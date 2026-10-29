"""고정 카메라 연속 프레임에서 박스가 흔들리는 원인 측정.
1) 깊이 시간 잡음: 픽셀별(4px 간격) 깊이의 프레임 간 표준편차를 거리별로, 깊이가 있다 없다 하는 픽셀 비율.
2) 박스 흔들림: 바닥 고정·나누기 끔으로 같은 덩어리(IoU≥0.5로 이어짐)의 박스 테두리 좌표 표준편차(px),
   그리고 테두리가 바뀐 프레임에서 박스 끝을 만든 점이 '한두 점짜리 가장자리'인지.
예: python3 jitter_cause.py ~/amr_rag_test/live10hz"""
import json
from dataclasses import replace
from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stability_sim import base_config  # noqa: E402
from amr_vision import obstacles as ob  # noqa: E402
from amr_vision.obstacle_tracks import box_iou  # noqa: E402

folder = Path(sys.argv[1]).expanduser()
meta = json.loads((folder / "frames.json").read_text())
k = meta["k"]
depths = np.stack([cv2.imread(str(folder / f"{f['index']:04d}_depth.png"), cv2.IMREAD_UNCHANGED)[::4, ::4].astype(np.float32) * 0.001
                   for f in meta["frames"]])
valid = depths > 0
always = valid.all(0)
some = valid.any(0) & ~always
z = np.where(valid, depths, np.nan)
med, std = np.nanmedian(z, 0), np.nanstd(z, 0)
print(f"== 깊이 시간 잡음 ({len(depths)}장, 카메라 고정)")
for lo, hi in ((0.3, 1), (1, 2), (2, 3), (3, 4), (4, 5)):
    m = always & (med >= lo) & (med < hi)
    if m.any():
        print(f"   {lo}~{hi}m: 픽셀 {int(m.sum())}개, 프레임 간 표준편차 중앙 {np.median(std[m]) * 100:.1f}cm, 90% {np.percentile(std[m], 90) * 100:.1f}cm")
print(f"   깊이가 있다 없다 하는 픽셀: 화면의 {100 * some.mean():.1f}% (항상 있음 {100 * always.mean():.1f}%)")

# 박스 흔들림: 바닥 고정, 나누기 끔, 장착값은 앞 10장으로 추정
base = base_config()
est = [e for e in (ob.estimate_mount(d[...] if False else cv2.imread(str(folder / f"{f['index']:04d}_depth.png"), cv2.IMREAD_UNCHANGED).astype(np.float32) * 0.001,
                                     k, base, seed=f["index"]) for f in meta["frames"][:10]) if e]
mount = ob.combine_mount(est, 4, .03, 2.)
config = replace(base, camera_height_m=mount["camera_height_m"], camera_pitch_deg=mount["camera_pitch_deg"],
                 camera_roll_deg=mount["camera_roll_deg"], floor_mode="fixed", split_enable=False).validate()
tracks = []  # [ [box,...] ]
for f in meta["frames"]:
    depth = cv2.imread(str(folder / f"{f['index']:04d}_depth.png"), cv2.IMREAD_UNCHANGED).astype(np.float32) * 0.001
    res = ob.detect_obstacles(depth, k, config, seed=f["index"])
    for c in res["clusters"]:
        best = max(tracks, key=lambda t: box_iou(t[-1], c["box_xyxy"]), default=None)
        if best is not None and box_iou(best[-1], c["box_xyxy"]) >= .5:
            best.append(c["box_xyxy"])
        else:
            tracks.append([c["box_xyxy"]])
print("== 박스 테두리 흔들림 (바닥 고정·나누기 끔, 40장 이상 이어진 덩어리)")
for t in sorted(tracks, key=len, reverse=True):
    if len(t) < 40:
        break
    b = np.array(t)
    s = b.std(0)
    w, h = np.median(b[:, 2] - b[:, 0]), np.median(b[:, 3] - b[:, 1])
    print(f"   박스 {int(w)}x{int(h)}px ({len(t)}장): 왼 {s[0]:.1f} 위 {s[1]:.1f} 오른 {s[2]:.1f} 아래 {s[3]:.1f}px | "
          f"한 변이 4px↑ 바뀐 프레임 {int((np.abs(np.diff(b, axis=0)) >= 4).any(1).sum())}/{len(t) - 1}")
