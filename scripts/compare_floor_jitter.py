"""바닥 흔들림 대책 비교(고정 장착 기록, 기록 다시 계산).

원인(analyze_floor_jitter.py): 카메라가 위로 약 14° 들려 바닥이 앞 1.1~1.5m 짧은 띠만 보인다. 그 띠를 지나는
기울기가 조금씩 다른 평면들의 inlier 수가 거의 같아(예: 1346 vs 1340) RANSAC 표본에 따라 평면이 시소처럼 기운다.
→ 카메라 위치 높이 0.32~0.45m, 앞 4m 바닥 높이 ±5cm 흔들림.

비교 방식:
  A 현재: 장착 기준 ±6° 안 평면, RANSAC 60회
  B ±2° / C ±1°: 기울기 허용만 줄임
  D 높이만: 기울기는 장착 추정값(수평 좌표의 위쪽) 그대로, 바닥 높이만 매 프레임 1차원으로 찾음
     (바닥 후보 높이의 1cm 히스토그램 최빈 구간 → ±3cm 안 점의 평균). 리프트 높이 변화는 따라가고 기울기 변화는 못 따라감.
기준 평면: 각 기록의 장착 추정값(자동 추정, 5프레임 일치). 고정 장착이라 실제 바닥은 변하지 않는다.
지표:
  높이 흔들림: 프레임별 카메라 위치 바닥 높이 5~95%, 이웃 프레임 차 최대
  앞 2m·4m 바닥 오차: 기준 평면 대비 그 위치 바닥 높이 차 |·|의 95%
  바닥 새는 점: 기준 ±3cm 바닥 점 중 추정 높이 ≥ min_height(장애물 후보가 됨), 범위 안. 프레임당 평균
  물체 지우는 점: 기준 높이 10cm~max_height 점 중 추정 높이 < min_height(바닥으로 지워짐). 프레임당 평균
  seed 흔들림: 지정 프레임을 seed 40개로 → 바닥 높이 범위
예: python3 scripts/compare_floor_jitter.py ~/amr_vision_records/<세션> ... [--seed-frame 세션이름:번호 ...]
"""
import argparse
from dataclasses import replace
import json
import math
from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_scene_records import recompute  # noqa: E402
from amr_vision import obstacles as ob  # noqa: E402


def floor_height_only(level, config):
    """기울기는 장착값 그대로(수평 좌표 위쪽 UP), 높이만 찾는다. 반환 (normal, d, inliers) 또는 None."""
    y = level[np.abs(config.camera_height_m - level[:, 1]) <= config.ransac_height_tolerance_m, 1]
    if len(y) < config.ransac_min_points:
        return None
    bins = np.arange(y.min(), y.max() + .02, .01)
    hist, edges = np.histogram(y, bins)
    # 3칸(3cm) 창 합이 가장 큰 곳 = 바닥 높이 후보
    window = np.convolve(hist, np.ones(3, int), mode="same")
    center = edges[int(np.argmax(window))] + .005
    inlier = y[np.abs(y - center) <= config.ransac_distance_m]
    if len(inlier) < config.ransac_min_points:
        return None
    return ob.UP, float(inlier.mean()), len(inlier)  # 수평 좌표에서 바닥 위 높이 = -Y + d


METHODS = {
    "A 현재 ±6°": lambda level, c, rng: ob.fit_floor(level, c, rng),
    "B ±2°": lambda level, c, rng: ob.fit_floor(level, replace(c, ransac_max_tilt_deg=2.0), rng),
    "C ±1°": lambda level, c, rng: ob.fit_floor(level, replace(c, ransac_max_tilt_deg=1.0), rng),
    "D 높이만": lambda level, c, rng: floor_height_only(level, c),
}


def load(folder):
    records = []
    for p in folder.glob("*_scene.json"):
        try:
            records.append(json.loads(p.read_text()))
        except (json.JSONDecodeError, UnicodeDecodeError):
            pass
    return sorted(records, key=lambda r: r["stamp_ns"])


def prepare(folder, r):
    raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
    config, _ = recompute(r, raw)
    depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
    points, _, _ = ob.back_project(depth, r["camera_k"], config.stride)
    level = points @ ob.level_rotation(config.camera_pitch_deg, config.camera_roll_deg).T.astype(np.float32)
    return config, level


def plane_height_at(plane, forward):
    """수평 좌표 앞 forward m, 좌우 0 위치에서 평면 바닥의 Y(아래 +)."""
    normal, d = np.asarray(plane[0], float), plane[1]
    # normal·(0, Y, f) + d = 0 → Y = -(d + n_z f) / n_y
    return -(d + normal[2] * forward) / normal[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sessions", nargs="+", type=Path)
    parser.add_argument("--seed-frame", action="append", default=[], help="세션폴더이름:frame_sequence")
    args = parser.parse_args()
    truth_up = ob.UP  # 기준: 기록 장착값(수평 좌표의 위쪽, 높이 = 설정 카메라 높이)
    for folder in args.sessions:
        folder = folder.expanduser()
        records = [r for r in load(folder) if r["mount"]["state"] == "ok"]  # 장착 추정이 끝난 프레임만
        if not records:
            print(f"== {folder.name}: 장착 추정 완료 프레임 없음, 건너뜀")
            continue
        prepared = [prepare(folder, r) for r in records]
        mount = records[0]["obstacle_config"]
        print(f"== {folder.name} ({len(records)}장) 기준 장착 {mount['camera_height_m']:.3f}m pitch {mount['camera_pitch_deg']:.1f}°")
        for name, method in METHODS.items():
            heights, err2, err4, leak, erase, found = [], [], [], [], [], 0
            for r, (config, level) in zip(records, prepared):
                plane = method(level, config, np.random.default_rng(r["frame_sequence"]))
                if plane is None:
                    continue
                found += 1
                normal, d = np.asarray(plane[0], float), float(plane[1])
                heights.append(d)
                truth_d = config.camera_height_m
                for forward, bucket in ((2.0, err2), (4.0, err4)):
                    bucket.append(abs(plane_height_at((normal, d), forward) - truth_d))
                above = level @ normal + d
                true_above = level @ truth_up + truth_d
                in_range = (level[:, 2] >= config.min_range_m) & (level[:, 2] <= config.max_range_m)
                leak.append(int((in_range & (np.abs(true_above) <= .03) & (above >= config.min_height_m)).sum()))
                erase.append(int((in_range & (true_above > .10) & (true_above < config.max_height_m)
                                  & (above < config.min_height_m)).sum()))
            h = np.array(heights)
            print(f"   {name:9s} 찾음 {found:3d}/{len(records)} | 높이 5~95% {np.percentile(h, 5):.3f}~{np.percentile(h, 95):.3f}m "
                  f"이웃 차 최대 {np.abs(np.diff(h)).max() * 100:4.1f}cm | 바닥 오차 95% 2m {np.percentile(err2, 95) * 100:4.1f}cm "
                  f"4m {np.percentile(err4, 95) * 100:4.1f}cm | 바닥 새는 점 {np.mean(leak):6.1f} 물체 지우는 점 {np.mean(erase):6.1f}")
    for item in args.seed_frame:
        name, sequence = item.rsplit(":", 1)
        folder = next(f.expanduser() for f in args.sessions if f.name == name)
        r = next(r for r in load(folder) if r["frame_sequence"] == int(sequence))
        config, level = prepare(folder, r)
        line = []
        for method_name, method in METHODS.items():
            d = [p[1] for p in (method(level, config, np.random.default_rng(s)) for s in range(40)) if p is not None]
            line.append(f"{method_name} {min(d):.3f}~{max(d):.3f}m")
        print(f"seed 40개 #{sequence}: " + " | ".join(line))


if __name__ == "__main__":
    main()
