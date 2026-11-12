"""추적 번호 이어짐 통계(변경 전·후): 번호가 이전 등장에서 이어진 모든 경우를, 위에서 본 3D 상자 중심 이동으로 나눈다.
같은 자리(≤0.5m) / 애매(0.5~1m) / 의심(>1m). 정답이 없어 추정이며, 의심 표본 그림(이전·이번 프레임)을 함께 낸다.
인자: --sessions ... --sample-out <jpg> [--sample 12]
"""
import argparse
import glob
import json
import os
import random

import cv2
import numpy as np
import yaml
from PIL import Image

from amr_vision import legacy_core as core
from amr_vision import obstacle_tracks as ot
import eval_unify as E
from track_veto_viz import draw_box, header

ap = argparse.ArgumentParser()
ap.add_argument("--sessions", nargs="+", required=True)
ap.add_argument("--sample-out", required=True)
ap.add_argument("--sample", type=int, default=12)
a = ap.parse_args()
Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in E.ObstacleConfig.__dataclass_fields__}
links = {"before": [], "after": []}
for sess in a.sessions:
    folder = (glob.glob(os.path.expanduser(f"~/laptop_records/{sess}*")) + glob.glob(os.path.expanduser(f"~/amr_vision_records/{sess}*")))[0]
    recs = []
    for p in glob.glob(os.path.join(folder, "*_scene.json")):
        try:
            recs.append(json.load(open(p)))
        except Exception:
            pass
    recs.sort(key=lambda r: r["stamp_ns"])
    pipe = E.Pipeline(E.settings("new", Y), base)
    trackers = {"after": pipe.tracker, "before": ot.ObstacleTracker(Y["obstacle_track_iou"], Y["obstacle_track_dist_m"], 3.0, 1, 1e9)}
    last = {"before": {}, "after": {}}   # 번호 → (중심, 시각, 프레임, 박스, 거리)
    for seq, r in enumerate(recs):
        depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
        oc = r["obstacle_config"]
        items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y.get("track_id"),
                      depth=core.estimate_depth(depth, y["box_xyxy"], E.ARGS)) for y in (r.get("yolo") or [])]
        t = r["stamp_ns"] / 1e9
        pipe.run(depth, [float(v) for v in r["camera_k"]], items,
                 dict(camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"], camera_roll_deg=oc["camera_roll_deg"]),
                 r.get("frame_sequence", seq), t)
        obs = pipe.last["obs"]
        ids = {"after": [o["obstacle_track_id"] for o in obs]}
        copies = [dict(o) for o in obs]
        trackers["before"].update(copies, t)
        ids["before"] = [c["obstacle_track_id"] for c in copies]
        for mode in ("before", "after"):
            for o, tid in zip(obs, ids[mode]):
                fp = ot.footprint_of(o)
                if fp is None:
                    continue
                if tid in last[mode]:
                    c0, t0, f0, b0, z0 = last[mode][tid]
                    links[mode].append(dict(move=float(np.linalg.norm(fp[0] - c0)), dt=t - t0, session=sess, folder=folder,
                                            prev=(f0, b0, z0), cur=(seq, o["box_xyxy"], o["position"][2]), tid=tid, recs=recs))
                last[mode][tid] = (fp[0], t, seq, o["box_xyxy"], o["position"][2])
for mode in ("before", "after"):
    m = np.array([l["move"] for l in links[mode]])
    n = len(m)
    print(f"{mode}: 이어진 경우 {n} | 같은 자리(≤0.5m) {np.sum(m <= 0.5)} ({np.mean(m <= 0.5):.1%}) | 애매(0.5~1m) {np.sum((m > 0.5) & (m <= 1))} "
          f"({np.mean((m > 0.5) & (m <= 1)):.1%}) | 의심(>1m) {np.sum(m > 1)} ({np.mean(m > 1):.1%})")
# 변경 후 의심 표본 그림(눈으로 확인용)
sus = [l for l in links["after"] if l["move"] > 1]
random.seed(0)
pick = random.sample(sus, min(a.sample, len(sus)))
rows = []
for k, l in enumerate(pick):
    f0, b0, z0 = l["prev"]
    f1, b1, z1 = l["cur"]
    r0, r1 = l["recs"][f0], l["recs"][f1]
    im0 = Image.fromarray(cv2.cvtColor(cv2.imread(os.path.join(l["folder"], r0["rgb_file"])), cv2.COLOR_BGR2RGB))
    im1 = Image.fromarray(cv2.cvtColor(cv2.imread(os.path.join(l["folder"], r1["rgb_file"])), cv2.COLOR_BGR2RGB))
    draw_box(im0, b0, (80, 160, 255), f"o{l['tid']} {z0:.1f}m")
    draw_box(im1, b1, (255, 200, 60), f"o{l['tid']} {z1:.1f}m")
    header(im0, f"#{k + 1} {l['session'][:15]} 이전")
    header(im1, f"#{k + 1} {l['dt']:.1f}초 뒤 · 중심 {l['move']:.1f}m 이동")
    rows.append(np.hstack([np.asarray(im0), np.asarray(im1)]))
pairs = [np.hstack([rows[i], rows[i + 1]]) if i + 1 < len(rows) else np.hstack([rows[i], np.zeros_like(rows[i])]) for i in range(0, len(rows), 2)]
cv2.imwrite(a.sample_out, cv2.cvtColor(np.vstack(pairs), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 75])
print("의심 표본", len(pick), "/", len(sus))
