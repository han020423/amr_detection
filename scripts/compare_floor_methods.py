"""바닥 찾기 방식 비교(기록 다시 계산): band / all(Pires식) / 직전 바닥 이어 쓰기.

예: python3 scripts/compare_floor_methods.py ~/amr_vision_records/<세션> ... [--out result.json]
지표(프레임 수):
  ok       : 바닥을 찾음(ransac) 또는 이어 찾음(tracked)
  held     : 못 찾아 직전 평면 유지 / fallback: 장착값 대체
  floor→obs: 실제 바닥 점(기준 평면 ±3cm)이 장애물 덩어리에 200개 이상 들어감
  erased   : 기준 평면보다 10cm 이상 높은 점이 바닥으로 지워짐 200개 이상(장애물 놓침)
기준 평면:
  --fixed d,pitch,roll 을 주면 그 고정 평면(고정 장착 세션, 카메라 광학 좌표 기준).
  없으면 프레임마다 높이 범위를 넓힌 band 탐색(0.55±0.35m, 수평 기준 25°, 300회)으로 찾은 평면(손 시험용, 덜 확실).
  처음 쓴 "모든 점 + 25°" 기준은 벽이 많은 장면에서 다른 면을 잡아 버렸다(고정 세션에서 ±20° 이상 흔들림).
주의: 기록은 1초 1장이라 노드(최대 10Hz)보다 프레임 사이 변화가 크다. 이어 쓰기 시험은 hold를 2.5초로 둔다.
"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "artifacts/AMR_IPC_INT8_WBF_RAG/src/amr_vision"))
from amr_vision import obstacles as ob  # noqa: E402

NAMES = {"camera_height_m", "camera_pitch_deg", "camera_roll_deg"}
METHODS = {
    "A band ±6° (현재)": dict(),
    "B all ±6°": dict(floor_search="all"),
    "C all ±20°": dict(floor_search="all", ransac_max_tilt_deg=20.0),
    "D band ±6° + 이어쓰기": dict(floor_tracking=True, floor_hold_s=2.5),
    "E all ±20° + 이어쓰기": dict(floor_search="all", ransac_max_tilt_deg=20.0, floor_tracking=True, floor_hold_s=2.5),
}
MOUNTS = {"설정 0.55m·0°(기록 당시)": dict(), "명목 0.35m·위5°": dict(camera_height_m=0.35, camera_pitch_deg=-5.0)}


def base_config(record):
    s = record["obstacle_config"]
    keys = {f.name for f in ob.ObstacleConfig.__dataclass_fields__.values()}
    values = {(k if k in NAMES else k[len("obstacle_"):]): v for k, v in s.items()}
    return ob.ObstacleConfig(**{k: v for k, v in values.items() if k in keys})


def truth_plane(points, config, fixed=None):
    """기준 바닥 평면 (normal, d) — 카메라 광학 좌표 기준."""
    if fixed is not None:
        d, pitch, roll = fixed
        return ob.level_rotation(pitch, roll).T @ ob.UP, d
    wide = replace(config, floor_search="band", camera_height_m=0.55, camera_pitch_deg=0.0, camera_roll_deg=0.0,
                   ransac_height_tolerance_m=0.35, ransac_max_tilt_deg=25.0, ransac_iterations=300)
    plane = ob.fit_floor(points, wide, np.random.default_rng(0))
    return None if plane is None else plane[:2]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sessions", nargs="+", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--fixed", type=lambda s: tuple(float(v) for v in s.split(",")),
                        help="고정 기준 평면 d,pitch,roll (예: 0.373,-14.1,-0.5)")
    parser.add_argument("--mount", action="append", default=[],
                        help="추가 장착 설정 이름=높이,pitch (예: 정확값=0.37,-14.1)")
    args = parser.parse_args()
    for item in args.mount:
        name, values = item.rsplit("=", 1)
        h, p = (float(v) for v in values.split(","))
        MOUNTS[name] = dict(camera_height_m=h, camera_pitch_deg=p)
    report = {}
    for folder in args.sessions:
        folder = folder.expanduser()
        records = sorted((json.loads(p.read_text()) for p in folder.glob("*_scene.json")), key=lambda r: r["stamp_ns"])
        frames = []
        for r in records:
            raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
            depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
            frames.append((r, depth))
        report[folder.name] = {}
        for mount_name, mount in MOUNTS.items():
            for method_name, method in METHODS.items():
                counts = dict(ok=0, held=0, fallback=0, floor_obs=0, erased=0, frames=len(frames), ms=[])
                prior = None
                for r, depth in frames:
                    config = replace(base_config(r), **mount, **method).validate()
                    t = r["stamp_ns"] / 1e9
                    started = time.perf_counter()
                    res = ob.detect_obstacles(depth, r["camera_k"], config, seed=r["frame_sequence"], debug=True,
                                              prior=prior, time_s=t)
                    counts["ms"].append((time.perf_counter() - started) * 1000)
                    floor = res["floor"]
                    if floor["source"] in ("ransac", "tracked"):
                        counts["ok"] += 1
                        prior = dict(floor["plane"], time_s=t)
                    counts["held"] += floor["source"] == "held"
                    counts["fallback"] += floor["source"] == "fixed_fallback"
                    # 기준 평면은 카메라 광학 좌표에서 비교한다(debug 배열과 같은 점 순서).
                    points, _, _ = ob.back_project(depth, r["camera_k"], config.stride)
                    truth = truth_plane(points, config, args.fixed)
                    if truth is None:
                        continue
                    true_above = points @ truth[0] + truth[1]
                    d = res["debug"]
                    in_range = (d["forward"] >= config.min_range_m) & (d["forward"] <= config.max_range_m)
                    counts["floor_obs"] += int(((np.abs(true_above) <= 0.03) & (d["cluster"] >= 0)).sum()) >= 200
                    counts["erased"] += int((in_range & (true_above > 0.10) & (true_above < config.max_height_m)
                                             & (d["above"] < config.min_height_m)).sum()) >= 200
                counts["ms"] = round(float(np.median(counts["ms"])), 1)
                report[folder.name][f"{mount_name} | {method_name}"] = counts
                print(f"{folder.name[:15]} {mount_name:18s} {method_name:22s} ok {counts['ok']:3d}/{counts['frames']:3d} "
                      f"held {counts['held']:3d} fallback {counts['fallback']:3d} | 바닥→장애물 {counts['floor_obs']:3d} "
                      f"장애물→바닥 {counts['erased']:3d} | {counts['ms']}ms", flush=True)
    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
