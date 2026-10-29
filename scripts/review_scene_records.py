"""amr_vision 기록 모드(_scene.json + _rgb.png + _depth.png) 요약과 확인용 그림.

예: python3 scripts/review_scene_records.py ~/amr_vision_records/<세션> --out reports/.../record_review
- summary.json: 바닥 추정·장애물 수·클래스·처리 시간 통계
- <세션>_sheet_XX.png: 고른 프레임의 RGB(박스) + 깊이(박스) 나란히, 여러 장 격자
- <세션>_frames/: 모든 프레임 개별 그림(--all)
기록 영상·박스는 노드 내부(정방향) 좌표 그대로다. 깊이 색: 가까울수록 빨강, 무효 검정.

가운데 칸(바닥 판정): 기록된 깊이·K·설정·seed(frame_sequence)로 장애물 계산을 다시 해서 점마다 칠한다.
  초록=바닥(바닥 위 높이 < obstacle_min_height_m), 보라=높이 상한 초과(천장 등), 파랑=거리 범위 밖,
  노랑=범위 안이지만 덩어리에 못 든 점(잡음·작은 덩어리), 주황=장애물 덩어리, 칠 없음=깊이 없음.
다시 계산한 바닥 판정·덩어리 수가 기록과 같은지 summary.json의 reproduced 항목에 적는다.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "artifacts/AMR_IPC_INT8_WBF_RAG/src/amr_vision"))
from amr_vision.obstacles import ObstacleConfig, detect_obstacles  # noqa: E402

COLORS = {"yolo": (0, 220, 0), "obstacle": (0, 165, 255), "registered": (255, 0, 255)}
POINT_COLORS = dict(floor=(0, 200, 0), high=(200, 0, 200), out=(200, 120, 0), loose=(0, 230, 230), cluster=(0, 140, 255))


def recompute(record, raw):
    """노드와 같은 입력·설정·seed로 장애물 계산을 다시 한다."""
    s = record["obstacle_config"]
    names = {"camera_height_m", "camera_pitch_deg", "camera_roll_deg"}
    config = ObstacleConfig(**{key if key in names else key[len("obstacle_"):]: value for key, value in s.items()})
    depth = raw.astype(np.float32) * record["depth_16u_scale_m"]
    # 직전 바닥 이어 쓰기를 켠 기록은 그때 쓴 직전 평면(floor_prior)을 같이 넘겨야 같은 결과가 나온다.
    return config, detect_obstacles(depth, record["camera_k"], config.validate(), seed=record["frame_sequence"], debug=True,
                                    prior=record.get("floor_prior"), time_s=record["stamp_ns"] / 1e9)


def floor_view(rgb, config, result):
    d = result["debug"]
    labels = np.full(d["u"].shape, "", object)
    in_range = (d["forward"] >= config.min_range_m) & (d["forward"] <= config.max_range_m)
    labels[~in_range] = "out"
    labels[in_range & (d["above"] < config.min_height_m)] = "floor"
    labels[in_range & (d["above"] > config.max_height_m)] = "high"
    labels[d["keep"]] = "loose"
    labels[d["cluster"] >= 0] = "cluster"
    paint = np.zeros_like(rgb)
    mask = np.zeros(rgb.shape[:2], bool)
    step = config.stride
    for name, color in POINT_COLORS.items():
        for u, v in zip(d["u"][labels == name], d["v"][labels == name]):
            paint[v:v + step, u:u + step] = color
            mask[v:v + step, u:u + step] = True
    view = (rgb * .35).astype(np.uint8)
    view[mask] = (rgb[mask] * .35 + paint[mask] * .65).astype(np.uint8)
    counts = Counter(labels)
    text = " ".join(f"{k}={counts.get(k, 0)}" for k in POINT_COLORS)
    cv2.rectangle(view, (0, 0), (view.shape[1], 22), (0, 0, 0), -1)
    cv2.putText(view, text, (5, 16), cv2.FONT_HERSHEY_SIMPLEX, .42, (255, 255, 255), 1)
    return view, counts


def kind(class_id):
    return "obstacle" if class_id == "obstacle" else "registered" if class_id.startswith("registered:") else "yolo"


def depth_view(raw, scale, max_m=5.0):
    meters = raw.astype(np.float32) * scale
    valid = meters > 0
    norm = np.clip(meters / max_m, 0, 1)
    view = cv2.applyColorMap(np.uint8((1 - norm) * 255), cv2.COLORMAP_JET)
    view[~valid] = 0
    return view


def render(folder, record):
    """반환: (RGB+박스 | 바닥 판정 | 깊이+박스) 그림, 다시 계산 결과가 기록과 같은지."""
    rgb = cv2.imread(str(folder / record["rgb_file"]))
    raw = cv2.imread(str(folder / record["depth_file"]), cv2.IMREAD_UNCHANGED)
    depth = depth_view(raw, record["depth_16u_scale_m"])
    config, result = recompute(record, raw)
    floor_panel, _ = floor_view(rgb, config, result)
    same = (result["floor"]["source"] == record["floor"]["source"] and
            abs(result["floor"]["camera_height_m"] - record["floor"]["camera_height_m"]) < 1e-6 and
            [c["box_xyxy"] for c in result["clusters"]] == [c["box_xyxy"] for c in record["clusters"]])
    for canvas in (rgb, depth):
        for d in record["detections"]:
            x1, y1, x2, y2 = (int(round(v)) for v in d["box_xyxy"])
            color = COLORS[kind(d["class_id"])]
            p = d["position_xyz"]
            dist = f" {np.linalg.norm(p):.2f}m" if p and None not in p else ""
            label = ("obs" if d["class_id"] == "obstacle" else d["class_id"]) + dist
            cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)
            cv2.putText(canvas, label, (x1 + 3, max(14, y1 + 14)), cv2.FONT_HERSHEY_SIMPLEX, .45, (0, 0, 0), 3)
            cv2.putText(canvas, label, (x1 + 3, max(14, y1 + 14)), cv2.FONT_HERSHEY_SIMPLEX, .45, color, 1)
    floor = record["floor"]
    text = (f"#{record['frame_sequence']} floor={floor['source']} h={floor['camera_height_m']:.2f}m "
            + (f"tilt={floor['tilt_deg']:.1f}deg " if floor.get("tilt_deg") is not None else "")
            + f"clusters={len(record['clusters'])} rot={record.get('image_rotation_deg', 'n/a')}")
    cv2.rectangle(rgb, (0, 0), (rgb.shape[1], 22), (0, 0, 0), -1)
    cv2.putText(rgb, text, (5, 16), cv2.FONT_HERSHEY_SIMPLEX, .45, (255, 255, 255), 1)
    return np.hstack([rgb, floor_panel, depth]), same


def stats(values):
    values = [v for v in values if v is not None]
    if not values:
        return None
    a = np.asarray(values, float)
    return dict(n=len(a), min=round(float(a.min()), 3), median=round(float(np.median(a)), 3),
                p90=round(float(np.percentile(a, 90)), 3), max=round(float(a.max()), 3))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sessions", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--per-sheet", type=int, default=8)
    parser.add_argument("--sheets", type=int, default=2)
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    summary = {}
    for folder in args.sessions:
        folder = folder.expanduser()
        records = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*_scene.json"))]
        if not records:
            summary[folder.name] = dict(frames=0)
            continue
        classes = Counter(d["class_id"] for r in records for d in r["detections"])
        summary[folder.name] = dict(
            frames=len(records),
            seconds=round((records[-1]["stamp_ns"] - records[0]["stamp_ns"]) / 1e9, 1),
            image_rotation_deg=Counter(str(r.get("image_rotation_deg", "n/a")) for r in records),
            floor_source=Counter(r["floor"]["source"] for r in records),
            floor_height_m=stats([r["floor"]["camera_height_m"] for r in records if r["floor"]["source"] == "ransac"]),
            floor_tilt_deg=stats([r["floor"]["tilt_deg"] for r in records]),
            floor_inliers=stats([r["floor"]["inliers"] for r in records if r["floor"]["source"] == "ransac"]),
            clusters_per_frame=stats([len(r["clusters"]) for r in records]),
            merged_into_yolo=sum(c.get("merged_into") is not None for r in records for c in r["clusters"]),
            detections_by_class=dict(classes.most_common()),
            obstacle_nearest_m=stats([c["nearest_m"] for r in records for c in r["clusters"] if c.get("merged_into") is None]),
            obstacle_height_top_m=stats([c["height_range_m"][1] for r in records for c in r["clusters"]]),
            kept_points=stats([r["obstacle_stats"]["kept_points"] for r in records]),
            valid_points=stats([r["obstacle_stats"]["valid_points"] for r in records]),
            obstacle_ms=stats([r["timing_ms"]["obstacle_ms"] for r in records]),
            yolo_ms=stats([r["timing_ms"]["yolo_ms"] for r in records]),
            source_age_ms=stats([r["timing_ms"]["source_age_ms"] for r in records]))
        pick = set(np.linspace(0, len(records) - 1, min(len(records), args.per_sheet * args.sheets)).round().astype(int))
        target = args.out / f"{folder.name}_frames"
        if args.all:
            target.mkdir(exist_ok=True)
        frames, same_count = [], 0
        for i, r in enumerate(records):
            image, same = render(folder, r)
            same_count += same
            if i in pick:
                frames.append(image)
            if args.all:
                cv2.imwrite(str(target / f"{r['frame_sequence']:06d}.jpg"), image, [cv2.IMWRITE_JPEG_QUALITY, 85])
        summary[folder.name]["reproduced"] = dict(same=same_count, frames=len(records))
        for s in range(0, len(frames), args.per_sheet):
            sheet = cv2.resize(np.vstack(frames[s:s + args.per_sheet]), None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
            cv2.imwrite(str(args.out / f"{folder.name}_sheet_{s // args.per_sheet + 1:02d}.png"), sheet)
    (args.out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
