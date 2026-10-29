"""기록에서 AMR 자리 박스(나누기 켬, 최소 높이 0.05)가 있는 프레임을 시간 간격을 두고 골라
RGB 원본을 out_dir에 복사하고 boxes.json({파일명: 박스})을 쓴다. 확인용 잘라낸 모음 그림(check.png)도 만든다.
예: python3 pick_amr_views.py --out-dir <폴더> --per-session 5 <세션> ..."""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import shutil
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organized_seg import ROOT  # noqa: E402
from compare_sessions import final_boxes  # noqa: E402
sys.path.insert(0, str(ROOT / "scripts"))
from review_scene_records import recompute  # noqa: E402
from amr_vision import obstacles as ob  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("sessions", nargs="+", type=Path)
parser.add_argument("--out-dir", type=Path, required=True)
parser.add_argument("--per-session", type=int, default=5)
parser.add_argument("--clean", type=float, default=None,
                    help="등록 비교와 같은 여백(10%)으로 자른 범위에서 다른 장애물·YOLO 박스가 차지하는 비율이 이 값을 넘으면 뺌")
args = parser.parse_args()


def padded(box, pad=0.1):
    x1, y1, x2, y2 = box
    w, h = x2 - x1, y2 - y1
    return [x1 - w * pad, y1 - h * pad, x2 + w * pad, y2 + h * pad]


def overlaps(a, b):
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])
args.out_dir.mkdir(parents=True, exist_ok=True)
boxes_json, tiles = {}, []
for folder in args.sessions:
    folder = folder.expanduser()
    found = []
    for p in sorted(folder.glob("*_scene.json")):
        try:
            r = json.loads(p.read_text())
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
        base, _ = recompute(r, raw)
        config = replace(base, min_height_m=0.05, split_enable=True).validate()
        boxes = final_boxes(r, ob.detect_obstacles(raw.astype(np.float32) * r["depth_16u_scale_m"], r["camera_k"], config,
                                                   seed=r["frame_sequence"])["clusters"])
        amr = [b for b in boxes if 3.0 <= b["nearest_m"] <= 4.8 and b["box_xyxy"][0] >= 330 and
               b["box_xyxy"][2] - b["box_xyxy"][0] >= 60 and b["box_xyxy"][3] - b["box_xyxy"][1] >= 28 and
               b["box_xyxy"][3] > 270 and b["box_xyxy"][1] < 330]
        if amr:
            best = max(amr, key=lambda b: (b["box_xyxy"][2] - b["box_xyxy"][0]) * (b["box_xyxy"][3] - b["box_xyxy"][1]))
            if args.clean is not None:
                rx1, ry1, rx2, ry2 = (int(round(v)) for v in padded(best["box_xyxy"]))
                region = np.zeros((480, 640), bool)
                region[max(0, ry1):ry2, max(0, rx1):rx2] = True
                cover = np.zeros_like(region)
                for o in [b["box_xyxy"] for b in boxes if b is not best] + [y["box_xyxy"] for y in r["yolo"]]:
                    ox1, oy1, ox2, oy2 = (int(v) for v in o)
                    cover[oy1:oy2, ox1:ox2] = True
                if (region & cover).sum() / max(region.sum(), 1) > args.clean:
                    continue
            found.append((r, best))
    picks = [found[i] for i in np.linspace(0, len(found) - 1, min(args.per_session, len(found))).astype(int)] if found else []
    for r, b in picks:
        name = f"cam_{folder.name[9:15]}_{r['frame_sequence']}.png"
        shutil.copy(folder / r["rgb_file"], args.out_dir / name)
        boxes_json[name] = [float(v) for v in b["box_xyxy"]]
        rgb = cv2.imread(str(folder / r["rgb_file"]))
        x1, y1, x2, y2 = (int(round(v)) for v in padded(b["box_xyxy"]))  # 등록 비교와 같은 여백 10%로 잘린 모습
        crop = cv2.resize(rgb[max(0, y1):y2, max(0, x1):x2], (240, 100))
        cv2.putText(crop, name[4:-4], (3, 14), cv2.FONT_HERSHEY_SIMPLEX, .4, (255, 255, 255), 1)
        tiles.append(crop)
    print(f"{folder.name}: AMR 박스 있는 프레임 {len(found)}개 중 {len(picks)}장 선택")
(args.out_dir / "boxes.json").write_text(json.dumps(boxes_json, indent=1))
if tiles:
    while len(tiles) % 5:
        tiles.append(np.zeros_like(tiles[0]))
    cv2.imwrite(str(args.out_dir.parent / "check_amr_views.png"), np.vstack([np.hstack(tiles[i:i + 5]) for i in range(0, len(tiles), 5)]))
