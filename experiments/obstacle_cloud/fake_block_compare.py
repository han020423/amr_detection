"""가짜 막힘 줄이기 비교(2026-11-18): 기록을 노드와 같은 함수(obstacle_cloud → path_block.measure → PathBlockJudge)로
돌려 설정별 CAUTION·BLOCKED 구간 수를 비교하고, 결과가 바뀐 장을 그린다.
  이전: 칸 5개 이상이면 장애물(면적 안 봄), 주의 유지 없음
  면적: 통로 안 면적 합 30cm² 이상이어야 장애물(path_block_min_area_m2 0.003)
  면적+유지: 위 + 장애물이 사라져도 1초 CAUTION 유지(path_block_caution_keep_s 1.0)
  +바닥8°: 위 + 바닥 RANSAC 기울기 허용 6→8°(obstacle_ransac_max_tilt_deg)
기록은 약 1초 1장(노드는 5Hz)이라 주의 유지 효과는 실제보다 작게 보인다.
출력: <out>/fake_block.json, <out>/f_<기록>_<번호>.jpg(면적 조건으로 장애물에서 빠진 장), <out>/t_<기록>_<번호>.jpg(바닥 8°로 바뀐 장)
인자: --sessions <기록 폴더...> --out <폴더> [--draw 6]
"""
import argparse
import glob
import json
import os
from dataclasses import replace

import cv2
import numpy as np
import yaml
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree

from amr_vision import path_block as pb
from amr_vision.objects3d import floor_axes
from amr_vision.obstacles import ObstacleConfig, floor_plane_optical, obstacle_cloud
from cloud_viz import font
import eval_unify as E

STATE = {pb.CLEAR: "CLEAR", pb.CAUTION: "CAUTION", pb.BLOCKED: "BLOCKED"}


def corridor_mask(P, axes, c):
    """measure()와 같은 통로 안 점(외톨이 제외)."""
    if not len(P):
        return np.zeros(0, bool), np.zeros((0, 2))
    lonely = np.fromiter((len(x) == 1 for x in cKDTree(P).query_ball_point(P, c.lonely_m)), bool, len(P))
    fl = P @ np.asarray(axes, float)[:2].T
    return (~lonely) & (fl[:, 0] > 0) & (fl[:, 0] <= c.ahead_m) & (np.abs(fl[:, 1]) <= c.half_m), fl


def draw(raw, k, P, mask, title, sub, path):
    img = raw.copy()
    for (x, y, z), m in zip(P, mask):
        if z > 0.1:
            u, v = int(round(x * k[0] / z + k[2])), int(round(y * k[4] / z + k[5]))
            if 0 <= u < 640 and 0 <= v < 480:
                cv2.circle(img, (u, v), 5 if m else 2, (255, 40, 40) if m else (120, 200, 255), -1 if m else 1, cv2.LINE_AA)
    pil = Image.fromarray(img)
    band = Image.new("RGBA", (640, 54), (0, 0, 0, 175))
    pil.paste(band, (0, 0), band)
    d = ImageDraw.Draw(pil)
    d.text((12, 5), title, font=font(18, True), fill=(240, 242, 246))
    d.text((12, 31), sub, font=font(13), fill=(205, 210, 218))
    pil.save(path, quality=88)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--draw", type=int, default=6)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
    base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in ObstacleConfig.__dataclass_fields__}
    pbase = pb.PathBlockConfig(ahead_m=Y["path_block_ahead_m"], half_m=Y["path_block_half_m"], need_gap_m=Y["path_block_need_gap_m"],
                               min_points=Y["path_block_min_points"], lonely_m=Y["path_block_lonely_m"], hold_s=Y["path_block_hold_s"],
                               blind_keep_s=Y["path_block_blind_keep_s"], blind_margin_m=Y["path_block_blind_margin_m"],
                               release_margin_m=Y["path_block_release_margin_m"])
    variants = {"이전": (replace(pbase, min_area_m2=0.0, caution_keep_s=0.0), 6.0),
                "면적": (replace(pbase, min_area_m2=0.003, caution_keep_s=0.0), 6.0),
                "면적+유지": (replace(pbase, min_area_m2=0.003, caution_keep_s=1.0), 6.0),
                "+바닥8°": (replace(pbase, min_area_m2=0.003, caution_keep_s=1.0), 8.0)}
    result = {}
    for folder in a.sessions:
        name = os.path.basename(folder.rstrip("/"))
        recs = []
        for p in glob.glob(os.path.join(folder, "*_scene.json")):
            try:
                recs.append(json.load(open(p)))
            except ValueError:
                pass
        recs.sort(key=lambda r: r["stamp_ns"])
        t0 = recs[0]["stamp_ns"] / 1e9
        judges = {v: pb.PathBlockJudge(c.validate()) for v, (c, _) in variants.items()}
        rows, drawn_f, drawn_t = [], 0, 0
        for seq, r in enumerate(recs):
            t = r["stamp_ns"] / 1e9 - t0
            depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
            oc = r["obstacle_config"]
            k = [float(v) for v in r["camera_k"]]
            row = dict(seq=seq, t=round(t, 1))
            clouds = {}
            for tilt in (6.0, 8.0):
                cfg = ObstacleConfig(**dict(base, camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"],
                                            camera_roll_deg=oc["camera_roll_deg"], ransac_max_tilt_deg=tilt)).validate()
                cl = obstacle_cloud(depth, k, cfg, Y["obstacle_points_voxel_m"], Y["obstacle_points_max_range_m"], seed=seq)
                up, _ = floor_plane_optical(cl["floor"], cfg)
                axes = floor_axes(up)
                cam_h = cl["floor"]["camera_height_m"] or cfg.camera_height_m
                clouds[tilt] = (cl, axes, up, cam_h)
                row[f"floor{int(tilt)}"] = cl["floor"]["source"]
                row[f"h{int(tilt)}"] = round(float(cam_h), 3)
            for v, (c, tilt) in variants.items():
                cl, axes, up, cam_h = clouds[tilt]
                m = pb.measure(cl["points"], cl["labels"], axes, c, k, 640, cam_h, up, 480, areas=cl["areas"])
                j = judges[v].step(t, m)
                row[v] = dict(state=j["state"], id=j["block_id"], hit=m["hit"], n=m["points"], area_cm2=round(m["area"] * 1e4, 1),
                              near=None if np.isnan(m["nearest"]) else round(m["nearest"], 2), gap=round(m["gap"], 2))
            rows.append(row)
            old, new = row["이전"], row["면적"]
            raw = None
            if old["hit"] and not new["hit"] and drawn_f < a.draw:
                cl, axes, _, _ = clouds[6.0]
                P = cl["points"].astype(np.float64)
                mask, _ = corridor_mask(P, axes, variants["면적"][0])
                raw = cv2.cvtColor(cv2.imread(os.path.join(folder, r["rgb_file"])), cv2.COLOR_BGR2RGB)
                draw(raw, k, P, mask, f"{name[:15]} {seq}번 장({t:.0f}초) · 이전 {STATE[old['state']]} → 면적 조건 {STATE[row['면적+유지']['state']]}",
                     f"통로 안 칸 {old['n']}개 · 실제 면적 {old['area_cm2']}cm² (<30) · 가장 가까운 {old['near']}m",
                     os.path.join(a.out, f"f_{name[:15]}_{seq:03d}.jpg"))
                drawn_f += 1
            if row["floor6"] != row["floor8"] and drawn_t < a.draw:
                cl, axes, _, cam_h = clouds[8.0]
                P = cl["points"].astype(np.float64)
                mask, _ = corridor_mask(P, axes, variants["면적"][0])
                raw = cv2.cvtColor(cv2.imread(os.path.join(folder, r["rgb_file"])), cv2.COLOR_BGR2RGB) if raw is None else raw
                f6 = row["면적+유지"]; f8 = row["+바닥8°"]
                draw(raw, k, P, mask, f"{name[:15]} {seq}번 장 · 바닥 6° {row['floor6']} → 8° {row['floor8']}",
                     f"카메라 높이 6° {row['h6']}m → 8° {row['h8']}m (장착 {oc['camera_height_m']:.2f}) · 통로 칸 {f6['n']}→{f8['n']} · {STATE[f6['state']]}→{STATE[f8['state']]}",
                     os.path.join(a.out, f"t_{name[:15]}_{seq:03d}.jpg"))
                drawn_t += 1
        summary = {}
        for v in variants:
            st = [x[v]["state"] for x in rows]
            entries = sum(1 for p, q in zip([pb.CLEAR] + st, st) if q == pb.BLOCKED and p != pb.BLOCKED)
            summary[v] = dict(caution_frames=st.count(pb.CAUTION), blocked_frames=st.count(pb.BLOCKED), blocked_events=entries,
                              block_ids=rows[-1][v]["id"], hit_frames=sum(x[v]["hit"] for x in rows))
        changed = sum(x["floor6"] != x["floor8"] for x in rows)
        result[name] = dict(frames=len(rows), summary=summary, floor_changed=changed, rows=rows)
        print(name, len(rows), "장 |", " | ".join(f"{v}: 구간 {s['block_ids']} 막힘 {s['blocked_events']}회/{s['blocked_frames']}장 주의 {s['caution_frames']}장"
                                               for v, s in summary.items()), f"| 바닥 8°로 바뀐 장 {changed}", flush=True)
    json.dump(result, open(os.path.join(a.out, "fake_block.json"), "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
