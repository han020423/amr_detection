"""YOLO 결과를 점구름 좌표로: 박스 안 깊이 점 → 바닥(5cm 아래) 제거 → 박스 거리(새 거리 규칙) ±max(0.3m, 10%) 점만 = 물체 점.
중심 = 물체 점 x·y·z 중앙값, 크기 = 5~95% 범위. 장애물 점구름(회색)과 같이 그린다. 인자: 출력, 세션:seq ..."""
import glob, json, os, sys, types
sys.modules.setdefault("torch", types.ModuleType("torch"))
import cv2, numpy as np
from amr_vision import legacy_core as core
from amr_vision.obstacles import ObstacleConfig, obstacle_cloud, detect_obstacles, back_project, level_rotation
out = sys.argv[1]
names = {"camera_height_m", "camera_pitch_deg", "camera_roll_deg"}
args = types.SimpleNamespace(min_depth=0.3, max_depth=20.0, roi_fraction=0.4)
COL = {"person": (60, 220, 60), "forklift": (255, 80, 255), "cart": (0, 220, 255), "AMR": (255, 255, 0), "pallet": (0, 120, 255)}


def yolo_points(depth, k, box, z_ref, above, pts, u, v):
    x1, y1, x2, y2 = box
    inside = (u >= x1) & (u < x2) & (v >= y1) & (v < y2) & (pts[:, 2] > 0.3) & (above > 0.05)
    band = max(0.3, 0.1 * z_ref)
    sel = inside & (np.abs(pts[:, 2] - z_ref) <= band)
    return sel


rows = []
for spec in sys.argv[2:]:
    sess, seq = spec.split(":")
    folder = glob.glob(os.path.expanduser(f"~/laptop_records/*{sess}*"))[0]
    r = next(json.load(open(p)) for p in glob.glob(os.path.join(folder, "*_scene.json")) if json.load(open(p))["frame_sequence"] == int(seq))
    cfg = ObstacleConfig(**{kk if kk in names else kk[len("obstacle_"):]: vv for kk, vv in r["obstacle_config"].items()}).validate()
    depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
    k = r["camera_k"]
    cloud = obstacle_cloud(depth, k, cfg, 0.05, 4.0, seed=r["frame_sequence"], prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
    d = detect_obstacles(depth, k, cfg, seed=r["frame_sequence"], debug=True, prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)["debug"]
    pts, u, v, above = d["points"], d["u"], d["v"], d["above"]
    rgb = cv2.imread(os.path.join(folder, r["rgb_file"]))
    top = np.full((480, 480, 3), 25, np.uint8); side = np.full((480, 480, 3), 25, np.uint8)
    for m in range(1, 5):
        y = 470 - m * 110; cv2.line(top, (0, y), (480, y), (55, 55, 55), 1); cv2.putText(top, f"{m}m", (4, y - 3), 0, .4, (140, 140, 140), 1)
    for hm in (0.5, 1.0, 1.5):
        y = 460 - int(hm * 240); cv2.line(side, (0, y), (480, y), (55, 55, 55), 1); cv2.putText(side, f"{hm}m", (4, y - 3), 0, .4, (140, 140, 140), 1)
    cv2.line(side, (0, 460), (480, 460), (0, 150, 0), 2)
    P, H = cloud["points"], cloud["heights"]
    for (x, z) in P[:, [0, 2]]: cv2.circle(top, (int(240 + x * 80), int(470 - z * 110)), 1, (110, 110, 110), -1)
    for (z, h) in zip(P[:, 2], H): cv2.circle(side, (int(10 + z * 115), int(460 - h * 240)), 1, (110, 110, 110), -1)
    lines = []
    for y in r.get("yolo") or []:
        e = core.estimate_depth(depth, y["box_xyxy"], args)
        if e["z_m"] is None:
            lines.append(f"{y['class_name']}: 거리 없음"); continue
        c = COL.get(y["class_name"], (255, 255, 255))
        x1, y1, x2, y2 = (int(t) for t in y["box_xyxy"])
        cv2.rectangle(rgb, (x1, y1), (x2, y2), c, 2)
        sel = yolo_points(depth, k, y["box_xyxy"], e["z_m"], above, pts, u, v)
        if sel.sum() < 20 or e["status"] == "too_close":
            lines.append(f"{y['class_name']}: {e['status']} {e['z_m']:.2f}m (물체 점 {int(sel.sum())}개 → 박스 중심 방향만)"); continue
        op, oh = pts[sel], above[sel]
        center = np.median(op, 0); lo, hi = np.percentile(op, 5, 0), np.percentile(op, 95, 0); hlo, hhi = np.percentile(oh, [5, 95])
        for uu, vv in zip(u[sel], v[sel]): cv2.circle(rgb, (int(uu), int(vv)), 1, c, -1)
        for (x, z) in op[:, [0, 2]]: cv2.circle(top, (int(240 + x * 80), int(470 - z * 110)), 1, c, -1)
        for (z, h) in zip(op[:, 2], oh): cv2.circle(side, (int(10 + z * 115), int(460 - h * 240)), 1, c, -1)
        cx, cz = int(240 + center[0] * 80), int(470 - center[2] * 110)
        cv2.rectangle(top, (int(240 + lo[0] * 80), int(470 - hi[2] * 110)), (int(240 + hi[0] * 80), int(470 - lo[2] * 110)), c, 1)
        cv2.drawMarker(top, (cx, cz), (255, 255, 255), cv2.MARKER_CROSS, 10, 2)
        cv2.putText(top, f"{y['class_name']} x{center[0]:+.2f} z{center[2]:.2f}", (cx + 6, cz - 6), 0, .42, c, 1)
        cv2.rectangle(side, (int(10 + lo[2] * 115), int(460 - hhi * 240)), (int(10 + hi[2] * 115), int(460 - hlo * 240)), c, 1)
        lines.append(f"{y['class_name']}: 중심 x {center[0]:+.2f} y {center[1]:+.2f} z {center[2]:.2f}m, 폭 {hi[0] - lo[0]:.2f} × 깊이 {hi[2] - lo[2]:.2f}m, "
                     f"바닥 위 {hlo:.2f}~{hhi:.2f}m, 물체 점 {int(sel.sum())}개 ({e['status']})")
    cv2.drawMarker(top, (240, 470), (255, 255, 255), cv2.MARKER_TRIANGLE_UP, 14, 2)
    cv2.rectangle(rgb, (0, 0), (640, 24), (0, 0, 0), -1); cv2.putText(rgb, f"{sess} #{seq}  YOLO + object points", (6, 17), 0, .55, (255, 255, 255), 1)
    cv2.putText(top, "top view (gray = obstacle cloud)", (200, 18), 0, .42, (200, 200, 200), 1)
    cv2.putText(side, "side view: forward vs height", (240, 18), 0, .42, (200, 200, 200), 1)
    rows.append(np.hstack([rgb, top, side]))
    print(f"[{sess} #{seq}]"); [print("  " + l) for l in lines]
cv2.imwrite(out, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 85])
