"""/amr/vision/objects3d 결과 그림: 화면에 3D 상자 투영 + 라벨 | 위에서 본 그림 | 옆에서 본 그림(회색 = 장애물 점구름). 인자: 출력, 세션:seq ..."""
import glob, json, os, sys, types
import cv2, numpy as np
from amr_vision import legacy_core as core, scene
from amr_vision.objects3d import yolo_objects_3d
from amr_vision.obstacles import ObstacleConfig, detect_obstacles, floor_plane_optical, obstacle_cloud
names = {"camera_height_m", "camera_pitch_deg", "camera_roll_deg"}
args = types.SimpleNamespace(min_depth=0.3, max_depth=20.0, roi_fraction=0.4)
COL = [(60, 230, 60), (255, 120, 255), (0, 220, 255), (255, 255, 0), (80, 160, 255)]
out, rows = sys.argv[1], []
EDGES = [(0, 1), (1, 3), (3, 2), (2, 0), (4, 5), (5, 7), (7, 6), (6, 4), (0, 4), (1, 5), (2, 6), (3, 7)]
for spec in sys.argv[2:]:
    sess, seq = spec.split(":")
    folder = glob.glob(os.path.expanduser(f"~/laptop_records/*{sess}*"))[0]
    r = next(json.load(open(p)) for p in glob.glob(os.path.join(folder, "*_scene.json")) if json.load(open(p))["frame_sequence"] == int(seq))
    cfg = ObstacleConfig(**{k if k in names else k[len("obstacle_"):]: v for k, v in r["obstacle_config"].items()}).validate()
    depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
    k = r["camera_k"]; kw = dict(seed=r["frame_sequence"], prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
    items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y["track_id"],
                  depth=core.estimate_depth(depth, y["box_xyxy"], args)) for y in r["yolo"]]
    obs = detect_obstacles(depth, k, cfg, debug=True, **kw)
    yolo, rest = scene.merge(items, obs["clusters"], k, 0.5)
    ids = scene.detection_ids(yolo + rest)[:len(yolo)]
    up, d = floor_plane_optical(obs["floor"], cfg)
    objs = yolo_objects_3d(obs["debug"], items, up, cfg.min_height_m)
    cloud = obstacle_cloud(depth, k, cfg, 0.05, 4.0, **kw)
    rgb = cv2.imread(os.path.join(folder, r["rgb_file"]))
    top = np.full((480, 480, 3), 25, np.uint8); side = np.full((480, 480, 3), 25, np.uint8)
    T = lambda x, z: (int(240 + x * 80), int(470 - z * 110))
    S = lambda z, h: (int(10 + z * 115), int(460 - h * 240))
    for m in range(1, 5):
        cv2.line(top, (0, 470 - m * 110), (480, 470 - m * 110), (55, 55, 55), 1); cv2.putText(top, f"{m}m", (4, 467 - m * 110), 0, .4, (140, 140, 140), 1)
    for hm in (0.5, 1.0, 1.5):
        y = 460 - int(hm * 240); cv2.line(side, (0, y), (480, y), (55, 55, 55), 1); cv2.putText(side, f"{hm}m", (4, y - 3), 0, .4, (140, 140, 140), 1)
    cv2.line(side, (0, 460), (480, 460), (0, 150, 0), 2)
    for (x, z) in cloud["points"][:, [0, 2]]: cv2.circle(top, T(x, z), 1, (100, 100, 100), -1)
    for z, h in zip(cloud["points"][:, 2], cloud["heights"]): cv2.circle(side, S(z, h), 1, (100, 100, 100), -1)
    height = lambda p: float(np.dot(up, p) + d)
    text = []
    for i, (e, ident, o) in enumerate(zip(yolo, ids, objs)):
        c = COL[i % len(COL)]
        x1, y1, x2, y2 = (int(v) for v in e["box_xyxy"])
        cv2.rectangle(rgb, (x1, y1), (x2, y2), c, 1)
        if o is None:
            cv2.putText(rgb, f"{ident} {e['class_id']}: no depth", (x1 + 3, y1 + 16), 0, .5, c, 1); continue
        if o["method"] == "ray":
            p = e["position"]
            cv2.putText(rgb, f"{ident} {e['class_id']} ray z{p[2]:.2f}", (x1 + 3, y1 + 16), 0, .5, c, 2)
            cv2.drawMarker(top, T(p[0], p[2]), c, cv2.MARKER_TILTED_CROSS, 12, 2); continue
        A, ctr, half = np.array(o["axes"]), np.array(o["center"]), np.array(o["size"]) / 2
        corners = np.array([ctr + A.T @ (half * np.array(sg)) for sg in [(a, b, cc) for a in (-1, 1) for b in (-1, 1) for cc in (-1, 1)]])
        uv = [(int(p[0] * k[0] / p[2] + k[2]), int(p[1] * k[4] / p[2] + k[5])) for p in corners]
        for a, b in EDGES: cv2.line(rgb, uv[a], uv[b], c, 2)
        pos = o["position"]
        cv2.putText(rgb, f"{ident} {e['class_id']} x{pos[0]:+.2f} z{pos[2]:.2f}", (x1 + 3, max(14, y1 - 4)), 0, .5, c, 2)
        foot = [corners[j] for j in (0, 2, 6, 4)]  # 아래 네 꼭짓점(z축 -)
        cv2.polylines(top, [np.array([T(p[0], p[2]) for p in foot], np.int32)], True, c, 2)
        cv2.circle(top, T(pos[0], pos[2]), 4, (255, 255, 255), -1); cv2.putText(top, ident, T(pos[0] + .08, pos[2] + .08), 0, .45, c, 1)
        hr = o["height_range_m"]; zs = [p[2] for p in corners]
        cv2.rectangle(side, S(min(zs), hr[1]), S(max(zs), hr[0]), c, 2); cv2.putText(side, ident, S(max(zs) + .03, hr[1]), 0, .45, c, 1)
        text.append(f"{ident} {e['class_id']} {e['score']:.2f}: x{pos[0]:+.2f} z{pos[2]:.2f}  {o['size'][0]:.2f}x{o['size'][1]:.2f}x{o['size'][2]:.2f}m  h {hr[0]:.2f}-{hr[1]:.2f}")
    cv2.rectangle(rgb, (0, 456), (640, 480), (0, 0, 0), -1)
    cv2.putText(rgb, f"{sess} #{seq} | " + (" / ".join(text)[:90] if text else ""), (4, 473), 0, .42, (255, 255, 255), 1)
    cv2.drawMarker(top, (240, 470), (255, 255, 255), cv2.MARKER_TRIANGLE_UP, 14, 2)
    cv2.putText(top, "top view (box footprint, dot = position)", (130, 18), 0, .42, (200, 200, 200), 1)
    cv2.putText(side, "side view (forward vs height above floor)", (130, 18), 0, .42, (200, 200, 200), 1)
    rows.append(np.hstack([rgb, top, side]))
    print(f"[{sess} #{seq}]", *text, sep="\n  ")
cv2.imwrite(out, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 85])
