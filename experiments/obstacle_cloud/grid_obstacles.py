"""점구름 격자 지도 위에 깊이 장애물(노드가 /amr/vision/detections로 발행하는 장애물) 표시.
지도: 점구름(바닥 제거) 5cm 칸 누적(점 +2, 보이는 빈 곳 -1, 2 이상 막힘). 노랑 = 막힘, 하늘색 = 벽 점.
그 위에 이번 프레임 깊이 장애물(정리 후 발행분)의 점을 장애물마다 다른 색, 바닥 상자 사각형, 번호·거리.
YOLO와 합쳐진 덩어리는 흰색(종류 이름).
인자: 출력, 세션, 그릴 seq들(가장 가까운 seq)"""
import colorsys, glob, json, math, os, sys, types
import cv2, numpy as np, yaml
from amr_vision import legacy_core as core, scene
from amr_vision.objects3d import floor_axes, yolo_objects_3d
from amr_vision.obstacles import ObstacleConfig, obstacle_cloud, detect_obstacles, floor_plane_optical

Y = list(yaml.safe_load(open("/mnt/c/Users/RND-001/prj/amr_detection/ros_ws/src/amr_vision/config/vision.yaml")).values())[0]["ros__parameters"]
fields = ObstacleConfig.__dataclass_fields__
base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in fields}
args = types.SimpleNamespace(min_depth=0.3, max_depth=20.0, roi_fraction=0.4)


def color(i):
    r, g, b = colorsys.hsv_to_rgb((0.95 + i * 0.137) % 1.0, 0.8, 1.0)
    return (int(b * 255), int(g * 255), int(r * 255))


def area(b): return max(0, b[2] - b[0]) * max(0, b[3] - b[1])
def inter(a, b): return area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])


out, sess, show = sys.argv[1], sys.argv[2], [int(s) for s in sys.argv[3:]]
CELL, X0, X1, Z1, SC = 0.05, -2.5, 2.5, 4.2, 4
NX, NZ = int((X1 - X0) / CELL), int(Z1 / CELL)
gx = (np.arange(NX) + 0.5) * CELL + X0
gz = (np.arange(NZ) + 0.5) * CELL
GX, GZ = np.meshgrid(gx, gz)
R, ANG = np.hypot(GX, GZ), np.degrees(np.arctan2(GX, GZ))
score = np.zeros((NZ, NX))
seen = np.zeros((NZ, NX), bool)
folder = glob.glob(os.path.expanduser(f"~/amr_vision_records/{sess}*"))[0]
recs = []
for p in glob.glob(os.path.join(folder, "*_scene.json")):
    try:
        recs.append(json.load(open(p)))
    except Exception:
        pass
recs.sort(key=lambda r: r["stamp_ns"])
t0 = recs[0]["stamp_ns"]
seqs = [r["frame_sequence"] for r in recs]
show = {min(seqs, key=lambda q: abs(q - s)) for s in show}


def cells(P):
    ix = ((P[:, 0] - X0) / CELL).astype(int)
    iz = (P[:, 2] / CELL).astype(int)
    m = (ix >= 0) & (ix < NX) & (iz >= 0) & (iz < NZ)
    return iz[m], ix[m]


def gpt(x, z): return int((x - X0) / CELL * SC), int((NZ - z / CELL) * SC)


rows = []
for r in recs:
    oc = r["obstacle_config"]
    cfg = ObstacleConfig(**dict(base, camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"],
                                camera_roll_deg=oc["camera_roll_deg"])).validate()
    depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
    k = r["camera_k"]
    H, W = depth.shape
    hfov = math.degrees(math.atan(W / 2 / k[0]))
    cl = obstacle_cloud(depth, k, cfg, 0.05, 4.0, seed=r["frame_sequence"], prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
    P = cl["points"]
    single = np.zeros((NZ, NX), bool)
    single[cells(P)] = True
    wallc = np.zeros((NZ, NX), bool)
    wallc[cells(P[cl["labels"] == 1])] = True
    bins = np.arange(-hfov, hfov + 0.5, 0.5)
    near = np.full(len(bins), 4.0)
    if len(P):
        bi = np.clip(((np.degrees(np.arctan2(P[:, 0], P[:, 2])) + hfov) / 0.5).astype(int), 0, len(bins) - 1)
        np.minimum.at(near, bi, np.hypot(P[:, 0], P[:, 2]))
    cb = np.clip(((ANG + hfov) / 0.5).astype(int), 0, len(bins) - 1)
    free = (np.abs(ANG) <= hfov) & (R <= np.minimum(near[cb] - 0.10, 4.0)) & (R >= 0.3)
    score[free] = np.maximum(score[free] - 1, 0)
    score[single] = np.minimum(score[single] + 2, 6)
    seen |= free | single
    if r["frame_sequence"] not in show:
        continue
    # 노드와 같은 장애물 정리: YOLO 합치기 → 겹친 박스 합치기 → 짧은 변 12px 미만 제외
    res = detect_obstacles(depth, k, cfg, seed=r["frame_sequence"], debug=True, prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
    items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y["track_id"],
                  depth=core.estimate_depth(depth, y["box_xyxy"], args)) for y in (r.get("yolo") or [])]
    yolo, obs = scene.merge(items, res["clusters"], k, Y["merge_min_overlap"])
    obs = scene.merge_nested(obs, Y["nested_merge_min_overlap"], Y["nested_merge_depth_margin_m"],
                             Y["nested_merge_max_container_area_ratio"] * W * H, Y["nested_merge_max_container_span_m"])
    obs = [o for o in obs if min(o["box_xyxy"][2] - o["box_xyxy"][0], o["box_xyxy"][3] - o["box_xyxy"][1]) >= Y["detections_min_box_px"]]
    d = res["debug"]
    DP, U, V, A, C = d["points"], d["u"], d["v"], d["above"], d["cluster"]
    up, _ = floor_plane_optical(res["floor"], cfg)
    axes = floor_axes(up)
    marks = []  # (점 선택, 색, 글자, 2D 박스)
    for n, o in enumerate(obs):
        members = [ci for ci, c in enumerate(res["clusters"])
                   if area(c["box_xyxy"]) > 0 and inter(c["box_xyxy"], o["box_xyxy"]) / area(c["box_xyxy"]) >= 0.8
                   and c["forward_range_m"][1] >= o["forward_range_m"][0] - .3 and c["forward_range_m"][0] <= o["forward_range_m"][1] + .3]
        sel = np.isin(C, members)
        if sel.any():
            marks.append((sel, color(n), f"obs{n + 1} {o['position'][2]:.2f}m", o["box_xyxy"]))
    for it, o in zip(items, yolo_objects_3d(d, items, up, cfg.min_height_m)):
        if o is None or o["method"] != "points":
            continue
        z = it["depth"]["z_m"]
        x1, y1, x2, y2 = it["box_xyxy"]
        sel = (DP[:, 2] > 0) & (A > cfg.min_height_m) & (U >= x1) & (U < x2) & (V >= y1) & (V < y2) & (np.abs(DP[:, 2] - z) <= max(0.3, 0.1 * z))
        marks.append((sel, (255, 255, 255), f"{it['class_name']} {o['position'][2]:.2f}m", it["box_xyxy"]))

    def grid_img(accum):
        g = np.full((NZ, NX, 3), 18, np.uint8)
        g[seen] = (55, 55, 55)
        if accum:
            occ = score >= 2
            g[(score > 0) & ~occ] = (0, 90, 160)
            g[occ] = (0, 200, 255)
            g[wallc & occ] = (230, 170, 60)
        else:
            g[single] = (0, 200, 255)
            g[wallc] = (230, 170, 60)
        for sel, c, _, _ in marks:
            g[cells(DP[sel])] = c
        im = cv2.resize(np.flipud(g), (NX * SC, NZ * SC), interpolation=cv2.INTER_NEAREST)
        for sel, c, text, _ in marks:
            co = DP[sel].astype(float) @ axes.T
            lo, hi = np.percentile(co, 2, 0), np.percentile(co, 98, 0)
            ctr, half = axes.T @ ((lo + hi) / 2), (hi - lo) / 2
            cs = [ctr + axes.T @ (half * np.array([a, b, 0])) for a, b in ((-1, -1), (-1, 1), (1, 1), (1, -1))]
            poly = np.array([gpt(p[0], p[2]) for p in cs], np.int32)
            cv2.polylines(im, [poly], True, c, 2)
            org = (int(poly[:, 0].max()) + 5, int(poly[:, 1].mean()) + 4)
            cv2.putText(im, text, org, 0, .45, (0, 0, 0), 3)
            cv2.putText(im, text, org, 0, .45, c, 1)
        for m in range(1, 5):
            y = int((NZ - m / CELL) * SC)
            cv2.line(im, (0, y), (im.shape[1], y), (90, 90, 90), 1)
            cv2.putText(im, f"{m}m", (3, y - 3), 0, .4, (160, 160, 160), 1)
        cv2.drawMarker(im, gpt(0, 0.03), (255, 255, 255), cv2.MARKER_TRIANGLE_UP, 14, 2)
        title = "accumulated cloud grid + this frame's obstacles" if accum else "this frame cloud grid + obstacles"
        head = np.zeros((26, im.shape[1], 3), np.uint8)
        cv2.putText(head, title, (8, 18), 0, .5, (230, 230, 230), 1)
        return np.vstack([head, im])

    imgs = [grid_img(False), grid_img(True)]
    rgb = cv2.imread(os.path.join(folder, r["rgb_file"]))
    for sel, c, text, box in marks:
        for i in np.nonzero(sel)[0][::3]:
            cv2.circle(rgb, (int(U[i]), int(V[i])), 1, c, -1)
        x1, y1, x2, y2 = (int(t) for t in box)
        cv2.rectangle(rgb, (x1, y1), (x2, y2), c, 2)
        cv2.putText(rgb, text, (x1 + 3, max(40, y1 - 4)), 0, .5, (0, 0, 0), 3)
        cv2.putText(rgb, text, (x1 + 3, max(40, y1 - 4)), 0, .5, c, 1)
    cv2.rectangle(rgb, (0, 0), (640, 24), (0, 0, 0), -1)
    cv2.putText(rgb, f"{sess} #{r['frame_sequence']} t={(r['stamp_ns'] - t0) / 1e9:.0f}s  depth obstacles {len(obs)}, YOLO {len(yolo)}",
                (6, 17), 0, .5, (255, 255, 255), 1)
    rgb = cv2.resize(rgb, (int(640 * imgs[0].shape[0] / 480), imgs[0].shape[0]))
    rows.append(np.hstack([rgb] + imgs))
    print(f"#{r['frame_sequence']}: {[m[2] for m in marks]}")
cv2.imwrite(out, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 85])
