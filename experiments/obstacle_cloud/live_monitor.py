"""실시간 전체 시험 측정(amr 쪽): /amr/vision/detections 지연·주기, 깊이 물체 수, Jetson 힌트 반영(registered 이름·o<n>-k 조각),
/vlm_live/object_hints 수신, 추적 번호가 처음 나온 뒤 이름이 붙기까지 시간. 인자: --seconds --out"""
import argparse
import json
import time

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from amr_vision_msgs.msg import ObjectHintArray
from vision_msgs.msg import Detection2DArray

QOS = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.VOLATILE, history=HistoryPolicy.KEEP_LAST)


def ns(h):
    return h.stamp.sec * 1_000_000_000 + h.stamp.nanosec


class Monitor(Node):
    def __init__(self):
        super().__init__("live_monitor")
        self.create_subscription(Detection2DArray, "/amr/vision/detections", self.on_det, QOS)
        self.create_subscription(ObjectHintArray, "/vlm_live/object_hints", self.on_hint, QOS)
        self.rows, self.hints, self.first_seen, self.first_named = [], [], {}, {}

    def on_det(self, msg):
        now = self.get_clock().now().nanoseconds
        depth = [d for d in msg.detections if d.results and (d.results[0].hypothesis.class_id == "obstacle"
                                                            or d.results[0].hypothesis.class_id.startswith("registered:"))]
        for d in depth:
            base = d.id.split("-")[0]
            self.first_seen.setdefault(base, now)
            if d.results[0].hypothesis.class_id.startswith("registered:") and base not in self.first_named:
                self.first_named[base] = (now, d.results[0].hypothesis.class_id)
        self.rows.append(dict(latency_ms=(now - ns(msg.header)) / 1e6, depth=len(depth), yolo=len(msg.detections) - len(depth),
                              named=sum(d.results[0].hypothesis.class_id.startswith("registered:") for d in depth),
                              pieces=sum("-" in d.id for d in depth)))

    def on_hint(self, msg):
        now = self.get_clock().now().nanoseconds
        self.hints.append(dict(age_ms=(now - ns(msg.header)) / 1e6, n=len(msg.hints),
                               kinds=[int(h.action) for h in msg.hints]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=60)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    rclpy.init()
    m = Monitor()
    end = time.monotonic() + a.seconds
    while time.monotonic() < end:
        rclpy.spin_once(m, timeout_sec=0.1)
    r = m.rows
    lat = np.array([x["latency_ms"] for x in r]) if r else np.zeros(1)
    kinds = [k for h in m.hints for k in h["kinds"]]
    name_delay = [(t - m.first_seen[b]) / 1e6 for b, (t, _) in m.first_named.items() if b in m.first_seen]
    s = dict(frames=len(r), rate_hz=round(len(r) / a.seconds, 2),
             detections_latency_ms=dict(median=round(float(np.median(lat)), 1), p95=round(float(np.percentile(lat, 95)), 1)),
             depth_per_frame=round(float(np.mean([x["depth"] for x in r])), 2) if r else None,
             yolo_per_frame=round(float(np.mean([x["yolo"] for x in r])), 2) if r else None,
             frames_with_name=sum(x["named"] > 0 for x in r), frames_with_pieces=sum(x["pieces"] > 0 for x in r),
             hint_msgs=len(m.hints), hint_rate_hz=round(len(m.hints) / a.seconds, 2),
             hint_age_ms_median=round(float(np.median([h["age_ms"] for h in m.hints])), 1) if m.hints else None,
             hint_kinds=dict(name=kinds.count(0), clear=kinds.count(1), split=kinds.count(2), merge=kinds.count(3)),
             named_tracks={b: c for b, (t, c) in m.first_named.items()},
             first_seen_to_name_ms=dict(median=round(float(np.median(name_delay)), 1), n=len(name_delay)) if name_delay else None)
    json.dump(dict(summary=s, rows=r, hints=m.hints), open(a.out, "w"), ensure_ascii=False)
    print(json.dumps(s, ensure_ascii=False, indent=1))
    m.destroy_node()
    rclpy.try_shutdown()


if __name__ == "__main__":
    main()
