"""노드 코드(obstacles.split_touching, obstacle_split_enable)가 시험(hybrid)과 같은 결과인지 + 장애물 처리 시간.
최소 높이 0.10, 노드와 같은 후처리 뒤 최종 박스. 예: python3 verify_node_split.py <세션> ..."""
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
from show_tradeoffs import only_in  # noqa: E402
sys.path.insert(0, str(ROOT / "scripts"))
from review_scene_records import recompute  # noqa: E402
from amr_vision import obstacles as ob  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("sessions", nargs="+", type=Path)
args = parser.parse_args()
for folder in args.sessions:
    folder = folder.expanduser()
    s = {m: dict(boxes=0, both=0, amr=0, ms=[]) for m in ("off", "on")}
    lost = lost_far = n = 0
    split_ms = []
    for p in sorted(folder.glob("*_scene.json")):
        try:
            r = json.loads(p.read_text())
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        n += 1
        raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
        base, _ = recompute(r, raw)
        depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
        out = {}
        for m, on in (("off", False), ("on", True)):
            config = replace(base, min_height_m=0.10, split_enable=on).validate()
            res = ob.detect_obstacles(depth, r["camera_k"], config, seed=r["frame_sequence"])
            boxes = final_boxes(r, res["clusters"])
            out[m] = boxes
            s[m]["boxes"] += len(boxes); s[m]["ms"].append(res["stats"]["obstacle_ms"])
            kind = desk_amr(boxes)
            if kind:
                s[m][kind] += 1
            if on:
                split_ms.append(res["stats"].get("split_ms", 0))
        gone = only_in(out["off"], out["on"])
        lost += len(gone); lost_far += sum(1 for b in gone if b["nearest_m"] >= 3.5)
    print(f"== {folder.name} ({n}장)")
    for m, x in s.items():
        print(f"   나누기 {m:3s}: 박스 {x['boxes'] / n:.1f}/프레임 | 책상+AMR 한 박스 {x['both']:3d} / AMR 따로 {x['amr']:3d} | "
              f"장애물 처리 중앙 {np.median(x['ms']):.1f}ms p95 {np.percentile(x['ms'], 95):.1f}ms")
    print(f"   나누기 단계만 중앙 {np.median(split_ms):.1f}ms p95 {np.percentile(split_ms, 95):.1f}ms | 꺼짐 박스가 켬에서 사라짐 {lost} (3.5m↑ {lost_far})")
