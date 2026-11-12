"""추적 3D 확인 효과 그림: 사진에서 겹쳐 보이는 앞뒤 물체를 예전 추적(사진 IoU)은 같은 번호로 이었고, 지금(3D 확인)은 새 번호로 나눈 경우.
기록을 노드와 같은 처리(eval_unify.Pipeline 장애물 부분, 현재 vision.yaml)로 돌리며, IoU로만 이어질 후보였는데 위에서 본 3D 자리가
멀어(1.0m + 2m/s×지난 시간) 막힌 순간을 모은다. 그림 한 줄 = [이전 프레임: 그 번호 물체] [이번 프레임: 이어질 뻔한 물체] [위에서 본 위치].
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
from PIL import Image, ImageDraw, ImageFont

from amr_vision import legacy_core as core
from amr_vision import obstacle_tracks as ot
import eval_unify as E

FONT = ImageFont.truetype("/mnt/c/Windows/Fonts/malgun.ttf", 17)
FONT_S = ImageFont.truetype("/mnt/c/Windows/Fonts/malgun.ttf", 14)


class LoggingTracker(ot.ObstacleTracker):
    """지금 추적과 같고, 3D 확인으로 막힌 짝(예전 방식이면 이어졌을 짝)을 기록한다."""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.events, self.frame = [], None

    def update(self, obstacles, time_s):
        for index, entry in enumerate(obstacles):
            fp = ot.footprint_of(entry)
            for track_id, track in self.tracks.items():
                iou = ot.box_iou(entry["box_xyxy"], track["box"])
                dist = math.dist(entry["position"], track["position"])
                split = self.split_m + ot.MAX_SPEED_MPS * max(0.0, time_s - track["last_s"])
                if dist > self.dist_max_m and iou >= self.iou_min and fp is not None and track["footprint"] is not None \
                        and ot.apart_3d(fp, track["footprint"], split):
                    self.events.append(dict(frame=self.frame, entry=dict(entry), track_id=track_id, iou=iou,
                                            track=dict(box=track["box"], position=track["position"], footprint=track["footprint"],
                                                       frame=track.get("frame"))))
        ended = super().update(obstacles, time_s)
        for entry in obstacles:
            self.tracks[entry["obstacle_track_id"]]["frame"] = self.frame
        return ended


def draw_box(img, box, color, text):
    d = ImageDraw.Draw(img)
    x1, y1, x2, y2 = box
    d.rectangle([x1, y1, x2, y2], outline=color, width=4)
    tw = d.textlength(text, font=FONT)
    ty = max(0, y1 - 24)
    d.rectangle([x1, ty, x1 + tw + 8, ty + 23], fill=(0, 0, 0))
    d.text((x1 + 4, ty + 1), text, font=FONT, fill=color)


def header(img, text):
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, img.width, 28], fill=(0, 0, 0))
    d.text((8, 4), text, font=FONT, fill=(255, 255, 255))


def top_view(ev, size=480):
    img = Image.new("RGB", (size, size), (25, 25, 25))
    d = ImageDraw.Draw(img)
    T = lambda f, l: (size / 2 - l * 72, size - 20 - f * 72)  # 앞 f, 왼쪽 l(m) → 화소
    for m in range(1, 7):
        y = size - 20 - m * 72
        d.line([0, y, size, y], fill=(60, 60, 60))
        d.text((4, y - 18), f"{m}m", font=FONT_S, fill=(150, 150, 150))
    cam = T(0, 0)
    d.polygon([cam, (cam[0] - 9, cam[1] + 14), (cam[0] + 9, cam[1] + 14)], fill=(255, 255, 255))
    for (c, h), color, label in ((ev["track"]["footprint"], (80, 160, 255), "이전 프레임 물체"),
                                 (ot.footprint_of(ev["entry"]), (255, 90, 90), "이번 프레임 물체")):
        x1, y1 = T(c[0] + h[0], c[1] + h[1])
        x2, y2 = T(c[0] - h[0], c[1] - h[1])
        d.rectangle([min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)], outline=color, width=3)
        d.line([cam, T(c[0], c[1])], fill=color, width=1)
        d.text((max(x1, x2) + 6, (y1 + y2) / 2 - 10), label, font=FONT_S, fill=color)
    a, b = np.asarray(ev["track"]["footprint"][0]), np.asarray(ot.footprint_of(ev["entry"])[0])
    header(img, f"위에서 본 위치: 두 물체 중심 {np.linalg.norm(a - b):.1f}m 떨어짐")
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--sessions", nargs="+", required=True)
    ap.add_argument("--max", type=int, default=8)
    a = ap.parse_args()
    Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
    base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in E.ObstacleConfig.__dataclass_fields__}
    events = []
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
        tracker = LoggingTracker(Y["obstacle_track_iou"], Y["obstacle_track_dist_m"], 3.0, 1, Y["obstacle_track_split_m"])
        pipe.tracker = tracker
        frames = {}
        for seq, r in enumerate(recs):
            depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
            oc = r["obstacle_config"]
            items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y.get("track_id"),
                          depth=core.estimate_depth(depth, y["box_xyxy"], E.ARGS)) for y in (r.get("yolo") or [])]
            tracker.frame = seq
            frames[seq] = (folder, r)
            pipe.run(depth, [float(v) for v in r["camera_k"]], items,
                     dict(camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"], camera_roll_deg=oc["camera_roll_deg"]),
                     r.get("frame_sequence", seq), r["stamp_ns"] / 1e9)
        for ev in tracker.events:
            if ev["track"]["frame"] is not None:
                ev.update(session=sess, frames=frames)
                events.append(ev)
        print(sess, "막은 짝", len(tracker.events), flush=True)
    # 같은 프레임 중복은 하나만, 두 물체 거리 큰 순
    seen, picked = set(), []
    for ev in sorted(events, key=lambda e: -np.linalg.norm(np.asarray(e["track"]["footprint"][0]) - np.asarray(ot.footprint_of(e["entry"])[0]))):
        key = (ev["session"], ev["frame"])
        if key in seen:
            continue
        seen.add(key)
        picked.append(ev)
        if len(picked) >= a.max:
            break
    rows = []
    for ev in picked:
        folder, prev = ev["frames"][ev["track"]["frame"]]
        _, cur = ev["frames"][ev["frame"]]
        dt = (cur["stamp_ns"] - prev["stamp_ns"]) / 1e9
        img_prev = Image.fromarray(cv2.cvtColor(cv2.imread(os.path.join(folder, prev["rgb_file"])), cv2.COLOR_BGR2RGB))
        img_cur = Image.fromarray(cv2.cvtColor(cv2.imread(os.path.join(folder, cur["rgb_file"])), cv2.COLOR_BGR2RGB))
        tid, new_id = ev["track_id"], ev["entry"].get("obstacle_track_id")
        draw_box(img_prev, ev["track"]["box"], (80, 160, 255), f"o{tid}  {ev['track']['position'][2]:.1f}m")
        header(img_prev, f"{ev['session'][:15]}  이전 프레임 (번호 o{tid})")
        draw_box(img_cur, ev["entry"]["box_xyxy"], (255, 90, 90), f"{ev['entry']['position'][2]:.1f}m")
        header(img_cur, f"{dt:.1f}초 뒤  예전: o{tid}로 이어짐 → 지금: 다른 번호")
        rows.append(np.hstack([np.asarray(img_prev), np.asarray(img_cur), np.asarray(top_view(ev))]))
    cv2.imwrite(a.out, cv2.cvtColor(np.vstack(rows), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 82])
    print("그림", a.out, "장면", len(rows), "전체 막은 짝", len(events))


if __name__ == "__main__":
    main()
