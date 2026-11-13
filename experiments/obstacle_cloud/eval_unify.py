"""깊이 물체 일원화 평가: 같은 프레임·같은 입력으로 IPC 예전 / IPC 새 / Jetson A2(기록) / amr 실시간(기록)을 비교한다.

입력: VLM IPC 기록(prj/vlm/data/laptop_live_*/ipc/record: 512×384 영상·깊이·meta(camera_k·amr detections)·objects.jsonl(Jetson A2)).
Jetson처럼 깊이를 640×480으로 늘리고(가까운 값) K를 1.25배 해 amr 파이프라인(노드 process_scene과 같은 순서)에 넣는다.
장착값(높이·기울기)은 같은 시험의 amr 기록(obstacle_config) 중앙값. 기록이 약 1Hz라 추적 확정은 1프레임(confirm 1).
지표(VLM evaluation/compare_depth_vs_a2.py와 같은 정의, 512 좌표, 깊이 물체만 = obstacle·registered):
  all, near(앞 3m 안), large(영상 25%↑), small(짧은 변 32px 미만), duplicates(작은 쪽 70%↑ 겹친 쌍), keep_rate(다음 프레임 IoU 0.3↑),
  person_frag(박스 절반↑이 YOLO 사람 박스 안), person_swallow(사람 박스 절반↑ 덮고 1.5배↑ 큼), proc_ms(IPC만).
인자: --record <ipc/record 폴더> --amr-session <amr 기록 이름> --out <json> [--modes old,new]
"""
import argparse
import glob
import json
import math
import os
import time
import types

import cv2
import numpy as np
import yaml

from amr_vision import legacy_core as core, scene
from amr_vision.objects3d import footprint_near, nearest_own_point, obstacle_objects_3d
from amr_vision.obstacle_tracks import ObstacleTracker
from amr_vision.obstacles import ObstacleConfig, detect_obstacles, floor_plane_optical

YAML = "/mnt/c/Users/RND-001/prj/amr_detection/ros_ws/src/amr_vision/config/vision.yaml"
W5, H5, S = 512.0, 384.0, 1.25
LARGE, SMALL_PX, MATCH_IOU, DUP_IOA = 0.25, 32.0, 0.3, 0.7
DEPTH_CLASSES = ("obstacle",)
ARGS = types.SimpleNamespace(min_depth=0.3, max_depth=20.0, roi_fraction=0.4)


def corners(bbox):
    cx, cy, w, h = bbox
    return np.array([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], float)


def overlap(a, b):
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def size(a):
    return max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])


def iou(a, b):
    i = overlap(a, b)
    return i / (size(a) + size(b) - i + 1e-9)


def is_depth(o):
    return o["class_id"] in DEPTH_CLASSES or o["class_id"].startswith("registered:")


def frame_stats(objs, people):
    boxes = [corners(o["bbox"]) for o in objs]
    near = sum(1 for o in objs if o.get("position") and math.isfinite(o["position"][2]) and o["position"][2] <= 3.0)
    dup = sum(1 for i, a in enumerate(boxes) for b in boxes[i + 1:]
              if min(size(a), size(b)) > 0 and overlap(a, b) / min(size(a), size(b)) >= DUP_IOA)
    frag = sum(1 for b in boxes if any(size(b) > 0 and overlap(b, p) / size(b) >= 0.5 for p in people))
    swallow = sum(1 for b in boxes if any(size(p) > 0 and overlap(b, p) / size(p) >= 0.5 and size(b) >= 1.5 * size(p) for p in people))
    # A2와 같은 포함 제거(큰 박스 순으로, 이미 남긴 박스 안에 70%↑ 들어가면 뺌)를 했을 때의 수 — 비교용
    kept = []
    for b in sorted(boxes, key=lambda b: -size(b)):
        if not (size(b) and any(overlap(b, q) / size(b) >= DUP_IOA for q in kept)):
            kept.append(b)
    return dict(all=len(boxes), all_contain=len(kept), near=near, large=sum(size(b) / (W5 * H5) >= LARGE for b in boxes),
                small=sum(min(b[2] - b[0], b[3] - b[1]) < SMALL_PX for b in boxes), duplicates=dup,
                person_frag=frag, person_swallow=swallow)


def keep_rate(frames):
    kept = total = 0
    for prev, cur in zip(frames, frames[1:]):
        a = [corners(o["bbox"]) for o in prev]
        for o in cur:
            b = corners(o["bbox"])
            total += 1
            kept += any(iou(b, x) >= MATCH_IOU for x in a)
    return round(kept / max(total, 1), 3)


def settings(mode, Y):
    """old: 11/11 이전 / merge3d: 3D 거리 합치기 + 추적 3D 확인 / new: + 벽 여유 + 사람 영역 빼기(현재 vision.yaml)."""
    s = dict(Y)
    if mode in ("old", "merge3d", "new-tidy"):
        s.update(detections_contain_ioa=0.0, detections_min_area_m2=0.0)   # 발행 전 정리(A2 규칙) 끔
    if mode in ("old", "merge3d"):
        s.update(obstacle_person_exclude=False, obstacle_wall_margin_m=0.0)
    if mode == "old":
        s.update(nested_merge_max_gap_m=0.0, obstacle_track_split_m=1e9)
    if mode == "new-person":
        s.update(obstacle_person_exclude=False)
    if mode == "new-wall":
        s.update(obstacle_wall_margin_m=0.0)
    if mode == "new+area":
        s.update(objects_min_area_m2=0.02)

    return s


class Pipeline:
    """노드 process_scene의 장애물 부분(바닥·장애물 → YOLO 합치기 → 겹친 박스 합치기 → 12px → 3D 상자 → 추적)."""

    def __init__(self, s, base):
        fields = ObstacleConfig.__dataclass_fields__
        self.s = s
        self.base = dict(base, **{k[len("obstacle_"):]: v for k, v in s.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in fields})
        self.tracker = ObstacleTracker(s["obstacle_track_iou"], s["obstacle_track_dist_m"], 3.0, 1, s["obstacle_track_split_m"])

    def run(self, depth, k, items, mount, seq, t_s):
        s = self.s
        cfg = ObstacleConfig(**dict(self.base, **mount)).validate()
        H, W = depth.shape
        started = time.perf_counter()
        people = [dict(box_xyxy=it["box_xyxy"], z_m=it["depth"].get("z_m")) for it in items if it["class_name"] == "person"]
        res = detect_obstacles(depth, k, cfg, seed=seq, debug=True, time_s=t_s, people=people)
        own = [nearest_own_point(res["debug"], it, cfg.min_height_m) if it["class_name"] in scene.PERSON_CLASSES else None for it in items]
        yolo, obs = scene.merge(items, res["clusters"], k, s["merge_min_overlap"], own_points=own)
        up, _ = floor_plane_optical(res["floor"], cfg)
        near = footprint_near(res["debug"], up, s["nested_merge_max_gap_m"]) if s["nested_merge_max_gap_m"] > 0 else None
        obs = scene.merge_nested(obs, s["nested_merge_min_overlap"], s["nested_merge_depth_margin_m"],
                                 s["nested_merge_max_container_area_ratio"] * W * H, s["nested_merge_max_container_span_m"], near=near)
        obs = [o for o in obs if min(o["box_xyxy"][2] - o["box_xyxy"][0], o["box_xyxy"][3] - o["box_xyxy"][1]) >= s["detections_min_box_px"]]
        for o, b in zip(obs, obstacle_objects_3d(res["debug"], obs, up)):
            o["box3d"] = b
        if s.get("objects_min_area_m2"):
            # 시험: 3D 상자 앞면 넓이(폭 × 높이)가 기준 미만인 장애물 버림(A2 0.02m²와 같은 목적)
            obs = [o for o in obs if o["box3d"]["method"] != "points" or
                   max(o["box3d"]["size"][0], o["box3d"]["size"][1]) * o["box3d"]["size"][2] >= s["objects_min_area_m2"]]
        # 노드와 같은 발행 전 정리(넓이 → 포함 박스, 앞 물체 보호)
        if s.get("detections_min_area_m2", 0) > 0:
            obs = [o for o in obs if scene.front_area_m2(o, k) >= s["detections_min_area_m2"]]
        if s.get("detections_contain_ioa", 0) > 0:
            obs = scene.drop_contained(obs, s["detections_contain_ioa"], s["detections_contain_keep_front_m"])
        self.tracker.update(obs, t_s)
        ms = (time.perf_counter() - started) * 1000
        self.last = dict(res=res, obs=obs, yolo=yolo, cfg=cfg, up=up, k=k, items=items)  # 분석·내보내기용
        out = []
        for o in obs:
            x1, y1, x2, y2 = (v / S for v in o["box_xyxy"])
            out.append(dict(id=f"o{o['obstacle_track_id']}", class_id=o["class_id"], bbox=[(x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1],
                            position=[float(v) for v in o["position"]]))
        return out, ms, res["floor"]["source"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--record", required=True)
    ap.add_argument("--amr-session", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--modes", default="old,new")
    a = ap.parse_args()
    Y = list(yaml.safe_load(open(YAML)).values())[0]["ros__parameters"]
    fields = ObstacleConfig.__dataclass_fields__
    base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in fields}
    amr = []
    for p in glob.glob(os.path.expanduser(f"~/laptop_records/{a.amr_session}*/*_scene.json")):
        try:
            amr.append(json.load(open(p)))
        except Exception:
            pass
    amr.sort(key=lambda r: r["stamp_ns"])
    # 첫 프레임은 자동 추정 전 기본값일 수 있어 기록 전체 중앙값을 쓴다.
    mount = {key: float(np.median([r["obstacle_config"][key] for r in amr]))
             for key in ("camera_height_m", "camera_pitch_deg", "camera_roll_deg")}
    a2 = {}
    for line in open(os.path.join(a.record, "objects.jsonl"), encoding="utf-8"):
        row = json.loads(line)
        a2[row["stamp_ns"]] = row["objects"]
    modes = a.modes.split(",")
    pipes = {m: Pipeline(settings(m, Y), base) for m in modes}
    cols = {m: [] for m in modes + ["a2", "amr_live"]}
    stats = {m: [] for m in cols}
    times = {m: [] for m in modes}
    floor_src = []
    metas = sorted(glob.glob(os.path.join(a.record, "*_meta.json")))
    for seq, path in enumerate(metas):
        meta = json.load(open(path, encoding="utf-8"))
        st = meta["stamp_ns"]
        if st not in a2 or meta.get("detections") is None:
            continue
        depth = cv2.imread(path.replace("_meta.json", "_depth.png"), cv2.IMREAD_UNCHANGED)
        depth = cv2.resize(depth, (640, 480), interpolation=cv2.INTER_NEAREST).astype(np.float32) / 1000.0
        k = [v * S if i in (0, 2, 4, 5) else v for i, v in enumerate(meta["camera_k"])]
        dets = meta["detections"]
        people5 = [corners(d["bbox"]) for d in dets if d["class_id"] == "person"]
        items = []
        for d in dets:
            if is_depth(d):
                continue
            box = (corners(d["bbox"]) * S).tolist()
            tid = d["id"][1:] if d["id"].startswith("t") else None
            items.append(dict(class_name=d["class_id"], confidence=d["score"], box_xyxy=box,
                              track_id=int(tid) if tid and tid.isdigit() else None, depth=core.estimate_depth(depth, box, ARGS)))
        t_s = st / 1e9
        for m in modes:
            out, ms, src = pipes[m].run(depth, k, items, mount, seq, t_s)
            out = [o for o in out if is_depth(o)]
            cols[m].append(out)
            times[m].append(ms)
            if m == modes[-1]:
                floor_src.append(src)
        cols["a2"].append([o for o in a2[st] if is_depth(o)])
        cols["amr_live"].append([d for d in dets if is_depth(d)])
        for m in cols:
            stats[m].append(frame_stats(cols[m][-1], people5))
    result = dict(record=a.record, frames=len(cols["a2"]), mount=mount,
                  floor_sources={s: floor_src.count(s) for s in set(floor_src)})
    for m in cols:
        r = {k: round(float(np.mean([x[k] for x in stats[m]])), 3) for k in stats[m][0]}
        r["keep_rate"] = keep_rate(cols[m])
        r["large_frames"] = round(float(np.mean([x["large"] > 0 for x in stats[m]])), 3)
        if m in times:
            r["proc_ms_median"] = round(float(np.median(times[m])), 2)
            r["proc_ms_p90"] = round(float(np.percentile(times[m], 90)), 2)
        result[m] = r
    json.dump(dict(result, boxes={m: cols[m] for m in modes}), open(a.out, "w"), ensure_ascii=False)
    print(json.dumps(result, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
