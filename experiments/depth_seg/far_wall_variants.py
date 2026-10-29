"""먼 벽 조각 대책 비교(14:30 노트북 기록, 눈으로 붙인 분류 사용).
기록된 발행 장애물 박스(분류 있음)가 각 방식으로 다시 계산했을 때 남는지(IoU 0.5 이상 덩어리가 있는지) 센다.
인자: 세션폴더 boxes.csv 출력json"""
import csv, dataclasses, json, sys
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
import cv2
from amr_vision.obstacles import ObstacleConfig, detect_obstacles, back_project, level_rotation  # noqa: E402


def rng(a, b):
    return set(range(a, b + 1))


CAT = {}
for cat, idx in {
    "wall": rng(109, 112) | rng(114, 159) | {177} | rng(185, 191) | rng(195, 199) | {203, 204, 205} | rng(294, 296) | rng(304, 306)
            | rng(368, 370) | rng(375, 376) | rng(414, 415) | rng(391, 392),
    "glass": rng(102, 108), "part": {328, 329, 357, 404} | rng(267, 274), "mixed": rng(212, 217) | rng(405, 408),
    "unclear": {113} | rng(412, 413) | rng(416, 419) | {421},
}.items():
    for i in idx:
        CAT[i] = cat

folder, csvp, outp = Path(sys.argv[1]).expanduser(), sys.argv[2], sys.argv[3]
labeled = defaultdict(list)
for r in csv.DictReader(open(csvp)):
    labeled[int(r["seq"])].append(dict(idx=int(r["idx"]), cat=CAT.get(int(r["idx"]), "real"), box=json.loads(r["box"]), z=float(r["z"])))


def iou(a, b):
    w = max(0., min(a[2], b[2]) - max(a[0], b[0])); h = max(0., min(a[3], b[3]) - max(a[1], b[1]))
    i = w * h
    return i / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - i + 1e-9)


def features(result, depth, k, config):
    """덩어리별: 앞 거리 최대(범위 끝 닿음), 세로 평면 잔차(수평면 위 직선 맞춤 RMS), 가로 폭, 높이 폭."""
    d = result["debug"]
    pts, _, _ = back_project(depth, k, config.stride)
    level = pts @ level_rotation(config.camera_pitch_deg, config.camera_roll_deg).T
    out = []
    for order, c in enumerate(result["clusters"]):
        m = d["cluster"] == order
        xz = level[m][:, [0, 2]].astype(np.float64)
        xz -= xz.mean(0)
        s = np.linalg.svd(xz, full_matrices=False)[1] if len(xz) > 2 else np.array([0., 0.])
        out.append(dict(far=float(d["forward"][m].max()), near=float(d["forward"][m].min()),
                        resid=float(s[-1] / np.sqrt(max(1, len(xz)))), span=float(s[0] / np.sqrt(max(1, len(xz))) * 3.46),
                        rise=float(d["above"][m].max() - d["above"][m].min())))
    return out


VARIANTS = {
    "지금": dict(cfg={}),
    "범위 4.5m": dict(cfg=dict(max_range_m=4.5)),
    "벽 최소 폭 0.5m": dict(cfg=dict(wall_min_width_m=0.5)),
    "범위 끝 닿은 덩어리 버림": dict(cfg={}, drop=lambda f: f["far"] >= 4.85 and f["near"] >= 4.0),
    "범위 끝+평평한 세로면만 버림": dict(cfg={}, drop=lambda f: f["far"] >= 4.85 and f["near"] >= 4.0 and f["resid"] <= 0.04 and f["rise"] >= 0.5),
    "4m 밖 평평한 세로면 버림": dict(cfg={}, drop=lambda f: f["near"] >= 4.0 and f["resid"] <= 0.04 and f["rise"] >= 0.5),
}

recs = sorted((json.loads(p.read_text()) for p in folder.glob("*_scene.json")), key=lambda r: r["stamp_ns"])
kept = {name: Counter() for name in VARIANTS}
total = Counter()
lost_real = defaultdict(list)
feat_rows = []
ms = defaultdict(list)
for r in recs:
    raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
    s = r["obstacle_config"]
    names = {"camera_height_m", "camera_pitch_deg", "camera_roll_deg"}
    cfg0 = ObstacleConfig(**{key if key in names else key[len("obstacle_"):]: value for key, value in s.items()})
    depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
    labs = labeled.get(r["frame_sequence"], [])
    for lab in labs:
        total[lab["cat"]] += 1
    for name, v in VARIANTS.items():
        cfg = dataclasses.replace(cfg0, **v["cfg"]).validate()
        res = detect_obstacles(depth, r["camera_k"], cfg, seed=r["frame_sequence"], debug=True,
                               prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
        ms[name].append(res["stats"]["obstacle_ms"])
        boxes = [c["box_xyxy"] for c in res["clusters"]]
        if "drop" in v or name == "지금":
            fs = features(res, depth, r["camera_k"], cfg)
            if name == "지금":
                for lab in labs:
                    j = max(range(len(boxes)), key=lambda i: iou(lab["box"], boxes[i]), default=None)
                    if j is not None and iou(lab["box"], boxes[j]) >= .5:
                        feat_rows.append(dict(cat=lab["cat"], z=lab["z"], **{k2: round(x, 3) for k2, x in fs[j].items()}))
            if "drop" in v:
                boxes = [b for b, f in zip(boxes, fs) if not v["drop"](f)]
        for lab in labs:
            if any(iou(lab["box"], b) >= .5 for b in boxes):
                kept[name][lab["cat"]] += 1
            elif lab["cat"] == "real" and name != "지금":
                lost_real[name].append((r["frame_sequence"], lab["idx"], lab["z"]))

print("분류별 박스 수:", dict(total))
for name in VARIANTS:
    k = kept[name]
    print(f"{name}: 벽 조각 남음 {k['wall']}/{total['wall']}, 실제 물체 남음 {k['real']}/{total['real']}, "
          f"조각 {k['part']}/{total['part']}, 유리 {k['glass']}/{total['glass']}, 장애물 {np.median(ms[name]):.0f}ms")
    if name in lost_real:
        lr = lost_real[name]
        print(f"   잃은 실제 물체 idx: {sorted(set(i for _, i, _ in lr))[:60]}")
print("특징(지금, 4m 밖):")
for cat in ("wall", "real"):
    rows = [f for f in feat_rows if f["cat"] == cat and f["near"] >= 4.0]
    if rows:
        a = {k2: np.array([f[k2] for f in rows]) for k2 in ("far", "resid", "span", "rise")}
        print(f"  {cat} {len(rows)}개: " + ", ".join(f"{k2} 중앙 {np.median(x):.2f} [{x.min():.2f}~{x.max():.2f}]" for k2, x in a.items()))
json.dump(dict(feat=feat_rows, lost={k: v for k, v in lost_real.items()}), open(outp, "w"))
