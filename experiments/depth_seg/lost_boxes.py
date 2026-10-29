"""grid 설정에서 사라지는 박스 확인: voxel(지금) 최종 박스 중 grid 최종 박스와 겹침이 거의 없는 것(IoU<0.1, 포함<0.5).
거리·크기 분포와 예시 그림. 예: python3 lost_boxes.py <세션> --a 2 --k 0.003 --min-points 120 --out lost.png"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organized_seg import ROOT, grid_segments  # noqa: E402
from compare_sessions import as_clusters, final_boxes  # noqa: E402
sys.path.insert(0, str(ROOT / "scripts"))
from review_scene_records import recompute  # noqa: E402
from amr_vision import obstacles as ob  # noqa: E402
from amr_vision.scene import intersection, area  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("session", type=Path)
parser.add_argument("--a", type=float, default=2.0)
parser.add_argument("--k", type=float, default=0.003)
parser.add_argument("--min-points", type=int, default=120)
parser.add_argument("--min-voxels", type=int, default=0)
parser.add_argument("--min-height", type=float, default=0.10)
parser.add_argument("--out")
args = parser.parse_args()
folder = args.session.expanduser()
lost, examples, total = [], [], 0
for p in sorted(folder.glob("*_scene.json")):
    try:
        r = json.loads(p.read_text())
    except (json.JSONDecodeError, UnicodeDecodeError):
        continue
    raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
    base, _ = recompute(r, raw)
    config = replace(base, min_height_m=args.min_height).validate()
    depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
    points, u, v = ob.back_project(depth, r["camera_k"], config.stride)
    res = ob.detect_obstacles(depth, r["camera_k"], config, seed=r["frame_sequence"], debug=True)
    d = res["debug"]
    groups = grid_segments(points, u, v, d["keep"] & (d["wall"] < 0), config.stride, r["camera_k"][0], args.a, args.k, None, args.min_points,
                           args.min_voxels, config.voxel_m)
    vox = final_boxes(r, res["clusters"])
    grid = final_boxes(r, as_clusters(groups, u, v, points, d["above"], d["forward"], config.stride))
    total += len(vox)
    frame_lost = []
    cover = np.zeros((480, 640), bool)  # grid 박스들을 합친 영역(나뉜 경우를 사라짐으로 세지 않게)
    for g in grid:
        x1, y1, x2, y2 = (int(round(x)) for x in g["box_xyxy"])
        cover[y1:y2, x1:x2] = True
    for b in vox:
        x1, y1, x2, y2 = (int(round(x)) for x in b["box_xyxy"])
        best = cover[y1:y2, x1:x2].mean() if (y2 > y1 and x2 > x1) else 0
        if best < .5:
            frame_lost.append(b)
            x1, y1, x2, y2 = b["box_xyxy"]
            lost.append((b["nearest_m"], x2 - x1, y2 - y1, r["frame_sequence"]))
    if frame_lost and len(examples) < 6:
        view = cv2.imread(str(folder / r["rgb_file"]))
        for g in grid:
            cv2.rectangle(view, tuple(int(x) for x in g["box_xyxy"][:2]), tuple(int(x) for x in g["box_xyxy"][2:]), (0, 200, 0), 2)
        for b in frame_lost:
            cv2.rectangle(view, tuple(int(x) for x in b["box_xyxy"][:2]), tuple(int(x) for x in b["box_xyxy"][2:]), (0, 0, 255), 2)
            cv2.putText(view, f"{b['nearest_m']:.1f}m", (int(b["box_xyxy"][0]), max(14, int(b["box_xyxy"][1]) - 3)),
                        cv2.FONT_HERSHEY_SIMPLEX, .45, (0, 0, 255), 1)
        cv2.putText(view, f"#{r['frame_sequence']} red=lost(voxel only) green=grid", (5, 18), cv2.FONT_HERSHEY_SIMPLEX, .5, (255, 255, 255), 2)
        examples.append(view)
dist = np.array([x[0] for x in lost]) if lost else np.zeros(0)
print(f"{folder.name}: voxel 최종 박스 {total}개 중 grid에서 사라짐 {len(lost)}개 ({100 * len(lost) / max(total, 1):.1f}%)")
if lost:
    print(f"  거리 분포: <2m {int((dist < 2).sum())}, 2~3.5m {int(((dist >= 2) & (dist < 3.5)).sum())}, 3.5m↑ {int((dist >= 3.5).sum())}")
    for x in sorted(lost, key=lambda x: -x[1] * x[2])[:8]:
        print(f"  #{x[3]} {x[0]:.1f}m {int(x[1])}x{int(x[2])}px")
if args.out and examples:
    while len(examples) % 3:
        examples.append(np.zeros_like(examples[0]))
    cv2.imwrite(args.out, cv2.resize(np.vstack([np.hstack(examples[i:i + 3]) for i in range(0, len(examples), 3)]), None, fx=.5, fy=.5))
