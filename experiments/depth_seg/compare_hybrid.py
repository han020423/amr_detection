"""voxel(지금) / grid / hybrid(섞음) 비교. 최소 높이 0.10, 노드와 같은 후처리 뒤 최종 박스.
지표: 박스/프레임, 책상+AMR 한 박스 / AMR 따로, voxel에 있던 박스가 사라진 수(합친 영역 50% 미만), 3.5m↑ 손실, 처리 시간.
그림(--out-dir): show_tradeoffs가 고른 같은 프레임을 세 칸으로.
예: python3 compare_hybrid.py <세션> ... --out-dir out/hybrid [--big-voxels 20]"""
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
from compare_sessions import as_clusters, final_boxes, desk_amr  # noqa: E402
from show_tradeoffs import only_in, panel  # noqa: E402
from hybrid import grid_labels, split_clusters  # noqa: E402
sys.path.insert(0, str(ROOT / "scripts"))
from review_scene_records import recompute  # noqa: E402
from amr_vision import obstacles as ob  # noqa: E402

A, K, MIN_VOXELS, MIN_HEIGHT = 2.0, 0.003, 8, 0.10
SHOW = {"20261026_094004_8fd6cec1": [28, 79, 267, 637, 96, 303], "20261022_150820_bbe455f9": [492],
        "20261026_100144_879588fd": [194], "20261022_155939_87531b17": [431]}


def compute(folder, r, big_voxels):
    raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
    base, _ = recompute(r, raw)
    config = replace(base, min_height_m=MIN_HEIGHT).validate()
    depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
    points, u, v = ob.back_project(depth, r["camera_k"], config.stride)
    res = ob.detect_obstacles(depth, r["camera_k"], config, seed=r["frame_sequence"], debug=True)
    d = res["debug"]
    valid = d["keep"] & (d["wall"] < 0)
    fx = r["camera_k"][0]
    grid_groups = grid_segments(points, u, v, valid, config.stride, fx, A, K, None, 0, MIN_VOXELS, config.voxel_m)
    t0 = time.perf_counter()
    labels = grid_labels(points, u, v, valid, config.stride, fx, A, K)
    hyb_groups = split_clusters(points, d["cluster"], len(res["clusters"]), labels, config.voxel_m, big_voxels)
    hyb_ms = (time.perf_counter() - t0) * 1000
    vox_groups = [np.nonzero(d["cluster"] == i)[0] for i in range(len(res["clusters"]))]
    out = {}
    for name, groups in (("voxel", vox_groups), ("grid", grid_groups), ("hybrid", hyb_groups)):
        clusters = res["clusters"] if name == "voxel" else as_clusters(groups, u, v, points, d["above"], d["forward"], config.stride)
        out[name] = (groups, final_boxes(r, clusters))
    return out, (u, v, config.stride), hyb_ms


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sessions", nargs="+", type=Path)
    parser.add_argument("--big-voxels", type=int, default=20)
    parser.add_argument("--out-dir", type=Path)
    args = parser.parse_args()
    for folder in args.sessions:
        folder = folder.expanduser()
        stats = {m: dict(boxes=0, both=0, amr=0, lost=0, lost_far=0) for m in ("voxel", "grid", "hybrid")}
        times, rows, n = [], [], 0
        for p in sorted(folder.glob("*_scene.json")):
            try:
                r = json.loads(p.read_text())
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            n += 1
            out, (u, v, stride), ms = compute(folder, r, args.big_voxels)
            times.append(ms)
            vox_boxes = out["voxel"][1]
            for m, (groups, boxes) in out.items():
                s = stats[m]
                s["boxes"] += len(boxes)
                kind = desk_amr(boxes)
                if kind:
                    s[kind] += 1
                if m != "voxel":
                    lost = only_in(vox_boxes, boxes)
                    s["lost"] += len(lost); s["lost_far"] += sum(1 for b in lost if b["nearest_m"] >= 3.5)
            if args.out_dir and r["frame_sequence"] in SHOW.get(folder.name, []):
                rgb = cv2.imread(str(folder / r["rgb_file"]))
                yolo = [dict(box_xyxy=y["box_xyxy"]) for y in r["yolo"]]
                tag = f"{folder.name[9:13]} #{r['frame_sequence']}"
                panels = []
                for m in ("voxel", "grid", "hybrid"):
                    groups, boxes = out[m]
                    missing = [] if m == "voxel" else only_in(vox_boxes, boxes)
                    panels.append(panel(rgb, u, v, groups, boxes, missing, yolo, f"{tag} {m.upper()}: {len(boxes)} boxes", stride))
                rows.append(np.hstack(panels))
        print(f"== {folder.name} ({n}장) [hybrid 큰 조각 {args.big_voxels}칸, 나누기 중앙 {np.median(times):.0f}ms]")
        for m, s in stats.items():
            extra = "" if m == "voxel" else f" | voxel 박스 사라짐 {s['lost']} (3.5m↑ {s['lost_far']})"
            print(f"   {m:6s}: 박스 {s['boxes'] / n:.1f}/프레임 | 책상+AMR 한 박스 {s['both']:3d} / AMR 따로 {s['amr']:3d}{extra}")
        if args.out_dir and rows:
            args.out_dir.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(args.out_dir / f"{folder.name}.png"), cv2.resize(np.vstack(rows), None, fx=.6, fy=.6, interpolation=cv2.INTER_AREA))


if __name__ == "__main__":
    main()
