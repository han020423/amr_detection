"""ROS 노드 단위 시험(rclpy 필요, 서버 없음): 발행 메시지 내용·깊이 단위·회전·버리기·로그."""
import socket
import time

import cv2
import numpy as np
import pytest

rclpy = pytest.importorskip("rclpy")

from amr_camera_bridge.node import CameraBridge          # noqa: E402
from amr_camera_bridge.protocol import parse_info        # noqa: E402

INFO = dict(width=64, height=48, fx=40., fy=41., cx=30., cy=20., depth_scale_mm=1.0,
            distortion=dict(k1=0.1, p1=0.01, p2=-0.02))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module", autouse=True)
def ros():
    rclpy.init()
    yield
    rclpy.shutdown()


@pytest.fixture
def make():
    nodes = []

    def build(**kw):
        node = CameraBridge(url=f"http://127.0.0.1:{free_port()}", retry_min_s=5.0, retry_max_s=5.0, **kw)
        sent = []
        for name in ("color_pub", "depth_pub", "color_info_pub", "depth_info_pub"):
            if getattr(node, name) is not None:
                getattr(node, name).publish = lambda msg, n=name: sent.append((n, msg))
        nodes.append(node)
        return node, sent
    yield build
    for node in nodes:
        node.close()
        node.destroy_node()


def frame():
    bgr = np.zeros((48, 64, 3), np.uint8)
    bgr[:, :32] = (255, 0, 0)            # 왼쪽 파랑
    bgr[:24, :, 2] = 200                 # 위쪽 빨강 섞음
    ok, jpeg = cv2.imencode(".png", bgr)  # 무손실로 색 확인(cv2.imdecode는 png도 푼다)
    depth = np.arange(48*64, dtype=np.uint16).reshape(48, 64)
    return bgr, jpeg.tobytes(), depth


def test_log_levels_mixed(make):
    node, _ = make()
    for level in ("info", "warn", "error", "info", "warn"):   # 12/18 버그: 같은 위치에서 수준을 바꾸면 ValueError
        node._log(level, f"{level} 시험")


def test_publish_pair(make):
    node, sent = make()
    bgr, jpeg, depth = frame()
    stamp = time.time() - 0.05
    node.publish(stamp, jpeg, depth, 1.0, parse_info(INFO), time.time(), time.perf_counter())
    names = [n for n, _ in sent]
    assert names == ["color_info_pub", "depth_info_pub", "depth_pub", "color_pub"]
    msgs = dict(sent)
    color, dep, ci, di = msgs["color_pub"], msgs["depth_pub"], msgs["color_info_pub"], msgs["depth_info_pub"]
    assert {m.header.frame_id for m in msgs.values()} == {"camera_color_optical_frame"}
    assert len({(m.header.stamp.sec, m.header.stamp.nanosec) for m in msgs.values()}) == 1
    assert color.header.stamp.sec + color.header.stamp.nanosec*1e-9 == pytest.approx(stamp, abs=1e-6)
    assert (color.encoding, color.width, color.height, color.step) == ("rgb8", 64, 48, 192)
    rgb = np.frombuffer(bytes(color.data), np.uint8).reshape(48, 64, 3)
    assert (rgb == bgr[:, :, ::-1]).all()                              # BGR → RGB 순서
    assert (dep.encoding, dep.step, dep.is_bigendian) == ("16UC1", 128, 0)
    assert (np.frombuffer(bytes(dep.data), "<u2").reshape(48, 64) == depth).all()
    assert list(ci.k) == [40., 0., 30., 0., 41., 20., 0., 0., 1.] and ci.distortion_model == "rational_polynomial"
    assert list(ci.d) == pytest.approx([0.1, 0, 0.01, -0.02, 0, 0, 0, 0])
    assert list(ci.k) == list(di.k) and list(ci.d) == list(di.d) and (ci.width, ci.height) == (64, 48)
    assert node.published == 1 and node.samples[-1][2] >= 0


def test_depth_scale_to_mm(make):
    node, sent = make()
    _, jpeg, depth = frame()
    node.publish(time.time(), jpeg, depth, 0.5, parse_info(INFO), time.time(), time.perf_counter())
    dep = dict(sent)["depth_pub"]
    assert (np.frombuffer(bytes(dep.data), "<u2").reshape(48, 64) == np.rint(depth*0.5)).all()


def test_rotate_180(make):
    node, sent = make(rotate_deg=180)
    bgr, jpeg, depth = frame()
    node.publish(time.time(), jpeg, depth, 1.0, parse_info(INFO), time.time(), time.perf_counter())
    msgs = dict(sent)
    rgb = np.frombuffer(bytes(msgs["color_pub"].data), np.uint8).reshape(48, 64, 3)
    assert (rgb == bgr[::-1, ::-1, ::-1]).all()
    assert (np.frombuffer(bytes(msgs["depth_pub"].data), "<u2").reshape(48, 64) == depth[::-1, ::-1]).all()
    k, d = msgs["color_info_pub"].k, msgs["color_info_pub"].d
    assert (k[2], k[5]) == (63 - 30., 47 - 20.) and list(d[2:4]) == pytest.approx([-0.01, 0.02])


def test_size_mismatch_publishes_color_only(make):
    node, sent = make()
    _, jpeg, _ = frame()
    node.publish(time.time(), jpeg, np.zeros((24, 32), np.uint16), 1.0, parse_info(INFO), time.time(), time.perf_counter())
    assert [n for n, _ in sent] == ["color_info_pub", "color_pub"] and node.errors == 1


def test_info_size_differs_scaled(make):
    node, sent = make()
    _, jpeg, depth = frame()
    node.publish(time.time(), jpeg, depth, 1.0, parse_info(dict(INFO, width=128, height=96, fx=80., cx=60.)),
                 time.time(), time.perf_counter())
    ci = dict(sent)["color_info_pub"]
    assert (ci.width, ci.height, ci.k[0], ci.k[2]) == (64, 48, 40., 30.)


def test_old_frame_dropped(make):
    node, sent = make(max_age_s=1.0)
    _, jpeg, depth = frame()
    node.publish(time.time() - 1.5, jpeg, depth, 1.0, parse_info(INFO), time.time(), time.perf_counter())
    assert not sent and node.stale_dropped == 1


def test_bad_jpeg(make):
    node, sent = make()
    node.publish(time.time(), b"\xff\xd8broken", None, 1.0, None, time.time(), time.perf_counter())
    assert not sent and node.errors == 1


def test_mjpeg_mode_has_no_depth_topics(make, tmp_path):
    path = tmp_path / "info.json"
    path.write_text('{"width":64,"height":48,"fx":40,"fy":41,"cx":30,"cy":20,"depth_scale_mm":1}')
    node, sent = make(source="mjpeg", camera_info_file=str(path))
    assert node.depth_pub is None and node.depth_info_pub is None
    _, jpeg, _ = frame()
    node.on_jpeg(jpeg, time.time(), time.perf_counter())
    assert [n for n, _ in sent] == ["color_info_pub", "color_pub"]


@pytest.mark.parametrize("bad", [dict(source="x"), dict(rotate_deg=90), dict(stale_timeout_s=0), dict(qos="fast")])
def test_bad_params(bad):
    with pytest.raises(ValueError):
        node = CameraBridge(url=f"http://127.0.0.1:{free_port()}", **bad)
        node.close()


def test_mjpeg_repeated_frame_skipped(make):
    """제어 8090은 새 장면이 없어도 같은 장을 다시 보낸다: 같은 바이트면 다시 내지 않음."""
    node, sent = make(source="mjpeg")
    _, jpeg, _ = frame()
    other = cv2.imencode(".png", np.full((48, 64, 3), 7, np.uint8))[1].tobytes()
    for data in (jpeg, jpeg, jpeg, other, other, jpeg):
        node.on_jpeg(data, time.time(), time.perf_counter())
    assert node.published == 3 and node.repeated == 3          # jpeg, other, jpeg만 냄
    assert [n for n, _ in sent] == ["color_pub"]*3
    assert node.status()["repeated"] == 3


def test_mjpeg_repeats_count_as_no_new_image(make):
    """같은 장만 1초 넘게 오면 발행 0 + '새 영상 없음' 경고(끊김 처리와 같게)."""
    node, sent = make(source="mjpeg", stale_timeout_s=1.0)
    _, jpeg, _ = frame()
    node.on_jpeg(jpeg, time.time(), time.perf_counter())
    node.last_frame = time.monotonic() - 1.5                   # 마지막 새 장이 1.5초 전
    for _ in range(5):
        node.on_jpeg(jpeg, time.time(), time.perf_counter())
    node.watchdog()
    assert node.published == 1 and node.stalled_since is not None and node.last_stall_warn is not None
    other = cv2.imencode(".png", np.full((48, 64, 3), 9, np.uint8))[1].tobytes()
    node.on_jpeg(other, time.time(), time.perf_counter())       # 새 장면 → 다시 냄, 감시 풀림
    node.watchdog()
    assert node.published == 2 and node.stalled_since is None
