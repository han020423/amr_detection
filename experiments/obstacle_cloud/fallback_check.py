"""최신 기록에서 바닥 못 찾은 프레임: 실제 카메라 높이(넓은 범위 추정) vs 켤 때 잡은 높이 → 범위(±15cm) 밖이었나, 그때 장애물이 어떻게 됐나."""
import glob, json, os, dataclasses
import cv2, numpy as np
from amr_vision.obstacles import ObstacleConfig, estimate_mount, detect_obstacles
names = {"camera_height_m", "camera_pitch_deg", "camera_roll_deg"}
f = sorted(glob.glob(os.path.expanduser("~/laptop_records/20261110_134056*/*_scene.json")))
rows = []
for p in f:
    r = json.load(open(p))
    cfg = ObstacleConfig(**{k if k in names else k[len("obstacle_"):]: v for k, v in r["obstacle_config"].items()}).validate()
    depth = cv2.imread(p.replace("_scene.json", "_depth.png"), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
    est = estimate_mount(depth, r["camera_k"], dataclasses.replace(cfg, camera_height_m=0.45), seed=1, height_tolerance_m=0.35, max_tilt_deg=25.0)
    rows.append((r["frame_sequence"], r["floor"]["source"], cfg.camera_height_m, r["floor"]["camera_height_m"],
                 None if est is None else est["camera_height_m"], len(r["clusters"]),
                 None if est is None else (est["camera_pitch_deg"] - cfg.camera_pitch_deg, est["camera_roll_deg"] - cfg.camera_roll_deg)))
mount = rows[len(rows) // 2][2]
fb = [x for x in rows if x[1] == "fixed_fallback"]
ok = [x for x in rows if x[1] != "fixed_fallback"]
est_fb = [x[4] for x in fb if x[4] is not None]
print(f"켤 때 잡은 장착 높이(설정) {mount:.2f}m, 바닥 찾는 범위 {mount - .15:.2f}~{mount + .15:.2f}m")
print(f"바닥 찾음 {len(ok)}장: 그 프레임 실제 높이 범위 {min(x[3] for x in ok):.2f}~{max(x[3] for x in ok):.2f}m")
print(f"바닥 못 찾음 {len(fb)}장: 넓게 다시 추정한 실제 높이 {len(est_fb)}장에서 최소 {min(est_fb):.2f}, 중앙 {np.median(est_fb):.2f}, 최대 {max(est_fb):.2f}m"
      f" | 범위 밖 {sum(1 for h in est_fb if abs(h - mount) > .15)}장, 범위 안인데 실패 {sum(1 for h in est_fb if abs(h - mount) <= .15)}장, 추정도 실패 {len(fb) - len(est_fb)}장")
tilt = [max(abs(x[6][0]), abs(x[6][1])) for x in fb if x[6] is not None]
print(f"못 찾은 프레임의 기울기 차이(장착값 대비): 중앙 {np.median(tilt):.1f}°, 6° 넘음 {sum(t > 6 for t in tilt)}/{len(tilt)}장")
print(f"장애물 수(기록): 바닥 찾음 중앙 {np.median([x[5] for x in ok]):.0f} vs 못 찾음 중앙 {np.median([x[5] for x in fb]):.0f}")
seqs = [x[0] for x in fb]; print("못 찾은 프레임 구간:", seqs[:5], "...", seqs[-5:])
