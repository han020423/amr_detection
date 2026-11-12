"""amr 원본 기록(~/amr_vision_records 형식: 640×480 rgb·depth·scene.json)을 새 amr 처리(eval_unify.Pipeline = 노드 process_scene 장애물 부분,
현재 vision.yaml)에 넣은 결과를 프레임마다 낸다(VLM 새 파이프라인 전체 재실행용, 2026-11-11 VLM 요청).
  {stamp}_labels.png: 160×120 uint16(/amr/vision/object_labels 규칙, 값 v → detections[v-1])
  {stamp}_detections.json: {stamp_ns, detections:[{id, class_id, score, bbox_xyxy(640 원본 화소), position(가까운 점), box3d{center,size,yaw_deg,method}}]}
깊이는 기록 원본 640 그대로. 장착값은 프레임마다 그 기록의 obstacle_config(실시간 노드가 쓴 값). YOLO는 기록의 yolo 항목.
기록이 약 1Hz라 추적 확정 1프레임. stamp = scene.json 파일 이름 앞 숫자(stamp_ns).
인자: --in-root <세션 폴더들의 부모> --out-root <출력 부모> [--sessions 이름 ...]
"""
import argparse
import glob
import json
import os

import cv2
import numpy as np
import yaml

from amr_vision import legacy_core as core, scene
from amr_vision.hints import entry_points
from amr_vision.objects3d import label_grid, yolo_objects_3d, yolo_points
import eval_unify as E

ap = argparse.ArgumentParser()
ap.add_argument("--in-root", required=True)
ap.add_argument("--out-root", required=True)
ap.add_argument("--sessions", nargs="*")
a = ap.parse_args()
Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in E.ObstacleConfig.__dataclass_fields__}
clean = lambda v: [float(x) if x is not None and np.isfinite(x) else None for x in v] if v is not None else None
sessions = a.sessions or sorted(os.path.basename(d) for d in glob.glob(os.path.join(a.in_root, "*")) if os.path.isdir(d))
summary = {}
for sess in sessions:
    folder = os.path.join(a.in_root, sess)
    recs = []
    for p in glob.glob(os.path.join(folder, "*_scene.json")):
        try:
            recs.append((p, json.load(open(p))))
        except Exception:
            pass
    if not recs:
        continue
    recs.sort(key=lambda x: x[1]["stamp_ns"])
    out_dir = os.path.join(a.out_root, sess)
    os.makedirs(out_dir, exist_ok=True)
    pipe = E.Pipeline(E.settings("new", Y), base)
    counts = []
    for seq, (path, r) in enumerate(recs):
        stamp = os.path.basename(path).split("_")[0]
        depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
        k = [float(v) for v in r["camera_k"]]
        oc = r["obstacle_config"]
        mount = dict(camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"], camera_roll_deg=oc["camera_roll_deg"])
        items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y.get("track_id"),
                      depth=core.estimate_depth(depth, y["box_xyxy"], E.ARGS)) for y in (r.get("yolo") or [])]
        pipe.run(depth, k, items, mount, r.get("frame_sequence", seq), r["stamp_ns"] / 1e9)
        L = pipe.last
        debug, yolo, obs = L["res"]["debug"], L["yolo"], L["obs"]
        entries = yolo + obs
        ids = scene.detection_ids(entries)
        boxes = yolo_objects_3d(debug, items, L["up"], L["cfg"].min_height_m, min_points=Y["objects3d_min_points"]) + [o["box3d"] for o in obs]
        dets = []
        for e, i, b in zip(entries, ids, boxes):
            box3d = None if b is None else dict(center=clean(b["center"]) if b["center"] is not None else clean(e["position"]),
                                                size=[float(x) for x in b["size"]], yaw_deg=float(b.get("yaw_deg", 0.0)), method=b["method"])
            dets.append(dict(id=i, class_id=e["class_id"], score=float(e["score"]), bbox_xyxy=[float(x) for x in e["box_xyxy"]],
                             position=clean(e["position"]), box3d=box3d))
        selections = [yolo_points(debug, it, L["cfg"].min_height_m) for it in items] + [entry_points(o, debug) for o in obs]
        h, w = depth.shape
        grid = label_grid(debug, selections, [e["position"][2] for e in entries], w, h)
        cv2.imwrite(os.path.join(out_dir, f"{stamp}_labels.png"), grid)
        json.dump(dict(stamp_ns=int(stamp), detections=dets), open(os.path.join(out_dir, f"{stamp}_detections.json"), "w"), ensure_ascii=False)
        counts.append(len(obs))
    summary[sess] = dict(frames=len(recs), depth_objects_per_frame=round(float(np.mean(counts)), 2))
    print(sess, summary[sess], flush=True)
json.dump(dict(in_root=a.in_root, sessions=summary, config="ros_ws vision.yaml(3ce442d 기준, 발행 전 정리·벽 여유·사람 영역 빼기 포함)",
               note="원본 640 깊이, 장착값 = 프레임마다 기록 obstacle_config, YOLO = 기록 yolo, 기록 약 1Hz라 추적 확정 1프레임(confirm 1)"),
          open(os.path.join(a.out_root, "README.json"), "w"), ensure_ascii=False, indent=1)
print("done", sum(v["frames"] for v in summary.values()))
