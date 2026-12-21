#!/usr/bin/env python3
"""제어 실제 8091 구현을 흉내 낸 가짜 서버(개발 PC 시험 전용).

RgbdPair·RgbdStore·RgbdHandler·RgbdServer·read_rgbd_calibration은 제어 IPC의
~/amr_remote_client/amr_openvino_camera_depth_amr02.py(12/18 17:19 반영본, md5 74e2a5c4…)에서 그대로 복사했다.
바꾼 것은 카메라 부분뿐: pyorbbecsdk 대신 녹화(png)를 TARGET_FPS로 store.publish 한다(run_camera_pipeline의 publish 줄과 같은 인자).

  python3 fake_control_rgbd_server.py --record ~/laptop_records/20261110_134056_826bc7bd
  python3 fake_control_rgbd_server.py --synthetic

시험용 조작(FakeControl): pause/resume(카메라 멈춤), invalidate(카메라 오류), recalibrate(같은 프로그램 안에서 보정값 다시 읽음),
restart(제어 프로그램 재시작: 포트 닫힘 → 번호 1부터, 새 calibration_id).
"""
import argparse
import json
import math
import re
import socket
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from fake_common import load_record, synthetic

RGBD_HOST, RGBD_PORT = '127.0.0.1', 8091
TARGET_FPS = 10
FRAME_TIMEOUT_S = 0.35

stop_event = threading.Event()


# ---- 제어 코드에서 그대로 복사(시작) ----
@dataclass(frozen=True)
class RgbdPair:
    seq: int
    stamp: float
    received_at: float
    info: dict
    color: bytes
    depth: bytes


class RgbdStore:
    def __init__(self):
        self.changed = threading.Condition()
        self.latest = None
        self.seq = 0

    def publish(self, stamp, received_at, info, color, depth):
        with self.changed:
            self.seq += 1
            self.latest = RgbdPair(self.seq, stamp, received_at, info, color, depth)
            self.changed.notify_all()

    def invalidate(self):
        with self.changed:
            self.latest = None
            self.changed.notify_all()

    def _fresh(self):
        pair = self.latest
        if pair is not None and time.monotonic() - pair.received_at <= FRAME_TIMEOUT_S:
            return pair
        return None

    def get_latest(self):
        with self.changed:
            return self._fresh()

    def wait_after(self, after):
        deadline = time.monotonic() + 1.0
        with self.changed:
            while not stop_event.is_set():
                pair = self._fresh()
                if pair is not None and pair.seq > after:
                    return pair
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self.changed.wait(remaining)
        return None


class RgbdHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        # The AI bridge polls at frame rate. Keep the control terminal quiet.
        pass

    def reply(self, status, content_type=None, chunks=(), headers=()):
        self.send_response(status)
        self.send_header('Cache-Control', 'no-store')
        if content_type:
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(sum(map(len, chunks))))
        for name, value in headers:
            self.send_header(name, str(value))
        self.end_headers()
        for chunk in chunks:
            self.wfile.write(chunk)

    def do_GET(self):
        try:
            self.serve_rgbd()
        except OSError:
            # Disconnects and write timeouts are confined to this client.
            pass

    def serve_rgbd(self):
        try:
            url = urlsplit(self.path)
            query = parse_qs(url.query, keep_blank_values=True, max_num_fields=2)
            if url.path == '/pair':
                values = query.get('after', ['0'])
                if (query.keys() - {'after'} or len(values) != 1
                        or not re.fullmatch(r'[0-9]{1,19}', values[0])):
                    raise ValueError('Invalid after')
                after = int(values[0])
        except ValueError:
            self.send_error(400)
            return

        if url.path == '/info':
            pair = self.server.store.get_latest()
            if pair is None:
                body = b'{"error":"No fresh calibrated RGB-D pair"}'
                self.reply(503, 'application/json', (body,))
            else:
                body = json.dumps(pair.info, allow_nan=False).encode()
                self.reply(200, 'application/json', (body,))
        elif url.path == '/pair':
            pair = self.server.store.wait_after(after)
            if pair is None:
                self.reply(204)
                return
            headers = (
                ('X-Seq', pair.seq),
                ('X-Stamp', f'{pair.stamp:.9f}'),
                ('X-Color-Bytes', len(pair.color)),
                ('X-Depth-Width', pair.info['width']),
                ('X-Depth-Height', pair.info['height']),
                ('X-Depth-Scale', pair.info['depth_scale']),
                ('X-Calibration-Id', pair.info['calibration_id']),
            )
            self.reply(200, 'application/octet-stream', (pair.color, pair.depth), headers)
        else:
            self.send_error(404)


class RgbdServer(ThreadingHTTPServer):
    max_clients = 4
    request_queue_size = 4

    def __init__(self, address, store):
        self.store = store
        self.clients = {}
        self.clients_lock = threading.Lock()
        super().__init__(address, RgbdHandler)

    def process_request(self, request, client_address):
        with self.clients_lock:
            admitted = len(self.clients) < self.max_clients
            if admitted:
                self.clients[request] = time.monotonic() + 3.0
        if not admitted:
            self.shutdown_request(request)
            return
        try:
            request.settimeout(1.5)
            request.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 64 * 1024)
            super().process_request(request, client_address)
        except Exception:
            with self.clients_lock:
                self.clients.pop(request, None)
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self.clients_lock:
                self.clients.pop(request, None)

    def service_actions(self):
        now = time.monotonic()
        with self.clients_lock:
            expired = [client for client, deadline in self.clients.items() if now >= deadline]
        for client in expired:
            try:
                client.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def read_rgbd_calibration(pipeline, rotate):
    params = pipeline.get_camera_param()
    intr = params.rgb_intrinsic
    dist = params.rgb_distortion
    intrinsics = {name: float(getattr(intr, name)) for name in ('fx', 'fy', 'cx', 'cy')}
    distortion = {name: float(getattr(dist, name)) for name in
                  ('k1', 'k2', 'p1', 'p2', 'k3', 'k4', 'k5', 'k6')}
    if (not all(map(math.isfinite, (*intrinsics.values(), *distortion.values())))
            or intrinsics['fx'] <= 0 or intrinsics['fy'] <= 0
            or intr.width <= 0 or intr.height <= 0):
        raise ValueError('SDK did not return usable color intrinsics')
    return {
        **intrinsics,
        'calibration_id': uuid4().hex,
        'distortion': distortion,
        'distortion_model': getattr(dist.model, 'name', str(dist.model)),
        'width': int(intr.width),
        'height': int(intr.height),
        'depth_unit': 'mm',
        'depth_scale_unit': 'mm_per_raw_unit',
        'depth_format': 'uint16',
        'depth_byte_order': 'little-endian',
        'depth_layout': 'row-major',
        'depth_aligned_to': 'color',
        'rotated': False,
        'rotation_degrees': 0,
        'acs_rotation_degrees': 180 if rotate else 0,
        'mirrored': bool(params.is_mirrored),
    }
# ---- 제어 코드에서 그대로 복사(끝) ----


class FakePipeline:
    """pyorbbecsdk Pipeline.get_camera_param()만 흉내(녹화의 K·왜곡)."""

    def __init__(self, info):
        d = {**dict(k1=0., k2=0., p1=0., p2=0., k3=0., k4=0., k5=0., k6=0.), **(info.get("distortion") or {})}
        self.params = SimpleNamespace(
            rgb_intrinsic=SimpleNamespace(fx=info["fx"], fy=info["fy"], cx=info["cx"], cy=info["cy"],
                                          width=info["width"], height=info["height"]),
            rgb_distortion=SimpleNamespace(model=SimpleNamespace(name="BROWN_CONRADY_K6"), **d),
            is_mirrored=False)

    def get_camera_param(self):
        return self.params


class FakeControl:
    """제어 카메라 프로그램의 8091 부분: 녹화를 TARGET_FPS로 store.publish + RgbdServer."""

    def __init__(self, frames, info, port=RGBD_PORT, fps=TARGET_FPS, depth_scale=1.0):
        self.frames, self.pipeline, self.port, self.period, self.depth_scale = frames, FakePipeline(info), port, 1.0/fps, depth_scale
        self.paused, self.halt = threading.Event(), threading.Event()
        self.lock = threading.Lock()
        self.store = self.server = self.calibration = None
        self.restarts = 0

    def start(self):
        stop_event.clear()
        self._open()
        threading.Thread(target=self._camera, daemon=True, name="fake-camera").start()
        return self

    def _open(self):
        with self.lock:
            self.store, self.calibration = RgbdStore(), None
            self.server = RgbdServer((RGBD_HOST, self.port), self.store)
            self.port = self.server.server_address[1]
            self.opened_m = time.monotonic()
            threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.2}, daemon=True,
                             name="amr02-rgbd-http").start()

    def _close(self):
        with self.lock:
            server, self.server, self.store = self.server, None, None
        if server is not None:
            server.shutdown()
            server.server_close()

    def _camera(self):
        i, next_t = 0, time.perf_counter()
        while not self.halt.is_set():
            next_t += self.period
            delay = next_t - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                next_t = time.perf_counter()
            if self.paused.is_set():
                continue
            with self.lock:
                store = self.store
                if store is None:
                    continue
                if self.calibration is None:
                    self.calibration = read_rgbd_calibration(self.pipeline, False)
                calibration = self.calibration
            color, depth = self.frames[i % len(self.frames)]
            i += 1
            raw = depth if self.depth_scale == 1.0 else (depth / self.depth_scale).round().clip(0, 65535).astype('uint16')
            # run_camera_pipeline: store.publish(stamp, now, {**calibration, 'depth_scale': scale}, color, raw.astype('<u2').tobytes())
            store.publish(time.time(), time.monotonic(), {**calibration, 'depth_scale': self.depth_scale},
                          color, raw.astype('<u2', copy=False).tobytes())

    # 시험용 조작
    def pause(self):
        self.paused.set()

    def resume(self):
        self.paused.clear()

    def invalidate(self):
        with self.lock:
            if self.store is not None:
                self.store.invalidate()

    def recalibrate(self):
        """같은 프로그램 안에서 보정값을 다시 읽음(카메라 오류 뒤처럼): 번호는 이어지고 calibration_id만 바뀜."""
        with self.lock:
            self.calibration = None

    def restart(self, downtime_s=2.0):
        """제어 프로그램 재시작: 포트가 downtime_s 동안 닫힘, 다시 켜지면 번호 1부터·새 calibration_id.
        downtime_s=0이면 포트를 닫지 않고 store만 새로(받는 쪽이 연결 끊김을 못 보는 가장 빠른 재시작)."""
        self.restarts += 1
        if downtime_s <= 0:
            with self.lock:
                self.store, self.calibration = RgbdStore(), None
                self.server.store = self.store
            return
        self._close()
        time.sleep(downtime_s)
        self._open()

    def stop(self):
        self.halt.set()
        stop_event.set()
        self._close()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--record")
    p.add_argument("--synthetic", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--port", type=int, default=RGBD_PORT)
    p.add_argument("--fps", type=float, default=TARGET_FPS)
    p.add_argument("--depth-scale", type=float, default=1.0, help="SDK get_depth_scale() 흉내(mm per raw unit)")
    a = p.parse_args()
    frames, info = synthetic() if a.synthetic or not a.record else load_record(a.record, a.limit)
    control = FakeControl(frames, info, a.port, a.fps, a.depth_scale).start()
    print(f"fake control rgbd server {RGBD_HOST}:{control.port} {len(frames)}장 {a.fps}Hz (제어 RgbdServer 복사본)", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        control.stop()


if __name__ == "__main__":
    main()
