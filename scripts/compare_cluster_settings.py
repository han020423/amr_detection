"""장애물 덩어리 설정 비교(기록 다시 계산). 정답 박스가 없으므로 대리 지표 + 그림으로 판단한다.

예: python3 scripts/compare_cluster_settings.py ~/amr_vision_records/<세션> ... --render 99,239 --out-dir <폴더>
지표(바닥 처리는 기록 당시와 같은 설정·seed):
  미포함: 바닥보다 높은(장애물 후보) 점 중 어떤 덩어리에도 못 든 비율, 거리별 → 낮을수록 물체 점을 덜 버림
  덩어리/프레임: 가까운 점 거리별 덩어리 수 → 미포함이 줄면서 수가 줄면 쪼개진 것이 합쳐진 것
  ms: 장애물 처리 시간 중앙값
"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_scene_records import recompute, floor_view  # noqa: E402
from amr_vision import obstacles as ob  # noqa: E402

VARIANTS = {  # 기록 설정과 무관하게 값을 모두 적어 둔다(기록마다 기본값이 다를 수 있음)
    "이전 stride4 vmin2": dict(stride=4, voxel_min_points=2, voxel_min_points_far=2),
    "먼 거리 vmin1 (2.5m~)": dict(stride=4, voxel_min_points=2, voxel_min_points_far=1, far_range_m=2.5),
    "stride2 vmin2": dict(stride=2, voxel_min_points=2, voxel_min_points_far=2),
    "1번 stride2 + 먼 거리 vmin1": dict(stride=2, voxel_min_points=2, voxel_min_points_far=1, far_range_m=2.5),
    "stride2 vmin1 전체": dict(stride=2, voxel_min_points=1, voxel_min_points_far=1),
}


def nested_pairs(clusters, ratio=0.8):
    """작은 박스의 ratio 이상이 다른 박스 안에 들어가는 쌍의 수(겹친 박스 지표)."""
    count = 0
    for i, a in enumerate(clusters):
        for j, b in enumerate(clusters):
            if i == j:
                continue
            ax1, ay1, ax2, ay2 = a["box_xyxy"]
            bx1, by1, bx2, by2 = b["box_xyxy"]
            area_a = max(0, ax2 - ax1) * max(0, ay2 - ay1)
            area_b = max(0, bx2 - bx1) * max(0, by2 - by1)
            inter = max(0, min(ax2, bx2) - max(ax1, bx1)) * max(0, min(ay2, by2) - max(ay1, by1))
            if area_a <= area_b and area_a > 0 and inter / area_a >= ratio:
                count += 1
    return count
BINS = [0.3, 1, 2, 3, 4, 5]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sessions", nargs="+", type=Path)
    parser.add_argument("--render", default="", help="그림으로 비교할 frame_sequence 목록(첫 세션), 예: 99,239")
    parser.add_argument("--out-dir", type=Path)
    args = parser.parse_args()
    render = {int(v) for v in args.render.split(",") if v}
    rows = {name: [] for name in VARIANTS}
    for folder in args.sessions:
        folder = folder.expanduser()
        records = sorted((json.loads(p.read_text()) for p in folder.glob("*_scene.json")), key=lambda r: r["stamp_ns"])
        stats = {name: dict(loose=np.zeros(len(BINS) - 1), total=np.zeros(len(BINS) - 1),
                            clusters=np.zeros(len(BINS) - 1), ms=[], nested=0) for name in VARIANTS}
        for r in records:
            raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
            base, _ = recompute(r, raw)
            depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
            panels = []
            for name, change in VARIANTS.items():
                config = replace(base, **change).validate()
                res = ob.detect_obstacles(depth, r["camera_k"], config, seed=r["frame_sequence"], debug=True,
                                          prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
                s, d = stats[name], res["debug"]
                s["ms"].append(res["stats"]["obstacle_ms"])
                s["nested"] += nested_pairs(res["clusters"])
                for i in range(len(BINS) - 1):
                    m = d["keep"] & (d["forward"] >= BINS[i]) & (d["forward"] < BINS[i + 1])
                    s["total"][i] += m.sum()
                    s["loose"][i] += (m & (d["cluster"] < 0)).sum()
                for c in res["clusters"]:
                    i = np.searchsorted(BINS, c["forward_range_m"][0], side="right") - 1
                    if 0 <= i < len(BINS) - 1:
                        s["clusters"][i] += 1
                if r["frame_sequence"] in render and folder == args.sessions[0].expanduser():
                    rgb = cv2.imread(str(folder / r["rgb_file"]))
                    view, _ = floor_view(rgb, config, res)
                    for c in res["clusters"]:
                        x1, y1, x2, y2 = (int(v) for v in c["box_xyxy"])
                        cv2.rectangle(view, (x1, y1), (x2, y2), (255, 255, 255), 2)
                    cv2.rectangle(view, (0, 452), (640, 480), (0, 0, 0), -1)
                    cv2.putText(view, f"{name} | boxes={len(res['clusters'])}", (5, 472), cv2.FONT_HERSHEY_SIMPLEX, .55, (255, 255, 255), 1)
                    panels.append(view)
            if panels and args.out_dir:
                args.out_dir.mkdir(parents=True, exist_ok=True)
                grid = np.vstack([np.hstack(panels[i:i + 3] + [np.zeros_like(panels[0])] * (3 - len(panels[i:i + 3])))
                                  for i in range(0, len(panels), 3)])
                cv2.imwrite(str(args.out_dir / f"cluster_compare_{r['frame_sequence']:06d}.png"),
                            cv2.resize(grid, None, fx=.6, fy=.6, interpolation=cv2.INTER_AREA))
        print(f"== {folder.name} ({len(records)}장)")
        for name, s in stats.items():
            loose = " ".join(f"{BINS[i]}-{BINS[i+1]}m {s['loose'][i]/max(s['total'][i],1):5.1%}" for i in range(len(BINS) - 1))
            clusters = " ".join(f"{s['clusters'][i]/len(records):4.1f}" for i in range(len(BINS) - 1))
            print(f"  {name:26s} 미포함 [{loose}] | 덩어리/프레임 [{clusters}] | 겹친 박스쌍/프레임 {s['nested']/len(records):4.1f} | {np.median(s['ms']):5.1f}ms")


if __name__ == "__main__":
    main()
