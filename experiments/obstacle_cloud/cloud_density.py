"""점구름 밀도 비교(2026-11-13): 노드 내부 원본 점(깊이 2화소 간격, 바닥 위 장애물·벽 점)과 토픽(/amr/vision/obstacle_points)의
칸 크기(voxel)별 점 수·전송량·계산 시간을 같은 장면에서 비교하고 그림으로 낸다.
한 줄 = [원본 점(예전 그림 방식)] [토픽 5cm(지금)] [토픽 2cm]. 색 = 바닥 위 높이, 하늘색 = 벽.
인자: --session <기록 폴더> --out <폴더> --seq 84 177
"""
import argparse
import glob
import json
import os
import time

import cv2
import numpy as np
import yaml
from PIL import Image

from amr_vision.obstacles import ObstacleConfig, detect_obstacles, obstacle_cloud
from cloud_viz import photo_panel
import eval_unify as E


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seq", type=int, nargs="+", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
    base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in ObstacleConfig.__dataclass_fields__}
    recs = sorted((json.load(open(p)) for p in glob.glob(os.path.join(a.session, "*_scene.json"))), key=lambda r: r["stamp_ns"])
    max_range = Y["obstacle_points_max_range_m"]
    for seq in a.seq:
        r = recs[seq]
        oc = r["obstacle_config"]
        cfg = ObstacleConfig(**dict(base, camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"],
                                    camera_roll_deg=oc["camera_roll_deg"])).validate()
        depth = cv2.imread(os.path.join(a.session, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
        k = [float(v) for v in r["camera_k"]]
        res = detect_obstacles(depth, k, cfg, seed=seq, debug=True)
        d = res["debug"]
        use = d["keep"] & (d["forward"] <= max_range)
        raw_pts, raw_h, raw_lab = d["points"][use].astype(np.float64), d["above"][use], (d["wall"][use] >= 0).astype(np.uint8)
        rgb = cv2.cvtColor(cv2.imread(os.path.join(a.session, r["rgb_file"])), cv2.COLOR_BGR2RGB)
        panels = [photo_panel(rgb, raw_pts, raw_lab, raw_h, k, f"원본 점(예전 그림) {len(raw_pts):,}점",
                              f"깊이 2화소 간격 · 한 장 {len(raw_pts) * 20 / 1024:.0f}KB · 토픽으로는 안 보냄")]
        line = [f"원본 {len(raw_pts)}점({len(raw_pts) * 20 / 1024:.0f}KB)"]
        for voxel in (0.05, 0.03, 0.02):
            t = time.perf_counter()
            cl = obstacle_cloud(depth, k, cfg, voxel, max_range, seed=seq)
            ms = (time.perf_counter() - t) * 1000
            n = len(cl["points"])
            line.append(f"{voxel * 100:.0f}cm {n}점({n * 20 / 1024:.0f}KB, 10Hz {n * 20 * 10 / 1e6:.2f}MB/s, {ms:.0f}ms)")
            if voxel in (0.05, 0.02):
                panels.append(photo_panel(rgb, cl["points"].astype(np.float64), cl["labels"], cl["heights"], k,
                                          f"토픽 {voxel * 100:.0f}cm 칸{' (지금)' if voxel == 0.05 else ''} {n:,}점",
                                          f"칸마다 평균 1점 · 한 장 {n * 20 / 1024:.0f}KB · 10Hz면 {n * 20 * 10 / 1e6:.2f}MB/s"))
        img = Image.new("RGB", (640 * 3 + 16, 480), (8, 10, 14))
        for i, p in enumerate(panels):
            img.paste(p, (i * 648, 0))
        img.save(os.path.join(a.out, f"density_{os.path.basename(a.session.rstrip('/'))[:15]}_{seq:03d}.jpg"), quality=90)
        print(seq, " | ".join(line), flush=True)


if __name__ == "__main__":
    main()
