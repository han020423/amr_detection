"""(검출 물체 색 표시판) 고정 카메라 기록으로 장애물 격자 지도 누적(Nav2 장애물 층 원리 단순화).
칸 5cm, 좌우 ±3m·앞 0~4.5m. 매 프레임: 점구름(현재 설정, 바닥 위 5cm~높이 상한) 칸 +2(최대 6),
카메라에서 보이는 빈 공간(각도별 가장 가까운 장애물보다 10cm 앞까지, 4m 이내) 칸 -1. 점수 2 이상 = 막힘.
인자: 출력, 세션, 그릴 seq들"""
import glob, json, math, os, sys, types
import cv2, numpy as np, yaml
from amr_vision import legacy_core as core
from amr_vision.objects3d import yolo_objects_3d
from amr_vision.obstacles import ObstacleConfig, obstacle_cloud, detect_obstacles, floor_plane_optical
Y = list(yaml.safe_load(open("/mnt/c/Users/RND-001/prj/amr_detection/ros_ws/src/amr_vision/config/vision.yaml")).values())[0]["ros__parameters"]
fields = ObstacleConfig.__dataclass_fields__
base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in fields}
args = types.SimpleNamespace(min_depth=0.3, max_depth=20.0, roi_fraction=0.4)
out, sess, show = sys.argv[1], sys.argv[2], [int(s) for s in sys.argv[3:]]
CELL, X0, X1, Z1 = 0.05, -3.0, 3.0, 4.5
NX, NZ = int((X1 - X0) / CELL), int(Z1 / CELL)
gx = (np.arange(NX) + 0.5) * CELL + X0; gz = (np.arange(NZ) + 0.5) * CELL
GX, GZ = np.meshgrid(gx, gz)                      # (NZ, NX)
R, ANG = np.hypot(GX, GZ), np.degrees(np.arctan2(GX, GZ))
score = np.zeros((NZ, NX)); seen = np.zeros((NZ, NX), bool)
folder = glob.glob(os.path.expanduser(f"~/amr_vision_records/{sess}*"))[0]
recs = []
for p in glob.glob(os.path.join(folder, "*_scene.json")):
    try: recs.append(json.load(open(p)))
    except Exception: pass
recs.sort(key=lambda r: r["stamp_ns"]); t0 = recs[0]["stamp_ns"]
seqs = [r["frame_sequence"] for r in recs]
show = {min(seqs, key=lambda q: abs(q - s)) for s in show}
def to_img(grid_rgb):
    return cv2.resize(np.flipud(grid_rgb), (NX * 4, NZ * 4), interpolation=cv2.INTER_NEAREST)
rows = []
for r in recs:
    oc = r["obstacle_config"]
    cfg = ObstacleConfig(**dict(base, camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"],
                                camera_roll_deg=oc["camera_roll_deg"])).validate()
    depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
    k = r["camera_k"]; hfov = math.degrees(math.atan(depth.shape[1] / 2 / k[0]))
    cl = obstacle_cloud(depth, k, cfg, 0.05, 4.0, seed=r["frame_sequence"], prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
    P = cl["points"]
    single = np.zeros((NZ, NX), bool)
    ix = ((P[:, 0] - X0) / CELL).astype(int); iz = (P[:, 2] / CELL).astype(int)
    ok = (ix >= 0) & (ix < NX) & (iz >= 0) & (iz < NZ); single[iz[ok], ix[ok]] = True
    # 빈 공간 지우기: 0.5° 각도 칸마다 가장 가까운 장애물 거리
    bins = np.arange(-hfov, hfov + 0.5, 0.5)
    near = np.full(len(bins), 4.0)
    if len(P):
        a = np.degrees(np.arctan2(P[:, 0], P[:, 2])); rr = np.hypot(P[:, 0], P[:, 2])
        bi = np.clip(((a + hfov) / 0.5).astype(int), 0, len(bins) - 1)
        np.minimum.at(near, bi, rr)
    cb = np.clip(((ANG + hfov) / 0.5).astype(int), 0, len(bins) - 1)
    visible_free = (np.abs(ANG) <= hfov) & (R <= np.minimum(near[cb] - 0.10, 4.0)) & (R >= 0.3)
    score[visible_free] = np.maximum(score[visible_free] - 1, 0)
    score[single] = np.minimum(score[single] + 2, 6)
    seen |= visible_free | single
    if r["frame_sequence"] not in show: continue
    # 그림: RGB | 이번 프레임만 | 누적 지도
    rgb = cv2.imread(os.path.join(folder, r["rgb_file"]))
    res = detect_obstacles(depth, k, cfg, seed=r["frame_sequence"], debug=True, prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
    up, _ = floor_plane_optical(res["floor"], cfg)
    items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y["track_id"],
                  depth=core.estimate_depth(depth, y["box_xyxy"], args)) for y in (r.get("yolo") or [])]
    objs = yolo_objects_3d(res["debug"], items, up, cfg.min_height_m)
    # 검출 물체 점(objects3d와 같은 선택) → 칸. 1 = 사람, 2 = 그 밖
    d = res["debug"]; pts, uu, vv, above = d["points"], d["u"], d["v"], d["above"]
    obj_cells = np.zeros((NZ, NX), np.uint8); polys = []
    for it, o in zip(items, objs):
        if o is None or o["method"] != "points": continue
        z = it["depth"]["z_m"]; x1, y1, x2, y2 = it["box_xyxy"]
        sel = (pts[:, 2] > 0) & (above > cfg.min_height_m) & (uu >= x1) & (uu < x2) & (vv >= y1) & (vv < y2) & (np.abs(pts[:, 2] - z) <= max(0.3, 0.1 * z))
        q = pts[sel]; jx = ((q[:, 0] - X0) / CELL).astype(int); jz = (q[:, 2] / CELL).astype(int)
        m = (jx >= 0) & (jx < NX) & (jz >= 0) & (jz < NZ)
        obj_cells[jz[m], jx[m]] = 1 if it["class_name"] == "person" else 2
        c, A, sz = np.array(o["center"]), np.array(o["axes"]), np.array(o["size"])
        corners = [c + a * A[0] * sz[0] / 2 + b * A[1] * sz[1] / 2 for a, b in ((-1, -1), (-1, 1), (1, 1), (1, -1))]
        polys.append((it["class_name"], np.hypot(o["position"][0], o["position"][2]),
                      np.array([[(p[0] - X0) / CELL * 4, (NZ - p[2] / CELL) * 4] for p in corners], np.int32)))
    def base_img():
        g = np.full((NZ, NX, 3), 18, np.uint8); g[seen] = (55, 55, 55)
        return g
    g1 = base_img(); g1[single] = (0, 140, 255)
    g2 = base_img()
    occ = score >= 2
    g2[(score > 0) & ~occ] = (0, 90, 160); g2[occ] = (0, 200, 255)
    for g in (g1, g2):
        g[obj_cells == 1] = (60, 60, 255); g[obj_cells == 2] = (255, 160, 60)
    imgs = []
    for g, title in ((g1, "this frame only"), (g2, "accumulated costmap + detections overlay")):
        im = to_img(g)
        for name, dist, poly in polys:
            cv2.polylines(im, [poly], True, (255, 255, 255), 2)
            cv2.putText(im, f"{name} {dist:.2f}m", (int(poly[:, 0].max()) + 6, int(poly[:, 1].mean())), 0, .5, (255, 255, 255), 1)
        for m in range(1, 5):
            y = int((NZ - m / CELL) * 4); cv2.line(im, (0, y), (im.shape[1], y), (90, 90, 90), 1); cv2.putText(im, f"{m}m", (3, y - 3), 0, .4, (160, 160, 160), 1)
        cv2.drawMarker(im, (im.shape[1] // 2, im.shape[0] - 6), (255, 255, 255), cv2.MARKER_TRIANGLE_UP, 14, 2)
        cv2.putText(im, title, (8, 18), 0, .5, (230, 230, 230), 1)
        imgs.append(im)
    for it in items:
        x1, y1, x2, y2 = (int(t) for t in it["box_xyxy"]); cv2.rectangle(rgb, (x1, y1), (x2, y2), (60, 60, 255) if it["class_name"] == "person" else (255, 160, 60), 2)
    cv2.rectangle(rgb, (0, 0), (640, 24), (0, 0, 0), -1)
    cv2.putText(rgb, f"{sess} #{r['frame_sequence']}  t={(r['stamp_ns'] - t0) / 1e9:.0f}s  occupied cells {int(occ.sum())}", (6, 17), 0, .5, (255, 255, 255), 1)
    rgb = cv2.resize(rgb, (int(640 * imgs[0].shape[0] / 480), imgs[0].shape[0]))
    lg = np.full((22, 0, 3), 0, np.uint8)
    rows.append(np.hstack([rgb] + imgs))
    print(f"#{r['frame_sequence']} t={(r['stamp_ns'] - t0) / 1e9:.0f}s: 이번 프레임 칸 {int(single.sum())}, 누적 막힘 칸 {int(occ.sum())}, 사람 {sum(1 for it in items if it['class_name']=='person')}")
cv2.imwrite(out, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 85])
