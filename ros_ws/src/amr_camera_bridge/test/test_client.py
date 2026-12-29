"""받기 스레드 시험(ROS 없이): 가짜 서버(tools/)를 같은 프로세스에서 띄워 204·끊김·재연결을 본다."""
import socket
import threading
import time

import pytest

import fake_mjpeg_server
import fake_pair_server
from amr_camera_bridge.client import LogLimiter, MjpegClient, PairClient, split_url
from fake_common import synthetic

FAST = dict(timeout_s=2.0, retry_min_s=0.1, retry_max_s=0.4, log_interval_s=0.0)


class Collector:
    def __init__(self):
        self.items, self.infos, self.logs, self.cond = [], [], [], threading.Condition()

    def info(self, model):
        self.infos.append(model)

    def pair(self, pair, wall, perf):
        with self.cond:
            self.items.append((pair.seq, pair.stamp, wall, pair))
            self.cond.notify_all()

    def jpeg(self, data, wall, perf):
        with self.cond:
            self.items.append((len(self.items) + 1, wall, wall, data))
            self.cond.notify_all()

    def log(self, level, text):
        self.logs.append((level, text))

    def wait(self, count, timeout=5.0):
        with self.cond:
            assert self.cond.wait_for(lambda: len(self.items) >= count, timeout), f"{len(self.items)}/{count}장, 로그 {self.logs[-5:]}"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def frames():
    return synthetic(10)


@pytest.fixture
def pair_server(frames):
    server = fake_pair_server.make_server(*frames, port=0, fps=20).start()
    yield server
    server.stop()


def start_pair(server, c, **kw):
    client = PairClient(f"http://127.0.0.1:{server.port}", c.info, c.pair, c.log, **dict(FAST, **kw))
    client.start()
    return client


def test_split_url():
    assert split_url("http://127.0.0.1:8091", None) == ("127.0.0.1", 8091, "")
    assert split_url("127.0.0.1:8090", "/stream.mjpg") == ("127.0.0.1", 8090, "/stream.mjpg")
    assert split_url("http://h:1/a/b?x=1", "/s") == ("h", 1, "/a/b?x=1")
    with pytest.raises(ValueError):
        split_url("https://h:1", None)


def test_log_limiter():
    out = []
    limit = LogLimiter(lambda level, text: out.append(text), 60)
    for _ in range(5):
        limit("warn", "같은 문장")
    limit("warn", "다른 문장")
    assert out == ["같은 문장", "다른 문장"]


def test_pair_stream(pair_server):
    c = Collector()
    client = start_pair(pair_server, c)
    try:
        c.wait(15)
        seqs = [x[0] for x in c.items]
        assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)      # 같은 장을 두 번 받지 않음
        assert c.infos and c.infos[0].width == 640 and c.infos[0].d[2] == pytest.approx(0.001)
        assert all(0 <= wall - stamp < 0.1 for _, stamp, wall, _ in c.items)
        assert c.items[0][3].depth_raw.shape == (480, 640)
        assert client.connected and client.connects == 1 and client.failures == 0
    finally:
        client.stop(2)


def test_pair_204_when_camera_stalls(pair_server):
    c = Collector()
    client = start_pair(pair_server, c)
    try:
        c.wait(3)
        pair_server.producer.paused.set()
        time.sleep(2.5)                      # 서버가 1초씩 기다렸다가 204
        stalled = len(c.items)
        assert client.empty_polls >= 2 and client.connected and client.failures == 0
        pair_server.producer.paused.clear()
        c.wait(stalled + 5)
        assert client.connects == 1          # 204만으로는 다시 연결하지 않음
    finally:
        client.stop(2)


def test_pair_reconnect_after_drop(pair_server):
    c = Collector()
    client = start_pair(pair_server, c)
    try:
        c.wait(3)
        assert pair_server.drop_connections() >= 1
        n = len(c.items)
        c.wait(n + 5)
        assert client.connects >= 2 and client.failures >= 1
        assert len(c.infos) >= 2             # 다시 연결하면 /info도 다시 읽음
    finally:
        client.stop(2)


def test_pair_server_restart_seq_reset(frames):
    port = free_port()
    server = fake_pair_server.make_server(*frames, port=port, fps=20).start()
    c = Collector()
    client = start_pair(server, c)
    try:
        c.wait(20)
        server.stop()
        time.sleep(0.5)
        assert not client.connected or client.failures >= 1
        server = fake_pair_server.make_server(*frames, port=port, fps=20).start()   # 번호 1부터 다시
        n = len(c.items)
        c.wait(n + 3, timeout=8)
        assert c.items[n][0] < c.items[n-1][0]     # 새 서버의 작은 번호도 받음
        assert client.connects >= 2
    finally:
        client.stop(2)
        server.stop()


def test_pair_seq_goes_back_on_same_connection(pair_server):
    """연결은 그대로인데 번호만 작아진 경우(서버 쪽 재시작을 흉내): 이어 받고 seq_resets를 센다."""
    c = Collector()
    client = start_pair(pair_server, c)
    try:
        c.wait(10)
        with pair_server.producer.cond:
            pair_server.producer.share["seq"] = 0
        n = len(c.items)
        c.wait(n + 3)
        assert client.seq_resets >= 1 and client.connects == 1
    finally:
        client.stop(2)


def test_pair_server_not_up_yet(frames):
    port = free_port()
    c = Collector()
    client = PairClient(f"http://127.0.0.1:{port}", c.info, c.pair, c.log, **FAST)
    client.start()
    server = None
    try:
        time.sleep(1.0)
        assert client.failures >= 2 and not client.connected      # 간격을 두고 계속 시도, 죽지 않음
        assert not any(level == "error" for level, _ in c.logs)
        server = fake_pair_server.make_server(*frames, port=port, fps=20).start()
        c.wait(3, timeout=5)
        assert client.connected
    finally:
        client.stop(2)
        if server:
            server.stop()


def test_pair_depth_scale(frames):
    server = fake_pair_server.make_server(*frames, port=0, fps=20, depth_scale_mm=0.25).start()
    c = Collector()
    client = start_pair(server, c)
    try:
        c.wait(2)
        assert c.infos[0].depth_scale_mm == 0.25
        raw = c.items[0][3].depth_raw
        assert raw.max() == 20000                # 5000mm / 0.25
    finally:
        client.stop(2)
        server.stop()


@pytest.mark.parametrize("with_length", [True, False])
def test_mjpeg_stream_and_reconnect(frames, with_length):
    server = fake_mjpeg_server.make_server(frames[0], port=0, fps=20, with_length=with_length, resend=False).start()
    c = Collector()
    client = MjpegClient(f"http://127.0.0.1:{server.port}/stream.mjpg", c.jpeg, c.log, **FAST)
    client.start()
    try:
        c.wait(10)
        jpegs = {x[3] for x in c.items}
        assert all(j[:2] == b"\xff\xd8" and j[-2:] == b"\xff\xd9" for j in jpegs)
        assert jpegs <= {f[0] for f in frames[0]}      # 보낸 JPEG 그대로(앞뒤 줄바꿈 없음)
        server.drop_connections()
        n = len(c.items)
        c.wait(n + 5)
        assert client.connects >= 2
    finally:
        client.stop(2)
        server.stop()


def test_mjpeg_resend_while_camera_stalls(frames):
    """실제 제어 코드처럼 카메라가 멈춰도 같은 장을 계속 보냄: 연결은 유지되고 받은 바이트는 모두 같음."""
    server = fake_mjpeg_server.make_server(frames[0], port=0, fps=20).start()
    c = Collector()
    client = MjpegClient(f"http://127.0.0.1:{server.port}/stream.mjpg", c.jpeg, c.log, **FAST)
    client.start()
    try:
        c.wait(3)
        server.producer.paused.set()
        time.sleep(0.2)
        n = len(c.items)
        time.sleep(1.0)
        repeated = [x[3] for x in c.items[n:]]
        assert len(repeated) >= 10 and len(set(repeated)) == 1      # 같은 장이 주기마다 옴
        assert client.connects == 1 and client.failures == 0
    finally:
        client.stop(2)
        server.stop()


def test_mjpeg_wrong_path(frames):
    server = fake_mjpeg_server.make_server(frames[0], port=0, fps=20).start()
    c = Collector()
    client = MjpegClient(f"http://127.0.0.1:{server.port}/nothing", c.jpeg, c.log, **FAST)
    client.start()
    try:
        time.sleep(0.8)
        assert client.failures >= 1 and "404" in client.last_error and not c.items
    finally:
        client.stop(2)
        server.stop()


# ---- 제어 실제 구현(RgbdServer 복사본)으로 ----
import fake_control_rgbd_server as ctrl   # noqa: E402


@pytest.fixture
def control(frames):
    server = ctrl.FakeControl(*frames, port=0, fps=20).start()
    yield server
    server.stop()


def start_control_client(server, c, **kw):
    client = PairClient(f"http://127.0.0.1:{server.port}", c.info, c.pair, c.log, **dict(FAST, **kw))
    client.start()
    return client


def first_new_calibration(c, old_cal, timeout=6.0):
    """calibration_id가 old_cal과 다른 첫 쌍(seq, 받은 시각, Pair)."""
    end = time.time() + timeout
    while time.time() < end:
        with c.cond:
            for seq, stamp, wall, pair in c.items:
                if pair.calibration_id != old_cal:
                    return seq, wall, pair
            c.cond.wait(0.05)
    raise AssertionError(f"{timeout}초 안에 다시 받지 못함, 로그 {c.logs[-5:]}")


def test_control_each_response_closes(control):
    """HTTP/1.0: 응답마다 연결이 닫혀도 끊김으로 세지 않고 바로 새 연결, 빠진 번호 없음."""
    c = Collector()
    client = start_control_client(control, c)
    try:
        c.wait(30)
        seqs = [x[0] for x in c.items]
        assert seqs == list(range(seqs[0], seqs[0] + len(seqs)))    # 20Hz에서도 번호가 하나도 안 빠짐
        assert client.failures == 0 and client.connects == 1
        assert client.tcp_connects >= len(seqs)                       # 요청마다 새 TCP 연결
        assert c.infos[0].calibration_id and c.items[0][3].calibration_id == c.infos[0].calibration_id
        assert c.items[0][3].depth_scale_mm == 1.0
    finally:
        client.stop(2)


def test_control_503_before_first_frame(frames):
    server = ctrl.FakeControl(*frames, port=0, fps=20)
    server.paused.set()
    server.start()
    c = Collector()
    client = start_control_client(server, c)
    try:
        time.sleep(1.0)
        assert client.info_waits >= 3 and client.failures == 0 and client.connected   # 끊김이 아니라 기다림
        assert "503" in client.state_text() and not c.items
        server.resume()
        c.wait(5)
        assert client.failures == 0 and client.connects == 1
    finally:
        client.stop(2)
        server.stop()


def test_control_camera_error_invalidate(control):
    c = Collector()
    client = start_control_client(control, c)
    try:
        c.wait(5)
        control.pause()
        control.invalidate()
        time.sleep(1.5)
        assert client.empty_polls >= 1 and client.failures == 0
        control.resume()
        n = len(c.items)
        c.wait(n + 5)
    finally:
        client.stop(2)


def test_control_recalibrate_same_program(control):
    """같은 프로그램 안에서 보정값을 다시 읽음: 번호는 이어지고 /info를 다시 읽음."""
    c = Collector()
    client = start_control_client(control, c)
    try:
        c.wait(5)
        old = c.infos[-1].calibration_id
        control.recalibrate()
        n = len(c.items)
        c.wait(n + 10)
        assert c.infos[-1].calibration_id != old and client.calibration_changes == 1
        assert client.seq_resets == 0 and client.failures == 0
    finally:
        client.stop(2)


@pytest.mark.parametrize("downtime", [0.0, 1.0])
def test_control_restart(control, downtime):
    """제어 재시작(번호 1부터, 새 calibration_id). downtime 0 = 포트가 안 닫히는 가장 빠른 재시작."""
    c = Collector()
    client = start_control_client(control, c)
    try:
        c.wait(50)                         # after(약 50)를 새 서버가 1초(20장) 안에 따라잡지 못하게. 실제는 수천
        old_cal, old_seq = c.items[-1][3].calibration_id, c.items[-1][0]
        t0 = time.time()
        control.restart(downtime)
        seq, wall, pair = first_new_calibration(c, old_cal)
        took = wall - (t0 + downtime)      # 서버가 다시 켜진 뒤 첫 쌍까지
        assert seq < old_seq               # 새 서버 번호(1부터 다시). 롱폴 1초 동안 쌓인 것 중 최신을 받음
        assert took < 2.0                  # 3초 예비(after=0)보다 빨리
        assert c.infos[-1].calibration_id == pair.calibration_id
        if downtime == 0:
            assert client.calibration_changes == 1 and client.failures == 0
    finally:
        client.stop(2)


def test_control_max_clients(control):
    """제어 서버는 최대 4연결. 다리 노드는 1개만 씀 → 다른 3개가 붙어 있어도 받음."""
    import http.client as hc
    others = []
    for _ in range(3):
        conn = hc.HTTPConnection("127.0.0.1", control.port, timeout=3)
        conn.request("GET", "/pair?after=999999")   # 1초씩 붙잡는 요청
        others.append(conn)
    c = Collector()
    client = start_control_client(control, c)
    try:
        c.wait(10)
    finally:
        client.stop(2)
        for conn in others:
            conn.close()
