"""1번 시험: merge_nested에 3D 거리 조건(위에서 본 두 덩어리 점 사이 최소 거리 ≤ gap_m)을 더하면 시간·효과가 어떤가.
덩어리 바닥 자리 = 덩어리 점을 바닥 기준(앞·왼쪽) 5cm 칸으로 줄인 것. 합칠 후보 쌍만 KD-tree로 최소 거리 확인.
인자: 세션, 최대 프레임 수, gap_m"""
import glob, json, os, sys, time, types
import cv2, numpy as np, yaml
from scipy.spatial import cKDTree
from amr_vision import legacy_core as core, scene
from amr_vision.objects3d import floor_axes, obstacle_objects_3d
from amr_vision.obstacles import ObstacleConfig, detect_obstacles, floor_plane_optical

Y = list(yaml.safe_load(open("/mnt/c/Users/RND-001/prj/amr_detection/ros_ws/src/amr_vision/config/vision.yaml")).values())[0]["ros__parameters"]
fields = ObstacleConfig.__dataclass_fields__
base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in fields}
args = types.SimpleNamespace(min_depth=0.3, max_depth=20.0, roi_fraction=0.4)
sess, limit, GAP = sys.argv[1], int(sys.argv[2]), float(sys.argv[3])


def merge_nested_3d(obstacles, prints, min_overlap, depth_margin_m, max_container_area, max_container_span_m, gap_m):
    """scene.merge_nested와 같고, 합치기 전에 바닥 자리 최소 거리 ≤ gap_m 조건을 더한다. prints: cluster 번호 → (n,2) 5cm 칸 중심."""
    area, intersection = scene.area, scene.intersection
    items = [dict(o) for o in obstacles]
    checks = 0

    def can_contain(o):
        span = o["forward_range_m"][1] - o["forward_range_m"][0]
        return area(o["box_xyxy"]) <= max_container_area and span <= max_container_span_m

    def near(a, b):
        nonlocal checks
        checks += 1
        pa = np.concatenate([prints[i] for i in a["cluster_indices"]])
        pb = np.concatenate([prints[i] for i in b["cluster_indices"]])
        if not len(pa) or not len(pb):
            return True
        d, _ = cKDTree(pa).query(pb, k=1, distance_upper_bound=gap_m + 1e-6)
        return bool(np.isfinite(d).any())

    changed = True
    while changed:
        changed = False
        items.sort(key=lambda o: -area(o["box_xyxy"]))
        for i, big in enumerate(items):
            if not can_contain(big):
                continue
            for j in range(len(items) - 1, i, -1):
                small = items[j]
                sa = area(small["box_xyxy"])
                if sa <= 0 or intersection(small["box_xyxy"], big["box_xyxy"]) / sa < min_overlap:
                    continue
                (a1, a2), (b1, b2) = big["forward_range_m"], small["forward_range_m"]
                if b2 < a1 - depth_margin_m or b1 > a2 + depth_margin_m:
                    continue
                box = [min(big["box_xyxy"][0], small["box_xyxy"][0]), min(big["box_xyxy"][1], small["box_xyxy"][1]),
                       max(big["box_xyxy"][2], small["box_xyxy"][2]), max(big["box_xyxy"][3], small["box_xyxy"][3])]
                if not can_contain(dict(box_xyxy=box, forward_range_m=[min(a1, b1), max(a2, b2)])):
                    continue
                if not near(big, small):
                    continue
                nearer = big if big["nearest_m"] <= small["nearest_m"] else small
                big.update(box_xyxy=box, position=list(nearer["position"]), nearest_m=nearer["nearest_m"],
                           forward_range_m=[min(a1, b1), max(a2, b2)], merged_obstacles=big["merged_obstacles"] + small["merged_obstacles"],
                           cluster_indices=big["cluster_indices"] + small["cluster_indices"])
                del items[j]
                changed = True
            if changed:
                break
    return sorted(items, key=lambda o: o["nearest_m"]), checks


def fill_of(d, o, ob):
    sel = np.isin(d["cluster"], o["cluster_indices"])
    Ax = np.array(ob["axes"])
    loc = (d["points"][sel] - np.array(ob["center"])) @ Ax.T
    size = np.array(ob["size"])
    nx, ny = max(1, int(np.ceil(size[0] / 0.05))), max(1, int(np.ceil(size[1] / 0.05)))
    ix = np.clip(((loc[:, 0] + size[0] / 2) / 0.05).astype(int), 0, nx - 1)
    iy = np.clip(((loc[:, 1] + size[1] / 2) / 0.05).astype(int), 0, ny - 1)
    return len(set(zip(ix.tolist(), iy.tolist()))) / (nx * ny), size[0] * size[1]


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
t_detect, t_old, t_new, t_print, n_checks = [], [], [], [], []
stat = {"old": dict(n=0, low=0, merged=0), "new": dict(n=0, low=0, merged=0)}
for r in recs:
    oc = r["obstacle_config"]
    cfg = ObstacleConfig(**dict(base, camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"],
                                camera_roll_deg=oc["camera_roll_deg"])).validate()
    depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
    k = r["camera_k"]
    H, W = depth.shape
    t = time.perf_counter()
    res = detect_obstacles(depth, k, cfg, seed=r["frame_sequence"], debug=True, prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
    t_detect.append((time.perf_counter() - t) * 1000)
    items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y["track_id"],
                  depth=core.estimate_depth(depth, y["box_xyxy"], args)) for y in (r.get("yolo") or [])]
    yolo, obs0 = scene.merge(items, res["clusters"], k, Y["merge_min_overlap"])
    margs = (Y["nested_merge_min_overlap"], Y["nested_merge_depth_margin_m"], Y["nested_merge_max_container_area_ratio"] * W * H,
             Y["nested_merge_max_container_span_m"])
    t = time.perf_counter()
    old = scene.merge_nested(obs0, *margs)
    t_old.append((time.perf_counter() - t) * 1000)
    up, _ = floor_plane_optical(res["floor"], cfg)
    d = res["debug"]
    # 바닥 자리(덩어리별 5cm 칸): 새 방식에서만 필요한 계산
    t = time.perf_counter()
    axes2 = floor_axes(up)[:2]
    cl = d["cluster"]
    order = np.argsort(cl, kind="stable")
    bounds = np.searchsorted(cl[order], np.arange(len(res["clusters"]) + 1))
    P_all = d["points"]

    class Prints(dict):
        """필요한 덩어리만 바닥 자리(5cm 칸 중심)를 계산해 기억한다."""
        def __missing__(self, i):
            idx = order[bounds[i]:bounds[i + 1]]
            q = np.floor((P_all[idx] @ axes2.T) / 0.05).astype(np.int64)
            u = np.unique(q[:, 0] * 100000 + q[:, 1])
            v = np.column_stack([np.floor_divide(u + 50000, 100000), (u + 50000) % 100000 - 50000])
            self[i] = (v + 0.5) * 0.05
            return self[i]
    prints = Prints()
    t_print.append((time.perf_counter() - t) * 1000)
    t = time.perf_counter()
    new, checks = merge_nested_3d(obs0, prints, *margs, GAP)
    t_new.append((time.perf_counter() - t) * 1000)
    n_checks.append(checks)
    for name, obs in (("old", old), ("new", new)):
        obs = [o for o in obs if min(o["box_xyxy"][2] - o["box_xyxy"][0], o["box_xyxy"][3] - o["box_xyxy"][1]) >= Y["detections_min_box_px"]]
        for o, ob in zip(obs, obstacle_objects_3d(d, obs, up)):
            if ob["method"] != "points":
                continue
            f, a = fill_of(d, o, ob)
            stat[name]["n"] += 1
            stat[name]["merged"] += len(o["cluster_indices"]) > 1
            stat[name]["low"] += (a >= 0.15 and f < 0.3)
md = lambda v: f"중앙 {np.median(v):.2f}ms, 90% {np.percentile(v, 90):.2f}ms, 최대 {max(v):.2f}ms"
print(f"{sess}: {len(recs)}프레임, gap {GAP}m")
print(f"  장애물 계산(detect_obstacles) {md(t_detect)}")
print(f"  기존 합치기 {md(t_old)}")
print(f"  추가: 바닥 자리 계산 {md(t_print)}")
print(f"  새 합치기(거리 확인 포함) {md(t_new)}, 거리 확인 쌍 중앙 {np.median(n_checks):.0f}개(최대 {max(n_checks)})")
extra = np.array(t_print) + np.array(t_new) - np.array(t_old)
print(f"  프레임당 늘어난 시간 {md(extra)}")
for name in ("old", "new"):
    s = stat[name]
    print(f"  {name}: 상자 {s['n']}개, 합친 상자 {s['merged']}개, 채움률 30% 미만(0.15m²↑) {s['low']}개")
