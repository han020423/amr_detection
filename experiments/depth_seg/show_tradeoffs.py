"""voxel(지금) vs grid 장단점 그림: 같은 프레임을 왼쪽 voxel, 오른쪽 grid로. 점 색 = 덩어리, 주황 = 최종 박스(노드 후처리 뒤),
초록 = YOLO, 빨강 = 다른 쪽에만 있는 박스(그쪽이 놓친 것). 세 묶음을 자동으로 골라 저장한다.
  A_split  : voxel은 책상+AMR 한 박스, grid는 AMR 따로
  B_lost   : grid에서 3.5m 넘는 박스가 사라진 프레임
  C_frag   : grid 박스가 가장 많이 늘어난 프레임
예: python3 show_tradeoffs.py <세션> ... --out-dir out/tradeoffs"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organized_seg import ROOT, grid_segments  # noqa: E402
from compare_sessions import as_clusters, final_boxes, desk_amr  # noqa: E402
sys.path.insert(0, str(ROOT / "scripts"))
from review_scene_records import recompute  # noqa: E402
from amr_vision import obstacles as ob  # noqa: E402

A, K, MIN_VOXELS, MIN_HEIGHT = 2.0, 0.003, 8, 0.10


def coverage(boxes):
    cover = np.zeros((480, 640), bool)
    for b in boxes:
        x1, y1, x2, y2 = (int(round(x)) for x in b["box_xyxy"])
        cover[y1:y2, x1:x2] = True
    return cover


def only_in(boxes, other):
    cover = coverage(other)
    out = []
    for b in boxes:
        x1, y1, x2, y2 = (int(round(x)) for x in b["box_xyxy"])
        if y2 > y1 and x2 > x1 and cover[y1:y2, x1:x2].mean() < .5:
            out.append(b)
    return out


def panel(rgb, u, v, groups, boxes, missing, yolo, title, stride):
    view = rgb.copy()
    palette = np.random.default_rng(3).integers(60, 255, (max(len(groups), 1), 3))
    for g, m in enumerate(groups):
        for du in range(stride):
            for dv in range(stride):
                y, x = np.clip(v[m] + dv, 0, 479), np.clip(u[m] + du, 0, 639)
                view[y, x] = (view[y, x] // 2 + palette[g] // 2).astype(np.uint8)
    for y in yolo:
        x1, y1, x2, y2 = (int(c) for c in y["box_xyxy"])
        cv2.rectangle(view, (x1, y1), (x2, y2), (0, 220, 0), 2)
    for b in boxes:
        x1, y1, x2, y2 = (int(c) for c in b["box_xyxy"])
        cv2.rectangle(view, (x1, y1), (x2, y2), (0, 165, 255), 2)
    for b in missing:  # 이쪽에는 없고 다른 쪽에만 있는 박스 위치
        x1, y1, x2, y2 = (int(c) for c in b["box_xyxy"])
        cv2.rectangle(view, (x1, y1), (x2, y2), (0, 0, 255), 2)
        cv2.putText(view, f"missing {b['nearest_m']:.1f}m", (x1, max(34, y1 - 4)), cv2.FONT_HERSHEY_SIMPLEX, .45, (0, 0, 255), 2)
    cv2.rectangle(view, (0, 0), (640, 24), (0, 0, 0), -1)
    cv2.putText(view, title, (6, 17), cv2.FONT_HERSHEY_SIMPLEX, .55, (255, 255, 255), 1, cv2.LINE_AA)
    return view


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sessions", nargs="+", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--per", type=int, default=3)
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    cands = dict(A_split=[], B_lost=[], C_frag=[])
    frames = []
    for folder in args.sessions:
        folder = folder.expanduser()
        for p in sorted(folder.glob("*_scene.json")):
            try:
                r = json.loads(p.read_text())
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
            base, _ = recompute(r, raw)
            config = replace(base, min_height_m=MIN_HEIGHT).validate()
            depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
            points, u, v = ob.back_project(depth, r["camera_k"], config.stride)
            res = ob.detect_obstacles(depth, r["camera_k"], config, seed=r["frame_sequence"], debug=True)
            d = res["debug"]
            groups = grid_segments(points, u, v, d["keep"] & (d["wall"] < 0), config.stride, r["camera_k"][0],
                                   A, K, None, 0, MIN_VOXELS, config.voxel_m)
            vox = final_boxes(r, res["clusters"])
            grid = final_boxes(r, as_clusters(groups, u, v, points, d["above"], d["forward"], config.stride))
            lost_far = [b for b in only_in(vox, grid) if b["nearest_m"] >= 3.5]
            info = dict(folder=folder, r=r, n=len(frames))
            frames.append(info)
            if desk_amr(vox) == "both" and desk_amr(grid) == "amr":
                cands["A_split"].append((0, info))
            if lost_far:
                cands["B_lost"].append((-len(lost_far), info))
            cands["C_frag"].append((-(len(grid) - len(vox)), info))
    for name, items in cands.items():
        items.sort(key=lambda x: (x[0], x[1]["n"]))
        picked, seen = [], set()
        for _, info in items:  # 같은 세션에서 너무 붙은 프레임은 피함
            key = (info["folder"].name, info["r"]["frame_sequence"] // 60)
            if key not in seen:
                picked.append(info); seen.add(key)
            if len(picked) >= args.per:
                break
        rows = []
        for info in picked:
            folder, r = info["folder"], info["r"]
            raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
            rgb = cv2.imread(str(folder / r["rgb_file"]))
            base, _ = recompute(r, raw)
            config = replace(base, min_height_m=MIN_HEIGHT).validate()
            depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
            points, u, v = ob.back_project(depth, r["camera_k"], config.stride)
            res = ob.detect_obstacles(depth, r["camera_k"], config, seed=r["frame_sequence"], debug=True)
            d = res["debug"]
            groups = grid_segments(points, u, v, d["keep"] & (d["wall"] < 0), config.stride, r["camera_k"][0],
                                   A, K, None, 0, MIN_VOXELS, config.voxel_m)
            vox = final_boxes(r, res["clusters"])
            grid = final_boxes(r, as_clusters(groups, u, v, points, d["above"], d["forward"], config.stride))
            yolo = [dict(box_xyxy=y["box_xyxy"]) for y in r["yolo"]]
            vox_groups = [np.nonzero(d["cluster"] == i)[0] for i in range(len(res["clusters"]))]
            tag = f"{folder.name[9:13]} #{r['frame_sequence']}"
            rows.append(np.hstack([
                panel(rgb, u, v, vox_groups, vox, only_in(grid, vox), yolo, f"{tag} NOW voxel: {len(vox)} boxes", config.stride),
                panel(rgb, u, v, groups, grid, only_in(vox, grid), yolo, f"{tag} GRID: {len(grid)} boxes", config.stride)]))
        if rows:
            out = args.out_dir / f"{name}.png"
            cv2.imwrite(str(out), cv2.resize(np.vstack(rows), None, fx=.75, fy=.75, interpolation=cv2.INTER_AREA))
            print(out, [f"{i['folder'].name[9:13]}#{i['r']['frame_sequence']}" for i in picked])


if __name__ == "__main__":
    main()
