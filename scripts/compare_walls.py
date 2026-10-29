"""벽 구분(obstacle wall_enable) 전후 비교. 기록을 기록 당시 설정으로 다시 계산한다.

예: python3 scripts/compare_walls.py ~/amr_vision_records/<세션> ... --out-dir <폴더> [--render 6]
지표: 벽 수/프레임, 벽 점 비율, YOLO·겹침 합치기 뒤 장애물 박스 수/프레임(노드와 같은 순서), 벽 처리 시간.
그림: 왼쪽 기존, 오른쪽 벽 구분(벽 점 파랑 칠, 벽 박스 회색, 장애물 주황, YOLO 초록).
"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_scene_records import recompute  # noqa: E402
from amr_vision import obstacles as ob, scene  # noqa: E402

MAX_AREA, MAX_SPAN = .25 * 640 * 480, 1.5  # vision.yaml nested_merge_* 기본값


def boxes(r, res):
    items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"],
                  track_id=y["track_id"], depth=dict(z_m=y["depth_z_m"])) for y in r["yolo"]]
    yolo, obstacles = scene.merge(items, res["clusters"], r["camera_k"], r.get("merge_min_overlap", 0.5))
    return yolo, scene.merge_nested(obstacles, .8, .3, MAX_AREA, MAX_SPAN)


def draw(rgb, yolo, obstacles, walls, debug, title):
    view = rgb.copy()
    if debug is not None:
        mask = debug["wall"] >= 0
        for du in range(2):
            for dv in range(2):
                uu = np.clip(debug["u"][mask] + du, 0, 639); vv = np.clip(debug["v"][mask] + dv, 0, 479)
                view[vv, uu] = (.5 * view[vv, uu] + .5 * np.array([255, 120, 0])).astype(np.uint8)
    for e in walls:
        x1, y1, x2, y2 = (int(v) for v in e["box_xyxy"])
        cv2.rectangle(view, (x1, y1), (x2, y2), (160, 160, 160), 2)
        cv2.putText(view, f"wall {e['width_m']:.1f}m", (x1 + 2, min(476, y2 - 4)), cv2.FONT_HERSHEY_SIMPLEX, .42,
                    (200, 200, 200), 1, cv2.LINE_AA)
    for e in yolo:
        x1, y1, x2, y2 = (int(v) for v in e["box_xyxy"])
        cv2.rectangle(view, (x1, y1), (x2, y2), (0, 220, 0), 2)
    for e in obstacles:
        x1, y1, x2, y2 = (int(v) for v in e["box_xyxy"])
        cv2.rectangle(view, (x1, y1), (x2, y2), (0, 165, 255), 2)
        cv2.putText(view, f"{e['nearest_m']:.1f}m", (x1 + 2, max(14, y1 + 14)), cv2.FONT_HERSHEY_SIMPLEX, .42,
                    (0, 165, 255), 1, cv2.LINE_AA)
    cv2.rectangle(view, (0, 0), (640, 22), (0, 0, 0), -1)
    cv2.putText(view, title, (5, 16), cv2.FONT_HERSHEY_SIMPLEX, .5, (255, 255, 255), 1)
    return view


def load_records(folder):
    """읽을 수 없는(쓰다 끊긴) 기록은 건너뛰고 개수를 알린다."""
    records, broken = [], 0
    for p in folder.glob("*_scene.json"):
        try:
            records.append(json.loads(p.read_text()))
        except (json.JSONDecodeError, UnicodeDecodeError):
            broken += 1
    if broken:
        print(f"   ({folder.name}: 읽을 수 없는 기록 {broken}개 건너뜀)")
    return sorted(records, key=lambda r: r["stamp_ns"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sessions", nargs="+", type=Path)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--render", type=int, default=6)
    parser.add_argument("--min-width", type=float, default=ob.ObstacleConfig.wall_min_width_m)
    parser.add_argument("--min-height", type=float, default=ob.ObstacleConfig.wall_min_height_m)
    parser.add_argument("--tag", default="")
    args = parser.parse_args()
    for folder in args.sessions:
        folder = folder.expanduser()
        records = load_records(folder)
        before = after = wall_count = wall_points = kept_points = 0
        ms, base_ms, renders = [], [], []
        for r in records:
            raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
            config, _ = recompute(r, raw)
            depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
            common = dict(seed=r["frame_sequence"], prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
            old = ob.detect_obstacles(depth, r["camera_k"], config, **common)
            wall_config = replace(config, wall_enable=True, wall_min_width_m=args.min_width,
                                  wall_min_height_m=args.min_height).validate()
            new = ob.detect_obstacles(depth, r["camera_k"], wall_config, debug=True, **common)
            yolo, old_boxes = boxes(r, old)
            _, new_boxes = boxes(r, new)
            before += len(old_boxes); after += len(new_boxes); wall_count += len(new["walls"])
            wall_points += new["stats"].get("wall_points", 0); kept_points += new["stats"]["kept_points"]
            ms.append(new["stats"]["obstacle_ms"]); base_ms.append(old["stats"]["obstacle_ms"])
            renders.append((new["stats"].get("wall_points", 0), r, yolo, old_boxes, new_boxes, new))
        n = len(records)
        print(f"== {folder.name} ({n}장) 벽 {wall_count/n:.1f}개/프레임, 장애물 후보 점 중 벽 {100*wall_points/max(kept_points,1):.0f}% | "
              f"장애물 박스/프레임 {before/n:.1f} → {after/n:.1f} | 처리 중앙 {np.median(base_ms):.1f} → {np.median(ms):.1f}ms "
              f"(p90 {np.percentile(ms, 90):.1f}ms) | 벽 있는 프레임 {sum(1 for x in renders if x[5]['walls'])}/{n}")
        if args.out_dir:
            args.out_dir.mkdir(parents=True, exist_ok=True)
            picks = sorted(renders, key=lambda x: -x[0])
            # 벽 점이 많은 프레임 절반 + 고르게 뽑은 프레임 절반
            chosen = picks[:args.render // 2] + renders[::max(1, n // max(1, args.render - args.render // 2))][:args.render - args.render // 2]
            rows = []
            for _, r, yolo, old_boxes, new_boxes, new in chosen:
                rgb = cv2.imread(str(folder / r["rgb_file"]))
                rows.append(np.hstack([draw(rgb, yolo, old_boxes, [], None, f"#{r['frame_sequence']} before: {len(old_boxes)} boxes"),
                                       draw(rgb, yolo, new_boxes, new["walls"], new["debug"],
                                            f"#{r['frame_sequence']} wall: {len(new['walls'])} walls, {len(new_boxes)} boxes")]))
            cv2.imwrite(str(args.out_dir / f"{folder.name}_walls{args.tag}.png"),
                        cv2.resize(np.vstack(rows), None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA))


if __name__ == "__main__":
    main()
