"""높이 상한 1.0 vs 1.8: 점구름 점 수·시간, 장애물 박스 수, 벽 수(노트북 기록 2개 세션 다시 계산)."""
import dataclasses, glob, json, os, sys
import cv2, numpy as np
from amr_vision.obstacles import ObstacleConfig, detect_obstacles, obstacle_cloud
names = {"camera_height_m", "camera_pitch_deg", "camera_roll_deg"}
acc = {1.0: dict(pts=[], ms=[], boxes=[], big=[], walls=[], high=[]), 1.8: dict(pts=[], ms=[], boxes=[], big=[], walls=[], high=[])}
for folder in sys.argv[1:]:
    for p in sorted(glob.glob(os.path.join(os.path.expanduser(folder), "*_scene.json"))):
        r = json.load(open(p))
        base = ObstacleConfig(**{k if k in names else k[len("obstacle_"):]: v for k, v in r["obstacle_config"].items()})
        base = dataclasses.replace(base, wall_min_fill=0.5)
        depth = cv2.imread(p.replace("_scene.json", "_depth.png"), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
        kw = dict(seed=r["frame_sequence"], prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
        for hmax, a in acc.items():
            cfg = dataclasses.replace(base, max_height_m=hmax).validate()
            c = obstacle_cloud(depth, r["camera_k"], cfg, 0.05, 4.0, **kw)
            d = detect_obstacles(depth, r["camera_k"], cfg, **kw)
            a["pts"].append(len(c["points"])); a["ms"].append(d["stats"]["obstacle_ms"]); a["high"].append(int((c["heights"] > 1.0).sum()))
            a["boxes"].append(len(d["clusters"])); a["walls"].append(len(d["walls"]))
            a["big"].append(sum(1 for b in d["clusters"] if (b["box_xyxy"][2] - b["box_xyxy"][0]) * (b["box_xyxy"][3] - b["box_xyxy"][1]) > 0.25 * 640 * 480))
for hmax, a in acc.items():
    print(f"상한 {hmax}m: 점구름 점 중앙 {np.median(a['pts']):.0f}(1m 넘는 점 중앙 {np.median(a['high']):.0f}) | 장애물 계산 {np.median(a['ms']):.1f}ms | "
          f"박스/장 중앙 {np.median(a['boxes']):.0f}, 화면 1/4 넘는 큰 박스 합계 {sum(a['big'])} | 벽/장 평균 {np.mean(a['walls']):.2f}")
