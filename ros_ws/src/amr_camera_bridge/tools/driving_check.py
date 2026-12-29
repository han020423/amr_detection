#!/usr/bin/env python3
"""다리 노드(source:=driving_topics) 출력 확인(개발 PC 시험 전용). 다리 노드와 다른 프로세스에서 VLM·객체탐지처럼 받는다.

  python3 driving_check.py --seconds 30 --record <녹화> --frames-log frames.txt [--flip] [--vision] --json-out r.json

본 것: /ai/camera/* 네 토픽 주기·간격·형식·stamp 일치, amr_vision 입력 검사(validate_pair),
받는 쪽 지연(받은 시각 − stamp), 유효 깊이 비율·거리 오차(가짜 카메라가 쓴 녹화 원본과 비교), 상태 토픽.
"""
import argparse
import json
import sys
import threading
import time
from pathlib import Path

import numpy as np
import rclpy
from diagnostic_msgs.msg import DiagnosticArray
from rclpy.qos import QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from sensor_msgs.msg import CameraInfo, Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
TOPICS = dict(color=(Image, "/ai/camera/color/image_raw"), depth=(Image, "/ai/camera/depth/image_raw"),
              color_info=(CameraInfo, "/ai/camera/color/camera_info"), depth_info=(CameraInfo, "/ai/camera/depth/camera_info"))


def ns(h):
    return h.stamp.sec*1_000_000_000 + h.stamp.nanosec


def summary(values):
    if not len(values):
        return None
    a = np.asarray(values, float)
    return dict(n=int(a.size), mean=round(float(a.mean()), 2), p50=round(float(np.percentile(a, 50)), 2),
                p95=round(float(np.percentile(a, 95)), 2), max=round(float(a.max()), 2))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seconds", type=float, default=30.)
    p.add_argument("--warmup", type=float, default=3.)
    p.add_argument("--record")
    p.add_argument("--limit", type=int, default=150)
    p.add_argument("--frames-log")
    p.add_argument("--vision", action="store_true", help="/amr/vision/detections·objects도 셈")
    p.add_argument("--json-out")
    a = p.parse_args()

    rclpy.init()
    node = rclpy.create_node("driving_check")
    lock = threading.Lock()
    rows = {k: [] for k in TOPICS}
    keep = {"color": {}, "depth": {}, "color_info": {}, "depth_info": {}}
    status, vision = [], dict(detections=[], objects=[])

    def got(key, msg):
        now, mono = time.time(), time.monotonic()
        with lock:
            rows[key].append(dict(t=now, m=mono, stamp=ns(msg.header), frame=msg.header.frame_id, w=msg.width, h=msg.height,
                                  enc=getattr(msg, "encoding", None)))
            box = keep[key]
            box[ns(msg.header)] = (now, msg)
            while len(box) > 40:
                del box[min(box)]
    for key, (kind, topic) in TOPICS.items():
        node.create_subscription(kind, topic, lambda m, k=key: got(k, m), qos_profile_sensor_data)
    node.create_subscription(DiagnosticArray, "/ai/camera/status",
                             lambda m: status.append({kv.key: kv.value for kv in m.status[0].values} | dict(
                                 level=int.from_bytes(m.status[0].level, "little") if isinstance(m.status[0].level, bytes)
                                 else int(m.status[0].level), message=m.status[0].message, t=time.monotonic())), 10)
    if a.vision:
        from amr_vision_msgs.msg import TrackedObjectArray
        from vision_msgs.msg import Detection2DArray
        rel = QoSProfile(depth=5, reliability=ReliabilityPolicy.RELIABLE)
        node.create_subscription(Detection2DArray, "/amr/vision/detections",
                                 lambda m: vision["detections"].append((time.monotonic(), time.time(), ns(m.header), len(m.detections))), rel)
        node.create_subscription(TrackedObjectArray, "/amr/vision/objects",
                                 lambda m: vision["objects"].append((time.monotonic(), [o.class_name for o in m.objects])), rel)
    spin = threading.Thread(target=rclpy.spin, args=(node,), daemon=True)
    spin.start()
    start = time.monotonic()
    while time.monotonic() - start < a.seconds:
        time.sleep(0.1)
    since = start + a.warmup
    with lock:
        snap = {k: [r for r in v if r["m"] >= since] for k, v in rows.items()}
        kept = {k: dict(v) for k, v in keep.items()}

    report = dict(seconds=a.seconds, warmup=a.warmup, topics={})
    for key, rs in snap.items():
        if not rs:
            report["topics"][key] = dict(count=0)
            continue
        m = np.array([r["m"] for r in rs])
        report["topics"][key] = dict(count=len(rs), hz=round((len(rs) - 1)/max(m[-1] - m[0], 1e-6), 2),
                                     gap_ms=summary(np.diff(m)*1000.), frame_ids=sorted({r["frame"] for r in rs}),
                                     size=sorted({f"{r['w']}x{r['h']}" for r in rs}), encodings=sorted({str(r["enc"]) for r in rs}),
                                     recv_minus_stamp_ms=summary([(r["t"]*1e9 - r["stamp"])/1e6 for r in rs]))
    sets = {k: {r["stamp"] for r in v} for k, v in snap.items()}
    report["stamp_match"] = {f"color_with_{k}": round(len(sets["color"] & sets[k])/max(len(sets["color"]), 1), 4)
                             for k in ("depth", "color_info", "depth_info")}
    try:
        from amr_vision.validation import validate_pair
        stamps = sorted(set(kept["color"]) & set(kept["depth"]) & set(kept["color_info"]) & set(kept["depth_info"]))
        ok, errors = 0, {}
        for s in stamps:
            recv, c = kept["color"][s]
            try:
                validate_pair(c, kept["depth"][s][1], kept["color_info"][s][1], kept["depth_info"][s][1], int(recv*1e9), 500., 15.)
                ok += 1
            except ValueError as exc:
                errors[str(exc)] = errors.get(str(exc), 0) + 1
        report["amr_vision_validate_pair"] = dict(checked=len(stamps), passed=ok, errors=errors)
    except ImportError as exc:
        report["amr_vision_validate_pair"] = dict(skipped=str(exc))

    if a.record and a.frames_log:   # 원본 녹화 깊이와 비교
        import cv2
        from fake_common import load_record
        frames, _ = load_record(a.record, a.limit)
        index = {}
        for line in Path(a.frames_log).read_text().split("\n"):
            if line.strip():
                s, i = line.split()
                index[int(s)] = int(i)
        valid_ratio, kept_ratio, err, err95, compared = [], [], [], [], 0
        for s, (_, msg) in kept["depth"].items():
            if s not in index:
                continue
            got_mm = np.frombuffer(bytes(msg.data), "<u2").reshape(msg.height, msg.width).astype(np.int32)
            orig = frames[index[s]][1].astype(np.int32)
            both = (got_mm > 0) & (orig > 0)
            compared += 1
            valid_ratio.append((got_mm > 0).mean())
            kept_ratio.append(both.sum()/max((orig > 0).sum(), 1))      # 원본에 있던 깊이 중 다리 노드 출력에도 있는 비율
            d = np.abs(got_mm[both] - orig[both])
            err.append(float(np.median(d)))
            err95.append(float(np.percentile(d, 95)))
        report["compare_record"] = dict(frames=compared, output_valid_ratio=summary(valid_ratio),
                                        kept_vs_original=summary(kept_ratio), abs_err_mm_median=summary(err),
                                        abs_err_mm_p95=summary(err95), original_valid_ratio=round(float(np.mean(
                                            [(f[1] > 0).mean() for f in frames])), 4))
        report["frames_published_by_fake"] = len(index)
    if status:
        last = status[-1]
        report["status_last"] = {k: v for k, v in last.items() if k != "t"}
        report["status_levels"] = sorted({s["level"] for s in status})
        report["status_messages"] = sorted({s["message"] for s in status})
    if a.vision:
        det = [x for x in vision["detections"] if x[0] >= since]
        obj = [x for x in vision["objects"] if x[0] >= since]
        names = {}
        for _, ns_ in obj:
            for n in ns_:
                names[n] = names.get(n, 0) + 1
        report["amr_vision"] = dict(
            detections=len(det), detections_hz=round((len(det) - 1)/max(det[-1][0] - det[0][0], 1e-6), 2) if len(det) > 1 else 0,
            with_items=sum(1 for x in det if x[3]), latency_ms=summary([(x[1]*1e9 - x[2])/1e6 for x in det]),
            objects=len(obj), class_counts=names)
    node.destroy_node()
    rclpy.shutdown()
    text = json.dumps(report, ensure_ascii=False, indent=1)
    print(text, flush=True)
    if a.json_out:
        Path(a.json_out).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
