"""가짜 Jetson(ipc 모드 흉내) + 측정기: 실제 amr 노드의 /amr/vision/detections·objects3d·object_labels를 받아
시험용 힌트(amr_vision_msgs/ObjectHintArray)를 /vlm_live/object_hints로 보내고, 노드가 힌트를 반영하는지와 지연을 잰다.
objects3d·object_labels가 꺼진 설정이면 need로 detections만 짝지어 지연만 잰다.

힌트 규칙(시험용): 가장 가까운 장애물(o<n>)에 이름 "test_near", 화면 15% 이상인 장애물 하나는 좌우 반으로 split.
측정: detections 도착 지연(도착 시각 - header stamp, 노드 처리 포함), objects3d·labels 같은 stamp 짝, labels 값 범위,
힌트 보낸 뒤 그 추적에 이름/조각(o<n>-k)이 붙어 나온 비율·지연.
인자: --seconds --out <json>
"""
import argparse
import json
import time

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from amr_vision_msgs.msg import ObjectHint, ObjectHintArray
from sensor_msgs.msg import Image
from vision_msgs.msg import BoundingBox2D, Detection2DArray, Detection3DArray

QOS = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.VOLATILE, history=HistoryPolicy.KEEP_LAST)


def stamp_ns(h):
    return h.stamp.sec * 1_000_000_000 + h.stamp.nanosec


class Mock(Node):
    def __init__(self, need=("det", "obj", "labels")):
        super().__init__("mock_jetson")
        self.need = set(need)
        self.send_hints = True
        self.create_subscription(Detection2DArray, "/amr/vision/detections", self.on_det, QOS)
        self.create_subscription(Detection3DArray, "/amr/vision/objects3d", self.on_obj, QOS)
        self.create_subscription(Image, "/amr/vision/object_labels", self.on_labels, QOS)
        self.pub = self.create_publisher(ObjectHintArray, "/vlm_live/object_hints", QOS)
        self.det, self.obj, self.labels = {}, {}, {}
        self.rows = []
        self.sent = {}   # 추적 번호 → (종류, 보낸 시각 ns)
        self.applied = {}  # (추적, 종류) → 처음 반영 확인 지연 ms

    def now_ns(self):
        return self.get_clock().now().nanoseconds

    def on_det(self, msg):
        st = stamp_ns(msg.header)
        self.det[st] = (msg, self.now_ns())
        self.check(st)
        # 반영 확인: 보낸 힌트가 이번 detections에 붙었나
        for d in msg.detections:
            base = d.id.split("-")[0]
            if not base.startswith("o"):
                continue
            n = int(base[1:])
            if n in self.sent:
                kind, t = self.sent[n]
                ok = ("-" in d.id) if kind == "split" else d.results[0].hypothesis.class_id == "registered:test_near"
                if ok and (n, kind) not in self.applied:
                    self.applied[(n, kind)] = (self.now_ns() - t) / 1e6

    def on_obj(self, msg):
        self.obj[stamp_ns(msg.header)] = msg
        self.check(stamp_ns(msg.header))

    def on_labels(self, msg):
        self.labels[stamp_ns(msg.header)] = msg
        self.check(stamp_ns(msg.header))

    def check(self, st):
        have = dict(det=self.det, obj=self.obj, labels=self.labels)
        if not all(st in have[k] for k in self.need):
            return
        det, arrived = self.det.pop(st)
        obj, lab = self.obj.pop(st, None), self.labels.pop(st, None)
        if lab is not None:
            grid = np.frombuffer(bytes(lab.data), np.uint16).reshape(lab.height, lab.width)
        else:
            grid = np.zeros((120, 160), np.uint16)
        n = len(det.detections)
        values = set(np.unique(grid).tolist()) - {0}
        obstacles = [d for d in det.detections if d.results and (d.results[0].hypothesis.class_id == "obstacle"
                                                                  or d.results[0].hypothesis.class_id.startswith("registered:"))]
        self.rows.append(dict(latency_ms=(arrived - st) / 1e6, detections=n, objects3d=len(obj.detections) if obj else 0,
                              obstacles=len(obstacles), grid_shape=list(grid.shape), grid_dtype=str(grid.dtype),
                              label_values_ok=all(1 <= v <= n for v in values), labelled=len(values),
                              split_ids=sum("-" in d.id for d in det.detections),
                              named=sum(d.results[0].hypothesis.class_id == "registered:test_near" for d in det.detections if d.results)))
        # 힌트 만들기
        if "obj" not in self.need or not self.send_hints:
            return
        hints = []
        plain = [d for d in obstacles if "-" not in d.id]
        if plain:
            nearest = min(plain, key=lambda d: d.results[0].pose.pose.position.z)
            hints.append(ObjectHint(action=ObjectHint.NAME, id=nearest.id, name="test_near", score=0.9))
            self.sent.setdefault(int(nearest.id[1:]), ("name", self.now_ns()))
            big = [d for d in plain if d.bbox.size_x * d.bbox.size_y >= 0.15 * 640 * 480 and d.id != nearest.id]
            if big:
                b = big[0].bbox
                parts = []
                for cx, w in ((b.center.position.x - b.size_x / 4, b.size_x / 2), (b.center.position.x + b.size_x / 4, b.size_x / 2)):
                    part = BoundingBox2D(size_x=w, size_y=b.size_y)
                    part.center.position.x, part.center.position.y = cx, b.center.position.y
                    parts.append(part)
                hints.append(ObjectHint(action=ObjectHint.SPLIT, id=big[0].id, parts=parts))
                self.sent.setdefault(int(big[0].id[1:]), ("split", self.now_ns()))
        self.pub.publish(ObjectHintArray(header=det.header, hints=hints))


def summarize(node, seconds):
    rows = node.rows
    lat = np.array([r["latency_ms"] for r in rows]) if rows else np.array([0.0])
    names = [v for (n, k), v in node.applied.items() if k == "name"]
    splits = [v for (n, k), v in node.applied.items() if k == "split"]
    summary = dict(frames=len(rows), rate_hz=round(len(rows) / seconds, 2),
                   detections_latency_ms=dict(median=round(float(np.median(lat)), 1), p95=round(float(np.percentile(lat, 95)), 1)),
                   objects3d_equals_detections=round(float(np.mean([r["objects3d"] <= r["detections"] for r in rows])), 3) if rows else None,
                   labels_ok=round(float(np.mean([r["label_values_ok"] and r["grid_shape"] == [120, 160] for r in rows])), 3) if rows else None,
                   labelled_per_frame=round(float(np.mean([r["labelled"] for r in rows])), 2) if rows else None,
                   obstacles_per_frame=round(float(np.mean([r["obstacles"] for r in rows])), 2) if rows else None,
                   hint_tracks_sent=dict(name=sum(1 for v in node.sent.values() if v[0] == "name"),
                                         split=sum(1 for v in node.sent.values() if v[0] == "split")),
                   hint_applied=dict(name=len(names), split=len(splits)),
                   hint_apply_ms_median=dict(name=round(float(np.median(names)), 1) if names else None,
                                             split=round(float(np.median(splits)), 1) if splits else None),
                   frames_with_split_ids=sum(r["split_ids"] > 0 for r in rows), frames_with_name=sum(r["named"] > 0 for r in rows))
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=120)
    ap.add_argument("--out", required=True)
    ap.add_argument("--need", default="det,obj,labels", help="짝지을 토픽(det·obj·labels)")
    ap.add_argument("--no-hints", action="store_true", help="힌트를 보내지 않고 재기만")
    a = ap.parse_args()
    rclpy.init()
    node = Mock(a.need.split(","))
    node.send_hints = not a.no_hints
    end = time.monotonic() + a.seconds
    while rclpy.ok() and time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.1)
    summary = summarize(node, a.seconds)
    json.dump(dict(summary=summary, rows=node.rows), open(a.out, "w"), ensure_ascii=False)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    node.destroy_node()
    rclpy.try_shutdown()


if __name__ == "__main__":
    main()
