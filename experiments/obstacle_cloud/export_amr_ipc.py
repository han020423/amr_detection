"""VLM IPC 기록 프레임을 새 amr 처리(eval_unify.Pipeline = 노드 process_scene 장애물 부분, 최종 vision.yaml)에 넣은 결과를
프레임마다 파일로 낸다(VLM Jetson ipc 모드 같은 장면 비교용, 2026-11-11 VLM 요청).
  {stamp}_labels.png: 160×120 uint16(/amr/vision/object_labels와 같은 규칙, 값 v → detections[v-1])
  {stamp}_detections.json: /amr/vision/detections 배열 순서 그대로 [{id, class_id, score, bbox_xyxy(640 원본 화소),
      position(가까운 점, detections와 같음), box3d{center, size, yaw_deg, method}(objects3d와 같음)}]
입력 깊이는 기록 512×384를 640×480으로 늘린 것(Jetson과 같은 입력). 기록이 약 1Hz라 추적 확정은 1프레임.
인자: --record --amr-session --out-dir
"""
import argparse, glob, json, os
import cv2, numpy as np, yaml
from amr_vision import legacy_core as core, scene
from amr_vision.hints import entry_points
from amr_vision.objects3d import label_grid, yolo_objects_3d, yolo_points
import eval_unify as E

ap = argparse.ArgumentParser()
ap.add_argument("--record", required=True)
ap.add_argument("--amr-session", required=True)
ap.add_argument("--out-dir", required=True)
a = ap.parse_args()
os.makedirs(a.out_dir, exist_ok=True)
Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in E.ObstacleConfig.__dataclass_fields__}
amr = []
for p in glob.glob(os.path.expanduser(f"~/laptop_records/{a.amr_session}*/*_scene.json")):
    try: amr.append(json.load(open(p)))
    except Exception: pass
mount = {k: float(np.median([r["obstacle_config"][k] for r in amr])) for k in ("camera_height_m", "camera_pitch_deg", "camera_roll_deg")}
a2 = {json.loads(l)["stamp_ns"] for l in open(os.path.join(a.record, "objects.jsonl"), encoding="utf-8")}
pipe = E.Pipeline(E.settings("new", Y), base)
clean = lambda v: [float(x) if np.isfinite(x) else None for x in v] if v is not None else None
count = 0
for seq, path in enumerate(sorted(glob.glob(os.path.join(a.record, "*_meta.json")))):
    meta = json.load(open(path, encoding="utf-8"))
    st = meta["stamp_ns"]
    if st not in a2 or meta.get("detections") is None:
        continue
    depth = cv2.resize(cv2.imread(path.replace("_meta.json", "_depth.png"), cv2.IMREAD_UNCHANGED), (640, 480), interpolation=cv2.INTER_NEAREST).astype(np.float32) / 1000
    k = [v * E.S if i in (0, 2, 4, 5) else v for i, v in enumerate(meta["camera_k"])]
    items = []
    for d in meta["detections"]:
        if E.is_depth(d):
            continue
        box = (E.corners(d["bbox"]) * E.S).tolist()
        tid = d["id"][1:] if d["id"].startswith("t") else None
        items.append(dict(class_name=d["class_id"], confidence=d["score"], box_xyxy=box,
                          track_id=int(tid) if tid and tid.isdigit() else None, depth=core.estimate_depth(depth, box, E.ARGS)))
    pipe.run(depth, k, items, mount, seq, st / 1e9)
    L = pipe.last
    debug, yolo, obs = L["res"]["debug"], L["yolo"], L["obs"]
    entries = yolo + obs
    ids = scene.detection_ids(entries)
    yolo3d = yolo_objects_3d(debug, items, L["up"], L["cfg"].min_height_m, min_points=Y["objects3d_min_points"])
    boxes = yolo3d + [o["box3d"] for o in obs]
    out = []
    for e, i, b in zip(entries, ids, boxes):
        box3d = None if b is None else dict(center=clean(b["center"]) if b["center"] is not None else clean(e["position"]),
                                            size=[float(x) for x in b["size"]], yaw_deg=float(b.get("yaw_deg", 0.0)), method=b["method"])
        out.append(dict(id=i, class_id=e["class_id"], score=float(e["score"]), bbox_xyxy=[float(x) for x in e["box_xyxy"]],
                        position=clean(e["position"]), box3d=box3d))
    selections = [yolo_points(debug, it, L["cfg"].min_height_m) for it in items] + [entry_points(o, debug) for o in obs]
    grid = label_grid(debug, selections, [e["position"][2] for e in entries], 640, 480)
    cv2.imwrite(os.path.join(a.out_dir, f"{st}_labels.png"), grid)
    json.dump(dict(stamp_ns=st, detections=out), open(os.path.join(a.out_dir, f"{st}_detections.json"), "w"), ensure_ascii=False)
    count += 1
json.dump(dict(source=a.record, amr_session=a.amr_session, mount=mount, frames=count,
               note="새 amr 처리(3D 거리 합치기·추적 3D 확인·벽 여유·사람 영역 빼기), 512 깊이를 640으로 늘림, 추적 확정 1프레임(1Hz 기록)"),
          open(os.path.join(a.out_dir, "README.json"), "w"), ensure_ascii=False, indent=1)
print("frames", count, a.out_dir)
