"""YOLO 3D 객체 + 장애물 같이. 바닥 높이에서 찍은 프레임만, 현재 ros_ws vision.yaml 설정 + 기록의 장착값(높이·기울기)으로 다시 계산하고
노드의 발행 전 정리(YOLO 합치기 → 겹친 박스 합치기 → 짧은 변 12px 미만 제외)를 적용한 장애물만 점구름으로 그린다.
인자: 출력 접두어, 세션들. 3프레임 확인(추적)은 1초 1장 기록이라 재현 안 함."""
import colorsys, glob, json, os, sys, types, dataclasses
import cv2, numpy as np, yaml
from amr_vision import legacy_core as core, scene
from amr_vision.objects3d import floor_axes, yolo_objects_3d
from amr_vision.obstacles import ObstacleConfig, detect_obstacles, floor_plane_optical
Y = list(yaml.safe_load(open("/mnt/c/Users/RND-001/prj/amr_detection/ros_ws/src/amr_vision/config/vision.yaml")).values())[0]["ros__parameters"]
fields = ObstacleConfig.__dataclass_fields__
base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in fields}
args = types.SimpleNamespace(min_depth=0.3, max_depth=20.0, roi_fraction=0.4)
def color(i):
    r, g, b = colorsys.hsv_to_rgb((i * 0.137) % 1.0, 0.85, 1.0); return (int(b * 255), int(g * 255), int(r * 255))
EDGES = [(0, 1), (1, 3), (3, 2), (2, 0), (4, 5), (5, 7), (7, 6), (6, 4), (0, 4), (1, 5), (2, 6), (3, 7)]
def area(b): return max(0, b[2] - b[0]) * max(0, b[3] - b[1])
def inter(a, b): return area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])
prefix, sessions = sys.argv[1], sys.argv[2:]
frames = []
for s in sessions:
    folder = (glob.glob(os.path.expanduser(f"~/laptop_records/*{s}*")) + glob.glob(os.path.expanduser(f"~/amr_vision_records/*{s}*")))[0]
    for p in sorted(glob.glob(os.path.join(folder, "*_scene.json"))):
        r = json.load(open(p))
        if r["floor"]["source"] in ("ransac", "tracked") and 0.2 <= r["floor"]["camera_height_m"] <= 0.7:
            frames.append((s, folder, r))
print(f"바닥 높이 프레임 {len(frames)}장 (세션 {sessions})")
withy = [f for f in frames if f[2].get('yolo')]
print(f'YOLO 있는 프레임 {len(withy)}장')
pick = [frames[int(i)] for i in np.linspace(0, len(frames) - 1, 12)]
stat = dict(raw=[], pub=[])
rows = []
for s, folder, r in frames:
    pass
for idx, (s, folder, r) in enumerate(frames):
    oc = r["obstacle_config"]
    cfg = ObstacleConfig(**dict(base, camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"],
                                camera_roll_deg=oc["camera_roll_deg"])).validate()
    depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
    k = r["camera_k"]; H, W = depth.shape
    res = detect_obstacles(depth, k, cfg, seed=r["frame_sequence"], debug=True, prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
    items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y["track_id"],
                  depth=core.estimate_depth(depth, y["box_xyxy"], args)) for y in (r.get("yolo") or [])]
    yolo, obs = scene.merge(items, res["clusters"], k, Y["merge_min_overlap"])
    obs = scene.merge_nested(obs, Y["nested_merge_min_overlap"], Y["nested_merge_depth_margin_m"],
                             Y["nested_merge_max_container_area_ratio"] * W * H, Y["nested_merge_max_container_span_m"])
    obs = [o for o in obs if min(o["box_xyxy"][2] - o["box_xyxy"][0], o["box_xyxy"][3] - o["box_xyxy"][1]) >= Y["detections_min_box_px"]]
    stat["raw"].append(len(res["clusters"])); stat["pub"].append(len(obs))
    if (s, folder, r) not in pick: continue
    d = res["debug"]; P, U, V, A, C, Wl = d["points"], d["u"], d["v"], d["above"], d["cluster"], d["wall"]
    up, _ = floor_plane_optical(res["floor"], cfg); axes = floor_axes(up)
    rgb = cv2.imread(os.path.join(folder, r["rgb_file"]))
    top = np.full((480, 480, 3), 25, np.uint8); side = np.full((480, 480, 3), 25, np.uint8)
    T = lambda x, z: (int(240 + x * 80), int(470 - z * 110)); S = lambda z, h: (int(10 + z * 115), int(460 - h * 380))
    for m in range(1, 5):
        cv2.line(top, (0, 470 - m * 110), (480, 470 - m * 110), (55, 55, 55), 1); cv2.putText(top, f"{m}m", (4, 467 - m * 110), 0, .4, (140, 140, 140), 1)
    for hm in (0.5, 1.0):
        y = 460 - int(hm * 380); cv2.line(side, (0, y), (480, y), (55, 55, 55), 1); cv2.putText(side, f"{hm}m", (4, y - 3), 0, .4, (140, 140, 140), 1)
    cv2.line(side, (0, 460), (480, 460), (0, 150, 0), 2)
    for i in np.nonzero(Wl >= 0)[0][::2]:
        cv2.circle(rgb, (int(U[i]), int(V[i])), 1, (255, 150, 0), -1); cv2.circle(top, T(P[i, 0], P[i, 2]), 1, (255, 150, 0), -1); cv2.circle(side, S(P[i, 2], A[i]), 1, (255, 150, 0), -1)
    for n, o in enumerate(obs):
        members = [ci for ci, cl in enumerate(res["clusters"]) if area(cl["box_xyxy"]) > 0 and inter(cl["box_xyxy"], o["box_xyxy"]) / area(cl["box_xyxy"]) >= 0.8
                   and cl["forward_range_m"][1] >= o["forward_range_m"][0] - .3 and cl["forward_range_m"][0] <= o["forward_range_m"][1] + .3]
        sel = np.isin(C, members)
        if not sel.any(): continue
        c = color(n)
        for i in np.nonzero(sel)[0]:
            cv2.circle(rgb, (int(U[i]), int(V[i])), 1, c, -1); cv2.circle(top, T(P[i, 0], P[i, 2]), 1, c, -1); cv2.circle(side, S(P[i, 2], A[i]), 1, c, -1)
        co = P[sel].astype(float) @ axes.T; lo, hi = np.percentile(co, 2, 0), np.percentile(co, 98, 0)
        ctr, half = axes.T @ ((lo + hi) / 2), (hi - lo) / 2
        corners = np.array([ctr + axes.T @ (half * np.array([a, b, cc])) for a in (-1, 1) for b in (-1, 1) for cc in (-1, 1)])
        if (corners[:, 2] > 0.2).all():
            uv = [(int(p[0] * k[0] / p[2] + k[2]), int(p[1] * k[4] / p[2] + k[5])) for p in corners]
            for a, b in EDGES: cv2.line(rgb, uv[a], uv[b], c, 2)
        cv2.polylines(top, [np.array([T(p[0], p[2]) for p in [corners[j] for j in (0, 2, 6, 4)]], np.int32)], True, c, 2)
        nz = o["position"]; cv2.circle(top, T(nz[0], nz[2]), 4, (255, 255, 255), -1)
    # YOLO 3D 객체(흰색): 물체 점 흰색, 3D 상자 흰 굵은 선, 대표 위치 흰 별
    ids = scene.detection_ids(yolo + obs)[:len(yolo)]
    objs = yolo_objects_3d(d, items, up, cfg.min_height_m)
    for e, ident, o in zip(yolo, ids, objs):
        x1, y1, x2, y2 = (int(t) for t in e["box_xyxy"]); cv2.rectangle(rgb, (x1, y1), (x2, y2), (255, 255, 255), 1)
        if o is None:
            cv2.putText(rgb, f"{ident} {e['class_id']} no depth", (x1 + 3, y1 + 15), 0, .5, (255, 255, 255), 1); continue
        if o["method"] != "points":
            p = e["position"]; cv2.drawMarker(top, T(p[0], p[2]), (255, 255, 255), cv2.MARKER_TILTED_CROSS, 12, 2)
            cv2.putText(rgb, f"{ident} {e['class_id']} z{p[2]:.2f} (ray)", (x1 + 3, y1 + 15), 0, .5, (255, 255, 255), 2); continue
        z = o["position"][2]; band = max(0.3, 0.1 * z)
        sel = (P[:, 2] > 0) & (A > cfg.min_height_m) & (U >= x1) & (U < x2) & (V >= y1) & (V < y2) & (np.abs(P[:, 2] - z) <= band)
        for i in np.nonzero(sel)[0][::2]:
            cv2.circle(rgb, (int(U[i]), int(V[i])), 1, (235, 235, 235), -1); cv2.circle(top, T(P[i, 0], P[i, 2]), 1, (235, 235, 235), -1)
            cv2.circle(side, S(P[i, 2], A[i]), 1, (235, 235, 235), -1)
        Ax, ctr, half = np.array(o["axes"]), np.array(o["center"]), np.array(o["size"]) / 2
        cs = np.array([ctr + Ax.T @ (half * np.array([a, b, cc])) for a in (-1, 1) for b in (-1, 1) for cc in (-1, 1)])
        if (cs[:, 2] > 0.2).all():
            uv = [(int(p[0] * k[0] / p[2] + k[2]), int(p[1] * k[4] / p[2] + k[5])) for p in cs]
            for a, b in EDGES: cv2.line(rgb, uv[a], uv[b], (255, 255, 255), 3)
        cv2.polylines(top, [np.array([T(p[0], p[2]) for p in [cs[j] for j in (0, 2, 6, 4)]], np.int32)], True, (255, 255, 255), 2)
        pos = o["position"]; cv2.drawMarker(top, T(pos[0], pos[2]), (255, 255, 255), cv2.MARKER_STAR, 14, 2)
        cv2.putText(top, f"{ident} {e['class_id']}", T(pos[0] + .1, pos[2] + .1), 0, .45, (255, 255, 255), 1)
        hr = o["height_range_m"]; zs = cs[:, 2]
        cv2.rectangle(side, S(zs.min(), hr[1]), S(zs.max(), hr[0]), (255, 255, 255), 2)
        cv2.putText(rgb, f"{ident} {e['class_id']} x{pos[0]:+.2f} z{pos[2]:.2f} {o['size'][1]:.2f}x{o['size'][2]:.2f}m", (x1 + 3, max(14, y1 - 5)), 0, .5, (255, 255, 255), 2)
    cv2.drawMarker(top, (240, 470), (255, 255, 255), cv2.MARKER_TRIANGLE_UP, 14, 2)
    cv2.rectangle(rgb, (0, 0), (640, 24), (0, 0, 0), -1)
    cv2.putText(rgb, f"{s} #{r['frame_sequence']} cam {res['floor']['camera_height_m']:.2f}m | obstacles {len(obs)} (color) + YOLO {len(yolo)} (white)", (6, 17), 0, .5, (255, 255, 255), 1)
    rows.append(np.hstack([rgb, top, side]))
for part in range(0, len(rows), 6):
    cv2.imwrite(f"{prefix}_{part // 6 + 1}.jpg", np.vstack(rows[part:part + 6]), [cv2.IMWRITE_JPEG_QUALITY, 82])
print(f"장애물 수(전체 {len(stat['raw'])}장): 날것 덩어리 중앙 {np.median(stat['raw']):.0f}(최대 {max(stat['raw'])}) → 정리 후 발행 중앙 {np.median(stat['pub']):.0f}(최대 {max(stat['pub'])})")
