"""겹친 장애물 박스 합치기(scene.merge_nested) 전후 비교(기록 다시 계산, 1번 설정 적용).

예: python3 scripts/compare_nested_merge.py ~/amr_vision_records/<세션> ... --out-dir <폴더> [--render 6]
지표: YOLO와 합친 뒤 남은 장애물 박스 수/프레임, 겹친 박스쌍(작은 박스 80%↑가 다른 박스 안)/프레임,
합쳐진 묶음의 앞 거리 폭(크면 거리가 다른 것끼리 합쳐졌을 수 있음). 그림: 합치기가 많이 일어난 프레임.
"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_scene_records import recompute  # noqa: E402
from compare_cluster_settings import nested_pairs  # noqa: E402
from amr_vision import obstacles as ob, scene  # noqa: E402

OPTION1 = dict(stride=2, voxel_min_points=2, voxel_min_points_far=1, far_range_m=2.5)


def draw(rgb, yolo, obstacles, title):
    view = rgb.copy()
    for e in yolo:
        x1, y1, x2, y2 = (int(v) for v in e["box_xyxy"])
        cv2.rectangle(view, (x1, y1), (x2, y2), (0, 220, 0), 2)
    for e in obstacles:
        x1, y1, x2, y2 = (int(v) for v in e["box_xyxy"])
        color = (255, 0, 255) if e.get("merged_obstacles", 1) > 1 else (0, 165, 255)
        cv2.rectangle(view, (x1, y1), (x2, y2), color, 2)
        cv2.putText(view, f"{e['nearest_m']:.1f}m" + (f" x{e['merged_obstacles']}" if e.get("merged_obstacles", 1) > 1 else ""),
                    (x1 + 2, max(14, y1 + 14)), cv2.FONT_HERSHEY_SIMPLEX, .42, color, 1, cv2.LINE_AA)
    cv2.rectangle(view, (0, 0), (640, 22), (0, 0, 0), -1)
    cv2.putText(view, title, (5, 16), cv2.FONT_HERSHEY_SIMPLEX, .5, (255, 255, 255), 1)
    return view


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sessions", nargs="+", type=Path)
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--render", type=int, default=6, help="세션마다 합치기가 많은 프레임 몇 장을 그릴지")
    parser.add_argument("--min-overlap", type=float, default=0.8)
    parser.add_argument("--depth-margin", type=float, default=0.3)
    parser.add_argument("--max-area-ratio", type=float, default=None, help="흡수하는 박스의 최대 면적(영상 대비)")
    parser.add_argument("--max-span", type=float, default=None, help="흡수하는 박스의 최대 앞 거리 폭(m)")
    parser.add_argument("--tag", default="", help="그림 파일 이름 뒤에 붙일 이름")
    args = parser.parse_args()
    max_area = args.max_area_ratio * 640 * 480 if args.max_area_ratio else None
    for folder in args.sessions:
        folder = folder.expanduser()
        records = sorted((json.loads(p.read_text()) for p in folder.glob("*_scene.json")), key=lambda r: r["stamp_ns"])
        before = after = pairs_before = pairs_after = 0
        spans, ms, renders = [], [], []
        for r in records:
            raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
            base, _ = recompute(r, raw)
            config = replace(base, **OPTION1).validate()
            depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
            res = ob.detect_obstacles(depth, r["camera_k"], config, seed=r["frame_sequence"],
                                      prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
            items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"],
                          track_id=y["track_id"], depth=dict(z_m=y["depth_z_m"])) for y in r["yolo"]]
            yolo, obstacles = scene.merge(items, res["clusters"], r["camera_k"], r.get("merge_min_overlap", 0.5))
            started = time.perf_counter()
            merged = scene.merge_nested(obstacles, args.min_overlap, args.depth_margin, max_area, args.max_span)
            ms.append((time.perf_counter() - started) * 1000)
            before += len(obstacles); after += len(merged)
            pairs_before += nested_pairs(obstacles, args.min_overlap); pairs_after += nested_pairs(merged, args.min_overlap)
            for m in merged:
                if m["merged_obstacles"] > 1:
                    spans.append(m["forward_range_m"][1] - m["forward_range_m"][0])
            renders.append((len(obstacles) - len(merged), r, yolo, obstacles, merged))
        n = len(records)
        spans = np.array(spans) if spans else np.zeros(1)
        print(f"== {folder.name} ({n}장)  장애물 박스/프레임 {before/n:.1f} → {after/n:.1f} | 겹친 박스쌍/프레임 "
              f"{pairs_before/n:.1f} → {pairs_after/n:.1f} | 합쳐진 묶음 {len(spans) if spans.any() else 0}개, 앞 거리 폭 중앙 "
              f"{np.median(spans):.2f}m 최대 {spans.max():.2f}m (1.5m↑ {int((spans > 1.5).sum())}개) | {np.median(ms):.2f}ms")
        if args.out_dir:
            args.out_dir.mkdir(parents=True, exist_ok=True)
            rows = []
            for _, r, yolo, obstacles, merged in sorted(renders, key=lambda x: -x[0])[:args.render]:
                rgb = cv2.imread(str(folder / r["rgb_file"]))
                rows.append(np.hstack([draw(rgb, yolo, obstacles, f"#{r['frame_sequence']} before: {len(obstacles)} boxes"),
                                       draw(rgb, yolo, merged, f"#{r['frame_sequence']} after: {len(merged)} boxes")]))
            if rows:
                cv2.imwrite(str(args.out_dir / f"{folder.name}_nested_merge{args.tag}.png"),
                            cv2.resize(np.vstack(rows), None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA))


if __name__ == "__main__":
    main()
