"""벽 찾기 높이도 1.5m로 바꾸면(2026-11-17 사용자 요청) 비교: 같은 기록을 두 번 계산한다.
  B(지금 안) = 상자 1.5m, 벽은 1.0m 아래 점으로 찾고 윗부분(1.0~1.5m)만 벽에 붙임.
  D(벽도 1.5m) = 벽·상자 모두 1.5m 아래 점(obstacle_max_height_m 1.5). 점구름·막힘 판정은 별도로 1.0m을 쓴다고 보고 비교하지 않음.
벽 수·벽 넓이(폭 합), 상자 수, B의 물체가 D에서 벽이 된 것(그 물체 점의 절반 이상이 D 벽 점), D에서 새로 생긴 상자를 센다.
  그림 한 줄 = [B: 사진(벽 파랑 + 상자)] [B: 위에서 본 점구름] [D: 사진] [D: 위에서 본 점구름], 벽이 된 물체는 B 쪽에 빨강.
출력: <out>/compare.json, <out>/d<번호>.jpg
인자: --session <기록 폴더> --out <폴더> [--no-draw]
"""
import argparse
import glob
import json
import os
import time

import cv2
import numpy as np
import yaml
from PIL import Image, ImageDraw, ImageFont

from amr_vision import legacy_core as core
from amr_vision.hints import entry_points
from amr_vision.objects3d import floor_axes
from amr_vision.obstacles import obstacle_cloud
import eval_unify as E

FONT = ImageFont.truetype("/mnt/c/Windows/Fonts/malgunbd.ttf", 15)
FONT_S = ImageFont.truetype("/mnt/c/Windows/Fonts/malgun.ttf", 13)
EDGES = [(0, 1), (1, 3), (3, 2), (2, 0), (4, 5), (5, 7), (7, 6), (6, 4), (0, 4), (1, 5), (2, 6), (3, 7)]
PALETTE = [(90, 170, 255), (120, 220, 140), (240, 200, 80), (200, 130, 255), (90, 220, 220), (255, 140, 180), (170, 200, 90), (150, 160, 255)]
MERGED = (255, 120, 30)


def corners(b):
    ax, ctr, half = np.array(b["axes"]), np.array(b["center"]), np.array(b["size"]) / 2
    return np.array([ctr + ax.T @ (half * np.array([x, y, z])) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])


def run(pipe, r, folder, seq):
    depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
    oc = r["obstacle_config"]
    items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y.get("track_id"),
                  depth=core.estimate_depth(depth, y["box_xyxy"], E.ARGS)) for y in (r.get("yolo") or [])]
    _, ms, _ = pipe.run(depth, [float(v) for v in r["camera_k"]], items, dict(camera_height_m=oc["camera_height_m"],
                        camera_pitch_deg=oc["camera_pitch_deg"], camera_roll_deg=oc["camera_roll_deg"]), r.get("frame_sequence", seq), r["stamp_ns"] / 1e9)
    L = pipe.last
    pts = [entry_points(o, L["res"]["debug"]) for o in L["obs"]]
    return L, pts, ms, L["res"]["stats"].get("obstacle_ms", 0.0)


def describe(o):
    b = o["box3d"]
    hr = b.get("height_range_m") or [None, None]
    return dict(dist=float(o["nearest_m"]), size=[round(float(x), 2) for x in b["size"]], low=hr[1] is not None and hr[1] <= 0.35,
                big=max(b["size"][0], b["size"][1]) > 1.5, box=[round(float(x)) for x in o["box_xyxy"]])


def panels(folder, r, L, pts, merged, title):
    d, k = L["res"]["debug"], L["k"]
    P, U, V = d["points"], d["u"], d["v"]
    axes = floor_axes(L["up"])
    raw = cv2.cvtColor(cv2.imread(os.path.join(folder, r["rgb_file"])), cv2.COLOR_BGR2RGB)
    over = raw.copy()
    for j in np.nonzero(d["wall"] >= 0)[0]:
        cv2.circle(over, (int(U[j]), int(V[j])), 2, (60, 120, 255), -1)
    cols = [(230, 40, 40) if i in merged else PALETTE[i % len(PALETTE)] for i in range(len(pts))]
    for i, idx in enumerate(pts):
        for j in idx:
            cv2.circle(over, (int(U[j]), int(V[j])), 2, cols[i], -1)
    photo = Image.fromarray(cv2.addWeighted(over, 0.6, raw, 0.4, 0))
    dr = ImageDraw.Draw(photo)
    S, PX = 480, 88
    top = Image.new("RGB", (S, S), (18, 20, 26))
    dt = ImageDraw.Draw(top)
    T = lambda fw, lf: (S / 2 - lf * PX, S - 22 - fw * PX)
    for m in range(1, 6):
        y = S - 22 - m * PX
        dt.line([0, y, S, y], fill=(48, 52, 62))
        dt.text((6, y - 17), f"{m}m", font=FONT_S, fill=(130, 136, 150))
    fl = P.astype(np.float64) @ axes[:2].T
    A, cfg = d["above"], L["cfg"]
    bg = (A > cfg.min_height_m) & (A < 1.5) & (d["wall"] < 0)
    owned = np.zeros(len(P), bool)
    for idx in pts:
        owned[idx] = True
    for i in np.nonzero(bg & ~owned)[0][::2]:
        x, y = T(fl[i, 0], fl[i, 1])
        if 0 <= x < S and 0 <= y < S:
            top.putpixel((int(x), int(y)), (100, 104, 114))
    for i in np.nonzero(d["wall"] >= 0)[0][::3]:
        x, y = T(fl[i, 0], fl[i, 1])
        if 0 <= x < S and 0 <= y < S:
            top.putpixel((int(x), int(y)), (80, 150, 255))
    for i, idx in enumerate(pts):
        for j in idx:
            x, y = T(fl[j, 0], fl[j, 1])
            if 0 <= x < S - 1 and 0 <= y < S - 1:
                dt.rectangle([x, y, x + 1, y + 1], fill=cols[i])
    cam = T(0, 0)
    dt.polygon([cam, (cam[0] - 8, cam[1] + 14), (cam[0] + 8, cam[1] + 14)], fill=(255, 255, 255))
    for i, o in enumerate(L["obs"]):
        b = o["box3d"]
        if b["method"] != "points" or b.get("center") is None:
            continue
        cs = corners(b)
        width = 4 if i in merged else 2
        if (cs[:, 2] > 0.2).all():
            uv = [(p[0] * k[0] / p[2] + k[2], p[1] * k[4] / p[2] + k[5]) for p in cs]
            for p, q in EDGES:
                dr.line([uv[p], uv[q]], fill=cols[i], width=width)
        fp = cs @ axes[:2].T
        dt.polygon([T(*fp[j]) for j in (0, 2, 6, 4)], outline=cols[i], width=width)
        top_h = (b.get("height_range_m") or [0, 0])[1]
        label = f"{o['nearest_m']:.1f}m · 높이 {top_h:.1f}m" + (" → 벽" if i in merged else "")
        x1, y1 = o["box_xyxy"][:2]
        ty = max(26, y1 - 20)
        tw = dr.textlength(label, font=FONT)
        dr.rectangle([x1, ty, x1 + tw + 8, ty + 19], fill=(0, 0, 0))
        dr.text((x1 + 4, ty), label, font=FONT, fill=cols[i])
    dr.rectangle([0, 0, 640, 24], fill=(0, 0, 0))
    dr.text((8, 3), title, font=FONT, fill=(255, 255, 255))
    dt.rectangle([0, 0, S, 24], fill=(0, 0, 0))
    dt.text((8, 3), "위에서 본 점구름", font=FONT_S, fill=(220, 220, 220))
    return [photo, top]


def top_of(o):
    return float((o["box3d"].get("height_range_m") or [0, 0])[1] or 0)


def wall_area(walls):
    return sum(w["width_m"] * (w["height_range_m"][1] - w["height_range_m"][0]) for w in walls)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--no-draw", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
    base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in E.ObstacleConfig.__dataclass_fields__}
    recs = []
    for p in glob.glob(os.path.join(a.session, "*_scene.json")):
        try:
            recs.append(json.load(open(p)))
        except ValueError:
            pass
    recs.sort(key=lambda r: r["stamp_ns"])
    t0 = recs[0]["stamp_ns"] / 1e9
    pb_ = E.Pipeline(E.settings("new", dict(Y, obstacle_box_max_height_m=1.5)), base)
    pd_ = E.Pipeline(E.settings("new", dict(Y, obstacle_max_height_m=1.5, obstacle_box_max_height_m=0.0)), base)
    frames = []
    for seq, r in enumerate(recs):
        Lb, pb, _, msb = run(pb_, r, a.session, seq)
        Ld, pd, _, msd = run(pd_, r, a.session, seq)
        wall_d = Ld["res"]["debug"]["wall"] >= 0
        to_wall = {i for i, idx in enumerate(pb) if len(idx) and np.mean(wall_d[idx]) >= 0.5}
        new = {i for i, idx in enumerate(pd) if not any(len(pb[j]) and np.mean(np.isin(pb[j], idx)) >= 0.5 for j in range(len(pb)))}
        wb, wd = Lb["res"]["walls"], Ld["res"]["walls"]
        f = dict(seq=seq, t=round(r["stamp_ns"] / 1e9 - t0, 1), n_b=len(Lb["obs"]), n_d=len(Ld["obs"]), walls_b=len(wb), walls_d=len(wd),
                 wall_area_b=round(wall_area(wb), 2), wall_area_d=round(wall_area(wd), 2),
                 wall_pts_b=int(Lb["res"]["stats"].get("wall_points", 0)), wall_pts_d=int(Ld["res"]["stats"].get("wall_points", 0)),
                 to_wall=len(to_wall), to_wall_dist=[round(float(Lb["obs"][i]["nearest_m"]), 2) for i in sorted(to_wall)],
                 to_wall_top=[round(top_of(Lb["obs"][i]), 2) for i in sorted(to_wall)], new=len(new),
                 big_b=sum(max(o["box3d"]["size"][0], o["box3d"]["size"][1]) > 1.5 for o in Lb["obs"]),
                 big_d=sum(max(o["box3d"]["size"][0], o["box3d"]["size"][1]) > 1.5 for o in Ld["obs"]),
                 ms_b=round(msb, 1), ms_d=round(msd, 1))
        frames.append(f)
        changed = bool(to_wall or new or len(wb) != len(wd))
        if changed and not a.no_draw:
            row = panels(a.session, r, Lb, pb, to_wall, f"B 벽 1.0m · {f['t']:.0f}초 · 벽 {len(wb)} · 물체 {len(Lb['obs'])}") +                   panels(a.session, r, Ld, pd, set(), f"D 벽 1.5m · {f['t']:.0f}초 · 벽 {len(wd)} · 물체 {len(Ld['obs'])}")
            img = Image.new("RGB", (640 * 2 + 480 * 2 + 12, 480), (0, 0, 0))
            img.paste(row[0], (0, 0)); img.paste(row[1], (640, 0))
            img.paste(row[2], (640 + 480 + 12, 0)); img.paste(row[3], (640 * 2 + 480 + 12, 0))
            ImageDraw.Draw(img).rectangle([1120, 0, 1131, 480], fill=(60, 120, 255))
            img.save(os.path.join(a.out, f"d{seq:03d}.jpg"), quality=80)
        print(seq, "벽", len(wb), "→", len(wd), "물체", len(Lb["obs"]), "→", len(Ld["obs"]), "벽이 됨", len(to_wall), "새", len(new), flush=True)
    json.dump(dict(session=os.path.basename(a.session), frames=frames), open(os.path.join(a.out, "compare.json"), "w"), ensure_ascii=False)
    m = lambda key: np.mean([f[key] for f in frames])
    print(f"벽/장 {m('walls_b'):.2f} → {m('walls_d'):.2f} | 벽 넓이/장 {m('wall_area_b'):.2f} → {m('wall_area_d'):.2f} m²"
          f" | 벽 수가 바뀐 장 {sum(f['walls_b'] != f['walls_d'] for f in frames)}/{len(frames)}"
          f" | 물체/장 {m('n_b'):.2f} → {m('n_d'):.2f} | 벽이 된 물체 {sum(f['to_wall'] for f in frames)} | 새 상자 {sum(f['new'] for f in frames)}"
          f" | 큰 상자 {sum(f['big_b'] for f in frames)} → {sum(f['big_d'] for f in frames)} | ms {m('ms_b'):.1f} → {m('ms_d'):.1f}")


if __name__ == "__main__":
    main()
