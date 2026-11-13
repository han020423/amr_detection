"""장애물 최소 높이(obstacle_min_height_m) 낮추기 시험(2026-11-12, 로봇 넘는 턱 약 1cm, 지금 기준 5cm).
같은 기록을 노드와 같은 처리(eval_unify.Pipeline, 현재 vision.yaml)로 기준값마다 돌려, 5cm 기준과 비교한다.
  띠 점 = 바닥 위 기준값~5cm 사이 점(3m 안). 새 물체 = 점의 70% 이상이 5cm 기준 물체 점 밖인 물체(새로 생긴 물체).
  낮은 새 물체 = 새 물체 중 높이 98% 지점이 5cm 미만(기준을 낮춰서만 보이는 것: 진짜 낮은 물체 또는 바닥 잡음).
출력: <out>/low_height.json(프레임별 지표), <out>/l_<기록>_<번호>.jpg(새 물체가 많은 장면과 고른 장면).
  그림 한 줄 = [사진·5cm(지금)] [사진·3cm] [사진·2cm] [위에서 본 점구름·2cm]. 빨강 = 새로 생긴 물체, 노랑 점 = 띠 점.
인자: --sessions <기록 폴더...> --out <폴더> [--thresholds 0.05 0.04 0.03 0.02] [--step 1] [--draw 6]
"""
import argparse
import glob
import json
import os

import cv2
import numpy as np
import yaml
from PIL import Image, ImageDraw, ImageFont

from amr_vision import legacy_core as core
from amr_vision.hints import entry_points
from amr_vision.objects3d import floor_axes
import eval_unify as E

FONT = ImageFont.truetype("/mnt/c/Windows/Fonts/malgunbd.ttf", 16)
FONT_S = ImageFont.truetype("/mnt/c/Windows/Fonts/malgun.ttf", 13)
NEAR_M, BASE = 3.0, 0.05


def run(pipe, r, folder, seq, depth):
    oc = r["obstacle_config"]
    items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y.get("track_id"),
                  depth=core.estimate_depth(depth, y["box_xyxy"], E.ARGS)) for y in (r.get("yolo") or [])]
    _, ms, src = pipe.run(depth, [float(v) for v in r["camera_k"]], items, dict(camera_height_m=oc["camera_height_m"],
                          camera_pitch_deg=oc["camera_pitch_deg"], camera_roll_deg=oc["camera_roll_deg"]), seq, r["stamp_ns"] / 1e9)
    L = pipe.last
    return L, [entry_points(o, L["res"]["debug"]) for o in L["obs"]], L["res"]["stats"].get("obstacle_ms", 0.0), src


def photo(folder, r, L, pts, new, band, title):
    d = L["res"]["debug"]
    U, V = d["u"], d["v"]
    raw = cv2.cvtColor(cv2.imread(os.path.join(folder, r["rgb_file"])), cv2.COLOR_BGR2RGB)
    over = raw.copy()
    for j in np.nonzero(band)[0]:
        cv2.circle(over, (int(U[j]), int(V[j])), 1, (255, 225, 0), -1)
    for i, idx in enumerate(pts):
        col = (255, 40, 40) if i in new else (120, 190, 255)
        for j in idx[:: (1 if i in new else 3)]:
            cv2.circle(over, (int(U[j]), int(V[j])), 2 if i in new else 1, col, -1)
    img = Image.fromarray(cv2.addWeighted(over, 0.7, raw, 0.3, 0))
    dr = ImageDraw.Draw(img)
    for i, o in enumerate(L["obs"]):
        x1, y1, x2, y2 = o["box_xyxy"]
        if i in new:
            dr.rectangle([x1, y1, x2, y2], outline=(255, 40, 40), width=3)
            dr.text((x1 + 2, max(26, y1 - 18)), f"새 {o['nearest_m']:.1f}m", font=FONT_S, fill=(255, 60, 60))
        else:
            dr.rectangle([x1, y1, x2, y2], outline=(120, 190, 255), width=1)
    dr.rectangle([0, 0, 640, 24], fill=(0, 0, 0))
    dr.text((8, 3), title, font=FONT, fill=(255, 255, 255))
    return img


def top(L, pts, new, band):
    d = L["res"]["debug"]
    axes = floor_axes(L["up"])
    fl = d["points"].astype(np.float64) @ axes[:2].T
    S, PX = 480, 120
    img = Image.new("RGB", (S, S), (18, 20, 26))
    dr = ImageDraw.Draw(img)
    T = lambda fw, lf: (S / 2 - lf * PX, S - 22 - fw * PX)
    for m in range(1, 4):
        y = S - 22 - m * PX
        dr.line([0, y, S, y], fill=(48, 52, 62))
        dr.text((6, y - 17), f"{m}m", font=FONT_S, fill=(130, 136, 150))
    for idx, col in [(np.nonzero(band)[0], (255, 225, 0))] + [(p, (255, 40, 40) if i in new else (90, 150, 230)) for i, p in enumerate(pts)]:
        for j in idx:
            x, y = T(fl[j, 0], fl[j, 1])
            if 0 <= x < S and 0 <= y < S:
                img.putpixel((int(x), int(y)), col)
    cam = T(0, 0)
    dr.polygon([cam, (cam[0] - 8, cam[1] + 14), (cam[0] + 8, cam[1] + 14)], fill=(255, 255, 255))
    dr.rectangle([0, 0, S, 24], fill=(0, 0, 0))
    dr.text((8, 3), "위에서 본 점(2cm) · 노랑 = 2~5cm 띠 점", font=FONT_S, fill=(220, 220, 220))
    return img


def process(folder, name, recs, thresholds, Y, base, out_dir, picks=None):
    """기준값마다 파이프라인을 처음부터 돌려 프레임별 지표를 낸다. picks가 있으면 그 장면만 그림을 저장한다."""
    pipes = {t: E.Pipeline(dict(E.settings("new", Y), obstacle_min_height_m=t), base) for t in thresholds}
    frames = []
    low_t = min(thresholds)
    for seq, r in enumerate(recs):
        depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
        out = {t: run(pipes[t], r, folder, seq, depth) for t in thresholds}
        Lb, pb = out[BASE][0], out[BASE][1]
        base_pts = np.zeros(len(Lb["res"]["debug"]["u"]), bool)
        for idx in pb:
            base_pts[idx] = True
        f = dict(seq=seq, cam_h=r["floor"].get("camera_height_m"), floor=out[BASE][3], per={})
        dd = {}
        for t in thresholds:
            L, pts, ms, src = out[t]
            d = L["res"]["debug"]
            rng = np.linalg.norm(d["points"], axis=1)
            band = (d["above"] >= t) & (d["above"] < BASE) & (rng <= NEAR_M) & (d["wall"] < 0)
            owned = np.zeros(len(d["u"]), bool)
            for idx in pts:
                owned[idx] = True
            new, new_items = set(), []
            for i, (o, idx) in enumerate(zip(L["obs"], pts)):
                if len(idx) == 0 or np.mean(~base_pts[idx]) < 0.7:
                    continue
                top98 = float(np.percentile(d["above"][idx], 98))
                new.add(i)
                new_items.append(dict(dist=round(float(o["nearest_m"]), 2), points=int(len(idx)), low=top98 < BASE,
                                      top=round(top98, 3), box=[round(float(v)) for v in o["box_xyxy"]]))
            f["per"][str(t)] = dict(n=len(L["obs"]), band=int(band.sum()), band_in_obj=int((band & owned).sum()), new=new_items,
                                    big=sum(max(o["box3d"]["size"][:2]) > 1.5 for o in L["obs"] if o["box3d"]["method"] == "points"),
                                    ms=round(ms, 1))
            dd[t] = (L, pts, new, band)
        frames.append(f)
        if picks is not None and seq in picks:
            row = []
            for t in (BASE, 0.03, low_t):
                L, pts, new, band = dd[t]
                row.append(photo(folder, r, L, pts, new if t != BASE else set(), band if t != BASE else np.zeros_like(band),
                                 f"{int(round(t * 100))}cm{' (지금)' if t == BASE else ''} · 물체 {len(L['obs'])}개" + (f" · 새 {len(new)}" if t != BASE else "")))
            L, pts, new, band = dd[low_t]
            row.append(top(L, pts, new, band))
            img = Image.new("RGB", (640 * 3 + 480, 480), (0, 0, 0))
            for i, p in enumerate(row):
                img.paste(p, (640 * i, 0))
            ImageDraw.Draw(img).text((1930, 455), f"{name[:15]} #{seq} 카메라 {f['cam_h'] or 0:.2f}m", font=FONT_S, fill=(200, 200, 200))
            img.save(os.path.join(out_dir, f"l_{name[:15]}_{seq:03d}.jpg"), quality=80)
    return frames


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--thresholds", type=float, nargs="+", default=[0.05, 0.04, 0.03, 0.02])
    ap.add_argument("--step", type=int, default=1)
    ap.add_argument("--draw", type=int, default=6)
    ap.add_argument("--extra", type=int, nargs="*", default=[], help="꼭 그릴 장면 번호(step 적용 뒤 번호)")
    ap.add_argument("--draw-only", action="store_true", help="지표 실행 없이 --extra 장면만 그림")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
    base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in E.ObstacleConfig.__dataclass_fields__}
    result = {}
    for folder in a.sessions:
        name = os.path.basename(folder.rstrip("/"))
        recs = []
        for path in glob.glob(os.path.join(folder, "*_scene.json")):
            try:
                recs.append(json.load(open(path)))
            except ValueError:
                print("읽기 실패, 건너뜀:", os.path.basename(path), flush=True)
        recs = sorted(recs, key=lambda r: r["stamp_ns"])[:: a.step]
        if a.draw_only:
            process(folder, name, recs, a.thresholds, Y, base, a.out, picks=set(a.extra))
            continue
        frames = process(folder, name, recs, a.thresholds, Y, base, a.out, picks=None)
        result[name] = frames
        # 그림(두 번째 실행, 추적 상태가 같도록 처음부터): 2cm 새 물체가 많은 장면 절반 + 고르게 절반
        order = sorted(range(len(frames)), key=lambda i: -len(frames[i]["per"][str(min(a.thresholds))]["new"]))
        picks = set(order[: a.draw // 2]) | set(np.linspace(0, len(frames) - 1, a.draw - a.draw // 2).astype(int).tolist()) | set(a.extra)
        process(folder, name, recs, a.thresholds, Y, base, a.out, picks=picks)
        for t in a.thresholds:
            per = [f["per"][str(t)] for f in frames]
            nn = [len(p["new"]) for p in per]
            low = [sum(x["low"] for x in p["new"]) for p in per]
            print(f"{name} {t:.2f}m: 물체/장 {np.mean([p['n'] for p in per]):.2f} | 새 물체/장 {np.mean(nn):.2f} (낮은 것 {np.mean(low):.2f}) | "
                  f"띠 점/장 {np.mean([p['band'] for p in per]):.0f} (물체에 든 {np.mean([p['band_in_obj'] for p in per]):.0f}) | "
                  f"큰 상자 {sum(p['big'] for p in per)} | ms {np.mean([p['ms'] for p in per]):.1f}", flush=True)
    if not a.draw_only:
        json.dump(result, open(os.path.join(a.out, "low_height.json"), "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
