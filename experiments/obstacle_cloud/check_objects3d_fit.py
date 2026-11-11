"""(상자 방향 맞춤 전후 비교판) 기록 프레임으로 노드의 /amr/vision/objects3d 메시지(VisionNode.objects3d_message)를 만들고, 메시지 내용만으로 그린다.
노드와 같은 처리: detect_obstacles → scene.merge → merge_nested → 짧은 변 12px 미만 제외 → yolo/obstacle 3D → 메시지.
(장애물 추적 확정 3프레임은 1초 1장 기록이라 재현 안 함 — 확정 전 장애물도 포함됨)
그림: 사진 위 3D 상자(메시지 bbox) | 위에서 본 상자 + 대표 위치 | 옆에서 본 높이(바닥 기준).
인자: 출력 접두어, (세션:seq) 목록"""
import colorsys, glob, json, math, os, sys, types
import cv2, numpy as np, yaml
from amr_vision import legacy_core as core, scene
sys.modules.setdefault('message_filters', types.ModuleType('message_filters'))  # 개발 WSL에 없음(메시지 함수만 씀)
from amr_vision.node import VisionNode
import time
from amr_vision import objects3d as o3d
from amr_vision.objects3d import obstacle_objects_3d, yolo_objects_3d
from amr_vision.obstacles import ObstacleConfig, detect_obstacles, floor_plane_optical, obstacle_cloud
from std_msgs.msg import Header

Y = list(yaml.safe_load(open("/mnt/c/Users/RND-001/prj/amr_detection/ros_ws/src/amr_vision/config/vision.yaml")).values())[0]["ros__parameters"]
fields = ObstacleConfig.__dataclass_fields__
base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in fields}
args = types.SimpleNamespace(min_depth=0.3, max_depth=20.0, roi_fraction=0.4)
EDGES = [(0, 1), (1, 3), (3, 2), (2, 0), (4, 5), (5, 7), (7, 6), (6, 4), (0, 4), (1, 5), (2, 6), (3, 7)]


def color(i):
    r, g, b = colorsys.hsv_to_rgb((i * 0.137) % 1.0, 0.85, 1.0)
    return (int(b * 255), int(g * 255), int(r * 255))


def quat_matrix(q):
    x, y, z, w = q.x, q.y, q.z, q.w
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


prefix, picks = sys.argv[1], [a.split(":") for a in sys.argv[2:]]
T = lambda x, z: (int(240 + x * 80), int(470 - z * 110))
S = lambda z, h: (int(10 + z * 115), int(460 - h * 380))
rows, table = [], []
for sess, seq in picks:
    folder = (glob.glob(os.path.expanduser(f"~/laptop_records/{sess}*")) + glob.glob(os.path.expanduser(f"~/amr_vision_records/{sess}*")))[0]
    recs = []
    for p in glob.glob(os.path.join(folder, "*_scene.json")):
        try:
            recs.append(json.load(open(p)))
        except Exception:
            pass
    r = min(recs, key=lambda r: abs(r["frame_sequence"] - int(seq)))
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
    entries = yolo + obs
    up, d0 = floor_plane_optical(res["floor"], cfg)
    ids = scene.detection_ids(entries)
    msgs, times = {}, {}
    for mode, steps in (("before", np.array([0.0])), ("after", np.arange(-44.0, 46.0, 2.0))):
        o3d.YAW_STEPS_DEG = steps
        started = time.perf_counter()
        objects = yolo_objects_3d(res["debug"], items, up, cfg.min_height_m, min_points=Y["objects3d_min_points"]) +             obstacle_objects_3d(res["debug"], obs, up)
        times[mode] = (time.perf_counter() - started) * 1000
        msgs[mode] = (VisionNode.objects3d_message(Header(frame_id="camera_color_optical_frame"), entries, ids, objects, 0), objects)
    rgb = cv2.imread(os.path.join(folder, r["rgb_file"]))
    # 회색 = 실제로 보내는 장애물 점구름(/amr/vision/obstacle_points: 바닥 위 min~max_height, 5cm, 4m 이내)
    cl = obstacle_cloud(depth, k, cfg, Y["obstacle_points_voxel_m"], Y["obstacle_points_max_range_m"], seed=r["frame_sequence"],
                        prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
    DP = cl["points"]
    vis = np.arange(len(DP))
    tops = []
    for mode in ("before", "after"):
        msg, objects = msgs[mode]
        top = np.full((480, 480, 3), 25, np.uint8)
        for m in range(1, 5):
            cv2.line(top, (0, 470 - m * 110), (480, 470 - m * 110), (55, 55, 55), 1)
            cv2.putText(top, f"{m}m", (4, 467 - m * 110), 0, .4, (140, 140, 140), 1)
        for i in vis:
            cv2.circle(top, T(DP[i, 0], DP[i, 2]), 1, (110, 110, 110), -1)
        n_obs = 0
        for det, obj in zip(msg.detections, [o for o in objects if o is not None]):
            hyp = det.results[0].hypothesis
            is_yolo = not (hyp.class_id == "obstacle" or hyp.class_id.startswith("registered:"))
            c = (255, 255, 255) if is_yolo else color(n_obs)
            n_obs += 0 if is_yolo else 1
            b = det.bbox
            ctr = np.array([b.center.position.x, b.center.position.y, b.center.position.z])
            Rm = quat_matrix(b.center.orientation)
            size = np.array([b.size.x, b.size.y, b.size.z])
            pos = det.results[0].pose.pose.position
            pos = np.array([pos.x, pos.y, pos.z])
            name = hyp.class_id.replace("registered:", "reg:")
            if mode == "after":
                table.append(f"{sess}#{r['frame_sequence']} {det.id:>4} {name:<10} 중심 x{pos[0]:+.2f} z{pos[2]:.2f} 길이{size[0]:.2f}·폭{size[1]:.2f}·높이{size[2]:.2f}m 방향{obj.get('yaw_deg', 0):+.0f}°")
            if not size.any():
                cv2.drawMarker(top, T(pos[0], pos[2]), c, cv2.MARKER_TILTED_CROSS, 12, 2)
                continue
            corners = np.array([ctr + Rm @ (size / 2 * np.array([a, bb, cc])) for a in (-1, 1) for bb in (-1, 1) for cc in (-1, 1)])
            if mode == "after" and (corners[:, 2] > 0.2).all():
                uv = [(int(p[0] * k[0] / p[2] + k[2]), int(p[1] * k[4] / p[2] + k[5])) for p in corners]
                for a, bb in EDGES:
                    cv2.line(rgb, uv[a], uv[bb], c, 3 if is_yolo else 2)
            cv2.polylines(top, [np.array([T(p[0], p[2]) for p in [corners[j] for j in (0, 2, 6, 4)]], np.int32)], True, c, 2)
            cv2.circle(top, T(pos[0], pos[2]), 3, c, -1)
            yaw = obj.get("yaw_deg", 0)
            if mode == "after" and yaw:
                cv2.putText(top, f"{yaw:+.0f}", T(corners[:, 0].max() + 0.04, ctr[2]), 0, .4, c, 1)
        cv2.drawMarker(top, (240, 470), (255, 255, 255), cv2.MARKER_TRIANGLE_UP, 14, 2)
        title = "before: camera-facing boxes" if mode == "before" else "after: boxes fitted to points (deg)"
        cv2.putText(top, f"{title}  {times[mode]:.1f}ms", (8, 18), 0, .45, (220, 220, 220), 1)
        tops.append(top)
    cv2.rectangle(rgb, (0, 0), (640, 24), (0, 0, 0), -1)
    cv2.putText(rgb, f"{sess} #{r['frame_sequence']} | cap {cfg.max_height_m:.1f}m | YOLO {len(yolo)} (white) + obstacles {len(obs)} (color)", (6, 17), 0, .45, (255, 255, 255), 1)
    rows.append(np.hstack([rgb] + tops))
for part in range(0, len(rows), 6):
    cv2.imwrite(f"{prefix}_{part // 6 + 1}.jpg", np.vstack(rows[part:part + 6]), [cv2.IMWRITE_JPEG_QUALITY, 82])
print(chr(10).join(table))
