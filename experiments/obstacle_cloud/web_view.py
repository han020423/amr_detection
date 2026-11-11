"""웹 화면(WSLg 창이 안 뜨는 문제 회피, 2026-11-11): 카메라 영상 위에 /amr/vision/detections를 같은 stamp 프레임에 그려
http://localhost:<port>/ 로 보여 준다(MJPEG). WSL 미러 네트워크라 Windows 브라우저에서 localhost로 열린다.

색: 초록 = YOLO, 주황 = 깊이 장애물(o<n>), 빨강 = Jetson이 나눈 조각(o<n>-k), 보라 = 등록 이름(registered:).
글자: id, 종류, 거리(가까운 점 z). 왼쪽 위: 박스 지연(stamp → 도착), 주기, 물체 수.
인자: --port 8765
"""
import argparse
import threading
import time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from sensor_msgs.msg import Image
from vision_msgs.msg import Detection2DArray

QOS = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.VOLATILE, history=HistoryPolicy.KEEP_LAST)


def ns(h):
    return h.stamp.sec * 1_000_000_000 + h.stamp.nanosec


class View(Node):
    def __init__(self):
        super().__init__("amr_web_view")
        self.frames = OrderedDict()
        self.lock = threading.Lock()
        self.jpeg, self.times, self.latency = None, [], 0.0
        self.create_subscription(Image, "/camera/color/image_raw", self.on_color, qos_profile_sensor_data)
        self.create_subscription(Detection2DArray, "/amr/vision/detections", self.on_det, QOS)

    def on_color(self, msg):
        img = np.frombuffer(bytes(msg.data), np.uint8).reshape(msg.height, msg.width, -1)
        if msg.encoding == "rgb8":
            img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
        with self.lock:
            self.frames[ns(msg.header)] = img
            while len(self.frames) > 40:
                self.frames.popitem(last=False)

    def on_det(self, msg):
        st = ns(msg.header)
        with self.lock:
            img = self.frames.get(st)
        if img is None:
            return
        now = self.get_clock().now().nanoseconds
        self.latency = (now - st) / 1e6
        self.times = [t for t in self.times if now - t < 3e9] + [now]
        canvas = img.copy()
        depth = 0
        for d in msg.detections:
            if not d.results:
                continue
            cls = d.results[0].hypothesis.class_id
            b = d.bbox
            x1, y1 = int(b.center.position.x - b.size_x / 2), int(b.center.position.y - b.size_y / 2)
            x2, y2 = int(b.center.position.x + b.size_x / 2), int(b.center.position.y + b.size_y / 2)
            z = d.results[0].pose.pose.position.z
            if cls.startswith("registered:"):
                color, label = (220, 60, 220), cls[len("registered:"):]
            elif cls == "obstacle":
                color, label = ((60, 60, 255) if "-" in d.id else (0, 165, 255)), "obstacle"
            else:
                color, label = (0, 220, 0), cls
            depth += cls == "obstacle" or cls.startswith("registered:")
            cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)
            text = f"{d.id} {label} {z:.2f}m" if z == z else f"{d.id} {label}"
            cv2.putText(canvas, text, (x1 + 2, max(14, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 3)
            cv2.putText(canvas, text, (x1 + 2, max(14, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1)
        rate = len(self.times) / 3.0
        head = f"box delay {self.latency:.0f}ms  {rate:.1f}Hz  depth objects {depth}  all {len(msg.detections)}"
        cv2.rectangle(canvas, (0, 0), (canvas.shape[1], 24), (0, 0, 0), -1)
        cv2.putText(canvas, head, (6, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
        ok, buf = cv2.imencode(".jpg", canvas, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if ok:
            self.jpeg = buf.tobytes()


PAGE = b"""<!doctype html><html><head><meta charset="utf-8"><title>amr view</title>
<style>body{margin:0;background:#111;color:#ddd;font-family:sans-serif}img{width:100%;max-width:1280px;display:block;margin:auto}
p{text-align:center;font-size:14px}</style></head><body><img src="/stream">
<p>green YOLO / orange depth obstacle / red Jetson split piece / purple registered name</p></body></html>"""


def serve(view, port):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path != "/stream":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(PAGE)
                return
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            last = None
            try:
                while True:
                    jpg = view.jpeg
                    if jpg is not None and jpg is not last:
                        self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n")
                        last = jpg
                    time.sleep(0.03)
            except (BrokenPipeError, ConnectionResetError):
                return

    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    rclpy.init()
    view = View()
    threading.Thread(target=serve, args=(view, a.port), daemon=True).start()
    print(f"http://localhost:{a.port}/", flush=True)
    rclpy.spin(view)


if __name__ == "__main__":
    main()
