"""IPC 새 파이프라인이 Jetson A2보다 많은 것(겹친 박스·작은 박스·사람 삼킴·벽 근처 조각)의 원인을 3D로 나눠 센다.
인자: --record, --amr-session (eval_unify와 같음)"""
import argparse, glob, json, math, os
import cv2, numpy as np, yaml
from amr_vision import legacy_core as core
import eval_unify as E

ap = argparse.ArgumentParser()
ap.add_argument("--record", required=True)
ap.add_argument("--amr-session", required=True)
a = ap.parse_args()
Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in E.ObstacleConfig.__dataclass_fields__}
amr = []
for p in glob.glob(os.path.expanduser(f"~/laptop_records/{a.amr_session}*/*_scene.json")):
    try: amr.append(json.load(open(p)))
    except Exception: pass
mount = {k: float(np.median([r["obstacle_config"][k] for r in amr])) for k in ("camera_height_m", "camera_pitch_deg", "camera_roll_deg")}
a2 = {json.loads(l)["stamp_ns"] for l in open(os.path.join(a.record, "objects.jsonl"), encoding="utf-8")}
pipe = E.Pipeline(E.settings("new", Y), base)
dup_d, small_n, frames, wall_frag, swallow_kind = [], 0, 0, 0, []
for seq, path in enumerate(sorted(glob.glob(os.path.join(a.record, "*_meta.json")))):
    meta = json.load(open(path, encoding="utf-8"))
    if meta["stamp_ns"] not in a2 or meta.get("detections") is None:
        continue
    frames += 1
    depth = cv2.resize(cv2.imread(path.replace("_meta.json", "_depth.png"), cv2.IMREAD_UNCHANGED), (640, 480), interpolation=cv2.INTER_NEAREST).astype(np.float32) / 1000
    k = [v * E.S if i in (0, 2, 4, 5) else v for i, v in enumerate(meta["camera_k"])]
    items = [dict(class_name=d["class_id"], confidence=d["score"], box_xyxy=(E.corners(d["bbox"]) * E.S).tolist(), track_id=None,
                  depth=core.estimate_depth(depth, (E.corners(d["bbox"]) * E.S).tolist(), E.ARGS)) for d in meta["detections"] if not E.is_depth(d)]
    pipe.run(depth, k, items, mount, seq, meta["stamp_ns"] / 1e9)
    L = pipe.last
    obs, res = [o for o in L["obs"] if E.is_depth(o)], L["res"]
    boxes = [np.array(o["box_xyxy"]) for o in obs]
    for i in range(len(obs)):
        for j in range(i + 1, len(obs)):
            A, B = boxes[i], boxes[j]
            small = min(E.size(A), E.size(B))
            if small > 0 and E.overlap(A, B) / small >= E.DUP_IOA:
                ca, cb = obs[i]["box3d"]["floor_center"], obs[j]["box3d"]["floor_center"]
                dup_d.append(float(np.hypot(ca[0] - cb[0], ca[1] - cb[1])))
    # A2 넓이 기준(박스 실제 넓이 = 화소 폭·높이 × 거리/초점) 0.02m² 미만
    for o in obs:
        x1, y1, x2, y2 = o["box_xyxy"]; z = o["position"][2]
        if (x2 - x1) * z / k[0] * (y2 - y1) * z / k[4] < 0.02:
            small_n += 1
    # 벽 근처 조각: 장애물 점 70%↑이 벽 상자(가로·높이 +0.3m, 두께 0.1+0.1×거리) 안
    d = res["debug"]
    for o in obs:
        sel = np.isin(d["cluster"], o["cluster_indices"])
        P = d["points"][sel]
        if not len(P): continue
        for w in res["walls"]:
            bo = w["box_optical"]; C, Ax, Sz = np.array(bo["center"]), np.array(bo["axes"]), np.array(bo["size"])
            loc = (P - C) @ Ax.T
            dist = float(np.linalg.norm(C))
            half = np.array([Sz[0] / 2 + 0.3, Sz[1] / 2 + 0.3, max(Sz[2], 0.1 + 0.1 * dist) / 2])
            if np.mean(np.all(np.abs(loc) <= half, 1)) >= 0.7:
                wall_frag += 1; break
    for p5 in [E.corners(dd["bbox"]) * E.S for dd in meta["detections"] if dd["class_id"] == "person"]:
        for o, b in zip(obs, boxes):
            if E.size(p5) > 0 and E.overlap(b, p5) / E.size(p5) >= 0.5 and E.size(b) >= 1.5 * E.size(p5):
                swallow_kind.append(round(float(o["position"][2]), 2))
dup_d = np.array(dup_d)
print(f"{frames}프레임")
print(f"  겹친 쌍 {len(dup_d)} (프레임당 {len(dup_d)/frames:.2f}): 위에서 본 중심 거리 <0.3m {np.sum(dup_d<0.3)}, 0.3~1m {np.sum((dup_d>=0.3)&(dup_d<1))}, ≥1m {np.sum(dup_d>=1)}")
print(f"  A2 넓이 기준(0.02m²) 미만 장애물 프레임당 {small_n/frames:.2f}")
print(f"  벽 상자(여유 포함) 안 조각 프레임당 {wall_frag/frames:.2f}")
print(f"  사람 삼킨 박스 {len(swallow_kind)}개, 그 박스 가까운 거리 {sorted(swallow_kind)[:20]}")
