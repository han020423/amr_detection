"""장애물 상자 높이 상한 1.0 → 1.5m 전·후 비교(2026-11-17, obstacle_box_max_height_m).
같은 기록을 노드와 같은 처리(eval_unify.Pipeline, 현재 vision.yaml)로 두 번 돌린다: 전 = 상자 높이 1.0m(box_max_height 0), 후 = 지정 값.
벽은 1.0m 아래 점으로 같은 방식으로 찾는지(벽 수·폭·높이 범위 같음), 점구름(막힘 판정 입력)이 같은지, 상자가 어떻게 바뀌는지 본다.
  높아진 상자 = 같은 물체(전 물체 점의 절반 이상이 후 물체 점)의 상자 꼭대기가 0.1m 넘게 높아짐.
  새 상자 = 전 물체 어느 것과도 점이 절반 넘게 겹치지 않는 후 물체(대부분 1.0m 위에만 있는 물체).
  그림 한 줄 = [전: 사진 + 상자] [전: 위에서 본 점구름] [후: 사진 + 상자] [후: 위에서 본 점구름], 1.0m 넘는 상자는 굵은 주황.
출력: <out>/compare.json, <out>/h<번호>.jpg
인자: --session <기록 폴더> --out <폴더> --box-height 1.5 [--no-draw]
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
    cols = [MERGED if i in merged else PALETTE[i % len(PALETTE)] for i in range(len(pts))]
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
    bg = (A > cfg.min_height_m) & (A < cfg.max_height_m) & (d["wall"] < 0)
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
        label = f"{o['nearest_m']:.1f}m · 높이 {top_h:.1f}m" + (" ↑" if i in merged else "")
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--box-height", type=float, default=1.5)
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
    # Pipeline은 settings의 obstacle_* 값이 base보다 우선이라 settings 쪽에서 바꾼다.
    before = E.Pipeline(E.settings("new", dict(Y, obstacle_box_max_height_m=0.0)), base)
    after = E.Pipeline(E.settings("new", dict(Y, obstacle_box_max_height_m=a.box_height)), base)
    frames = []
    for seq, r in enumerate(recs):
        Lb, pb, msb, obb = run(before, r, a.session, seq)
        La, pa, msa, oba = run(after, r, a.session, seq)
        wb, wa = Lb["res"]["walls"], La["res"]["walls"]
        walls_same = [(round(w["width_m"], 2), [round(x, 2) for x in w["height_range_m"]]) for w in wb] ==                      [(round(w["width_m"], 2), [round(x, 2) for x in w["height_range_m"]]) for w in wa]
        depth = cv2.imread(os.path.join(a.session, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
        k = [float(v) for v in r["camera_k"]]
        cb = obstacle_cloud(depth, k, Lb["cfg"], Y["obstacle_points_voxel_m"], Y["obstacle_points_max_range_m"], seed=seq)
        ca = obstacle_cloud(depth, k, La["cfg"], Y["obstacle_points_voxel_m"], Y["obstacle_points_max_range_m"], seed=seq)
        cloud_same = cb["points"].shape == ca["points"].shape and bool(np.allclose(cb["points"], ca["points"])) and bool((cb["labels"] == ca["labels"]).all())
        grown, new = set(), set()
        for i, idx in enumerate(pa):
            got = [j for j in range(len(pb)) if len(pb[j]) and np.mean(np.isin(pb[j], idx)) >= 0.5]
            if not got:
                new.add(i)
            elif top_of(La["obs"][i]) > max(top_of(Lb["obs"][j]) for j in got) + 0.1:
                grown.add(i)
        ob, oa = [describe(o) for o in Lb["obs"]], [describe(o) for o in La["obs"]]
        changed = bool(grown or new or len(ob) != len(oa))
        f = dict(seq=seq, t=round(r["stamp_ns"] / 1e9 - t0, 1), n_before=len(ob), n_after=len(oa), changed=changed,
                 grown=len(grown), new=len(new), tall_after=sum(top_of(o) > 1.0 for o in La["obs"]),
                 new_tops=[round(top_of(La["obs"][i]), 2) for i in sorted(new)], new_dist=[round(float(La["obs"][i]["nearest_m"]), 2) for i in sorted(new)],
                 walls_before=len(wb), walls_after=len(wa), walls_same=walls_same,
                 wall_points_before=int(Lb["res"]["stats"].get("wall_points", 0)), wall_points_after=int(La["res"]["stats"].get("wall_points", 0)),
                 wall_upper_cells=int(La["res"]["stats"].get("wall_upper_cells", 0)), cloud_same=cloud_same,
                 big_before=sum(x["big"] for x in ob), big_after=sum(x["big"] for x in oa),
                 ms_before=round(obb, 1), ms_after=round(oba, 1))
        frames.append(f)
        if changed and not a.no_draw:
            row = panels(a.session, r, Lb, pb, set(), f"전(1.0m) · {f['t']:.0f}초 · 물체 {len(ob)}개") +                   panels(a.session, r, La, pa, {i for i, o in enumerate(La["obs"]) if top_of(o) > 1.0}, f"후({a.box_height}m) · {f['t']:.0f}초 · 물체 {len(oa)}개")
            img = Image.new("RGB", (640 * 2 + 480 * 2 + 12, 480), (0, 0, 0))
            img.paste(row[0], (0, 0)); img.paste(row[1], (640, 0))
            img.paste(row[2], (640 + 480 + 12, 0)); img.paste(row[3], (640 * 2 + 480 + 12, 0))
            ImageDraw.Draw(img).rectangle([1120, 0, 1131, 480], fill=(255, 120, 30))
            img.save(os.path.join(a.out, f"h{seq:03d}.jpg"), quality=80)
        print(seq, len(ob), "→", len(oa), "높아짐", len(grown), "새", len(new), "벽같음", walls_same, "점구름같음", cloud_same, flush=True)
    json.dump(dict(session=os.path.basename(a.session), box_height=a.box_height, frames=frames), open(os.path.join(a.out, "compare.json"), "w"), ensure_ascii=False)
    m = lambda key: np.mean([f[key] for f in frames])
    print(f"물체/장 {m('n_before'):.2f} → {m('n_after'):.2f} | 달라진 장 {sum(f['changed'] for f in frames)}/{len(frames)}"
          f" | 높아진 상자 {sum(f['grown'] for f in frames)} | 새 상자 {sum(f['new'] for f in frames)} | 1.0m 넘는 상자/장 {m('tall_after'):.2f}"
          f" | 큰 상자 {sum(f['big_before'] for f in frames)} → {sum(f['big_after'] for f in frames)}"
          f" | 벽 같은 장 {sum(f['walls_same'] for f in frames)}/{len(frames)} | 점구름 같은 장 {sum(f['cloud_same'] for f in frames)}/{len(frames)}"
          f" | 벽 점 {m('wall_points_before'):.0f} → {m('wall_points_after'):.0f}"
          f" | 장애물 처리 ms {m('ms_before'):.1f} → {m('ms_after'):.1f}")


if __name__ == "__main__":
    main()
