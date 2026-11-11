"""objects3d 계산 시간(상자 방향 맞춤 전/후)과 방향이 돌아간 비율. 인자: 세션, 최대 프레임 수"""
import glob, json, os, sys, time, types
import cv2, numpy as np, yaml
from amr_vision import legacy_core as core, scene
from amr_vision import objects3d as o3d
from amr_vision.obstacles import ObstacleConfig, detect_obstacles, floor_plane_optical

Y = list(yaml.safe_load(open("/mnt/c/Users/RND-001/prj/amr_detection/ros_ws/src/amr_vision/config/vision.yaml")).values())[0]["ros__parameters"]
fields = ObstacleConfig.__dataclass_fields__
base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in fields}
args = types.SimpleNamespace(min_depth=0.3, max_depth=20.0, roi_fraction=0.4)
sess, limit = sys.argv[1], int(sys.argv[2])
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
times = {"before": [], "after": []}
rotated, total, counts = 0, 0, []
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
    obs = scene.merge_nested(obs, Y["nested_merge_min_overlap"], Y["nested_merge_depth_margin_m"],
                             Y["nested_merge_max_container_area_ratio"] * W * H, Y["nested_merge_max_container_span_m"])
    obs = [o for o in obs if min(o["box_xyxy"][2] - o["box_xyxy"][0], o["box_xyxy"][3] - o["box_xyxy"][1]) >= Y["detections_min_box_px"]]
    up, _ = floor_plane_optical(res["floor"], cfg)
    for mode, steps in (("before", np.array([0.0])), ("after", np.arange(-44.0, 46.0, 2.0))):
        o3d.YAW_STEPS_DEG = steps
        t = time.perf_counter()
        objs = o3d.yolo_objects_3d(res["debug"], items, up, cfg.min_height_m) + o3d.obstacle_objects_3d(res["debug"], obs, up)
        times[mode].append((time.perf_counter() - t) * 1000)
    pts = [o for o in objs if o is not None and o["method"] == "points"]
    rotated += sum(1 for o in pts if o["yaw_deg"] != 0)
    total += len(pts)
    counts.append(len(pts))
print(f"{sess}: {len(recs)}프레임, 프레임당 물체 중앙 {np.median(counts):.0f}개")
for m in times:
    print(f"  {m}: 중앙 {np.median(times[m]):.1f}ms, 90% {np.percentile(times[m], 90):.1f}ms, 최대 {max(times[m]):.1f}ms")
print(f"  상자 방향 돌린 비율 {rotated}/{total} = {rotated / max(total, 1):.0%}")
