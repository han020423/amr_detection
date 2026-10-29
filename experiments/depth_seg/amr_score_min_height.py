"""나누기 켬 + 최소 높이 0.05 vs 0.10: AMR 자리 박스를 잘라 등록 갤러리(our_amr) 점수 비교.
예: python3 amr_score_min_height.py <세션> <모델폴더> <갤러리폴더>"""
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

folder, model, gallery_dir = Path(sys.argv[1]).expanduser(), sys.argv[2], sys.argv[3]
embedder = Embedder(model, "intel:cpu", 2)
gallery = load_gallery(gallery_dir, embedder.identity, 0.1)
amr_rows = gallery.row_object == gallery.names.index("our_amr")
scores = {0.05: [], 0.10: []}
top1 = {0.05: [], 0.10: []}
for p in sorted(folder.glob("*_scene.json")):
    try:
        r = json.loads(p.read_text())
    except (json.JSONDecodeError, UnicodeDecodeError):
        continue
    raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
    rgb = cv2.imread(str(folder / r["rgb_file"]))
    base, _ = recompute(r, raw)
    depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
    for h in scores:
        config = replace(base, min_height_m=h, split_enable=True).validate()
        boxes = final_boxes(r, ob.detect_obstacles(depth, r["camera_k"], config, seed=r["frame_sequence"])["clusters"])
        amr = [b for b in boxes if 3.0 <= b["nearest_m"] <= 4.8 and b["box_xyxy"][0] >= 330 and
               b["box_xyxy"][2] - b["box_xyxy"][0] >= 40 and b["box_xyxy"][3] > 270 and b["box_xyxy"][1] < 330]
        if not amr:
            continue
        b = max(amr, key=lambda b: b["box_xyxy"][2] - b["box_xyxy"][0])
        vec, _ = embedder.embed([crop_box(rgb, b["box_xyxy"], 0.1)])
        scores[h].append(float(np.max(vec[0] @ gallery.embeddings[amr_rows].T)))
        top1[h].append(gallery.search(vec, 1)[0][0][0])
for h in scores:
    s = np.array(scores[h])
    print(f"최소 높이 {h:.2f}: AMR 박스 {len(s)}개, our_amr 점수 중앙 {np.median(s):.3f} (90% {np.percentile(s, 90):.3f}), "
          f"0.5 이상 {int((s >= .5).sum())}개, 1위가 our_amr {sum(1 for t in top1[h] if t == 'our_amr')}개")
