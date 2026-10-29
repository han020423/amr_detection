"""바닥 추정 흔들림 분석.

1) 세션 시계열: 기록에 남은 프레임별 바닥(높이·기울기·출처)의 흩어짐.
   예: python3 scripts/analyze_floor_jitter.py series ~/amr_vision_records/<세션> ...
2) 한 프레임 seed 반복: 같은 입력에서 RANSAC이 고르는 평면들을 모아 무리별로 나누고,
   각 평면의 inlier 수(전체 후보 기준)·바닥 점이 놓인 앞 거리·화면 위치를 비교, 그림으로 칠한다.
   예: python3 scripts/analyze_floor_jitter.py seeds ~/amr_vision_records/<세션> <frame_sequence> --out a.png
"""
import argparse
import json
import math
from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_scene_records import recompute  # noqa: E402
from amr_vision import obstacles as ob  # noqa: E402


def load(folder):
    records = []
    for p in folder.glob("*_scene.json"):
        try:
            records.append(json.loads(p.read_text()))
        except (json.JSONDecodeError, UnicodeDecodeError):
            pass
    return sorted(records, key=lambda r: r["stamp_ns"])


def series(folders):
    for folder in folders:
        records = load(folder.expanduser())
        h = np.array([r["floor"]["camera_height_m"] for r in records])
        tilt = np.array([r["floor"]["tilt_deg"] if r["floor"]["tilt_deg"] is not None else np.nan for r in records])
        sources = {}
        for r in records:
            sources[r["floor"]["source"]] = sources.get(r["floor"]["source"], 0) + 1
        med = np.median(h)
        dh = np.abs(np.diff(h))
        print(f"== {folder.name} ({len(h)}장) 출처 {sources}")
        print(f"   높이 중앙 {med:.3f}m, 5~95% {np.percentile(h, 5):.3f}~{np.percentile(h, 95):.3f}m, "
              f"중앙에서 3cm↑ {int((np.abs(h - med) > .03).sum())}장, 5cm↑ {int((np.abs(h - med) > .05).sum())}장 | "
              f"이웃 프레임 차 중앙 {np.median(dh) * 100:.1f}cm 최대 {dh.max() * 100:.1f}cm | 기울기 {np.nanmin(tilt):.1f}~{np.nanmax(tilt):.1f}°")


def plane_angles(normal):
    """수평 좌표 바닥 법선 → (앞뒤 기울기, 좌우 기울기) 도. 위쪽 법선 (0,-1,0)이 0,0."""
    nx, ny, nz = normal
    return math.degrees(math.atan2(nz, -ny)), math.degrees(math.atan2(nx, -ny))


def seeds(folder, sequence, n, out):
    folder = folder.expanduser()
    record = next(r for r in load(folder) if r["frame_sequence"] == sequence)
    raw = cv2.imread(str(folder / record["depth_file"]), cv2.IMREAD_UNCHANGED)
    config, _ = recompute(record, raw)
    depth = raw.astype(np.float32) * record["depth_16u_scale_m"]
    points, u, v = ob.back_project(depth, record["camera_k"], config.stride)
    level = points @ ob.level_rotation(config.camera_pitch_deg, config.camera_roll_deg).T.astype(np.float32)
    band = np.abs(config.camera_height_m - level[:, 1]) <= config.ransac_height_tolerance_m
    print(f"#{sequence} 장착(설정) {config.camera_height_m:.3f}m pitch {config.camera_pitch_deg:.1f}° | 유효 점 {len(level)}, "
          f"바닥 후보(높이 ±{config.ransac_height_tolerance_m}m) {int(band.sum())}")
    planes = []
    for seed in range(n):
        plane = ob.fit_floor(level, config, np.random.default_rng(seed))
        if plane is not None:
            planes.append(plane)
    print(f"  {n}번 중 평면 찾음 {len(planes)}")
    # 같은 평면 무리: 높이 2cm·각도 1° 안이면 같은 무리
    groups = []
    for normal, d, inliers in planes:
        a = plane_angles(normal)
        for g in groups:
            if abs(g["d"] - d) < .02 and abs(g["a"][0] - a[0]) < 1 and abs(g["a"][1] - a[1]) < 1:
                g["count"] += 1
                break
        else:
            groups.append(dict(normal=normal, d=d, a=a, count=1))
    colors = [(0, 200, 0), (0, 0, 255), (255, 0, 0), (0, 200, 255), (255, 0, 255)]
    rgb = cv2.imread(str(folder / record["rgb_file"]))
    views = []
    for index, g in enumerate(sorted(groups, key=lambda g: -g["count"])[:5]):
        dist = level @ g["normal"] + g["d"]
        inlier = band & (np.abs(dist) <= config.ransac_distance_m)  # band 후보 중 inlier(RANSAC 점수와 같은 기준)
        fw = level[inlier, 2]
        resid = dist[inlier]
        print(f"  무리{index}: {g['count']:3d}번  높이 {g['d']:.3f}m  앞뒤 {g['a'][0]:+.2f}° 좌우 {g['a'][1]:+.2f}°  "
              f"inlier {int(inlier.sum())}  앞거리 {np.percentile(fw, 5):.2f}~{np.percentile(fw, 95):.2f}m "
              f"(중앙 {np.median(fw):.2f})  잔차 표준편차 {resid.std() * 100:.1f}cm")
        view = rgb.copy()
        view[v[inlier], u[inlier]] = colors[index]
        for du in range(1, config.stride):
            view[v[inlier], np.minimum(u[inlier] + du, 639)] = colors[index]
        cv2.putText(view, f"group{index} n={g['count']} h={g['d']:.3f} fwd{g['a'][0]:+.1f} side{g['a'][1]:+.1f}",
                    (5, 20), cv2.FONT_HERSHEY_SIMPLEX, .55, (255, 255, 255), 2)
        views.append(view)
    # 무리끼리 차이: 서로 다른 평면이 바닥 후보 점을 얼마나 나눠 갖는지
    if len(groups) >= 2:
        g0, g1 = sorted(groups, key=lambda g: -g["count"])[:2]
        for name, depth_m in (("1m", 1.0), ("2m", 2.0), ("3m", 3.0), ("4m", 4.0)):
            # 앞 depth_m 위치 바닥에서 두 평면의 높이 차
            p = np.array([0.0, g0["d"], depth_m])  # 첫 평면 위 대략의 바닥 점(수평 좌표 Y 아래가 +)
            diff = (p @ g1["normal"] + g1["d"]) - (p @ g0["normal"] + g0["d"])
            print(f"    앞 {name} 바닥에서 무리0·무리1 평면 높이 차 {diff * 100:+.1f}cm")
    if out and views:
        cv2.imwrite(out, cv2.resize(np.hstack(views[:3]), None, fx=.6, fy=.6))


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="mode", required=True)
    a = sub.add_parser("series")
    a.add_argument("sessions", nargs="+", type=Path)
    b = sub.add_parser("seeds")
    b.add_argument("session", type=Path)
    b.add_argument("sequence", type=int)
    b.add_argument("--n", type=int, default=100)
    b.add_argument("--out")
    args = parser.parse_args()
    if args.mode == "series":
        series(args.sessions)
    else:
        seeds(args.session, args.sequence, args.n, args.out)


if __name__ == "__main__":
    main()
