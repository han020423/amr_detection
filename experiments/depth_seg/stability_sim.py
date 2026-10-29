"""연속 프레임(capture_live.py, 약 10Hz)에서 나누기 판단 안정화 비교. 노드와 같은 순서로 박스→추적(3프레임 확정).
  off    : 나누기 끔
  now    : 지금(매 프레임 따로, 큰 조각 20칸)
  nframe : 덩어리 자리별로 나누기/합치기 판단이 N프레임 연속 바뀔 때만 바꿈(1번 제안). 나뉜 상태 유지는 12칸 기준.
  hyst   : 이력 기준. 합쳐져 있던 자리는 30칸 이상 조각이 둘 이상일 때 나눔, 나뉘어 있던 자리는 12칸 기준으로 유지.
덩어리 자리 = 나누기 끈 voxel 덩어리 박스. 이전 프레임 자리와 IoU 0.5 이상이면 같은 자리로 본다.
지표: 발행 장애물 추적 수, 이전 프레임 박스가 그대로(IoU≥0.7) 남은 비율, 박스/프레임, 처리 시간.
예: python3 stability_sim.py ~/amr_rag_test/live10hz [--n 3]"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import sys

import cv2
import numpy as np
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from organized_seg import ROOT  # noqa: E402
from compare_sessions import desk_amr  # noqa: E402
from amr_vision import obstacles as ob, scene  # noqa: E402
from amr_vision.obstacle_tracks import ObstacleTracker, box_iou  # noqa: E402

YAML = ROOT / "artifacts/AMR_IPC_INT8_WBF_RAG/src/amr_vision/config/vision.yaml"


def base_config():
    p = yaml.safe_load(YAML.read_text())["amr_vision"]["ros__parameters"]
    fields = ob.ObstacleConfig.__dataclass_fields__
    names = {"camera_height_m", "camera_pitch_deg", "camera_roll_deg"}
    values = {(k if k in names else k[len("obstacle_"):]): v for k, v in p.items() if k.startswith("obstacle_") or k in names}
    return ob.ObstacleConfig(**{k: v for k, v in values.items() if k in fields}).validate()


def children(parent, pieces):
    """나누기 결과 조각 중 이 덩어리(parent) 박스 안에 든 것(면적 80% 이상)."""
    out = []
    for c in pieces:
        x1, y1, x2, y2 = c["box_xyxy"]
        px1, py1, px2, py2 = parent["box_xyxy"]
        inter = max(0, min(x2, px2) - max(x1, px1)) * max(0, min(y2, py2) - max(y1, py1))
        if inter >= 0.8 * (x2 - x1) * (y2 - y1):
            out.append(c)
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("capture", type=Path)
    parser.add_argument("--n", type=int, default=3)
    parser.add_argument("--fixed-floor", action="store_true", help="바닥을 시작 시 추정한 장착값으로 고정(floor_mode fixed)")
    args = parser.parse_args()
    folder = args.capture.expanduser()
    meta = json.loads((folder / "frames.json").read_text())
    k = meta["k"]
    base = base_config()
    # 노드처럼 시작 프레임들로 장착값 추정
    estimates = []
    for f in meta["frames"][:10]:
        depth = cv2.imread(str(folder / f"{f['index']:04d}_depth.png"), cv2.IMREAD_UNCHANGED).astype(np.float32) * 0.001
        e = ob.estimate_mount(depth, k, base, seed=f["index"])
        if e:
            estimates.append(e)
    mount = ob.combine_mount(estimates, 4, .03, 2.)
    if mount:
        base = replace(base, camera_height_m=mount["camera_height_m"], camera_pitch_deg=mount["camera_pitch_deg"],
                       camera_roll_deg=mount["camera_roll_deg"]).validate()
    if args.fixed_floor:
        base = replace(base, floor_mode="fixed").validate()
    print(f"{folder.name}: {len(meta['frames'])}장, 장착 {mount}, 바닥 {base.floor_mode}")
    variants = ("off", "now", "nframe", "hyst")
    res = {v: dict(tracker=ObstacleTracker(.3, .5, 1., 3), published=set(), prev=None, kept=[], boxes=[], both=0, amr=0,
                   state={}, ms=[]) for v in variants}
    for f in meta["frames"]:
        t = f["stamp_ns"] / 1e9
        depth = cv2.imread(str(folder / f"{f['index']:04d}_depth.png"), cv2.IMREAD_UNCHANGED).astype(np.float32) * 0.001
        whole = ob.detect_obstacles(depth, k, replace(base, split_enable=False), seed=f["index"])
        s12 = ob.detect_obstacles(depth, k, replace(base, split_enable=True, split_min_voxels=12), seed=f["index"])["clusters"]
        s20r = ob.detect_obstacles(depth, k, replace(base, split_enable=True, split_min_voxels=20), seed=f["index"])
        s20 = s20r["clusters"]
        s30 = ob.detect_obstacles(depth, k, replace(base, split_enable=True, split_min_voxels=30), seed=f["index"])["clusters"]
        for v in variants:
            r = res[v]
            if v == "off":
                clusters = whole["clusters"]
            elif v == "now":
                clusters = s20
            else:
                clusters, new_state = [], {}
                for u in whole["clusters"]:
                    c12, c20, c30 = children(u, s12), children(u, s20), children(u, s30)
                    prev_key = max(r["state"], key=lambda key: box_iou(key, u["box_xyxy"]), default=None)
                    prev = r["state"][prev_key] if prev_key is not None and box_iou(prev_key, u["box_xyxy"]) >= .5 \
                        else dict(split=False, count=0)
                    if v == "hyst":
                        split = len(c12) >= 2 if prev["split"] else len(c30) >= 2
                        st = dict(split=split, count=0)
                    else:
                        want = len(c20) >= 2
                        if want != prev["split"]:
                            count = prev["count"] + 1
                            st = dict(split=want, count=0) if count >= args.n else dict(split=prev["split"], count=count)
                        else:
                            st = dict(split=prev["split"], count=0)
                        split = st["split"]
                    pieces = (c12 if v == "hyst" else (c20 if len(c20) >= 2 else c12)) if split else []
                    clusters += pieces if len(pieces) >= 2 else [u]
                    new_state[tuple(u["box_xyxy"])] = st
                r["state"] = new_state
            _, obs = scene.merge([], clusters, k, .5)
            obs = scene.merge_nested(obs, .8, .3, .25 * 640 * 480, 1.5)
            obs = [o for o in obs if min(o["box_xyxy"][2] - o["box_xyxy"][0], o["box_xyxy"][3] - o["box_xyxy"][1]) >= 12]
            r["tracker"].update(obs, t)
            pub = [o for o in obs if o["obstacle_track_confirmed"]]
            r["published"].update(o["obstacle_track_id"] for o in pub)
            if r["prev"] is not None and pub:
                r["kept"].append(np.mean([max((box_iou(o["box_xyxy"], p["box_xyxy"]) for p in r["prev"]), default=0) >= .7 for o in pub]))
            r["prev"] = pub
            r["boxes"].append(len(pub))
            kind = desk_amr(pub)
            if kind:
                r[kind] += 1
    n = len(meta["frames"])
    for v in variants:
        r = res[v]
        print(f"   {v:7s}: 발행 추적 {len(r['published']):3d} | 박스 그대로 유지 {100 * np.mean(r['kept']):.0f}% | 박스 {np.mean(r['boxes']):.1f}/프레임 "
              f"| 책상+AMR 한 박스 {r['both']} / AMR 따로 {r['amr']} (/{n})")


if __name__ == "__main__":
    main()
