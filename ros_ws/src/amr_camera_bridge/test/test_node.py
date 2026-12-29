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


# ---- source=driving_topics(주행 카메라 원본 토픽) ----
import json as _json                                       # noqa: E402

from sensor_msgs.msg import CameraInfo, CompressedImage, Image as RosImage   # noqa: E402

from test_register import COLOR as DCOLOR, DEPTH as DDEPTH, DRIVING_FILE, scene_depth   # noqa: E402

BASE_NS = 1_797_000_000_000_000_000


def drive_node(make, tmp_path, calibration=True, **kw):
    path = ""
    if calibration:
        p = tmp_path / "amr01.json"
        p.write_text(_json.dumps(DRIVING_FILE))
        path = str(p)
    node, sent = make(source="driving_topics", calibration_file=path, use_numba=False, **kw)
    status = []
    node.client.status_pub.publish = lambda msg: status.append(msg)
    return node, sent, status


def header(msg, ns, frame):
    msg.header.stamp.sec, msg.header.stamp.nanosec = ns//1_000_000_000, ns % 1_000_000_000
    msg.header.frame_id = frame
    return msg


def depth_msgs(ns, z):
    info = header(CameraInfo(width=640, height=480, distortion_model="plumb_bob", d=[0.0]*5,
                             k=[DDEPTH.fx, 0., DDEPTH.cx, 0., DDEPTH.fy, DDEPTH.cy, 0., 0., 1.]), ns, "camera_depth_optical_frame")
    img = header(RosImage(width=640, height=480, encoding="32FC1", is_bigendian=0, step=640*4, data=z.astype("<f4").tobytes()),
                 ns, "camera_depth_optical_frame")
    return info, img


def color_msg(ns, w=640, h=480):
    bgr = np.zeros((h, w, 3), np.uint8)
    bgr[:, : w//2] = (255, 0, 0)
    return header(CompressedImage(format="jpeg", data=cv2.imencode(".png", bgr)[1].tobytes()), ns, "camera_color_optical_frame")


def feed(node, ns_color, ns_depth, z):
    info, img = depth_msgs(ns_depth, z)
    node.client.on_depth_info(info)
    node.client.on_color(color_msg(ns_color))
    node.client.on_depth(img)


def stamp_of(msg):
    return msg.header.stamp.sec*1_000_000_000 + msg.header.stamp.nanosec


def test_driving_topics_and_values(make, tmp_path):
    node, sent, _ = drive_node(make, tmp_path)
    s = node.settings
    assert (s["color_topic"], s["depth_topic"], s["color_info_topic"], s["depth_info_topic"]) == (
        "/ai/camera/color/image_raw", "/ai/camera/depth/image_raw", "/ai/camera/color/camera_info", "/ai/camera/depth/camera_info")
    now = time.time_ns()
    feed(node, now, now - 4_000_000, scene_depth(back_z=2.0))       # 깊이가 컬러보다 4ms 앞
    msgs = dict(sent)
    assert [n for n, _ in sent] == ["color_info_pub", "depth_info_pub", "depth_pub", "color_pub"]
    assert {stamp_of(m) for m in msgs.values()} == {now}                 # 넷 다 컬러 시각
    assert {m.header.frame_id for m in msgs.values()} == {"camera_color_optical_frame"}
    d = np.frombuffer(bytes(msgs["depth_pub"].data), "<u2").reshape(480, 640)
    # 파일의 실제 회전(0.1° 안쪽)·z 위치 차이 때문에 깊이 렌즈 앞 평면이 컬러 쪽에서 조금 기울어 보임 → ±5mm
    v = d[d > 0].astype(int)
    assert msgs["depth_pub"].encoding == "16UC1" and np.abs(v - 2000).max() <= 5 and (d > 0).mean() > 0.9
    k = list(msgs["color_info_pub"].k)
    assert k[0] == pytest.approx(DRIVING_FILE["color"]["fx"]) and k[2] == pytest.approx(DRIVING_FILE["color"]["cx"])
    assert list(msgs["color_info_pub"].d)[0] == pytest.approx(DRIVING_FILE["color_distortion"][0])
    assert list(msgs["depth_info_pub"].k) == k
    st = node.status()
    assert st["paired"] == 1 and st["published"] == 1 and st["register_ms"]["n"] == 1


def test_driving_pair_too_far_dropped(make, tmp_path):
    node, sent, _ = drive_node(make, tmp_path)
    now = time.time_ns()
    feed(node, now, now + 31_000_000, scene_depth(back_z=2.0))      # 31ms 차이
    assert not sent and node.client.pairer.dropped_far == 1


def test_driving_rotate_180(make, tmp_path):
    node, sent, _ = drive_node(make, tmp_path, rotate_deg=180)
    box = (1.0, -0.30, -0.10, -0.08, 0.08)                           # 컬러 화면 왼쪽에 1m 상자
    now = time.time_ns()
    feed(node, now, now, scene_depth(box=box))
    msgs = dict(sent)
    d = np.frombuffer(bytes(msgs["depth_pub"].data), "<u2").reshape(480, 640)
    cols = np.flatnonzero((d == 1000).any(0))
    assert cols.min() > 320                                           # 돌린 뒤에는 오른쪽
    rgb = np.frombuffer(bytes(msgs["color_pub"].data), np.uint8).reshape(480, 640, 3)
    assert rgb[240, 600, 2] > 200 and rgb[240, 40, 2] < 50            # 파란 왼쪽 절반이 오른쪽으로
    k = msgs["color_info_pub"].k
    assert k[2] == pytest.approx(639 - DRIVING_FILE["color"]["cx"]) and list(msgs["depth_info_pub"].k) == list(k)


def test_driving_color_info_topic_first(make, tmp_path):
    """/camera/color/camera_info가 오면 파일보다 그것을 씀."""
    node, sent, _ = drive_node(make, tmp_path)
    node.client.on_color_info(header(CameraInfo(width=640, height=480, distortion_model="plumb_bob", d=[0.0]*5,
                                                k=[400., 0., 320., 0., 400., 240., 0., 0., 1.]), 1, "camera_color_optical_frame"))
    now = time.time_ns()
    feed(node, now, now, scene_depth(back_z=2.0))
    assert list(dict(sent)["color_info_pub"].k)[0] == 400. and node.client.color_model()[1] == "토픽"


def test_driving_no_calibration(make, tmp_path):
    node, sent, _ = drive_node(make, tmp_path, calibration=False)
    now = time.time_ns()
    feed(node, now, now, scene_depth(back_z=2.0))
    assert not sent and node.client.no_calibration == 1
    node.client.publish_status()


def test_driving_input_timeout_status(make, tmp_path):
    node, sent, status = drive_node(make, tmp_path, input_timeout_s=0.2)
    now = time.time_ns()
    feed(node, now, now, scene_depth(back_z=2.0))
    node.client.check_inputs()
    assert not node.client.down
    time.sleep(0.3)
    node.client.on_color(color_msg(time.time_ns()))                   # 컬러만 계속, 깊이·깊이 내부값은 끊김
    node.client.check_inputs()
    assert node.client.down == {"depth", "depth_info"} and status            # 바로 상태 토픽도 냄
    st = status[-1].status[0]
    assert st.level == st.WARN and "깊이" in st.message
    assert "깊이" in node.client.state_text()


def test_driving_rejects_camera_namespace(make, tmp_path):
    with pytest.raises(ValueError, match="/camera/"):
        make(source="driving_topics", color_topic="/camera/color/image_raw2")
