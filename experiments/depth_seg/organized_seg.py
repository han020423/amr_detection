"""깊이만으로 장애물 나누기 시험(노드·설정과 무관, 기록만 읽음).

비교:
  voxel  : 지금 방식(7cm voxel 26-연결, obstacles.detect_obstacles 결과 그대로)
  grid   : 화면 격자 연결(organized segmentation, Trevor 외 IROS 2013 방식). stride 격자에서 바로 이웃(8방향)한
           장애물 후보 점끼리, 3D 거리 ≤ 허용치일 때만 연결. 허용치 = a × 점 간격(z·stride/fx) + k × z²
           (스테레오 깊이 잡음이 거리 제곱에 비례하는 것을 반영).
  grid+n : 위 조건 + 두 점 법선 사이 각도 ≤ --normal-deg (표면이 크게 꺾이는 곳에서 끊음, region growing 계열).
장애물 후보 점 = 노드와 같은 바닥·범위·높이 조건을 통과하고 벽이 아닌 점(detect_obstacles debug).
점 --min-points 미만 덩어리는 버림. 박스 수, 책상·AMR 분리 여부(그림), 처리 시간 출력.
예: python3 organized_seg.py ~/amr_vision_records/<세션> --frames 1785 --min-height 0.05 --out-dir out
"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "artifacts/AMR_IPC_INT8_WBF_RAG/src/amr_vision"))
from review_scene_records import recompute  # noqa: E402
from amr_vision import obstacles as ob  # noqa: E402


def grid_segments(points, u, v, valid, stride, fx, a, k, normal_deg, min_points, min_voxels=0, voxel_m=0.07):
    """stride 격자에서 이웃 연결 → 덩어리 목록(점 인덱스). normal_deg=None이면 법선 조건 없음.
    min_voxels>0이면 크기 기준을 점 수 대신 차지하는 voxel_m 칸 수로(거리와 무관한 실제 크기, 지금 방식 cluster_min_voxels와 같은 뜻)."""
    rows, cols = v // stride, u // stride
    h, w = rows.max() + 1, cols.max() + 1
    index = np.full((h, w), -1, np.int64)
    sel = np.nonzero(valid)[0]
    index[rows[sel], cols[sel]] = sel
    xyz = np.full((h, w, 3), np.nan, np.float32)
    xyz[rows[sel], cols[sel]] = points[sel]
    normals = None
    if normal_deg is not None:
        # 격자 이웃 차분의 외적으로 법선(가장자리·빈칸은 NaN)
        dx = np.full_like(xyz, np.nan); dy = np.full_like(xyz, np.nan)
        dx[:, 1:-1] = xyz[:, 2:] - xyz[:, :-2]
        dy[1:-1, :] = xyz[2:, :] - xyz[:-2, :]
        n = np.cross(dx, dy)
        normals = n / np.linalg.norm(n, axis=2, keepdims=True)
        cos_limit = np.cos(np.radians(normal_deg))
    src, dst = [], []
    for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
        r0 = slice(0, h - dr); c0 = slice(max(0, -dc), w - max(0, dc))
        r1 = slice(dr, h); c1 = slice(max(0, dc), w - max(0, -dc) if dc < 0 else w)
        if dc < 0:
            c0, c1 = slice(1, w), slice(0, w - 1)
        i0, i1 = index[r0, c0], index[r1, c1]
        p0, p1 = xyz[r0, c0], xyz[r1, c1]
        both = (i0 >= 0) & (i1 >= 0)
        z = np.fmax(p0[..., 2], p1[..., 2])
        tol = a * z * stride / fx + k * z * z
        ok = both & (np.linalg.norm(p0 - p1, axis=2) <= tol)
        if normals is not None:
            n0, n1 = normals[r0, c0], normals[r1, c1]
            cos = np.abs(np.sum(n0 * n1, axis=2))
            ok &= ~(cos < cos_limit)  # 법선을 못 구한 점(NaN)은 거리 조건만
        src.append(i0[ok]); dst.append(i1[ok])
    src, dst = np.concatenate(src), np.concatenate(dst)
    n_all = len(points)
    graph = coo_matrix((np.ones(len(src), np.int8), (src, dst)), shape=(n_all, n_all))
    _, labels = connected_components(graph, directed=False)
    groups = []
    lab = labels[sel]
    order = np.argsort(lab)
    lab_sorted, sel_sorted = lab[order], sel[order]
    cuts = np.nonzero(np.diff(lab_sorted))[0] + 1
    for members in np.split(sel_sorted, cuts):
        if min_voxels > 0:
            cells = np.unique(np.floor(points[members] / voxel_m).astype(np.int64), axis=0)
            if len(cells) >= min_voxels:
                groups.append(members)
        elif len(members) >= min_points:
            groups.append(members)
    return groups


def boxes_from(groups, u, v, points, stride):
    out = []
    for m in groups:
        d = np.linalg.norm(points[m], axis=1)
        out.append(dict(box_xyxy=[int(u[m].min()), int(v[m].min()), int(u[m].max()) + stride, int(v[m].max()) + stride],
                        nearest_m=float(d.min()), points=len(m)))
    return sorted(out, key=lambda b: b["nearest_m"])


def draw(rgb, u, v, groups, boxes, title, stride):
    view = rgb.copy()
    palette = np.random.default_rng(1).integers(40, 255, (max(len(groups), 1), 3))
    for g, m in enumerate(groups):
        for du in range(stride):
            for dv in range(stride):
                view[np.clip(v[m] + dv, 0, 479), np.clip(u[m] + du, 0, 639)] = palette[g]
    for b in boxes:
        x1, y1, x2, y2 = b["box_xyxy"]
        cv2.rectangle(view, (x1, y1), (x2, y2), (255, 255, 255), 1)
    cv2.rectangle(view, (0, 0), (640, 22), (0, 0, 0), -1)
    cv2.putText(view, title, (5, 16), cv2.FONT_HERSHEY_SIMPLEX, .5, (255, 255, 255), 1)
    return view


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("session", type=Path)
    parser.add_argument("--frames", nargs="*", type=int, default=[])
    parser.add_argument("--min-height", type=float, default=None)
    parser.add_argument("--a", type=float, default=3.0, help="점 간격 배수")
    parser.add_argument("--k", type=float, default=0.004, help="z² 계수(m⁻¹)")
    parser.add_argument("--normal-deg", type=float, default=45.0)
    parser.add_argument("--min-points", type=int, default=40)
    parser.add_argument("--out-dir", type=Path)
    args = parser.parse_args()
    folder = args.session.expanduser()
    records = []
    for p in sorted(folder.glob("*_scene.json")):
        try:
            r = json.loads(p.read_text())
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        if not args.frames or r["frame_sequence"] in args.frames:
            records.append(r)
    records.sort(key=lambda r: r["stamp_ns"])
    if args.out_dir:
        args.out_dir.mkdir(parents=True, exist_ok=True)
    totals = {"voxel": [], "grid": [], "grid+n": []}
    times = {"grid": [], "grid+n": []}
    for r in records:
        raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
        rgb = cv2.imread(str(folder / r["rgb_file"]))
        config, _ = recompute(r, raw)
        if args.min_height is not None:
            config = replace(config, min_height_m=args.min_height).validate()
        depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
        res = ob.detect_obstacles(depth, r["camera_k"], config, seed=r["frame_sequence"], debug=True)
        d = res["debug"]
        points, u, v = ob.back_project(depth, r["camera_k"], config.stride)
        valid = d["keep"] & (d["wall"] < 0)
        fx = r["camera_k"][0]
        views = []
        vox_groups = [np.nonzero(d["cluster"] == i)[0] for i in range(len(res["clusters"]))]
        views.append(draw(rgb, u, v, vox_groups, boxes_from(vox_groups, u, v, points, config.stride),
                          f"#{r['frame_sequence']} voxel(now): {len(vox_groups)}", config.stride))
        totals["voxel"].append(len(vox_groups))
        line = [f"#{r['frame_sequence']}: voxel {len(vox_groups)}"]
        for name, ndeg in (("grid", None), ("grid+n", args.normal_deg)):
            t0 = time.perf_counter()
            groups = grid_segments(points, u, v, valid, config.stride, fx, args.a, args.k, ndeg, args.min_points)
            ms = (time.perf_counter() - t0) * 1000
            times[name].append(ms)
            boxes = boxes_from(groups, u, v, points, config.stride)
            totals[name].append(len(groups))
            views.append(draw(rgb, u, v, groups, boxes, f"{name}: {len(groups)} ({ms:.0f}ms)", config.stride))
            line.append(f"{name} {len(groups)} ({ms:.0f}ms)")
        print(", ".join(line))
        if args.out_dir:
            cv2.imwrite(str(args.out_dir / f"{folder.name}_{r['frame_sequence']}.png"), np.hstack(views))
    if records:
        print("== 평균 덩어리 수: " + ", ".join(f"{k} {np.mean(v):.1f}" for k, v in totals.items()) +
              " | 처리 중앙 " + ", ".join(f"{k} {np.median(v):.0f}ms" for k, v in times.items()))


if __name__ == "__main__":
    main()
