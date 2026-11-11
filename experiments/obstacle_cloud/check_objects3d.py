"""기록으로 /amr/vision/objects3d 확인: 노드와 같은 순서(장애물 계산 → merge → yolo_objects_3d → 메시지)."""
import glob, json, math, os, sys, time, types
from collections import Counter
import cv2, numpy as np
from std_msgs.msg import Header
from amr_vision.node import VisionNode
from amr_vision import legacy_core as core, scene
from amr_vision.objects3d import yolo_objects_3d
from amr_vision.obstacles import ObstacleConfig, detect_obstacles, floor_plane_optical
names = {"camera_height_m", "camera_pitch_deg", "camera_roll_deg"}
args = types.SimpleNamespace(min_depth=0.3, max_depth=20.0, roi_fraction=0.4)
method, ms, show = Counter(), [], {("143024", 504), ("143024", 550), ("131214", 44)}
for folder in sys.argv[1:]:
    folder = os.path.expanduser(folder); sess = os.path.basename(folder)[9:15]
    for p in sorted(glob.glob(os.path.join(folder, "*_scene.json"))):
        r = json.load(open(p))
        if not r.get("yolo"): continue
        cfg = ObstacleConfig(**{k if k in names else k[len("obstacle_"):]: v for k, v in r["obstacle_config"].items()}).validate()
        depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
        k = r["camera_k"]
        items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y["track_id"],
                      depth=core.estimate_depth(depth, y["box_xyxy"], args)) for y in r["yolo"]]
        obs = detect_obstacles(depth, k, cfg, seed=r["frame_sequence"], debug=True, prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
        yolo, rest = scene.merge(items, obs["clusters"], k, 0.5)
        t = time.perf_counter()
        up, _ = floor_plane_optical(obs["floor"], cfg)
        objs = yolo_objects_3d(obs["debug"], items, up, cfg.min_height_m)
        ms.append((time.perf_counter() - t) * 1000)
        msg = VisionNode.objects3d_message(Header(frame_id="cam"), yolo, scene.detection_ids(yolo + rest)[:len(yolo)], objs, 0)
        for o in objs: method[o["method"] if o else "거리 없음"] += 1
        if (sess, r["frame_sequence"]) in show:
            for d in msg.detections:
                b, h = d.bbox, d.results[0]
                print(f"[{sess} #{r['frame_sequence']}] {d.id} {h.hypothesis.class_id} {h.hypothesis.score:.2f} | 위치 x {h.pose.pose.position.x:+.2f} "
                      f"z {h.pose.pose.position.z:.2f} | 상자 앞뒤 {b.size.x:.2f} 폭 {b.size.y:.2f} 높이 {b.size.z:.2f}m")
print(f"YOLO 항목 {sum(method.values())}개: {dict(method)} | 객체 3D 계산 중앙 {np.median(ms):.2f}ms, 최대 {max(ms):.2f}ms(프레임당)")
