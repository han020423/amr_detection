"""예전 추적(사진 IoU·가까운 점) vs 3D 추적(위에서 본 자리·칼만)을 같은 기록으로 비교.
노드와 같은 처리(장애물 → YOLO 합치기 → 3D 거리 조건 합치기 → 12px → 3D 상자 → 추적). 기록이 약 1Hz라 max_age 3초.
지표: 전체 추적 번호 수(적을수록 번호가 덜 바뀜), 확정 추적 평균 길이(프레임), 프레임당 확정 장애물 수, 추적 시간.
인자: 세션, 최대 프레임 수(0 = 전부)"""
import glob, json, os, sys, time, types
import cv2, numpy as np, yaml
from amr_vision import legacy_core as core, scene
from amr_vision.objects3d import footprint_near, obstacle_objects_3d
from amr_vision import obstacle_tracks as ot
from amr_vision.obstacle_tracks import ObstacleTracker
VETO = []
_apart = ot.apart_3d
def logged(a, b, split_m):
    r = _apart(a, b, split_m)
    if r:
        VETO.append((CUR["seq"], a[0].tolist(), b[0].tolist()))
    return r
ot.apart_3d = logged
CUR = {}
from amr_vision.obstacles import ObstacleConfig, detect_obstacles, floor_plane_optical

Y = list(yaml.safe_load(open("/mnt/c/Users/RND-001/prj/amr_detection/ros_ws/src/amr_vision/config/vision.yaml")).values())[0]["ros__parameters"]
fields = ObstacleConfig.__dataclass_fields__
base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in fields}
args = types.SimpleNamespace(min_depth=0.3, max_depth=20.0, roi_fraction=0.4)
sess, limit = sys.argv[1], int(sys.argv[2])
folder = (glob.glob(os.path.expanduser(f"~/laptop_records/{sess}*")) + glob.glob(os.path.expanduser(f"~/amr_vision_records/{sess}*")))[0]
recs = []
for p in glob.glob(os.path.join(folder, "*_scene.json")):
    try:
        recs.append(json.load(open(p)))
    except Exception:
        pass
recs.sort(key=lambda r: r["stamp_ns"])
if limit:
    recs = recs[:limit]
trackers = {"old": ObstacleTracker(Y["obstacle_track_iou"], Y["obstacle_track_dist_m"], 3.0, Y["obstacle_track_confirm_frames"]),
            "3d": ObstacleTracker(Y["obstacle_track_iou"], Y["obstacle_track_dist_m"], 3.0, Y["obstacle_track_confirm_frames"],
                                  Y["obstacle_track_split_m"])}
ids = {m: [] for m in trackers}
confirmed = {m: [] for m in trackers}
times = {m: [] for m in trackers}
lengths = {m: {} for m in trackers}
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
    obs = scene.merge_nested(obs, Y["nested_merge_min_overlap"], Y["nested_merge_depth_margin_m"],
                             Y["nested_merge_max_container_area_ratio"] * W * H, Y["nested_merge_max_container_span_m"],
                             near=footprint_near(res["debug"], up, Y["nested_merge_max_gap_m"]))
    obs = [o for o in obs if min(o["box_xyxy"][2] - o["box_xyxy"][0], o["box_xyxy"][3] - o["box_xyxy"][1]) >= Y["detections_min_box_px"]]
    for o, b in zip(obs, obstacle_objects_3d(res["debug"], obs, up)):
        o["box3d"] = b
    t_s = r["stamp_ns"] / 1e9
    CUR["seq"] = r["frame_sequence"]
    CUR.setdefault("frames", {})[r["frame_sequence"]] = (r, [dict(o) for o in obs])
    for mode, tracker in trackers.items():
        frame = [dict(o) for o in obs]
        if mode == "old":
            for o in frame:
                o.pop("box3d")
        t = time.perf_counter()
        tracker.update(frame, t_s)
        times[mode].append((time.perf_counter() - t) * 1000)
        conf = [o for o in frame if o["obstacle_track_confirmed"]]
        confirmed[mode].append(len(conf))
        for o in conf:
            ids[mode].append(o["obstacle_track_id"])
            lengths[mode][o["obstacle_track_id"]] = lengths[mode].get(o["obstacle_track_id"], 0) + 1
print(f"{sess}: {len(recs)}프레임")
for mode in trackers:
    L = np.array(list(lengths[mode].values()))
    print(f"  {mode:>3}: 확정 추적 번호 {len(L)}개, 추적 길이 중앙 {np.median(L):.0f}·평균 {L.mean():.1f}프레임, 10프레임 이상 {np.sum(L >= 10)}개 "
          f"(그 추적이 덮는 장애물 {L[L >= 10].sum() / max(L.sum(), 1):.0%}), 프레임당 확정 장애물 {np.mean(confirmed[mode]):.1f}, "
          f"추적 시간 중앙 {np.median(times[mode]):.2f}ms 최대 {max(times[mode]):.2f}ms")

print(f"  3D 확인으로 막은 짝: {len(VETO)}번 (프레임 {len(set(v[0] for v in VETO))}개)")
seqs = [r["frame_sequence"] for r in recs]
import collections
for seq, a, b in VETO[:12]:
    i = seqs.index(seq)
    print(f"    #{seq} (이전 #{seqs[i-1] if i else None}) 새 중심 앞{a[0]:.2f}·왼{a[1]:+.2f} / 이전 추적 중심 앞{b[0]:.2f}·왼{b[1]:+.2f} 거리 {np.hypot(a[0]-b[0], a[1]-b[1]):.2f}m")
