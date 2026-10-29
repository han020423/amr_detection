"""등록 비교 점수 분리: AMR 자리 박스 vs 그 밖의 장애물 박스(24px 이상)의 갤러리 최고 점수 분포. 나누기 켬, 최소 높이 --min-height.
기준값 후보별로 AMR 인식 수 / 다른 물체 오인식 수. 예: python3 score_separation.py <세션> <모델> <갤러리> --min-height 0.05"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organized_seg import ROOT  # noqa: E402
from compare_sessions import final_boxes  # noqa: E402
sys.path.insert(0, str(ROOT / "scripts"))
from review_scene_records import recompute  # noqa: E402
from amr_vision import obstacles as ob  # noqa: E402
from amr_vision.embedding import Embedder, crop_box  # noqa: E402
from amr_vision.registry import load_gallery  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("session", type=Path)
parser.add_argument("model")
parser.add_argument("gallery")
parser.add_argument("--min-height", type=float, default=0.05)
args = parser.parse_args()
folder = args.session.expanduser()
embedder = Embedder(args.model, "intel:cpu", 2)
gallery = load_gallery(args.gallery, embedder.identity, 0.1)
amr_scores, other = [], []  # other: (top1 이름, 점수)
other_amr = []  # 다른 장애물인데 our_amr 0.5 이상: (프레임, 박스, 거리, 점수, rgb 파일)
for p in sorted(folder.glob("*_scene.json")):
    try:
        r = json.loads(p.read_text())
    except (json.JSONDecodeError, UnicodeDecodeError):
        continue
    raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
    rgb = cv2.imread(str(folder / r["rgb_file"]))
    base, _ = recompute(r, raw)
    config = replace(base, min_height_m=args.min_height, split_enable=True).validate()
    boxes = final_boxes(r, ob.detect_obstacles(raw.astype(np.float32) * r["depth_16u_scale_m"], r["camera_k"], config,
                                               seed=r["frame_sequence"])["clusters"])
    boxes = [b for b in boxes if min(b["box_xyxy"][2] - b["box_xyxy"][0], b["box_xyxy"][3] - b["box_xyxy"][1]) >= 24]
    if not boxes:
        continue
    vecs, _ = embedder.embed([crop_box(rgb, b["box_xyxy"], 0.1) for b in boxes])
    for b, top in zip(boxes, gallery.search(vecs, 1)):
        x1, y1, x2, y2 = b["box_xyxy"]
        is_amr = 3.0 <= b["nearest_m"] <= 4.8 and x1 >= 330 and x2 - x1 >= 40 and y2 > 270 and y1 < 330
        (amr_scores.append(top[0]) if is_amr else other.append(top[0]))
        if not is_amr and top[0][0] == "our_amr" and top[0][1] >= .5:
            other_amr.append((r["frame_sequence"], [int(v) for v in b["box_xyxy"]], round(b["nearest_m"], 1), round(top[0][1], 2),
                              str(folder / r["rgb_file"])))
print(f"{folder.name}, 최소 높이 {args.min_height}: AMR 자리 박스 {len(amr_scores)}개, 그 밖 장애물 박스 {len(other)}개")
for th in (0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60, 0.65):
    hit = sum(1 for n, s in amr_scores if n == "our_amr" and s >= th)
    wrong = [(n, round(s, 2)) for n, s in other if s >= th]
    names = {}
    for n, _ in wrong:
        names[n] = names.get(n, 0) + 1
    print(f"  기준 {th:.2f}: AMR 인식 {hit}/{len(amr_scores)} | 다른 장애물이 등록 물체로 인식 {len(wrong)}/{len(other)} {names}")
if other_amr:
    print(f"다른 장애물인데 our_amr 0.5 이상 {len(other_amr)}개 예:")
    for x in other_amr[:12]:
        print("  ", x[:4])
    tiles = []
    for fs, box, dist, score, rgb_path in other_amr[:12]:
        view = cv2.imread(rgb_path)
        x1, y1, x2, y2 = box
        cv2.rectangle(view, (x1, y1), (x2, y2), (255, 0, 255), 2)
        cv2.putText(view, f"#{fs} our_amr {score} {dist}m", (5, 20), cv2.FONT_HERSHEY_SIMPLEX, .6, (255, 255, 255), 2)
        tiles.append(cv2.resize(view, (320, 240)))
    while len(tiles) % 4:
        tiles.append(np.zeros_like(tiles[0]))
    cv2.imwrite(str(Path(__file__).resolve().parent / "out/other_as_amr.png"),
                np.vstack([np.hstack(tiles[i:i + 4]) for i in range(0, len(tiles), 4)]))
