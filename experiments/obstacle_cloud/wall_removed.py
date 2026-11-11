"""벽 여유(덩어리 단위)로 빠지는 덩어리의 크기 분포: 벽 여유 0 / 0.3 결과 덩어리 비교. 인자: --record --amr-session"""
import argparse, glob, json, os
import cv2, numpy as np, yaml
from dataclasses import replace
from amr_vision.obstacles import ObstacleConfig, detect_obstacles
import eval_unify as E
ap = argparse.ArgumentParser(); ap.add_argument("--record"); ap.add_argument("--amr-session"); a = ap.parse_args()
Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in ObstacleConfig.__dataclass_fields__}
amr = []
for p in glob.glob(os.path.expanduser(f"~/laptop_records/{a.amr_session}*/*_scene.json")):
    try: amr.append(json.load(open(p)))
    except Exception: pass
mount = {k: float(np.median([r["obstacle_config"][k] for r in amr])) for k in ("camera_height_m", "camera_pitch_deg", "camera_roll_deg")}
cfg1 = ObstacleConfig(**dict(base, **mount)).validate(); cfg0 = replace(cfg1, wall_margin_m=0.0)
rows = []
for seq, path in enumerate(sorted(glob.glob(os.path.join(a.record, "*_meta.json")))):
    meta = json.load(open(path, encoding="utf-8"))
    depth = cv2.resize(cv2.imread(path.replace("_meta.json", "_depth.png"), cv2.IMREAD_UNCHANGED), (640, 480), interpolation=cv2.INTER_NEAREST).astype(np.float32) / 1000
    k = [v * E.S if i in (0, 2, 4, 5) else v for i, v in enumerate(meta["camera_k"])]
    r0 = detect_obstacles(depth, k, cfg0, seed=seq); r1 = detect_obstacles(depth, k, cfg1, seed=seq)
    keep1 = {tuple(round(x) for x in c["box_xyxy"]) for c in r1["clusters"]}
    for c in r0["clusters"]:
        if tuple(round(x) for x in c["box_xyxy"]) not in keep1:
            x1, y1, x2, y2 = c["box_xyxy"]; z = c["nearest_m"]
            rows.append(dict(seq=seq, stamp=meta["stamp_ns"], voxels=c["voxels"], area=(x2 - x1) * z / k[0] * (y2 - y1) * z / k[4],
                             h=c["height_range_m"][1] - c["height_range_m"][0], z=z, box=[round(x / E.S) for x in c["box_xyxy"]]))
v = np.array([r["voxels"] for r in rows]); ar = np.array([r["area"] for r in rows])
print(f"빠진(또는 바뀐) 덩어리 {len(rows)}개, 프레임당 {len(rows)/(seq+1):.2f}")
for q in (50, 75, 90, 95): print(f"  {q}%: voxels {np.percentile(v, q):.0f}, 넓이 {np.percentile(ar, q):.3f}m²")
for r in sorted(rows, key=lambda r: -r["voxels"])[:12]: print("  ", r)
z = np.array([r["z"] for r in rows])
for lim in (1.5, 2.0, 2.5, 3.0):
    print(f"  가까운 거리 < {lim}m: {np.sum(z < lim)}개")
for r in sorted([r for r in rows if r["z"] < 2.5], key=lambda r: r["z"]):
    print("   near", r["seq"], round(r["z"], 2), r["voxels"], round(r["area"], 3), r["box"])
