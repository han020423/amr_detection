"""추적 변경 전·후 비교 그림: 같은 기록·같은 장애물에 변경 전 추적(사진 IoU·가까운 점만)과 변경 후 추적(+3D 확인)을 함께 돌려,
앞뒤로 떨어진 다른 물체에 붙는 번호를 나란히 보인다.
한 줄 = [이전 프레임: 그 물체(전·후 번호)] [이번 프레임 · 변경 전: 같은 번호로 이어짐] [이번 프레임 · 변경 후: 새 번호] [위에서 본 위치].
각 칸에는 그 프레임의 장애물 전부를 회색으로, 문제 물체만 색으로 그린다.
인자: --out <jpg> --sessions <기록 이름 앞부분...> [--max 8]
"""
import argparse
import glob
import json
import os

import cv2
import numpy as np
import yaml
from PIL import Image

from amr_vision import legacy_core as core
from amr_vision import obstacle_tracks as ot
import eval_unify as E
from track_veto_viz import FONT, LoggingTracker, draw_box, header, top_view


class IndexedLoggingTracker(LoggingTracker):
    """막힌 짝에 장애물 순서 번호(index)를 함께 남긴다."""

    def update(self, obstacles, time_s):
        before = len(self.events)
        for i, entry in enumerate(obstacles):
            entry["_index"] = i
        ended = super().update(obstacles, time_s)
        for ev in self.events[before:]:
            ev["index"] = ev["entry"]["_index"]
        return ended


def panel(folder, rec, boxes, focus, color, text, title):
    img = Image.fromarray(cv2.cvtColor(cv2.imread(os.path.join(folder, rec["rgb_file"])), cv2.COLOR_BGR2RGB))
    for i, (box, label) in enumerate(boxes):
        if i != focus:
            draw_box(img, box, (150, 150, 150), label)
    draw_box(img, boxes[focus][0], color, text)
    header(img, title)
    return np.asarray(img)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--sessions", nargs="+", required=True)
    ap.add_argument("--max", type=int, default=8)
    a = ap.parse_args()
    Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
    base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in E.ObstacleConfig.__dataclass_fields__}
    rows, total = [], 0
    for sess in a.sessions:
        folder = (glob.glob(os.path.expanduser(f"~/laptop_records/{sess}*")) + glob.glob(os.path.expanduser(f"~/amr_vision_records/{sess}*")))[0]
        recs = []
        for p in glob.glob(os.path.join(folder, "*_scene.json")):
            try:
                recs.append(json.load(open(p)))
            except Exception:
                pass
        recs.sort(key=lambda r: r["stamp_ns"])
        pipe = E.Pipeline(E.settings("new", Y), base)
        new = IndexedLoggingTracker(Y["obstacle_track_iou"], Y["obstacle_track_dist_m"], 3.0, 1, Y["obstacle_track_split_m"])
        old = ot.ObstacleTracker(Y["obstacle_track_iou"], Y["obstacle_track_dist_m"], 3.0, 1, 1e9)   # 3D 확인 없음 = 변경 전
        pipe.tracker = new
        frames = []
        for seq, r in enumerate(recs):
            depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
            oc = r["obstacle_config"]
            items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y.get("track_id"),
                          depth=core.estimate_depth(depth, y["box_xyxy"], E.ARGS)) for y in (r.get("yolo") or [])]
            new.frame = seq
            pipe.run(depth, [float(v) for v in r["camera_k"]], items,
                     dict(camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"], camera_roll_deg=oc["camera_roll_deg"]),
                     r.get("frame_sequence", seq), r["stamp_ns"] / 1e9)
            obs = pipe.last["obs"]
            copies = [dict(o) for o in obs]
            old.update(copies, r["stamp_ns"] / 1e9)
            frames.append(dict(rec=r, boxes=[o["box_xyxy"] for o in obs], pos=[o["position"][2] for o in obs],
                               new=[o["obstacle_track_id"] for o in obs], old=[c["obstacle_track_id"] for c in copies]))
        for ev in new.events:
            pf = ev["track"]["frame"]
            if pf is None:
                continue
            prev, cur = frames[pf], frames[ev["frame"]]
            if ev["track_id"] not in prev["new"]:
                continue
            pi, ci = prev["new"].index(ev["track_id"]), ev["index"]
            old_prev, old_cur, new_prev, new_cur = prev["old"][pi], cur["old"][ci], prev["new"][pi], cur["new"][ci]
            total += 1
            if old_prev != old_cur:      # 변경 전에도 이어지지 않았으면(다른 짝을 골랐으면) 비교 대상 아님
                continue
            dt = (cur["rec"]["stamp_ns"] - prev["rec"]["stamp_ns"]) / 1e9
            p_boxes = [(b, f"{z:.1f}m") for b, z in zip(prev["boxes"], prev["pos"])]
            c_old = [(b, f"o{i}") for b, i in zip(cur["boxes"], cur["old"])]
            c_new = [(b, f"o{i}") for b, i in zip(cur["boxes"], cur["new"])]
            row = [panel(folder, prev["rec"], p_boxes, pi, (80, 160, 255),
                         f"전 o{old_prev} / 후 o{new_prev}  {prev['pos'][pi]:.1f}m", f"이전 프레임 · 이 물체 {prev['pos'][pi]:.1f}m"),
                   panel(folder, cur["rec"], c_old, ci, (255, 70, 70), f"o{old_cur}  {cur['pos'][ci]:.1f}m (같은 번호)",
                         f"{dt:.1f}초 뒤 · 변경 전: 다른 물체가 o{old_cur} 이어받음(잘못)"),
                   panel(folder, cur["rec"], c_new, ci, (60, 220, 90), f"o{new_cur}  {cur['pos'][ci]:.1f}m (새 번호)",
                         f"{dt:.1f}초 뒤 · 변경 후: 새 번호 o{new_cur}(맞음)"),
                   np.asarray(top_view(ev))]
            rows.append((np.linalg.norm(np.asarray(ev["track"]["footprint"][0]) - np.asarray(ot.footprint_of(ev["entry"])[0])), np.hstack(row)))
        print(sess, "막힌 짝", len(new.events), flush=True)
    rows.sort(key=lambda x: -x[0])
    picked = [r for _, r in rows[:a.max]]
    cv2.imwrite(a.out, cv2.cvtColor(np.vstack(picked), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 80])
    print("그림", a.out, "장면", len(picked), "/ 변경 전에 실제로 잘못 이어진 경우", len(rows), "/ 막힌 짝 전체", total)


if __name__ == "__main__":
    main()
