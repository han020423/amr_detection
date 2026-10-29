"""실행 중인 노드의 /amr/vision/detections를 읽기만 해서 장애물 박스 안정성 측정:
이전 메시지 박스와 IoU≥0.7로 이어진 비율, 장애물 추적 수, 박스 수, 등록 물체 이름 분포. 예: python3 detections_stability.py 15"""
import sys, time
from collections import Counter
import numpy as np, rclpy
from rclpy.qos import QoSProfile, ReliabilityPolicy
from vision_msgs.msg import Detection2DArray

seconds = float(sys.argv[1])
rclpy.init(); n = rclpy.create_node("detections_stability")
prev, kept, counts, ids, names = None, [], [], set(), Counter()
def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter + 1e-9)
def on(m):
    global prev
    boxes = []
    for d in m.detections:
        if not d.id.startswith("o"):
            continue
        cx, cy, w, h = d.bbox.center.position.x, d.bbox.center.position.y, d.bbox.size_x, d.bbox.size_y
        boxes.append((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
        ids.add(d.id); names[d.results[0].hypothesis.class_id] += 1
    if prev is not None and boxes:
        kept.append(np.mean([max((iou(b, p) for p in prev), default=0) >= .7 for b in boxes]))
    prev = boxes; counts.append(len(boxes))
n.create_subscription(Detection2DArray, "/amr/vision/detections", on, QoSProfile(depth=5, reliability=ReliabilityPolicy.RELIABLE))
t0 = time.monotonic()
while time.monotonic() - t0 < seconds:
    rclpy.spin_once(n, timeout_sec=.02)
print(f"메시지 {len(counts)} ({len(counts) / seconds:.1f}Hz) | 장애물 박스 {np.mean(counts):.1f}/메시지 | 박스 그대로 유지 {100 * np.mean(kept):.0f}% | "
      f"장애물 추적 {len(ids)}개 | 이름 {dict(names)}")
