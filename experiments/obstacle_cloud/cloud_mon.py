"""/amr/vision/obstacle_points 측정(별도 프로세스): 주기·지연(헤더 시각 → 받은 시각)·점 수·전송량. 인자: --seconds --out"""
import argparse
import json
import time

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import PointCloud2


class CloudMon(Node):
    def __init__(self):
        super().__init__("cloud_mon")
        self.rows = []
        self.create_subscription(PointCloud2, "/amr/vision/obstacle_points", self.on_cloud, qos_profile_sensor_data)

    def on_cloud(self, msg):
        now = self.get_clock().now().nanoseconds
        stamp = msg.header.stamp.sec * 1_000_000_000 + msg.header.stamp.nanosec
        self.rows.append(dict(latency_ms=(now - stamp) / 1e6, points=int(msg.width), bytes=len(msg.data)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rclpy.init()
    node = CloudMon()
    end = time.monotonic() + a.seconds
    while time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.1)
    rows = node.rows
    out = dict(messages=len(rows), hz=round(len(rows) / a.seconds, 2))
    if rows:
        lat = np.array([r["latency_ms"] for r in rows])
        pts = np.array([r["points"] for r in rows])
        out.update(latency_ms=dict(median=round(float(np.median(lat)), 1), p95=round(float(np.percentile(lat, 95)), 1)),
                   points=dict(median=int(np.median(pts)), p95=int(np.percentile(pts, 95))),
                   mb_per_s=round(sum(r["bytes"] for r in rows) / a.seconds / 1e6, 3))
    json.dump(out, open(a.out, "w"), indent=1)
    print(json.dumps(out, ensure_ascii=False))
    node.destroy_node()
    rclpy.try_shutdown()


if __name__ == "__main__":
    main()
