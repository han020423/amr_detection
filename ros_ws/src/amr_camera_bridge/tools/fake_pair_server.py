#!/usr/bin/env python3
"""가짜 8091 서버(개발 PC 시험 전용). 제어 카메라 프로그램이 내놓을 /info·/pair를 흉내 낸다.

  python3 fake_pair_server.py --record ~/laptop_records/20261110_134056_826bc7bd --fps 10
  python3 fake_pair_server.py --synthetic            # 녹화 없이 만든 영상

형식은 experiments/camera_bridge/RESULT_20261218.md "제어팀에 알려 줄 형식"과 같다.
"""
import argparse
import json
import time
from urllib.parse import parse_qs, urlsplit

from fake_common import FakeServer, Producer, TrackedHandler, load_record, synthetic


class PairHandler(TrackedHandler):
    protocol_version = "HTTP/1.1"      # 연결을 이어 씀(매번 새로 붙지 않게)
    info = {}
    wait_s = 1.0

    def _send(self, status, body=b"", headers=()):
        self.send_response(status)
        for key, value in headers:
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/info":
            return self._send(200, json.dumps(self.info).encode(), [("Content-Type", "application/json")])
        if url.path != "/pair":
            return self._send(404)
        try:
            after = int(parse_qs(url.query).get("after", ["0"])[0])
        except ValueError:
            return self._send(400)
        share = self.producer.wait_newer(after, self.wait_s)
        if share is None:
            return self._send(204)
        depth = share["depth"].astype("<u2", copy=False).tobytes()
        self._send(200, share["color"] + depth, [
            ("Content-Type", "application/octet-stream"),
            ("X-Seq", str(share["seq"])), ("X-Stamp", f"{share['stamp']:.6f}"),
            ("X-Color-Bytes", str(len(share["color"]))),
            ("X-Depth-Width", str(share["w"])), ("X-Depth-Height", str(share["h"]))])


def make_server(frames, info, port=8091, fps=10.0, depth_scale_mm=1.0, host="127.0.0.1"):
    info = dict(info, depth_scale_mm=depth_scale_mm)
    return FakeServer(PairHandler, port, Producer(frames, fps, depth_scale_mm), host, info=info)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--record", help="녹화 폴더(*_rgb.png, *_depth.png, *_scene.json)")
    p.add_argument("--synthetic", action="store_true")
    p.add_argument("--limit", type=int, default=0, help="앞에서 몇 장만(0=전부)")
    p.add_argument("--port", type=int, default=8091)
    p.add_argument("--fps", type=float, default=10.0)
    p.add_argument("--depth-scale-mm", type=float, default=1.0, help="raw 한 칸이 몇 mm인지(단위 변환 시험)")
    a = p.parse_args()
    frames, info = synthetic() if a.synthetic or not a.record else load_record(a.record, a.limit)
    server = make_server(frames, info, a.port, a.fps, a.depth_scale_mm).start()
    print(f"fake pair server 127.0.0.1:{server.port} {len(frames)}장 {a.fps}Hz info={json.dumps(server.httpd.RequestHandlerClass.info)}", flush=True)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        server.stop()


if __name__ == "__main__":
    main()
