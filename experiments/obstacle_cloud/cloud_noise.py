"""장애물 점구름 내용 점검(2026-11-13): 기록 전체를 노드와 같은 함수(obstacles.obstacle_cloud, 현재 vision.yaml)로 만들어
바닥 잡음이 얼마나 섞이는지 본다. 정답이 없어 대리 지표를 쓴다.
  외톨이 점 = 주변 10cm 안에 다른 점이 없는 점(물체 면은 5cm 칸이라 이웃이 있음). 낮은 외톨이 = 그중 바닥 위 10cm 이하(바닥 잡음 후보).
  통로 = 카메라 앞 0.8m·폭 0.9m(로봇 0.7m + 여유). 통로에 점이 있는 장, 그 점이 모두 외톨이인 장(잡음만으로 막힘 판단될 위험).
인자: --sessions <기록 폴더...> --out <json> [--step 2]
"""
import argparse
import glob
import json
import os

import cv2
import numpy as np
import yaml
from scipy.spatial import cKDTree

from amr_vision.obstacles import ObstacleConfig, floor_plane_optical, obstacle_cloud
from amr_vision.objects3d import floor_axes
import eval_unify as E

AHEAD, HALF = 0.8, 0.45


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--step", type=int, default=2)
    a = ap.parse_args()
    Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
    base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in ObstacleConfig.__dataclass_fields__}
    out = {}
    for folder in a.sessions:
        name = os.path.basename(folder.rstrip("/"))
        recs = []
        for p in glob.glob(os.path.join(folder, "*_scene.json")):
            try:
                recs.append(json.load(open(p)))
            except ValueError:
                pass
        recs = sorted(recs, key=lambda r: r["stamp_ns"])[:: a.step]
        rows = []
        for seq, r in enumerate(recs):
            oc = r["obstacle_config"]
            cfg = ObstacleConfig(**dict(base, camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"],
                                        camera_roll_deg=oc["camera_roll_deg"])).validate()
            depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
            cl = obstacle_cloud(depth, [float(v) for v in r["camera_k"]], cfg, Y["obstacle_points_voxel_m"], Y["obstacle_points_max_range_m"], seed=seq)
            P, h, lab = cl["points"].astype(np.float64), cl["heights"], cl["labels"]
            n = len(P)
            if n:
                tree = cKDTree(P)
                lonely = np.array([len(x) == 1 for x in tree.query_ball_point(P, 0.10)])
                up, _ = floor_plane_optical(cl["floor"], cfg)
                fl = P @ floor_axes(up)[:2].T
                corr = (fl[:, 0] > 0) & (fl[:, 0] <= AHEAD) & (np.abs(fl[:, 1]) <= HALF) & (lab == 0)
            else:
                lonely = corr = np.zeros(0, bool)
            rows.append(dict(n=n, lonely=int(lonely.sum()), low_lonely=int((lonely & (h <= 0.10)).sum()), walls=int(lab.sum()),
                             corr=int(corr.sum()), corr_lonely_only=bool(corr.any() and lonely[corr].all()),
                             floor=cl["floor"]["source"], ms=round(cl["stats"]["cloud_ms"], 1)))
        n = np.array([x["n"] for x in rows])
        s = dict(frames=len(rows), points_median=int(np.median(n)), points_p95=int(np.percentile(n, 95)),
                 lonely_share=round(sum(x["lonely"] for x in rows) / max(1, n.sum()), 4),
                 low_lonely_per_frame=round(float(np.mean([x["low_lonely"] for x in rows])), 2),
                 frames_with_low_lonely=sum(x["low_lonely"] > 0 for x in rows),
                 corridor_frames=sum(x["corr"] > 0 for x in rows), corridor_noise_only_frames=sum(x["corr_lonely_only"] for x in rows),
                 floor_fallback=sum(x["floor"] not in ("ransac", "tracked") for x in rows), ms_mean=round(float(np.mean([x["ms"] for x in rows])), 1))
        out[name] = s
        print(name, s, flush=True)
    json.dump(out, open(a.out, "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
