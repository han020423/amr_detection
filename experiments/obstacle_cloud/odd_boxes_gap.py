"""깊이 장애물 상자 중 '이상한' 것 찾기: 위에서 본 상자 바닥 면적 중 실제 점이 있는 5cm 칸 비율(채움률).
채움률이 낮으면 상자가 빈 공간을 많이 덮음. 원인 구분: 합친 덩어리 수(merge_nested), 덩어리 하나 안의 점 분포.
인자: 출력 접두어, 세션, 최대 프레임 수, 그릴 개수"""
import colorsys, glob, json, os, sys, types
import cv2, numpy as np, yaml
from amr_vision import legacy_core as core, scene
import time
from amr_vision.objects3d import footprint_near, obstacle_objects_3d
from amr_vision.obstacles import ObstacleConfig, detect_obstacles, floor_plane_optical

Y = list(yaml.safe_load(open("/mnt/c/Users/RND-001/prj/amr_detection/ros_ws/src/amr_vision/config/vision.yaml")).values())[0]["ros__parameters"]
fields = ObstacleConfig.__dataclass_fields__
base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in fields}
args = types.SimpleNamespace(min_depth=0.3, max_depth=20.0, roi_fraction=0.4)


def color(i):
    r, g, b = colorsys.hsv_to_rgb((i * 0.27) % 1.0, 0.85, 1.0)
    return (int(b * 255), int(g * 255), int(r * 255))


prefix, sess, limit, n_draw = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
folder = (glob.glob(os.path.expanduser(f"~/laptop_records/{sess}*")) + glob.glob(os.path.expanduser(f"~/amr_vision_records/{sess}*")))[0]
recs = []
for p in sorted(glob.glob(os.path.join(folder, "*_scene.json"))):
    try:
        r = json.load(open(p))
    except Exception:
        continue
    if r["floor"]["source"] in ("ransac", "tracked") and 0.2 <= r["floor"]["camera_height_m"] <= 0.7:
        recs.append(r)
recs = recs[::max(1, len(recs) // limit)][:limit]
rows, worst, TM = [], [], []
for r in recs:
    oc = r["obstacle_config"]
    cfg = ObstacleConfig(**dict(base, camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"],
                                camera_roll_deg=oc["camera_roll_deg"])).validate()
    depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
    k = r["camera_k"]
    H, W = depth.shape
    res = detect_obstacles(depth, k, cfg, seed=r["frame_sequence"], debug=True, prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
    items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y["track_id"],
                  depth=core.estimate_depth(depth, y["box_xyxy"], args)) for y in (r.get("yolo") or [])]
    yolo, obs = scene.merge(items, res["clusters"], k, Y["merge_min_overlap"])
    up, _ = floor_plane_optical(res["floor"], cfg)
    t = time.perf_counter()
    near = footprint_near(res["debug"], up, Y["nested_merge_max_gap_m"]) if Y["nested_merge_max_gap_m"] > 0 else None
    obs = scene.merge_nested(obs, Y["nested_merge_min_overlap"], Y["nested_merge_depth_margin_m"],
                             Y["nested_merge_max_container_area_ratio"] * W * H, Y["nested_merge_max_container_span_m"], near=near)
    TM.append((time.perf_counter() - t) * 1000)
    obs = [o for o in obs if min(o["box_xyxy"][2] - o["box_xyxy"][0], o["box_xyxy"][3] - o["box_xyxy"][1]) >= Y["detections_min_box_px"]]
    objs = obstacle_objects_3d(res["debug"], obs, up)
    d = res["debug"]
    for o, ob in zip(obs, objs):
        if ob["method"] != "points":
            continue
        sel = np.isin(d["cluster"], o["cluster_indices"])
        Ax = np.array(ob["axes"])
        loc = (d["points"][sel] - np.array(ob["center"])) @ Ax.T
        size = np.array(ob["size"])
        nx, ny = max(1, int(np.ceil(size[0] / 0.05))), max(1, int(np.ceil(size[1] / 0.05)))
        ix = np.clip(((loc[:, 0] + size[0] / 2) / 0.05).astype(int), 0, nx - 1)
        iy = np.clip(((loc[:, 1] + size[1] / 2) / 0.05).astype(int), 0, ny - 1)
        fill = len(set(zip(ix.tolist(), iy.tolist()))) / (nx * ny)
        area = size[0] * size[1]
        rows.append(dict(fill=fill, area=area, merged=len(o["cluster_indices"]), dist=o["nearest_m"]))
        if area >= 0.15:
            worst.append((fill, area, r, o, ob, cfg))
rows_f = np.array([x["fill"] for x in rows]); areas = np.array([x["area"] for x in rows]); merged = np.array([x["merged"] for x in rows])
dist = np.array([x["dist"] for x in rows])
print(f"{sess}: {len(recs)}프레임, 장애물 상자 {len(rows)}개, 합치기(거리 조건 포함) 중앙 {np.median(TM):.2f}ms 90% {np.percentile(TM, 90):.2f}ms 최대 {max(TM):.2f}ms")
big = areas >= 0.15
print(f"  바닥 면적 0.15m² 이상 {big.sum()}개: 채움률 중앙 {np.median(rows_f[big]):.2f}, 30% 미만 {np.sum(rows_f[big] < 0.3)}개")
for name, m in (("덩어리 1개", big & (merged == 1)), ("여러 덩어리 합침", big & (merged > 1))):
    if m.any():
        print(f"  {name}: {m.sum()}개, 채움률 중앙 {np.median(rows_f[m]):.2f}, 30% 미만 {np.sum(rows_f[m] < 0.3)}개({np.mean(rows_f[m] < 0.3):.0%})")
for name, m in (("3m 미만", big & (dist < 3)), ("3m 이상", big & (dist >= 3))):
    if m.any():
        print(f"  {name}: {m.sum()}개, 30% 미만 {np.mean(rows_f[m] < 0.3):.0%}")
# 채움률 낮은 상자 그리기: 사진(덩어리별 색) | 위에서 본 덩어리별 점 + 상자
worst.sort(key=lambda w: w[0])
picked, seen = [], set()
for w in worst:
    if w[2]["frame_sequence"] in seen:
        continue
    seen.add(w[2]["frame_sequence"]); picked.append(w)
    if len(picked) >= n_draw:
        break
img_rows = []
T = lambda x, z: (int(240 + x * 80), int(470 - z * 110))
for fill, area, r, o, ob, cfg in picked:
    depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
    k = r["camera_k"]
    res = detect_obstacles(depth, k, cfg, seed=r["frame_sequence"], debug=True, prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
    d = res["debug"]
    rgb = cv2.imread(os.path.join(folder, r["rgb_file"]))
    top = np.full((480, 480, 3), 25, np.uint8)
    for m in range(1, 5):
        cv2.line(top, (0, 470 - m * 110), (480, 470 - m * 110), (55, 55, 55), 1)
        cv2.putText(top, f"{m}m", (4, 467 - m * 110), 0, .4, (140, 140, 140), 1)
    other = np.nonzero((d["above"] > cfg.min_height_m) & (d["above"] <= cfg.max_height_m) & (d["points"][:, 2] > 0) & (d["points"][:, 2] < 4.4))[0][::4]
    for i in other:
        cv2.circle(top, T(d["points"][i, 0], d["points"][i, 2]), 1, (80, 80, 80), -1)
    for j, ci in enumerate(o["cluster_indices"]):
        c = color(j)
        idx = np.nonzero(d["cluster"] == ci)[0]
        for i in idx[::2]:
            cv2.circle(rgb, (int(d["u"][i]), int(d["v"][i])), 1, c, -1)
            cv2.circle(top, T(d["points"][i, 0], d["points"][i, 2]), 1, c, -1)
        cl = res["clusters"][ci]
        x1, y1, x2, y2 = (int(v) for v in cl["box_xyxy"])
        cv2.rectangle(rgb, (x1, y1), (x2, y2), c, 1)
    Ax, ctr, half = np.array(ob["axes"]), np.array(ob["center"]), np.array(ob["size"]) / 2
    cs = [ctr + Ax.T @ (half * np.array([a, b, 0])) for a, b in ((-1, -1), (-1, 1), (1, 1), (1, -1))]
    cv2.polylines(top, [np.array([T(p[0], p[2]) for p in cs], np.int32)], True, (255, 255, 255), 2)
    x1, y1, x2, y2 = (int(v) for v in o["box_xyxy"])
    cv2.rectangle(rgb, (x1, y1), (x2, y2), (255, 255, 255), 2)
    cv2.drawMarker(top, (240, 470), (255, 255, 255), cv2.MARKER_TRIANGLE_UP, 14, 2)
    cv2.rectangle(rgb, (0, 0), (640, 24), (0, 0, 0), -1)
    cv2.putText(rgb, f"#{r['frame_sequence']} fill {fill:.0%} area {area:.2f}m2 clusters {len(o['cluster_indices'])} near {o['nearest_m']:.2f}m",
                (6, 17), 0, .5, (255, 255, 255), 1)
    cv2.putText(top, "white = published box, color = its clusters, gray = other points", (6, 18), 0, .4, (200, 200, 200), 1)
    img_rows.append(np.hstack([rgb, top]))
    print(f"  그림: #{r['frame_sequence']} 채움 {fill:.0%} 면적 {area:.2f}m² 덩어리 {len(o['cluster_indices'])}개 가까운 {o['nearest_m']:.2f}m 크기 {np.round(ob['size'], 2).tolist()}")
for part in range(0, len(img_rows), 6):
    cv2.imwrite(f"{prefix}_{part // 6 + 1}.jpg", np.vstack(img_rows[part:part + 6]), [cv2.IMWRITE_JPEG_QUALITY, 82])
