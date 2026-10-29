"""나누기 켠 상태에서 최소 높이 0.05 vs 0.10: 책상+AMR 붙음, 박스 수, AMR 자리 박스 높이(납작해지는지).
AMR 자리 = 정면 장면 오른쪽(x1≥330), 3~4.8m, 박스 아래가 270px 아래. 예: python3 compare_min_height_split.py <세션> ..."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organized_seg import ROOT  # noqa: E402
from compare_sessions import final_boxes, desk_amr  # noqa: E402
sys.path.insert(0, str(ROOT / "scripts"))
from review_scene_records import recompute  # noqa: E402
from amr_vision import obstacles as ob  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("sessions", nargs="+", type=Path)
args = parser.parse_args()
for folder in args.sessions:
    folder = folder.expanduser()
    s = {h: dict(boxes=0, both=0, amr=0, heights=[]) for h in (0.05, 0.10)}
    n = 0
    for p in sorted(folder.glob("*_scene.json")):
        try:
            r = json.loads(p.read_text())
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        n += 1
        raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
        base, _ = recompute(r, raw)
        depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
        for h in s:
            config = replace(base, min_height_m=h, split_enable=True).validate()
            res = ob.detect_obstacles(depth, r["camera_k"], config, seed=r["frame_sequence"])
            boxes = final_boxes(r, res["clusters"])
            s[h]["boxes"] += len(boxes)
            kind = desk_amr(boxes)
            if kind:
                s[h][kind] += 1
            for b in boxes:
                x1, y1, x2, y2 = b["box_xyxy"]
                if 3.0 <= b["nearest_m"] <= 4.8 and x1 >= 330 and x2 - x1 >= 40 and y2 > 270 and y1 < 330:
                    s[h]["heights"].append(y2 - y1)
    print(f"== {folder.name} ({n}장, 나누기 켬)")
    for h, x in s.items():
        hh = np.array(x["heights"]) if x["heights"] else np.zeros(1)
        print(f"   최소 높이 {h:.2f}: 박스 {x['boxes'] / n:.1f}/프레임 | 책상+AMR 한 박스 {x['both']:3d} / AMR 따로 {x['amr']:3d} | "
              f"AMR 자리 박스 높이 중앙 {np.median(hh):.0f}px (24px 미만 {int((hh < 24).sum())}/{len(x['heights'])})")
