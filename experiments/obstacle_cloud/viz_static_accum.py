"""viz_latest 방식(사진 3D 상자 + 위에서 본 점 + 옆에서 본 높이)에 누적 점을 회색으로 깔기. 고정 카메라 기록용.
누적: 점구름(5cm 칸) 점을 칸별로 보관, 2D 칸 점수(점 +2, 보이는 빈 곳 -1, 최대 6)가 0이 되면 그 칸 점 삭제(Nav2 mark+clear와 같은 원리).
회색 = 지금까지 누적되어 남아 있는 점, 색 = 이번 프레임 깊이 장애물(노드 발행분), 흰색 = YOLO 3D 물체.
인자: 출력 접두어, 세션, 그릴 seq들(가장 가까운 seq)"""
import colorsys, glob, json, math, os, sys, types
import cv2, numpy as np, yaml
from amr_vision import legacy_core as core, scene
from amr_vision.objects3d import floor_axes, yolo_objects_3d
from amr_vision.obstacles import ObstacleConfig, obstacle_cloud, detect_obstacles, floor_plane_optical

Y = list(yaml.safe_load(open("/mnt/c/Users/RND-001/prj/amr_detection/ros_ws/src/amr_vision/config/vision.yaml")).values())[0]["ros__parameters"]
fields = ObstacleConfig.__dataclass_fields__
base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in fields}
args = types.SimpleNamespace(min_depth=0.3, max_depth=20.0, roi_fraction=0.4)
EDGES = [(0, 1), (1, 3), (3, 2), (2, 0), (4, 5), (5, 7), (7, 6), (6, 4), (0, 4), (1, 5), (2, 6), (3, 7)]


def color(i):
    r, g, b = colorsys.hsv_to_rgb((i * 0.137) % 1.0, 0.85, 1.0)
    return (int(b * 255), int(g * 255), int(r * 255))


def area(b): return max(0, b[2] - b[0]) * max(0, b[3] - b[1])
def inter(a, b): return area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])


prefix, sess, show = sys.argv[1], sys.argv[2], [int(s) for s in sys.argv[3:]]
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

# 누적 격자(2D 점수) + 칸별 점 보관
CELL, X0, X1, Z1 = 0.05, -3.0, 3.0, 4.5
NX, NZ = int((X1 - X0) / CELL), int(Z1 / CELL)
GX, GZ = np.meshgrid((np.arange(NX) + 0.5) * CELL + X0, (np.arange(NZ) + 0.5) * CELL)
R, ANG = np.hypot(GX, GZ), np.degrees(np.arctan2(GX, GZ))
score = np.zeros((NZ, NX))
store = {}  # (iz, ix) -> (points (n,3), heights (n,))

T = lambda x, z: (int(240 + x * 80), int(470 - z * 110))
S = lambda z, h: (int(10 + z * 115), int(460 - h * 380))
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
    P, Hh = cl["points"], cl["heights"]
    ix = ((P[:, 0] - X0) / CELL).astype(int)
    iz = (P[:, 2] / CELL).astype(int)
    ok = (ix >= 0) & (ix < NX) & (iz >= 0) & (iz < NZ)
    single = np.zeros((NZ, NX), bool)
    single[iz[ok], ix[ok]] = True
    bins = np.arange(-hfov, hfov + 0.5, 0.5)
    near = np.full(len(bins), 4.0)
    if len(P):
        bi = np.clip(((np.degrees(np.arctan2(P[:, 0], P[:, 2])) + hfov) / 0.5).astype(int), 0, len(bins) - 1)
        np.minimum.at(near, bi, np.hypot(P[:, 0], P[:, 2]))
    cb = np.clip(((ANG + hfov) / 0.5).astype(int), 0, len(bins) - 1)
    free = (np.abs(ANG) <= hfov) & (R <= np.minimum(near[cb] - 0.10, 4.0)) & (R >= 0.3)
    score[free] = np.maximum(score[free] - 1, 0)
    score[single] = np.minimum(score[single] + 2, 6)
    # 칸별 점 갱신: 이번에 점이 들어온 칸은 새 점으로 교체, 점수 0이 된 칸은 삭제
    order = np.lexsort((ix[ok], iz[ok]))
    keys = np.stack([iz[ok][order], ix[ok][order]], 1)
    Pk, Hk = P[ok][order], Hh[ok][order]
    if len(keys):
        starts = np.r_[0, np.nonzero(np.any(np.diff(keys, axis=0) != 0, axis=1))[0] + 1, len(keys)]
        for a, b in zip(starts[:-1], starts[1:]):
            store[(int(keys[a, 0]), int(keys[a, 1]))] = (Pk[a:b], Hk[a:b])
    for key in [key for key in store if score[key] <= 0]:
        del store[key]
    if r["frame_sequence"] not in show:
        continue
    res = detect_obstacles(depth, k, cfg, seed=r["frame_sequence"], debug=True, prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
    items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y["track_id"],
                  depth=core.estimate_depth(depth, y["box_xyxy"], args)) for y in (r.get("yolo") or [])]
    yolo, obs = scene.merge(items, res["clusters"], k, Y["merge_min_overlap"])
    obs = scene.merge_nested(obs, Y["nested_merge_min_overlap"], Y["nested_merge_depth_margin_m"],
                             Y["nested_merge_max_container_area_ratio"] * W * H, Y["nested_merge_max_container_span_m"])
    obs = [o for o in obs if min(o["box_xyxy"][2] - o["box_xyxy"][0], o["box_xyxy"][3] - o["box_xyxy"][1]) >= Y["detections_min_box_px"]]
    d = res["debug"]
    DP, U, V, A, C, Wl = d["points"], d["u"], d["v"], d["above"], d["cluster"], d["wall"]
    up, _ = floor_plane_optical(res["floor"], cfg)
    axes = floor_axes(up)
    rgb = cv2.imread(os.path.join(folder, r["rgb_file"]))
    top = np.full((480, 480, 3), 25, np.uint8)
    side = np.full((480, 480, 3), 25, np.uint8)
    # 보이는 빈 공간(누적 점수 기준 확인된 곳) 옅게
    seen_cells = np.argwhere(free)
    for zc, xc in seen_cells[::3]:
        cv2.circle(top, T(GX[zc, xc], GZ[zc, xc]), 1, (45, 45, 45), -1)
    for m in range(1, 5):
        cv2.line(top, (0, 470 - m * 110), (480, 470 - m * 110), (55, 55, 55), 1)
        cv2.putText(top, f"{m}m", (4, 467 - m * 110), 0, .4, (140, 140, 140), 1)
    for hm in (0.5, 1.0):
        y = 460 - int(hm * 380)
        cv2.line(side, (0, y), (480, y), (55, 55, 55), 1)
        cv2.putText(side, f"{hm}m", (4, y - 3), 0, .4, (140, 140, 140), 1)
    cv2.line(side, (0, 460), (480, 460), (0, 150, 0), 2)
    # 누적 점(회색): 이번 프레임에 안 보이는 남은 점은 진한 회색, 이번에도 찍힌 칸은 밝은 회색
    for key, (pts, hs) in store.items():
        c = (150, 150, 150) if single[key] else (95, 95, 95)
        for p, h in zip(pts, hs):
            cv2.circle(top, T(p[0], p[2]), 1, c, -1)
            cv2.circle(side, S(p[2], h), 1, c, -1)
    for i in np.nonzero(Wl >= 0)[0][::2]:
        cv2.circle(rgb, (int(U[i]), int(V[i])), 1, (255, 150, 0), -1)
        cv2.circle(top, T(DP[i, 0], DP[i, 2]), 1, (255, 150, 0), -1)
        cv2.circle(side, S(DP[i, 2], A[i]), 1, (255, 150, 0), -1)
    for n, o in enumerate(obs):
        members = [ci for ci, cl_ in enumerate(res["clusters"])
                   if area(cl_["box_xyxy"]) > 0 and inter(cl_["box_xyxy"], o["box_xyxy"]) / area(cl_["box_xyxy"]) >= 0.8
                   and cl_["forward_range_m"][1] >= o["forward_range_m"][0] - .3 and cl_["forward_range_m"][0] <= o["forward_range_m"][1] + .3]
        sel = np.isin(C, members)
        if not sel.any():
            continue
        c = color(n)
        for i in np.nonzero(sel)[0]:
            cv2.circle(rgb, (int(U[i]), int(V[i])), 1, c, -1)
            cv2.circle(top, T(DP[i, 0], DP[i, 2]), 1, c, -1)
            cv2.circle(side, S(DP[i, 2], A[i]), 1, c, -1)
        co = DP[sel].astype(float) @ axes.T
        lo, hi = np.percentile(co, 2, 0), np.percentile(co, 98, 0)
        ctr, half = axes.T @ ((lo + hi) / 2), (hi - lo) / 2
        corners = np.array([ctr + axes.T @ (half * np.array([a, b, cc])) for a in (-1, 1) for b in (-1, 1) for cc in (-1, 1)])
        if (corners[:, 2] > 0.2).all():
            uv = [(int(p[0] * k[0] / p[2] + k[2]), int(p[1] * k[4] / p[2] + k[5])) for p in corners]
            for a, b in EDGES:
                cv2.line(rgb, uv[a], uv[b], c, 2)
        cv2.polylines(top, [np.array([T(p[0], p[2]) for p in [corners[j] for j in (0, 2, 6, 4)]], np.int32)], True, c, 2)
        nz = o["position"]
        cv2.circle(top, T(nz[0], nz[2]), 4, (255, 255, 255), -1)
    ids = scene.detection_ids(yolo + obs)[:len(yolo)]
    objs = yolo_objects_3d(d, items, up, cfg.min_height_m)
    for e, ident, o in zip(yolo, ids, objs):
        x1, y1, x2, y2 = (int(t) for t in e["box_xyxy"])
        cv2.rectangle(rgb, (x1, y1), (x2, y2), (255, 255, 255), 1)
        if o is None:
            continue
        if o["method"] != "points":
            p = e["position"]
            cv2.drawMarker(top, T(p[0], p[2]), (255, 255, 255), cv2.MARKER_TILTED_CROSS, 12, 2)
            cv2.putText(rgb, f"{ident} {e['class_id']} z{p[2]:.2f} (ray)", (x1 + 3, max(40, y1 + 15)), 0, .5, (255, 255, 255), 2)
            continue
        z = o["position"][2]
        band = max(0.3, 0.1 * z)
        sel = (DP[:, 2] > 0) & (A > cfg.min_height_m) & (U >= x1) & (U < x2) & (V >= y1) & (V < y2) & (np.abs(DP[:, 2] - z) <= band)
        for i in np.nonzero(sel)[0][::2]:
            cv2.circle(rgb, (int(U[i]), int(V[i])), 1, (235, 235, 235), -1)
            cv2.circle(top, T(DP[i, 0], DP[i, 2]), 1, (235, 235, 235), -1)
            cv2.circle(side, S(DP[i, 2], A[i]), 1, (235, 235, 235), -1)
        Ax, ctr, half = np.array(o["axes"]), np.array(o["center"]), np.array(o["size"]) / 2
        cs = np.array([ctr + Ax.T @ (half * np.array([a, b, cc])) for a in (-1, 1) for b in (-1, 1) for cc in (-1, 1)])
        if (cs[:, 2] > 0.2).all():
            uv = [(int(p[0] * k[0] / p[2] + k[2]), int(p[1] * k[4] / p[2] + k[5])) for p in cs]
            for a, b in EDGES:
                cv2.line(rgb, uv[a], uv[b], (255, 255, 255), 3)
        cv2.polylines(top, [np.array([T(p[0], p[2]) for p in [cs[j] for j in (0, 2, 6, 4)]], np.int32)], True, (255, 255, 255), 2)
        pos = o["position"]
        cv2.drawMarker(top, T(pos[0], pos[2]), (255, 255, 255), cv2.MARKER_STAR, 14, 2)
        cv2.putText(top, f"{ident} {e['class_id']} {pos[2]:.2f}m", T(pos[0] + .1, pos[2] + .1), 0, .45, (255, 255, 255), 1)
        hr = o["height_range_m"]
        zs = cs[:, 2]
        cv2.rectangle(side, S(zs.min(), hr[1]), S(zs.max(), hr[0]), (255, 255, 255), 2)
        cv2.putText(rgb, f"{ident} {e['class_id']} x{pos[0]:+.2f} z{pos[2]:.2f} {o['size'][1]:.2f}x{o['size'][2]:.2f}m",
                    (x1 + 3, max(40, y1 - 5)), 0, .5, (255, 255, 255), 2)
    cv2.drawMarker(top, (240, 470), (255, 255, 255), cv2.MARKER_TRIANGLE_UP, 14, 2)
    cv2.putText(top, "top view: gray = accumulated", (8, 18), 0, .45, (200, 200, 200), 1)
    cv2.putText(side, "side view (height above floor)", (8, 18), 0, .45, (200, 200, 200), 1)
    cv2.rectangle(rgb, (0, 0), (640, 24), (0, 0, 0), -1)
    cv2.putText(rgb, f"{sess} #{r['frame_sequence']} t={(r['stamp_ns'] - t0) / 1e9:.0f}s | obstacles {len(obs)} (color) + YOLO {len(yolo)} (white)",
                (6, 17), 0, .5, (255, 255, 255), 1)
    rows.append(np.hstack([rgb, top, side]))
    print(f"#{r['frame_sequence']} t={(r['stamp_ns'] - t0) / 1e9:.0f}s: 장애물 {len(obs)}, YOLO {len(yolo)}, 누적 칸 {len(store)}")
for part in range(0, len(rows), 6):
    cv2.imwrite(f"{prefix}_{part // 6 + 1}.jpg", np.vstack(rows[part:part + 6]), [cv2.IMWRITE_JPEG_QUALITY, 82])
