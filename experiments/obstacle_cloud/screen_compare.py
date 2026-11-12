"""위아래로 쌓인 덩어리 합치기 전·후를 노드 로컬 화면 창(show_window)과 같은 그림으로 낸다(2026-11-12).
노드와 같은 그리기 함수를 그대로 쓴다: legacy_core.draw_frame(RGB + 컬러 깊이, YOLO 박스) + VisionNode.draw_scene
(바닥 초록·벽 파랑 칠, 장애물 주황 2D 박스 'obstacle 거리', 벽 'WALL 폭'). 처리는 eval_unify.Pipeline(현재 vision.yaml).
한 장 = 위: 전(stack_merge_overlap 0), 아래: 후(지정 값). 각 줄은 창과 같은 1280×480(왼쪽 RGB, 오른쪽 깊이).
인자: --session <기록 폴더> --out <폴더> --seq 84 115 ... [--overlap 0.4]
"""
import argparse
import glob
import json
import os
import types

import cv2
import numpy as np
import yaml
from PIL import Image, ImageDraw, ImageFont

from amr_vision import legacy_core as core
from amr_vision.node import VisionNode
import eval_unify as E

FONT = ImageFont.truetype("/mnt/c/Windows/Fonts/malgunbd.ttf", 22)


def screen(pipe, r, folder, seq, title):
    color = cv2.imread(os.path.join(folder, r["rgb_file"]))
    depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
    oc = r["obstacle_config"]
    items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y.get("track_id"),
                  depth=core.estimate_depth(depth, y["box_xyxy"], E.ARGS)) for y in (r.get("yolo") or [])]
    pipe.run(depth, [float(v) for v in r["camera_k"]], items, dict(camera_height_m=oc["camera_height_m"],
             camera_pitch_deg=oc["camera_pitch_deg"], camera_roll_deg=oc["camera_roll_deg"]), r.get("frame_sequence", seq), r["stamp_ns"] / 1e9)
    L = pipe.last
    res, cfg = L["res"], L["cfg"]
    d = res["debug"]
    h, w = depth.shape
    reference = core.estimate_depth(depth, (w / 2 - 25, h / 2 - 25, w / 2 + 25, h / 2 + 25), E.ARGS)
    canvas = core.draw_frame(color, depth, items, reference, E.ARGS, False)
    on_floor = np.abs(d["above"]) <= cfg.ransac_distance_m
    floor_pixels = (d["u"][on_floor], d["v"][on_floor], cfg.stride)
    entries = [dict(o, kind="obstacle") for o in L["obs"]] + \
              [dict(kind="wall", box_xyxy=wl["box_xyxy"], width_m=wl["width_m"]) for wl in res["walls"]]
    fake = types.SimpleNamespace(scene_preview=(0, entries, res.get("wall_pixels"), floor_pixels))
    VisionNode.draw_scene(fake, canvas, 0, w)
    img = Image.fromarray(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
    dr = ImageDraw.Draw(img)
    tw = dr.textlength(title, font=FONT)
    dr.rectangle([img.width - tw - 24, 0, img.width, 34], fill=(0, 0, 0))
    dr.text((img.width - tw - 12, 4), title, font=FONT, fill=(255, 255, 255))
    return img, len(L["obs"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seq", type=int, nargs="+", required=True)
    ap.add_argument("--overlap", type=float, default=0.4)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
    base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in E.ObstacleConfig.__dataclass_fields__}
    recs = sorted((json.load(open(p)) for p in glob.glob(os.path.join(a.session, "*_scene.json"))), key=lambda r: r["stamp_ns"])
    t0 = recs[0]["stamp_ns"] / 1e9
    before = E.Pipeline(dict(E.settings("new", Y), obstacle_stack_merge_overlap=0.0), base)
    after = E.Pipeline(dict(E.settings("new", Y), obstacle_stack_merge_overlap=a.overlap), base)
    want = set(a.seq)
    for seq, r in enumerate(recs):
        t = r["stamp_ns"] / 1e9 - t0
        top, nb = screen(before, r, a.session, seq, f"전 · {t:.0f}초")
        bottom, na = screen(after, r, a.session, seq, f"후 · {t:.0f}초")
        if seq not in want:
            continue
        sheet = Image.new("RGB", (top.width, top.height * 2 + 8), (255, 120, 30))
        sheet.paste(top, (0, 0))
        sheet.paste(bottom, (0, top.height + 8))
        sheet.save(os.path.join(a.out, f"s{seq:03d}.jpg"), quality=82)
        print(seq, f"{t:.0f}초", nb, "→", na, flush=True)


if __name__ == "__main__":
    main()
