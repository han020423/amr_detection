"""가짜 제어 카메라 서버 공용 부분(개발 PC 시험 전용). 녹화(컬러·깊이 png)나 만든 영상을 fps로 흘린다.

설계 문서(docs/AMR02_카메라_제어유지안.md 4.1)의 share_put/share_cond 구조를 그대로 따라 한다:
생산 스레드가 최신 한 쌍만 바꿔 끼우고, HTTP 스레드들이 그것을 보낸다.
"""
import glob
import json
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np

DISTORTION_KEYS = ("k1", "k2", "p1", "p2", "k3", "k4", "k5", "k6")


def load_record(folder, limit=0, quality=90):
    """녹화 폴더(<시각>_rgb.png, <시각>_depth.png, <시각>_scene.json) → (프레임 목록, /info dict).
    컬러는 카메라 MJPG처럼 JPEG로 다시 눌러 둔다. 깊이는 16비트 mm."""
    colors = sorted(glob.glob(os.path.join(os.path.expanduser(folder), "*_rgb.png")))
    if limit:
        colors = colors[:limit]
    frames = []
    for path in colors:
        depth = cv2.imread(path.replace("_rgb.png", "_depth.png"), cv2.IMREAD_UNCHANGED)
        bgr = cv2.imread(path, cv2.IMREAD_COLOR)
        if bgr is None or depth is None or depth.dtype != np.uint16 or depth.shape != bgr.shape[:2]:
            continue
        ok, jpeg = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, quality])
        frames.append((jpeg.tobytes(), np.ascontiguousarray(depth)))
    if not frames:
        raise FileNotFoundError(f"컬러·깊이 png 쌍이 없습니다: {folder}")
    h, w = frames[0][1].shape
    info = dict(width=w, height=h, fx=500.0, fy=500.0, cx=(w-1)/2, cy=(h-1)/2, depth_scale_mm=1.0, rotation_deg=0)
    scenes = sorted(glob.glob(os.path.join(os.path.expanduser(folder), "*_scene.json")))
    if scenes:
        scene = json.load(open(scenes[0], encoding="utf-8"))
        k, d = scene.get("camera_k"), scene.get("camera_d") or []
        if k:
            info.update(fx=k[0], fy=k[4], cx=k[2], cy=k[5])
        info["distortion"] = {key: float(v) for key, v in zip(DISTORTION_KEYS, d)}
    return frames, info


def synthetic(count=30, width=640, height=480, quality=90):
    """녹화가 없을 때: 번호가 찍힌 색 영상과 0.5~5m 경사 깊이."""
    frames = []
    for i in range(count):
        bgr = np.zeros((height, width, 3), np.uint8)
        bgr[:, :, 0] = np.linspace(0, 255, width, dtype=np.uint8)[None, :]
        bgr[:, :, 1] = (i*8) % 256
        cv2.putText(bgr, f"{i:03d}", (40, 120), cv2.FONT_HERSHEY_SIMPLEX, 3, (255, 255, 255), 6)
        depth = np.tile(np.linspace(500, 5000, width, dtype=np.uint16)[None, :], (height, 1))
        depth[:20, :20] = 0
        ok, jpeg = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, quality])
        frames.append((jpeg.tobytes(), depth))
    info = dict(width=width, height=height, fx=369.07, fy=368.93, cx=317.58, cy=239.91, depth_scale_mm=1.0,
                rotation_deg=0, distortion=dict(k1=0.01, k2=-0.02, p1=0.001, p2=-0.002, k3=0.003))
    return frames, info


class Producer(threading.Thread):
    """fps로 다음 프레임을 '찍는다'. stamp = 찍은 시각(time.time()), seq는 1부터."""

    def __init__(self, frames, fps=10.0, depth_scale_mm=1.0):
        super().__init__(daemon=True, name="producer")
        self.frames, self.period = frames, 1.0/fps
        # 깊이 단위 시험: 서버는 raw = mm / scale 로 낸다(받는 쪽이 × scale 해서 mm로 되돌려야 맞음)
        if depth_scale_mm != 1.0:
            self.frames = [(c, np.clip(np.rint(d/depth_scale_mm), 0, 65535).astype(np.uint16)) for c, d in frames]
        self.cond = threading.Condition()
        self.share = dict(seq=0)
        self.paused = threading.Event()
        self.stop_event = threading.Event()

    def run(self):
        i, next_t = 0, time.perf_counter()
        while not self.stop_event.is_set():
            next_t += self.period
            delay = next_t - time.perf_counter()
            if delay > 0:
                time.sleep(delay)
            else:
                next_t = time.perf_counter()
            if self.paused.is_set():
                continue
            color, depth = self.frames[i % len(self.frames)]
            i += 1
            with self.cond:   # 참조만 바꾸고 바로 나옴
                self.share = dict(seq=self.share["seq"] + 1, stamp=time.time(), color=color, depth=depth,
                                  w=depth.shape[1], h=depth.shape[0])
                self.cond.notify_all()

    def wait_newer(self, after, timeout):
        """after보다 새 것(또는 after가 지금 번호보다 크면 최신)을 기다림. 없으면 None."""
        with self.cond:
            ok = self.cond.wait_for(lambda: self.share["seq"] > after or 0 < self.share["seq"] < after, timeout)
            return dict(self.share) if ok else None


class FakeServer:
    """ThreadingHTTPServer 하나. drop_connections()로 열린 연결을 강제로 끊을 수 있다(끊김 시험)."""

    def __init__(self, handler, port, producer, host="127.0.0.1", **extra):
        handler_class = type("Handler", (handler,), dict(producer=producer, owner=self, **extra))
        self.httpd = ThreadingHTTPServer((host, port), handler_class)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.producer, self.sockets, self.lock = producer, set(), threading.Lock()
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True, name="httpd")

    def start(self):
        if not self.producer.is_alive():
            self.producer.start()
        self.thread.start()
        return self

    def drop_connections(self):
        with self.lock:
            sockets, self.sockets = list(self.sockets), set()
        for sock in sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        return len(sockets)

    def stop(self):
        self.httpd.shutdown()
        self.drop_connections()
        self.httpd.server_close()
        self.producer.stop_event.set()


class TrackedHandler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        with self.owner.lock:
            self.owner.sockets.add(self.connection)

    def finish(self):
        with self.owner.lock:
            self.owner.sockets.discard(self.connection)
        try:
            super().finish()
        except OSError:
            pass

    def log_message(self, *args):
        pass
