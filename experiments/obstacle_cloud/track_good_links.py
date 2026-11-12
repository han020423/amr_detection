"""추적이 같은 물체를 제대로 이어 준 경우 그림(3D 확인이 검사했지만 같은 물체로 보고 통과시킨 순간).
가장 가까운 점 거리(0.5m)로는 이어지지 않고 사진 IoU로만 후보가 된 짝 중, 위에서 본 3D 자리가 가까워 이어진 것.
변경 전·후 모두 같은 번호여야 정상(3D 확인이 같은 물체를 끊지 않는다는 근거).
한 줄 = [이전 프레임: 그 물체] [이번 프레임 · 변경 전 번호] [이번 프레임 · 변경 후 번호] [위에서 본 위치].
인자: --out <jpg> --sessions <기록 이름 앞부분...> [--max 8]
"""
import argparse
import glob
import json
import math
import os

import cv2
import numpy as np
import yaml
from PIL import Image, ImageDraw

from amr_vision import legacy_core as core
from amr_vision import obstacle_tracks as ot
import eval_unify as E
from track_veto_viz import FONT, FONT_S, draw_box, header
from track_before_after import panel


STATS = []   # (위에서 본 중심 차, 시간 간격) — 3D 확인 통과·변경 전에도 같은 번호인 짝


class AllowLoggingTracker(ot.ObstacleTracker):
    """IoU로만 후보가 됐고 3D 확인을 통과한 짝을 기록(실제로 이어졌는지는 update 뒤에 확인)."""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.events, self.frame = [], None

    def update(self, obstacles, time_s):
        cand = []
        for index, entry in enumerate(obstacles):
            fp = ot.footprint_of(entry)
            for track_id, track in self.tracks.items():
                iou = ot.box_iou(entry["box_xyxy"], track["box"])
                dist = math.dist(entry["position"], track["position"])
                split = self.split_m + ot.MAX_SPEED_MPS * max(0.0, time_s - track["last_s"])
                if dist > self.dist_max_m and iou >= self.iou_min and fp is not None and track["footprint"] is not None \
                        and not ot.apart_3d(fp, track["footprint"], split):
                    cand.append(dict(index=index, track_id=track_id, iou=iou, near_change=dist,
                                     track=dict(box=track["box"], footprint=track["footprint"], frame=track.get("frame"))))
        ended = super().update(obstacles, time_s)
        for c in cand:
            if obstacles[c["index"]]["obstacle_track_id"] == c["track_id"]:     # 실제로 이 짝으로 이어짐
                c.update(frame=self.frame, entry_footprint=ot.footprint_of(obstacles[c["index"]]))
                self.events.append(c)
        for entry in obstacles:
            self.tracks[entry["obstacle_track_id"]]["frame"] = self.frame
        return ended


def top_view(ev, size=480):
    img = Image.new("RGB", (size, size), (25, 25, 25))
    d = ImageDraw.Draw(img)
    T = lambda f, l: (size / 2 - l * 72, size - 20 - f * 72)
    for m in range(1, 7):
        y = size - 20 - m * 72
        d.line([0, y, size, y], fill=(60, 60, 60))
        d.text((4, y - 18), f"{m}m", font=FONT_S, fill=(150, 150, 150))
    cam = T(0, 0)
    d.polygon([cam, (cam[0] - 9, cam[1] + 14), (cam[0] + 9, cam[1] + 14)], fill=(255, 255, 255))
    for (c, h), color, label in ((ev["track"]["footprint"], (80, 160, 255), "이전 프레임"), (ev["entry_footprint"], (60, 220, 90), "이번 프레임")):
        x1, y1 = T(c[0] + h[0], c[1] + h[1])
        x2, y2 = T(c[0] - h[0], c[1] - h[1])
        d.rectangle([min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)], outline=color, width=3)
        d.text((max(x1, x2) + 6, (y1 + y2) / 2 - 10), label, font=FONT_S, fill=color)
    a, b = np.asarray(ev["track"]["footprint"][0]), np.asarray(ev["entry_footprint"][0])
    header(img, f"위에서 본 위치: 같은 자리(중심 {np.linalg.norm(a - b):.2f}m 차이)")
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--sessions", nargs="+", required=True)
    ap.add_argument("--max", type=int, default=8)
    a = ap.parse_args()
    Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
    base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in E.ObstacleConfig.__dataclass_fields__}
    rows, total, both_same = [], 0, 0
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
        new = AllowLoggingTracker(Y["obstacle_track_iou"], Y["obstacle_track_dist_m"], 3.0, 1, Y["obstacle_track_split_m"])
        old = ot.ObstacleTracker(Y["obstacle_track_iou"], Y["obstacle_track_dist_m"], 3.0, 1, 1e9)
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
        sess_rows = []
        for ev in new.events:
            pf = ev["track"]["frame"]
            if pf is None or ev["track_id"] not in frames[pf]["new"]:
                continue
            prev, cur = frames[pf], frames[ev["frame"]]
            pi, ci = prev["new"].index(ev["track_id"]), ev["index"]
            total += 1
            same_old = prev["old"][pi] == cur["old"][ci]
            both_same += same_old
            if not same_old:
                continue
            dt = (cur["rec"]["stamp_ns"] - prev["rec"]["stamp_ns"]) / 1e9
            center = float(np.linalg.norm(np.asarray(ev["track"]["footprint"][0]) - np.asarray(ev["entry_footprint"][0])))
            STATS.append((center, dt))
            if center > 0.5:          # 그림은 정말 같은 자리(위에서 본 중심 0.5m 안)만
                continue
            row = [panel(folder, prev["rec"], [(b, f"{z:.1f}m") for b, z in zip(prev["boxes"], prev["pos"])], pi, (80, 160, 255),
                         f"전 o{prev['old'][pi]} / 후 o{prev['new'][pi]}  {prev['pos'][pi]:.1f}m", f"{sess[:15]} 이전 프레임"),
                   panel(folder, cur["rec"], [(b, f"o{i}") for b, i in zip(cur["boxes"], cur["old"])], ci, (60, 220, 90),
                         f"o{cur['old'][ci]}  {cur['pos'][ci]:.1f}m", f"{dt:.1f}초 뒤 · 변경 전: o{cur['old'][ci]} 그대로"),
                   panel(folder, cur["rec"], [(b, f"o{i}") for b, i in zip(cur["boxes"], cur["new"])], ci, (60, 220, 90),
                         f"o{cur['new'][ci]}  {cur['pos'][ci]:.1f}m", f"{dt:.1f}초 뒤 · 변경 후: o{cur['new'][ci]} 그대로(같은 물체)"),
                   np.asarray(top_view(ev))]
            sess_rows.append((ev["near_change"], np.hstack(row)))
        sess_rows.sort(key=lambda x: -x[0])          # 가까운 점이 많이 달라졌는데도 이어진 순
        rows.extend(sess_rows[:2])                   # 세션마다 2장까지(장면 고르게)
        print(sess, "3D 확인 통과로 이어진 짝", len(sess_rows), flush=True)
    cv2.imwrite(a.out, cv2.cvtColor(np.vstack([r for _, r in rows[:a.max]]), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 80])
    print("그림", a.out, "장면", min(len(rows), a.max), "| 3D 확인 통과 짝", total, "| 그중 변경 전에도 같은 번호", both_same)
    c = np.array([x[0] for x in STATS]); t = np.array([x[1] for x in STATS])
    print(f"중심 차: 0.5m 안 {np.sum(c <= 0.5)}, 0.5~1m {np.sum((c > 0.5) & (c <= 1))}, 1m 넘음 {np.sum(c > 1)} "
          f"(그중 시간 간격 1.5초 넘음 {np.sum((c > 1) & (t > 1.5))}, 1.5초 이하 {np.sum((c > 1) & (t <= 1.5))})")


if __name__ == "__main__":
    main()
