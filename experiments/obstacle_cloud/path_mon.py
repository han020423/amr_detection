"""/amr/vision/path_block 기록(별도 프로세스): 받은 판정을 모두 저장하고 상태 바뀜을 출력한다. 인자: --seconds --out"""
import argparse
import json
import math
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from amr_vision_msgs.msg import PathBlock

NAMES = {0: "CLEAR", 1: "CAUTION", 2: "BLOCKED"}


class PathMon(Node):
    def __init__(self):
        super().__init__("path_mon")
        self.rows = []
        qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.VOLATILE, history=HistoryPolicy.KEEP_LAST)
        self.create_subscription(PathBlock, "/amr/vision/path_block", self.on_msg, qos)

    def on_msg(self, m):
        now = self.get_clock().now().nanoseconds
        stamp = m.header.stamp.sec * 1_000_000_000 + m.header.stamp.nanosec
        row = dict(t=time.monotonic(), latency_ms=(now - stamp) / 1e6, state=m.state, block_id=m.block_id, held_s=round(m.held_s, 2),
                   nearest_m=None if math.isnan(m.nearest_m) else round(m.nearest_m, 2), gap=round(m.widest_gap_m, 2),
                   half=round(m.visible_half_m, 2), blind=round(m.blind_m, 2), points=m.points, blind_hold=m.blind_hold, wall=m.wall,
                   object_ids=list(m.object_ids), frame=m.header.frame_id)
        if not self.rows or self.rows[-1]["state"] != m.state or self.rows[-1]["blind_hold"] != m.blind_hold:
            print(f"{row['t']:.1f} {NAMES[m.state]} id={m.block_id} near={row['nearest_m']} gap={row['gap']} pts={m.points} "
                  f"hold={m.blind_hold} wall={m.wall} ids={row['object_ids']}", flush=True)
        self.rows.append(row)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rclpy.init()
    node = PathMon()
    end = time.monotonic() + a.seconds
    while time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.1)
    json.dump(node.rows, open(a.out, "w"), ensure_ascii=False)
    n = len(node.rows)
    print(f"받은 판정 {n}개, {n / a.seconds:.2f}Hz")
    node.destroy_node()
    rclpy.try_shutdown()


if __name__ == "__main__":
    main()
