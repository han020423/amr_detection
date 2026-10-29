"""세션 전체 비교: voxel(지금) vs grid(화면 격자 연결), 최소 높이 0.05/0.10. 노드와 같은 후처리
(YOLO 합치기 → 겹친 박스 합치기 → 짧은 변 12px 미만 제외) 뒤 최종 박스 기준.
지표: 박스/프레임, 정면 장면에서 책상+AMR 한 박스 / AMR 따로(09:40·10:01 같은 자리 기준), 처리 시간.
예: python3 compare_sessions.py ~/amr_vision_records/<세션> ... [--a 3 --k 0.004]"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organized_seg import ROOT, grid_segments  # noqa: E402
sys.path.insert(0, str(ROOT / "scripts"))
from review_scene_records import recompute  # noqa: E402
from amr_vision import obstacles as ob, scene  # noqa: E402


def as_clusters(groups, u, v, points, above, forward, stride):
    out = []
    for m in groups:
        d = np.linalg.norm(points[m], axis=1)
        i = int(np.argmin(d))
        out.append(dict(box_xyxy=[float(u[m].min()), float(v[m].min()), float(u[m].max() + stride), float(v[m].max() + stride)],
                        nearest_xyz=[float(x) for x in points[m][i]], nearest_m=float(d[i]), points=len(m), voxels=len(m),
                        height_range_m=[float(above[m].min()), float(above[m].max())],
                        forward_range_m=[float(forward[m].min()), float(forward[m].max())]))
    return sorted(out, key=lambda c: c["nearest_m"])


def final_boxes(r, clusters):
    items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"],
                  track_id=y["track_id"], depth=dict(z_m=y["depth_z_m"])) for y in r["yolo"]]
    _, obs = scene.merge(items, clusters, r["camera_k"], r.get("merge_min_overlap", .5))
    obs = scene.merge_nested(obs, .8, .3, .25 * 640 * 480, 1.5)
    return [o for o in obs if min(o["box_xyxy"][2] - o["box_xyxy"][0], o["box_xyxy"][3] - o["box_xyxy"][1]) >= 12]


def desk_amr(boxes):
    """정면 장면 판정(desk_amr.py와 같은 기준): 'both' 한 박스 / 'amr' 따로 / None 해당 없음."""
    sel = [(o["box_xyxy"][0], o["box_xyxy"][2]) for o in boxes
           if 3.0 <= o["nearest_m"] <= 4.8 and o["box_xyxy"][3] > 270 and o["box_xyxy"][1] < 320]
    if any(x1 < 330 and x2 > 430 for x1, x2 in sel):
        return "both"
    if any(x1 >= 350 and x2 <= 480 and x2 - x1 >= 40 for x1, x2 in sel):
        return "amr"
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sessions", nargs="+", type=Path)
    parser.add_argument("--a", type=float, default=3.0)
    parser.add_argument("--k", type=float, default=0.004)
    parser.add_argument("--min-points", type=int, default=40)
    parser.add_argument("--min-voxels", type=int, default=0, help=">0이면 점 수 대신 7cm 칸 수로 크기 기준")
    args = parser.parse_args()
    for folder in args.sessions:
        folder = folder.expanduser()
        records = []
        for p in sorted(folder.glob("*_scene.json")):
            try:
                records.append(json.loads(p.read_text()))
            except (json.JSONDecodeError, UnicodeDecodeError):
                pass
        stats = {}
        for h in (.05, .10):
            for method in ("voxel", "grid"):
                stats[(h, method)] = dict(boxes=0, both=0, amr=0, ms=[])
        for r in records:
            raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
            base, _ = recompute(r, raw)
            depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
            points, u, v = ob.back_project(depth, r["camera_k"], base.stride)
            for h in (.05, .10):
                config = replace(base, min_height_m=h).validate()
                t0 = time.perf_counter()
                res = ob.detect_obstacles(depth, r["camera_k"], config, seed=r["frame_sequence"], debug=True)
                voxel_ms = (time.perf_counter() - t0) * 1000
                d = res["debug"]
                t1 = time.perf_counter()
                groups = grid_segments(points, u, v, d["keep"] & (d["wall"] < 0), config.stride, r["camera_k"][0],
                                       args.a, args.k, None, args.min_points, args.min_voxels, config.voxel_m)
                grid_clusters = as_clusters(groups, u, v, points, d["above"], d["forward"], config.stride)
                grid_ms = (time.perf_counter() - t1) * 1000
                for method, clusters, ms in (("voxel", res["clusters"], voxel_ms), ("grid", grid_clusters, grid_ms)):
                    boxes = final_boxes(r, clusters)
                    s = stats[(h, method)]
                    s["boxes"] += len(boxes); s["ms"].append(ms)
                    kind = desk_amr(boxes)
                    if kind:
                        s[kind] += 1
        n = len(records)
        size = f"min_voxels={args.min_voxels}" if args.min_voxels else f"min_points={args.min_points}"
        print(f"== {folder.name} ({n}장)  [grid a={args.a} k={args.k} {size}]")
        for (h, method), s in stats.items():
            print(f"   최소 높이 {h:.2f} {method:5s}: 박스 {s['boxes'] / n:.1f}/프레임 | 책상+AMR 한 박스 {s['both']:3d} / AMR 따로 {s['amr']:3d} "
                  f"| {'장애물 전체' if method == 'voxel' else '나누기만'} 중앙 {np.median(s['ms']):.0f}ms")


if __name__ == "__main__":
    main()
