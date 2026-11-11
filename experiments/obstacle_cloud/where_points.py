"""위에서 본 그림의 회색 점(바닥 위 깊이 점)이 사진 어디인지: 사진 위에 같은 색으로 찍기. 인자: 출력, 세션, seq"""
import glob, json, os, sys
import cv2, numpy as np, yaml
from amr_vision.obstacles import ObstacleConfig, detect_obstacles

Y = list(yaml.safe_load(open("/mnt/c/Users/RND-001/prj/amr_detection/ros_ws/src/amr_vision/config/vision.yaml")).values())[0]["ros__parameters"]
fields = ObstacleConfig.__dataclass_fields__
base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in fields}
out, sess, seq = sys.argv[1], sys.argv[2], int(sys.argv[3])
folder = (glob.glob(os.path.expanduser(f"~/laptop_records/{sess}*")) + glob.glob(os.path.expanduser(f"~/amr_vision_records/{sess}*")))[0]
recs = []
for p in glob.glob(os.path.join(folder, "*_scene.json")):
    try:
        recs.append(json.load(open(p)))
    except Exception:
        pass
r = min(recs, key=lambda r: abs(r["frame_sequence"] - seq))
oc = r["obstacle_config"]
cfg = ObstacleConfig(**dict(base, camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"],
                            camera_roll_deg=oc["camera_roll_deg"])).validate()
raw = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED)
depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
k = r["camera_k"]
res = detect_obstacles(depth, k, cfg, seed=r["frame_sequence"], debug=True, prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
d = res["debug"]
P, U, V, A = d["points"], d["u"], d["v"], d["above"]
sel = np.nonzero((A > cfg.min_height_m) & (A <= (float(sys.argv[4]) if len(sys.argv) > 4 else 99)) & (P[:, 2] > 0) & (P[:, 2] < 4.4))[0]
rgb = cv2.imread(os.path.join(folder, r["rgb_file"]))
top = np.full((480, 480, 3), 25, np.uint8)
T = lambda x, z: (int(240 + x * 80), int(470 - z * 110))
for m in range(1, 5):
    cv2.line(top, (0, 470 - m * 110), (480, 470 - m * 110), (55, 55, 55), 1)
    cv2.putText(top, f"{m}m", (4, 467 - m * 110), 0, .4, (140, 140, 140), 1)
# 왼쪽 갈래(x<0.3) 파랑, 오른쪽 갈래 주황, 그 밖 회색 — 사진과 위 그림에 같은 색
for i in sel:
    x, z = P[i, 0], P[i, 2]
    c = (255, 120, 0) if x < 0.0 and z > 2.0 else ((0, 160, 255) if x >= 0.0 and z > 2.0 else (160, 160, 160))
    cv2.circle(rgb, (int(U[i]), int(V[i])), 1, c, -1)
    cv2.circle(top, T(x, z), 1, c, -1)
cv2.drawMarker(top, (240, 470), (255, 255, 255), cv2.MARKER_TRIANGLE_UP, 14, 2)
h = A[sel]
print(f"#{r['frame_sequence']} 카메라 높이 {oc['camera_height_m']:.2f}m, 바닥 {res['floor']['source']} {res['floor']['camera_height_m']:.2f}m, 점 {len(sel)}")
for name, m in (("왼쪽 갈래", (P[sel, 0] < 0) & (P[sel, 2] > 2)), ("오른쪽 갈래", (P[sel, 0] >= 0) & (P[sel, 2] > 2))):
    if m.any():
        print(f"  {name}: {m.sum()}점, 높이 {np.percentile(h[m], 5):.2f}~{np.percentile(h[m], 95):.2f}m, 앞 {P[sel][m, 2].min():.2f}~{P[sel][m, 2].max():.2f}m, "
              f"사진 v {np.percentile(V[sel][m], 5):.0f}~{np.percentile(V[sel][m], 95):.0f}, u {np.percentile(U[sel][m], 5):.0f}~{np.percentile(U[sel][m], 95):.0f}")
vis = cv2.applyColorMap(cv2.convertScaleAbs(np.clip(depth, 0, 6), alpha=255 / 6), cv2.COLORMAP_TURBO)
vis[raw == 0] = 0
cv2.imwrite(out, np.hstack([rgb, top, cv2.resize(vis, (rgb.shape[1], rgb.shape[0]))[:, :480]]))
