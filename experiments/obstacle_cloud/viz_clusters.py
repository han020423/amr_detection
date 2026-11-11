"""깊이 장애물(덩어리)을 점구름으로: 덩어리마다 색, 바닥 기준 3D 상자, 벽은 파랑. 인자: 출력, 세션:seq ..."""
import colorsys, glob, json, os, sys
import cv2, numpy as np
from amr_vision.objects3d import floor_axes
from amr_vision.obstacles import ObstacleConfig, detect_obstacles, floor_plane_optical
names = {"camera_height_m", "camera_pitch_deg", "camera_roll_deg"}
EDGES = [(0, 1), (1, 3), (3, 2), (2, 0), (4, 5), (5, 7), (7, 6), (6, 4), (0, 4), (1, 5), (2, 6), (3, 7)]
def color(i):
    r, g, b = colorsys.hsv_to_rgb((i * 0.137) % 1.0, 0.85, 1.0)
    return (int(b * 255), int(g * 255), int(r * 255))
out, rows = sys.argv[1], []
for spec in sys.argv[2:]:
    sess, seq = spec.split(":")
    folder = glob.glob(os.path.expanduser(f"~/laptop_records/*{sess}*"))[0]
    r = next(json.load(open(p)) for p in glob.glob(os.path.join(folder, "*_scene.json")) if json.load(open(p))["frame_sequence"] == int(seq))
    cfg = ObstacleConfig(**{k if k in names else k[len("obstacle_"):]: v for k, v in r["obstacle_config"].items()}).validate()
    depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
    k = r["camera_k"]
    res = detect_obstacles(depth, k, cfg, seed=r["frame_sequence"], debug=True, prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
    d = res["debug"]; P, U, V, A, C, W = d["points"], d["u"], d["v"], d["above"], d["cluster"], d["wall"]
    up, _ = floor_plane_optical(res["floor"], cfg); axes = floor_axes(up)
    rgb = cv2.imread(os.path.join(folder, r["rgb_file"]))
    top = np.full((480, 480, 3), 25, np.uint8); side = np.full((480, 480, 3), 25, np.uint8)
    T = lambda x, z: (int(240 + x * 80), int(470 - z * 110)); S = lambda z, h: (int(10 + z * 115), int(460 - h * 240))
    for m in range(1, 5):
        cv2.line(top, (0, 470 - m * 110), (480, 470 - m * 110), (55, 55, 55), 1); cv2.putText(top, f"{m}m", (4, 467 - m * 110), 0, .4, (140, 140, 140), 1)
    for hm in (0.5, 1.0):
        y = 460 - int(hm * 240); cv2.line(side, (0, y), (480, y), (55, 55, 55), 1); cv2.putText(side, f"{hm}m", (4, y - 3), 0, .4, (140, 140, 140), 1)
    cv2.line(side, (0, 460), (480, 460), (0, 150, 0), 2)
    wall = W >= 0
    for i in np.nonzero(wall)[0][::2]:
        cv2.circle(rgb, (int(U[i]), int(V[i])), 1, (255, 150, 0), -1); cv2.circle(top, T(P[i, 0], P[i, 2]), 1, (255, 150, 0), -1); cv2.circle(side, S(P[i, 2], A[i]), 1, (255, 150, 0), -1)
    lines = []
    for n, cl in enumerate(res["clusters"]):
        sel = C == n
        if sel.sum() == 0: continue
        c = color(n); op = P[sel].astype(float)
        for i in np.nonzero(sel)[0]:
            cv2.circle(rgb, (int(U[i]), int(V[i])), 1, c, -1); cv2.circle(top, T(P[i, 0], P[i, 2]), 1, c, -1); cv2.circle(side, S(P[i, 2], A[i]), 1, c, -1)
        co = op @ axes.T; lo, hi = np.percentile(co, 2, 0), np.percentile(co, 98, 0)
        ctr, half = axes.T @ ((lo + hi) / 2), (hi - lo) / 2
        corners = np.array([ctr + axes.T @ (half * np.array([a, b, cc])) for a in (-1, 1) for b in (-1, 1) for cc in (-1, 1)])
        if (corners[:, 2] > 0.2).all():
            uv = [(int(p[0] * k[0] / p[2] + k[2]), int(p[1] * k[4] / p[2] + k[5])) for p in corners]
            for a, b in EDGES: cv2.line(rgb, uv[a], uv[b], c, 2)
        foot = [corners[j] for j in (0, 2, 6, 4)]
        cv2.polylines(top, [np.array([T(p[0], p[2]) for p in foot], np.int32)], True, c, 2)
        nz = cl["nearest_xyz"]; cv2.circle(top, T(nz[0], nz[2]), 4, (255, 255, 255), -1)
        cv2.putText(top, str(n), T(nz[0] + .05, nz[2] - .12), 0, .45, c, 1)
        hr = cl["height_range_m"]
        cv2.rectangle(side, S(cl["forward_range_m"][0], hr[1]), S(cl["forward_range_m"][1], hr[0]), c, 1)
        lines.append(f"{n}: 가까운 점 {cl['nearest_m']:.2f}m, 상자 앞뒤 {hi[0]-lo[0]:.2f} 폭 {hi[1]-lo[1]:.2f} 높이 {hi[2]-lo[2]:.2f}m, 바닥 위 {hr[0]:.2f}~{hr[1]:.2f}m, 점 {int(sel.sum())}")
    cv2.drawMarker(top, (240, 470), (255, 255, 255), cv2.MARKER_TRIANGLE_UP, 14, 2)
    cv2.rectangle(rgb, (0, 0), (640, 24), (0, 0, 0), -1)
    cv2.putText(rgb, f"{sess} #{seq}  depth obstacles {len(res['clusters'])} (color each), walls blue", (6, 17), 0, .5, (255, 255, 255), 1)
    cv2.putText(top, "top view (white dot = nearest point)", (150, 18), 0, .42, (200, 200, 200), 1)
    cv2.putText(side, "side view (forward vs height)", (220, 18), 0, .42, (200, 200, 200), 1)
    rows.append(np.hstack([rgb, top, side]))
    print(f"[{sess} #{seq}] 장애물 {len(res['clusters'])}개, 벽 {len(res['walls'])}개"); [print("  " + l) for l in lines]
cv2.imwrite(out, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 85])
