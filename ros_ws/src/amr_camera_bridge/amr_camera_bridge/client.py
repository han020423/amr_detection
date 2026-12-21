"""제어 카메라 프로그램에서 영상을 받는 스레드. ROS를 모른다(노드가 콜백으로 받음).

PairClient  : http://127.0.0.1:8091 — GET /info 한 번, GET /pair?after=<번호> 롱폴(서버가 최대 1초 기다림, 없으면 204)
MjpegClient : http://127.0.0.1:8090/stream.mjpg — multipart/x-mixed-replace에서 JPEG만

끊기면 retry_min_s(0.5초)부터 두 배씩(최대 retry_max_s 1초) 기다렸다가 다시 연결한다(같은 PC 안이라 거절된 연결 시도는 부담 없음). 연결할 때마다 /info도 다시 읽는다.

제어 실제 구현(12/18 amr_openvino_camera_depth_amr02.py RgbdServer)에 맞춘 것:
- HTTP/1.0이라 응답마다 서버가 연결을 닫는다 → http.client가 다음 요청 때 바로 새로 붙는다(끊김으로 세지 않음, 기다림 없음).
  연결은 늘 1개만 쓴다(서버는 최대 4개).
- /info는 0.35초 안의 새 쌍이 없으면 503 → 끊김이 아니라 "아직 영상 없음"으로 보고 0.2초마다 조용히 다시 물음.
- calibration_id는 제어 프로그램이 켜질 때(그리고 보정값을 다시 읽을 때)마다 바뀐다. /pair가 204일 때 /info의
  calibration_id가 바뀌었으면 재시작으로 보고 번호를 처음부터(after=0) 받는다. /pair 머리글 X-Calibration-Id가
  바뀌면 /info를 다시 읽는다.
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
    def __init__(self, url, log, timeout_s=3.0, retry_min_s=0.5, retry_max_s=1.0, log_interval_s=10.0):
        super().__init__(daemon=True, name=type(self).__name__)
        self.url, self.timeout_s, self.retry_min_s, self.retry_max_s = url, timeout_s, retry_min_s, retry_max_s
        self.log = LogLimiter(log, log_interval_s)
        self.stop_event = threading.Event()
        self.connected, self.last_error = False, "아직 연결 안 함"
        self.connects, self.failures, self.empty_polls, self.bad_frames, self.seq_resets = 0, 0, 0, 0, 0
        self.tcp_connects, self.info_waits, self.calibration_changes, self.duplicates = 0, 0, 0, 0
        self.note = ""          # 연결은 됐는데 영상이 없을 때 이유(감시 로그용)
        self._conn = None

    def state_text(self):
        if self.connected:
            return "연결됨, 새 영상 없음" + (f"({self.note})" if self.note else "")
        return f"연결 안 됨({self.last_error})"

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
                self._conn = _CountingConnection(self.host, self.port, timeout=self.timeout_s, owner=self)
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
                self.connected, self.note = False, ""
                if self._conn is not None:
                    self._conn.close()
                    self._conn = None
            if self.stop_event.wait(backoff):
                break
            backoff = min(backoff*2, self.retry_max_s)

    def _connected(self, text):
        self.connected, self.connects, self.note = True, self.connects + 1, ""
        if text:
            self.log("info", text, key=f"connect{self.connects}")


class _CountingConnection(http.client.HTTPConnection):
    """TCP 연결 수를 센다(서버가 응답마다 닫으면 요청 수만큼 늘어남)."""

    def __init__(self, *args, owner=None, **kw):
        super().__init__(*args, **kw)
        self.owner = owner

    def connect(self):
        super().connect()
        if self.owner is not None:
            self.owner.tcp_connects += 1


class PairClient(_Client):
    """on_info(CameraModel), on_pair(Pair, 받은 시스템 시각, 받은 perf_counter)."""

    def __init__(self, url, on_info, on_pair, log, reset_after_s=3.0, info_retry_s=0.2, **kw):
        super().__init__(url, log, **kw)
        self.host, self.port, self.base = split_url(url, None)
        self.on_info, self.on_pair, self.reset_after_s, self.info_retry_s = on_info, on_pair, reset_after_s, info_retry_s

    def _get(self, path):
        self._conn.request("GET", self.base + path)
        response = self._conn.getresponse()
        return response, response.read()

    def _read_info(self):
        """/info 200이 될 때까지. 503(0.35초 안 새 쌍 없음)은 조용히 다시 물음. 멈추라 하면 None."""
        while not self.stop_event.is_set():
            response, body = self._get("/info")
            if response.status == 200:
                return parse_info(body)
            if response.status != 503:
                raise ConnectionError(f"/info HTTP {response.status}")
            self.info_waits += 1
            self.connected, self.note = True, "/info 503: 제어 쪽에 아직 새 영상 없음"
            self.log("info", f"{self.url} 응답은 있으나 아직 새 영상 없음(/info 503) — 기다림", key="503")
            self.stop_event.wait(self.info_retry_s)
        return None

    def _use_info(self, model, why):
        self.on_info(model)
        cal = model.calibration_id[:8] if model.calibration_id else "-"
        self.log("info", f"{self.url} {why}: {model.width}x{model.height} fx={model.fx:.1f} fy={model.fy:.1f} "
                         f"cx={model.cx:.1f} cy={model.cy:.1f} 깊이 단위 {model.depth_scale_mm}mm 제어 쪽 회전 {model.rotation_deg}° "
                         f"보정 {cal} 왜곡 {model.source_distortion_model or '-'}", key=f"info{self.connects}{cal}{why}")

    def _fresh_info(self):
        response, body = self._get("/info")
        return parse_info(body) if response.status == 200 else None

    def session(self):
        model = self._read_info()
        if model is None:
            return
        self._connected("")
        self._use_info(model, "연결")
        after, empty_since, last, info_checked = 0, None, None, 0.0
        while not self.stop_event.is_set():
            response, body = self._get(f"/pair?after={after}")
            recv_perf, recv_wall = time.perf_counter(), time.time()
            if response.status == 204:
                self.empty_polls += 1
                self.note = "/pair 204: 1초 동안 새 쌍 없음"
                now = time.monotonic()
                empty_since = empty_since or now
                # 제어 프로그램이 다시 켜지면 번호가 1부터라 after>번호면 계속 204. /info의 calibration_id로 빨리 알아챔
                if after:
                    fresh = self._fresh_info()
                    if fresh is not None and fresh.calibration_id and fresh.calibration_id != model.calibration_id:
                        self.calibration_changes += 1
                        self.log("warn", f"/info 보정 번호가 바뀜({model.calibration_id[:8] or '-'} → {fresh.calibration_id[:8]}) — "
                                         f"제어 프로그램 재시작으로 보고 번호를 처음부터(after=0) 받음", key="restart")
                        model, after, empty_since = fresh, 0, None
                        self._use_info(model, "보정 번호 바뀜")
                        continue
                # 보정 번호가 없는 서버를 위한 예비: 3초째 204면 번호를 처음부터
                if after and now - empty_since > self.reset_after_s:
                    self.log("warn", f"/pair가 {now - empty_since:.1f}초째 빈 응답 — 번호를 처음부터(after=0) 다시 받음", key="reset")
                    after, empty_since = 0, None
                continue
            if response.status != 200:
                raise ConnectionError(f"/pair HTTP {response.status}")
            empty_since, self.note = None, ""
            try:
                pair = parse_pair(response.headers, body)
            except ValueError as exc:
                self.bad_frames += 1
                self.log("error", f"/pair 형식 오류, 이 한 쌍은 버림: {exc}", key="bad")
                continue
            if last == (pair.seq, pair.stamp, pair.calibration_id):   # after=0으로 되돌린 직후 같은 쌍이 다시 온 경우
                self.duplicates += 1
                after = pair.seq
                continue
            if pair.seq <= after:
                self.seq_resets += 1
                self.log("warn", f"/pair 번호가 줄었음({after} → {pair.seq}) — 제어 프로그램 재시작으로 보고 이어 받음", key="seq")
            # 같은 프로그램 안에서 보정값을 다시 읽은 경우(번호는 이어짐): camera_info를 새 값으로
            if pair.calibration_id and pair.calibration_id != model.calibration_id and time.monotonic() - info_checked > 1.0:
                info_checked = time.monotonic()
                fresh = self._fresh_info()
                if fresh is not None and fresh.calibration_id == pair.calibration_id:
                    self.calibration_changes += 1
                    model = fresh
                    self._use_info(model, "보정 번호 바뀜(/pair 머리글)")
            after, last = pair.seq, (pair.seq, pair.stamp, pair.calibration_id)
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
