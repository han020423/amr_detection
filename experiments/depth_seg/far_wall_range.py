"""벽 찾기에만 5m 밖 점까지 쓰는 방식 비교(장애물 범위는 5m 그대로). 설치된 obstacles.py를 고친 사본으로 시험(원본 수정 없음).
인자: 세션폴더 boxes.csv"""
import csv, dataclasses, importlib.util, json, sys, inspect
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np
import cv2
import amr_vision.obstacles as orig
from amr_vision.obstacles import ObstacleConfig

src = Path(inspect.getfile(orig)).read_text()
a = "    keep = ((forward >= config.min_range_m) & (forward <= config.max_range_m) &"
b = "        labels, count = ndimage.label(occupied, structure=np.ones((3, 3, 3), bool))"
assert src.count(a) == 1 and src.count(b) == 1
src = src.replace(a, "    keep = ((forward >= config.min_range_m) & (forward <= max(config.max_range_m, WALL_RANGE)) &")
src = src.replace(b, "        occupied[:, :, (np.arange(shape[2]) + low[2] + 0.5) * config.voxel_m > config.max_range_m] = False\n" + b)


def load(wall_range):
    spec = importlib.util.spec_from_loader(f"obs_{wall_range}", loader=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__dict__["WALL_RANGE"] = wall_range
    exec(compile(src, f"obstacles_wallrange_{wall_range}", "exec"), mod.__dict__)
    return mod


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
folder, csvp = Path(sys.argv[1]).expanduser(), sys.argv[2]
labeled = defaultdict(list)
for r in csv.DictReader(open(csvp)):
    labeled[int(r["seq"])].append(dict(track=r["track"], idx=int(r["idx"]), cat=CAT.get(int(r["idx"]), "real"), box=json.loads(r["box"]), z=float(r["z"])))


def iou(p, q):
    w = max(0., min(p[2], q[2]) - max(p[0], q[0])); h = max(0., min(p[3], q[3]) - max(p[1], q[1]))
    i = w * h
    return i / ((p[2] - p[0]) * (p[3] - p[1]) + (q[2] - q[0]) * (q[3] - q[1]) - i + 1e-9)


VARIANTS = {"지금(5m)": 5.0, "벽만 6m": 6.0}
mods = {n: load(w) for n, w in VARIANTS.items()}
recs = sorted((json.loads(p.read_text()) for p in folder.glob("*_scene.json")), key=lambda r: r["stamp_ns"])
kept = {n: Counter() for n in VARIANTS}
lost = defaultdict(list)
total = Counter()
ms, walls_n, boxes_n = defaultdict(list), defaultdict(list), defaultdict(list)
new_n = Counter()
names = {"camera_height_m", "camera_pitch_deg", "camera_roll_deg"}
for r in recs:
    raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
    s = r["obstacle_config"]
    cfg = ObstacleConfig(**{key if key in names else key[len("obstacle_"):]: value for key, value in s.items()}).validate()
    depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
    labs = labeled.get(r["frame_sequence"], [])
    for lab in labs:
        total[lab["cat"]] += 1
    for n, mod in mods.items():
        res = mod.detect_obstacles(depth, r["camera_k"], cfg, seed=r["frame_sequence"],
                                   prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
        ms[n].append(res["stats"]["obstacle_ms"]); walls_n[n].append(len(res["walls"])); boxes_n[n].append(len(res["clusters"])); new_n[n] += sum(1 for q in res["clusters"] if min(q["box_xyxy"][2] - q["box_xyxy"][0], q["box_xyxy"][3] - q["box_xyxy"][1]) >= 12 and not any(iou(lab["box"], q["box_xyxy"]) >= .5 for lab in labs))
        boxes = [c["box_xyxy"] for c in res["clusters"]]
        for lab in labs:
            if any(iou(lab["box"], q) >= .5 for q in boxes):
                kept[n][lab["cat"]] += 1
            elif lab["cat"] != "wall":
                lost[n].append(f"o{lab['track']}:{lab['cat']}")
print("분류별:", dict(total))
for n in VARIANTS:
    k = kept[n]
    print(f"{n}: 벽 조각 남음 {k['wall']}/{total['wall']}, 실제 {k['real']}/{total['real']}, 조각 {k['part']}/{total['part']}, "
          f"섞임 {k['mixed']}/{total['mixed']}, 유리 {k['glass']}/{total['glass']} | 덩어리/장 중앙 {np.median(boxes_n[n]):.0f}, "
          f"합계 {sum(boxes_n[n])}, 기록 박스와 안 맞는 12px 이상 {new_n[n]}, 벽/장 {np.mean(walls_n[n]):.2f}, 장애물 {np.median(ms[n]):.0f}ms p90 {np.percentile(ms[n], 90):.0f}")
    if lost[n]:
        print("   잃은(벽 조각 외, 추적별):", dict(Counter(lost[n]).most_common()))
