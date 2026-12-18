"""제어 카메라 프로그램에서 영상을 받는 스레드. ROS를 모른다(노드가 콜백으로 받음).

PairClient  : http://127.0.0.1:8091 — GET /info 한 번, GET /pair?after=<번호> 롱폴(서버가 최대 1초 기다림, 없으면 204)
MjpegClient : http://127.0.0.1:8090/stream.mjpg — multipart/x-mixed-replace에서 JPEG만

끊기면 retry_min_s부터 두 배씩(최대 retry_max_s) 기다렸다가 다시 연결한다. 연결할 때마다 /info도 다시 읽는다.
"""
import http.client
import sys
import threading
import time
from urllib.parse import urlsplit

from .protocol import MjpegReader, boundary_from_content_type, parse_info, parse_pair


def split_url(url, default_path):
    parts = urlsplit(url if "://" in url else "http://" + url)
    if parts.scheme != "http" or not parts.hostname:
        raise ValueError(f"http 주소여야 합니다: {url!r}")
    path = parts.path.rstrip("/") if default_path is None else (parts.path or default_path)
    if parts.query:
        path += "?" + parts.query
    return parts.hostname, parts.port or 80, path


class LogLimiter:
    """같은 문장은 interval_s 안에 한 번만. 넘긴 횟수는 다음 문장에 붙인다."""

    def __init__(self, log, interval_s):
        self.log, self.interval_s, self.last = log, interval_s, {}

    def __call__(self, level, text, key=None):
        key, now = key or text, time.monotonic()
        last, skipped = self.last.get(key, (None, 0))
        if last is not None and now - last < self.interval_s:
            self.last[key] = (last, skipped + 1)
            return
        self.last[key] = (now, 0)
        self.log(level, text + (f" (그사이 {skipped}번 더)" if skipped else ""))


class _Client(threading.Thread):
    def __init__(self, url, log, timeout_s=3.0, retry_min_s=0.5, retry_max_s=5.0, log_interval_s=10.0):
        super().__init__(daemon=True, name=type(self).__name__)
        self.url, self.timeout_s, self.retry_min_s, self.retry_max_s = url, timeout_s, retry_min_s, retry_max_s
        self.log = LogLimiter(log, log_interval_s)
        self.stop_event = threading.Event()
        self.connected, self.last_error = False, "아직 연결 안 함"
        self.connects, self.failures, self.empty_polls, self.bad_frames, self.seq_resets = 0, 0, 0, 0, 0
        self._conn = None

    def stop(self, timeout=None):
        self.stop_event.set()
        conn = self._conn
        if conn is not None and conn.sock is not None:
            try:
                conn.sock.shutdown(2)   # 막혀 있는 읽기를 바로 깨운다
            except OSError:
                pass
        self.join(timeout)

    def run(self):
        backoff = self.retry_min_s
        while not self.stop_event.is_set():
            try:
                self._conn = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout_s)
                self.session()
            except Exception as exc:        # 무슨 오류든 받기 스레드는 죽지 않고 다시 연결한다
                if self.connected:          # 붙어 있다가 끊겼으면 짧게 기다리고 다시
                    backoff = self.retry_min_s
                if not self.stop_event.is_set():
                    self.failures += 1
                    self.last_error = f"{type(exc).__name__}: {exc}"
                    try:
                        self.log("warn", f"{self.url} 연결 끊김/실패 — {self.last_error}. {backoff:.1f}초 뒤 다시 연결", key="fail")
                    except Exception as log_exc:
                        print(f"[camera_bridge] 로그 실패({log_exc}): {self.last_error}", file=sys.stderr, flush=True)
            finally:
                self.connected = False
                if self._conn is not None:
                    self._conn.close()
                    self._conn = None
            if self.stop_event.wait(backoff):
                break
            backoff = min(backoff*2, self.retry_max_s)

    def _connected(self, text):
        self.connected, self.connects = True, self.connects + 1
        self.log("info", text, key=f"connect{self.connects}")


class PairClient(_Client):
    """on_info(CameraModel), on_pair(Pair, 받은 시스템 시각, 받은 perf_counter)."""

    def __init__(self, url, on_info, on_pair, log, reset_after_s=3.0, **kw):
        super().__init__(url, log, **kw)
        self.host, self.port, self.base = split_url(url, None)
        self.on_info, self.on_pair, self.reset_after_s = on_info, on_pair, reset_after_s

    def _get(self, path):
        self._conn.request("GET", self.base + path)
        response = self._conn.getresponse()
        return response, response.read()

    def session(self):
        response, body = self._get("/info")
        if response.status != 200:
            raise ConnectionError(f"/info HTTP {response.status}")
        model = parse_info(body)
        self.on_info(model)
        self._connected(f"{self.url} 연결: {model.width}x{model.height} fx={model.fx:.1f} fy={model.fy:.1f} "
                                       f"cx={model.cx:.1f} cy={model.cy:.1f} 깊이 단위 {model.depth_scale_mm}mm "
                                       f"제어 쪽 회전 {model.rotation_deg}°")
        after, empty_since = 0, None
        while not self.stop_event.is_set():
            response, body = self._get(f"/pair?after={after}")
            recv_perf, recv_wall = time.perf_counter(), time.time()
            if response.status == 204:
                self.empty_polls += 1
                now = time.monotonic()
                empty_since = empty_since or now
                # 서버가 재시작해 번호가 작아졌는데 after>번호를 "새 것 없음"으로 처리하는 경우를 대비
                if after and now - empty_since > self.reset_after_s:
                    self.log("warn", f"/pair가 {now - empty_since:.1f}초째 빈 응답 — 번호를 처음부터(after=0) 다시 받음", key="reset")
                    after, empty_since = 0, None
                continue
            if response.status != 200:
                raise ConnectionError(f"/pair HTTP {response.status}")
            empty_since = None
            try:
                pair = parse_pair(response.headers, body)
            except ValueError as exc:
                self.bad_frames += 1
                self.log("error", f"/pair 형식 오류, 이 한 쌍은 버림: {exc}", key="bad")
                continue
            if pair.seq <= after:
                self.seq_resets += 1
                self.log("warn", f"/pair 번호가 줄었음({after} → {pair.seq}) — 제어 프로그램 재시작으로 보고 이어 받음", key="seq")
            after = pair.seq
            try:
                self.on_pair(pair, recv_wall, recv_perf)
            except Exception as exc:   # 노드 쪽 오류로 받기 스레드가 죽지 않게
                self.bad_frames += 1
                self.log("error", f"발행 중 오류: {type(exc).__name__}: {exc}", key="publish")


class MjpegClient(_Client):
    """on_jpeg(JPEG bytes, 받은 시스템 시각, 받은 perf_counter)."""

    def __init__(self, url, on_jpeg, log, **kw):
        super().__init__(url, log, **kw)
        self.host, self.port, self.path = split_url(url, "/stream.mjpg")
        self.on_jpeg = on_jpeg

    def session(self):
        self._conn.request("GET", self.path)
        response = self._conn.getresponse()
        if response.status != 200:
            raise ConnectionError(f"MJPEG HTTP {response.status}")
        reader = MjpegReader(response, boundary_from_content_type(response.getheader("Content-Type")))
        self._connected(f"{self.url} 연결(MJPEG, 컬러만)")
        while not self.stop_event.is_set():
            jpeg = reader.next()
            recv_perf, recv_wall = time.perf_counter(), time.time()
            if jpeg[:2] != b"\xff\xd8":
                self.bad_frames += 1
                self.log("error", "MJPEG 부분이 JPEG가 아님, 버림", key="bad")
                continue
            try:
                self.on_jpeg(jpeg, recv_wall, recv_perf)
            except Exception as exc:
                self.bad_frames += 1
                self.log("error", f"발행 중 오류: {type(exc).__name__}: {exc}", key="publish")
