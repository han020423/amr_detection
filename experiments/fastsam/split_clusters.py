"""FastSAM 시험(노드·설정과 무관, 기록만 읽음): 깊이 덩어리를 FastSAM 마스크로 다시 나누면 맞닿은 물체가 갈라지나.

순서(프레임마다):
  1) 기록 설정으로 깊이 덩어리 다시 계산(--min-height로 바닥 위 최소 높이만 바꿀 수 있음)
  2) FastSAM "전체 분할"(프롬프트 없음)로 마스크들을 얻음. 화면 --max-mask-ratio 넘는 큰 마스크(바닥·벽)는 버림
  3) 덩어리마다: 마스크 픽셀의 --inside 이상이 덩어리 박스(10% 넓힘) 안에 있고 덩어리 점의 5% 이상을 덮는 마스크가 후보.
     각 점은 자기를 덮는 후보 중 가장 큰 마스크(물체 단위 우선)에 배정. 배정 안 된 점은 남은 것끼리 한 무리.
     점 --min-points 이상인 무리만 새 박스.
출력: 프레임별 그림(왼쪽 깊이 덩어리 박스+마스크 색, 오른쪽 나눈 박스), FastSAM 시간.
예: python3 split_clusters.py ~/amr_vision_records/<세션> --frames 1785 1186 --min-height 0.05 --out-dir out
"""
import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import sys
import time

os.environ.setdefault("YOLO_OFFLINE", "1")  # ultralytics가 인터넷 확인·다운로드하지 않게
import cv2  # noqa: E402
import numpy as np  # noqa: E402
import torch  # noqa: E402
from ultralytics import FastSAM  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "artifacts/AMR_IPC_INT8_WBF_RAG/src/amr_vision"))
from review_scene_records import recompute  # noqa: E402
from amr_vision import obstacles as ob  # noqa: E402


def load(folder, frames, limit):
    records = []
    for p in sorted(folder.glob("*_scene.json")):
        try:
            r = json.loads(p.read_text())
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        if not frames or r["frame_sequence"] in frames:
            records.append(r)
    records.sort(key=lambda r: r["stamp_ns"])
    if limit and len(records) > limit:
        records = [records[i] for i in np.linspace(0, len(records) - 1, limit).astype(int)]
    return records


def split(cluster_index, debug, cluster, masks, args, stride):
    """한 덩어리의 점을 마스크로 나눠 새 박스 목록을 돌려준다."""
    member = np.nonzero(debug["cluster"] == cluster_index)[0]
    u, v = debug["u"][member], debug["v"][member]
    x1, y1, x2, y2 = cluster["box_xyxy"]
    pad_x, pad_y = (x2 - x1) * .1, (y2 - y1) * .1
    candidates = []
    for k, mask in enumerate(masks):
        area = mask.sum()
        ys, xs = np.nonzero(mask)
        inside = ((xs >= x1 - pad_x) & (xs <= x2 + pad_x) & (ys >= y1 - pad_y) & (ys <= y2 + pad_y)).mean()
        covered = mask[v, u]
        if inside >= args.inside and covered.mean() >= .05:
            candidates.append((area, k, covered))
    label = np.full(len(member), -1)
    for area, k, covered in sorted(candidates, key=lambda c: -c[0]):  # 큰 마스크부터, 아직 배정 안 된 점만
        label[(label < 0) & covered] = k
    boxes = []
    for k in np.unique(label):
        pick = label == k
        if pick.sum() < args.min_points:
            continue
        boxes.append(dict(box_xyxy=[float(u[pick].min()), float(v[pick].min()), float(u[pick].max() + stride), float(v[pick].max() + stride)],
                          mask=int(k), points=int(pick.sum())))
    return boxes, [c[1] for c in candidates]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("session", type=Path)
    parser.add_argument("--frames", nargs="*", type=int, default=[])
    parser.add_argument("--limit", type=int, default=0, help="프레임을 고르게 이만큼만")
    parser.add_argument("--min-height", type=float, default=None)
    parser.add_argument("--weights", type=Path, default=Path(__file__).resolve().parent / "models/FastSAM-s.pt")
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--conf", type=float, default=.4)
    parser.add_argument("--threads", type=int, default=4, help="torch CPU 스레드(노드와 나눠 쓰는 상황 가정)")
    parser.add_argument("--max-mask-ratio", type=float, default=.3)
    parser.add_argument("--inside", type=float, default=.7)
    parser.add_argument("--min-points", type=int, default=30)
    parser.add_argument("--out-dir", type=Path)
    args = parser.parse_args()
    torch.set_num_threads(args.threads)
    model = FastSAM(str(args.weights))
    folder = args.session.expanduser()
    records = load(folder, set(args.frames), args.limit)
    times, before, after = [], 0, 0
    if args.out_dir:
        args.out_dir.mkdir(parents=True, exist_ok=True)
    palette = np.random.default_rng(0).integers(60, 255, (256, 3))
    for index, r in enumerate(records):
        raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
        rgb = cv2.imread(str(folder / r["rgb_file"]))
        config, _ = recompute(r, raw)
        if args.min_height is not None:
            config = replace(config, min_height_m=args.min_height).validate()
        res = ob.detect_obstacles(raw.astype(np.float32) * r["depth_16u_scale_m"], r["camera_k"], config,
                                  seed=r["frame_sequence"], debug=True)
        started = time.perf_counter()
        out = model(rgb, device="cpu", retina_masks=True, imgsz=args.imgsz, conf=args.conf, iou=.9, verbose=False)
        elapsed = (time.perf_counter() - started) * 1000
        if index:  # 첫 장은 준비 시간이 섞여 뺀다
            times.append(elapsed)
        masks = out[0].masks.data.cpu().numpy().astype(bool) if out[0].masks is not None else np.zeros((0, 480, 640), bool)
        masks = np.array([m for m in masks if m.mean() <= args.max_mask_ratio]) if len(masks) else masks
        left, right = rgb.copy(), rgb.copy()
        for k, mask in enumerate(masks):
            left[mask] = (left[mask] * .55 + palette[k % 256] * .45).astype(np.uint8)
        split_boxes = []
        for ci, cluster in enumerate(res["clusters"]):
            boxes, _ = split(ci, res["debug"], cluster, masks, args, config.stride)
            split_boxes += boxes if boxes else [dict(box_xyxy=cluster["box_xyxy"], mask=-1, points=0)]
            x1, y1, x2, y2 = (int(v) for v in cluster["box_xyxy"])
            cv2.rectangle(left, (x1, y1), (x2, y2), (0, 165, 255), 2)
        for b in split_boxes:
            x1, y1, x2, y2 = (int(v) for v in b["box_xyxy"])
            cv2.rectangle(right, (x1, y1), (x2, y2), (0, 0, 255) if b["mask"] >= 0 else (0, 165, 255), 2)
        before += len(res["clusters"]); after += len(split_boxes)
        for view, title in ((left, f"#{r['frame_sequence']} depth clusters {len(res['clusters'])} + FastSAM masks {len(masks)}"),
                            (right, f"split boxes {len(split_boxes)} | FastSAM {elapsed:.0f}ms")):
            cv2.rectangle(view, (0, 0), (640, 22), (0, 0, 0), -1)
            cv2.putText(view, title, (5, 16), cv2.FONT_HERSHEY_SIMPLEX, .5, (255, 255, 255), 1)
        print(f"#{r['frame_sequence']}: 깊이 덩어리 {len(res['clusters'])} → 나눈 박스 {len(split_boxes)}, 마스크 {len(masks)}, FastSAM {elapsed:.0f}ms")
        if args.out_dir:
            cv2.imwrite(str(args.out_dir / f"{folder.name}_{r['frame_sequence']}.png"), np.hstack([left, right]))
    if records:
        n = len(records)
        print(f"== {n}장: 덩어리 {before / n:.1f} → 박스 {after / n:.1f}/프레임 | FastSAM(CPU {args.threads}스레드, {args.imgsz}) "
              f"중앙 {np.median(times) if times else float('nan'):.0f}ms, 90% {np.percentile(times, 90) if times else float('nan'):.0f}ms")


if __name__ == "__main__":
    main()
