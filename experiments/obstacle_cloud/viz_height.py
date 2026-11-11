"""높이 포함 장애물 점구름 그림: RGB 위 점(높이 색) | 위에서 본 그림(높이 색) | 옆에서 본 그림(앞 거리-높이). 인자: 출력, 세션, seq..."""
import glob, json, os, sys
import cv2, numpy as np
from amr_vision.obstacles import ObstacleConfig, obstacle_cloud
out, folder, seqs = sys.argv[1], os.path.expanduser(sys.argv[2]), [int(s) for s in sys.argv[3:]]
names = {"camera_height_m", "camera_pitch_deg", "camera_roll_deg"}
HMAX = 1.0
def color(h):  # 높이 0~1m → 파랑(낮음)~빨강(높음)
    c = cv2.applyColorMap(np.uint8(np.clip(h / HMAX, 0, 1) * 255).reshape(-1, 1), cv2.COLORMAP_JET).reshape(-1, 3)
    return [tuple(int(v) for v in x) for x in c]
recs = sorted((json.load(open(p)) for p in glob.glob(os.path.join(folder, "*_scene.json"))), key=lambda r: r["stamp_ns"])
rows, prior = [], None
for r in recs:
    cfg = ObstacleConfig(**{k if k in names else k[len("obstacle_"):]: v for k, v in r["obstacle_config"].items()}).validate()
    depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
    res = obstacle_cloud(depth, r["camera_k"], cfg, 0.05, 4.0, seed=r["frame_sequence"], prior=prior, time_s=r["stamp_ns"] / 1e9)
    if res["floor"]["source"] in ("ransac", "tracked"):
        prior = dict(res["floor"]["plane"], time_s=r["stamp_ns"] / 1e9)
    if r["frame_sequence"] not in seqs:
        continue
    P, H, k = res["points"], res["heights"], r["camera_k"]
    order = np.argsort(-P[:, 2])  # 먼 점부터 그려 가까운 점이 위로
    P, H, cols = P[order], H[order], color(H[order])
    rgb = cv2.imread(os.path.join(folder, r["rgb_file"]))
    u = (P[:, 0] * k[0] / P[:, 2] + k[2]).astype(int); v = (P[:, 1] * k[4] / P[:, 2] + k[5]).astype(int)
    for uu, vv, c in zip(u, v, cols):
        if 0 <= uu < 640 and 0 <= vv < 480: cv2.circle(rgb, (uu, vv), 2, c, -1)
    cv2.rectangle(rgb, (0, 0), (640, 26), (0, 0, 0), -1)
    cv2.putText(rgb, f"#{r['frame_sequence']}  points {len(P)}  floor {res['floor']['source']} {res['floor']['camera_height_m']:.2f}m", (6, 18), 0, .55, (255, 255, 255), 1)
    top = np.full((480, 480, 3), 25, np.uint8)  # 위에서: 가로 ±3m, 앞 0~4m
    for m in range(1, 5):
        y = 470 - m * 110; cv2.line(top, (0, y), (480, y), (60, 60, 60), 1); cv2.putText(top, f"{m}m", (4, y - 3), 0, .4, (150, 150, 150), 1)
    for (x, z), c in zip(P[:, [0, 2]][np.argsort(H)], [cols[i] for i in np.argsort(H)]):
        cv2.circle(top, (int(240 + x * 80), int(470 - z * 110)), 2, c, -1)
    cv2.drawMarker(top, (240, 470), (255, 255, 255), cv2.MARKER_TRIANGLE_UP, 14, 2)
    cv2.putText(top, "top view", (380, 20), 0, .5, (200, 200, 200), 1)
    side = np.full((480, 480, 3), 25, np.uint8)  # 옆에서: 가로축 앞 거리 0~4m, 세로축 높이 0~1.2m
    for hm in (0.25, 0.5, 0.75, 1.0):
        y = 460 - int(hm * 370); cv2.line(side, (0, y), (480, y), (60, 60, 60), 1); cv2.putText(side, f"{hm:.2f}m", (4, y - 3), 0, .4, (150, 150, 150), 1)
    cv2.line(side, (0, 460), (480, 460), (0, 160, 0), 2)
    for (z, h), c in zip(zip(P[:, 2], H), cols):
        cv2.circle(side, (int(10 + z * 115), int(460 - h * 370)), 2, c, -1)
    cv2.putText(side, "side view (x: forward 0-4m, y: height)", (110, 20), 0, .45, (200, 200, 200), 1)
    rows.append(np.hstack([rgb, top, side]))
bar = np.zeros((40, 1600, 3), np.uint8)
grad = cv2.applyColorMap(np.linspace(0, 255, 400).astype(np.uint8).reshape(1, -1), cv2.COLORMAP_JET)
bar[10:30, 600:1000] = np.repeat(grad, 20, 0)
cv2.putText(bar, "height above floor:  0m", (380, 26), 0, .55, (255, 255, 255), 1); cv2.putText(bar, f"{HMAX:.1f}m", (1010, 26), 0, .55, (255, 255, 255), 1)
cv2.imwrite(out, np.vstack(rows + [bar]), [cv2.IMWRITE_JPEG_QUALITY, 85])
print("ok", len(rows))
