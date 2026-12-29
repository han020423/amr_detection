#!/usr/bin/env python3
"""가짜 8090 서버(개발 PC 시험 전용). 제어 카메라 프로그램의 /stream.mjpg(multipart/x-mixed-replace)를 흉내 낸다.

  python3 fake_mjpeg_server.py --record ~/laptop_records/20261110_134056_826bc7bd --fps 10
  python3 fake_mjpeg_server.py --synthetic --no-length   # 부분에 Content-Length를 안 붙임
  python3 fake_mjpeg_server.py --synthetic --only-new    # 새 장이 생길 때만 보냄(예전 동작)

기본 동작은 실제 제어 코드(amr_openvino_camera_depth_amr02.py Handler.do_GET, 12/18 확인)와 같다:
경계 b'--frame', 부분 머리글 Content-Type: image/jpeg + Content-Length, 새 장면이 없어도
time.sleep(1/fps)마다 최신 장을 그대로 다시 보낸다(카메라가 멈춰도 같은 장이 계속 옴).
"""
import argparse
import time

from fake_common import FakeServer, Producer, TrackedHandler, load_record, synthetic

BOUNDARY = "frame"


class MjpegHandler(TrackedHandler):
    with_length = True
    resend = True       # True = 실제 제어 코드처럼 주기마다 최신 장을 다시 보냄
    fps = 10.0

    def do_GET(self):
        if self.path.split("?")[0] != "/stream.mjpg":
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", f"multipart/x-mixed-replace; boundary={BOUNDARY}")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        after = 0
        try:
            while not self.producer.stop_event.is_set():
                if self.resend:
                    share = self.producer.wait_newer(0, 1.0)      # 첫 장이 생길 때까지만 기다림
                    if share is None:
                        continue
                    time.sleep(1.0/self.fps)
                else:
                    share = self.producer.wait_newer(after, 1.0)
                    if share is None:
                        continue
                    after = share["seq"]
                head = f"--{BOUNDARY}\r\nContent-Type: image/jpeg\r\n"
                if self.with_length:
                    head += f"Content-Length: {len(share['color'])}\r\n"
                self.wfile.write(head.encode() + b"\r\n" + share["color"] + b"\r\n")
                self.wfile.flush()
        except OSError:
            pass


def make_server(frames, port=8090, fps=10.0, with_length=True, host="127.0.0.1", resend=True):
    return FakeServer(MjpegHandler, port, Producer(frames, fps), host, with_length=with_length, resend=resend, fps=fps)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--record")
    p.add_argument("--synthetic", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--port", type=int, default=8090)
    p.add_argument("--fps", type=float, default=10.0)
    p.add_argument("--no-length", action="store_true", help="부분 머리글에 Content-Length를 빼고 보냄")
    p.add_argument("--only-new", action="store_true", help="새 장이 생길 때만 보냄(기본은 실제처럼 주기마다 다시 보냄)")
    a = p.parse_args()
    frames, _ = synthetic() if a.synthetic or not a.record else load_record(a.record, a.limit)
    server = make_server(frames, a.port, a.fps, not a.no_length, resend=not a.only_new).start()
    print(f"fake mjpeg server 127.0.0.1:{server.port}/stream.mjpg {len(frames)}장 {a.fps}Hz", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        server.stop()


if __name__ == "__main__":
    main()
