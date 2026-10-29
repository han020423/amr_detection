"""바닥 위 최소 높이(obstacle_min_height_m) 비교(기록 다시 계산, 노드와 같은 순서로 박스).

예: python3 scripts/compare_min_height.py ~/amr_vision_records/<세션> ... --heights 0.05 0.10 --out-dir <폴더>
지표(프레임당 평균):
  boxes   : YOLO·겹침 합치기 뒤 짧은 변 12px 이상 장애물 박스 수(발행 기준과 같음, 추적 확정 제외)
  deep    : 앞뒤 폭 1m 넘는 박스 수(거리가 다른 물체가 붙었을 가능성. 벽·칸막이도 포함될 수 있음)
  low_only: 첫 기준에서 나왔지만 높이 상한이 두 번째 기준+5cm 미만인 덩어리(두 번째 기준에서 사라질 낮은 것) 수
그림: low_only가 있는 프레임에 그 덩어리를 빨강으로, deep 박스를 보라로 표시(왼쪽 첫 기준, 오른쪽 두 번째 기준).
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


def load(folder):
    records = []
    for p in folder.glob("*_scene.json"):
        try:
            records.append(json.loads(p.read_text()))
        except (json.JSONDecodeError, UnicodeDecodeError):
            pass
    return sorted(records, key=lambda r: r["stamp_ns"])


def boxes(r, clusters):
    items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"],
                  track_id=y["track_id"], depth=dict(z_m=y["depth_z_m"])) for y in r["yolo"]]
    _, obs = scene.merge(items, clusters, r["camera_k"], r.get("merge_min_overlap", .5))
    obs = scene.merge_nested(obs, .8, .3, .25 * 640 * 480, 1.5)
    return [o for o in obs if min(o["box_xyxy"][2] - o["box_xyxy"][0], o["box_xyxy"][3] - o["box_xyxy"][1]) >= 12]


def draw(rgb, obs, low, title):
    view = rgb.copy()
    for o in obs:
        x1, y1, x2, y2 = (int(v) for v in o["box_xyxy"])
        deep = o["forward_range_m"][1] - o["forward_range_m"][0] > 1.0
        cv2.rectangle(view, (x1, y1), (x2, y2), (255, 0, 255) if deep else (0, 165, 255), 2)
    for c in low:
        x1, y1, x2, y2 = (int(v) for v in c["box_xyxy"])
        cv2.rectangle(view, (x1, y1), (x2, y2), (0, 0, 255), 2)
        cv2.putText(view, f"{c['height_range_m'][1]*100:.0f}cm {c['nearest_m']:.1f}m", (x1, max(12, y1 - 3)),
                    cv2.FONT_HERSHEY_SIMPLEX, .4, (0, 0, 255), 1, cv2.LINE_AA)
    cv2.rectangle(view, (0, 0), (640, 20), (0, 0, 0), -1)
    cv2.putText(view, title, (4, 15), cv2.FONT_HERSHEY_SIMPLEX, .45, (255, 255, 255), 1)
    return view


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("sessions", nargs="+", type=Path)
    parser.add_argument("--heights", nargs=2, type=float, default=[0.05, 0.10])
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--render", type=int, default=6)
    args = parser.parse_args()
    h0, h1 = args.heights
    for folder in args.sessions:
        folder = folder.expanduser()
        records = load(folder)
        sums = {h: dict(boxes=0, deep=0, clusters=0) for h in (h0, h1)}
        low_total, renders = 0, []
        for r in records:
            raw = cv2.imread(str(folder / r["depth_file"]), cv2.IMREAD_UNCHANGED)
            base, _ = recompute(r, raw)
            depth = raw.astype(np.float32) * r["depth_16u_scale_m"]
            results = {}
            for h in (h0, h1):
                res = ob.detect_obstacles(depth, r["camera_k"], replace(base, min_height_m=h).validate(),
                                          seed=r["frame_sequence"], prior=r.get("floor_prior"), time_s=r["stamp_ns"] / 1e9)
                obs = boxes(r, res["clusters"])
                results[h] = (res, obs)
                sums[h]["boxes"] += len(obs)
                sums[h]["clusters"] += len(res["clusters"])
                sums[h]["deep"] += sum(1 for o in obs if o["forward_range_m"][1] - o["forward_range_m"][0] > 1.0)
            low = [c for c in results[h0][0]["clusters"] if c["height_range_m"][1] < h1 + .05]
            low_total += len(low)
            renders.append((len(low), r, results, low))
        n = max(len(records), 1)
        print(f"== {folder.name} ({len(records)}장)")
        for h in (h0, h1):
            s = sums[h]
            print(f"   최소 높이 {h:.2f}m: 박스 {s['boxes']/n:.1f}  앞뒤 1m↑ 박스 {s['deep']/n:.2f}  덩어리 {s['clusters']/n:.1f}")
        print(f"   {h0:.2f}에서만 있는 낮은 덩어리(높이 상한 {h1 + .05:.2f}m 미만): 프레임당 {low_total/n:.2f}, "
              f"있는 프레임 {sum(1 for x in renders if x[0])}/{n}")
        if args.out_dir:
            args.out_dir.mkdir(parents=True, exist_ok=True)
            picks = [x for x in sorted(renders, key=lambda x: -x[0]) if x[0]][:args.render // 2]
            deep_gain = sorted(renders, key=lambda x: -(sum(1 for o in x[2][h0][1] if o["forward_range_m"][1] - o["forward_range_m"][0] > 1)
                                                         - sum(1 for o in x[2][h1][1] if o["forward_range_m"][1] - o["forward_range_m"][0] > 1)))
            picks += [x for x in deep_gain if x not in picks][:args.render - len(picks)]
            rows = []
            for _, r, results, low in picks:
                rgb = cv2.imread(str(folder / r["rgb_file"]))
                rows.append(np.hstack([draw(rgb, results[h0][1], low, f"#{r['frame_sequence']} min {h0:.2f}m"),
                                       draw(rgb, results[h1][1], [], f"#{r['frame_sequence']} min {h1:.2f}m")]))
            if rows:
                cv2.imwrite(str(args.out_dir / f"{folder.name}_min_height.png"),
                            cv2.resize(np.vstack(rows), None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA))


if __name__ == "__main__":
    main()
