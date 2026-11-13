"""바닥 높이 오차 지도(2026-11-12): 최소 높이를 낮추면 빈 바닥이 1.0~1.2m 앞·화면 가장자리에서 장애물이 되는 원인 찾기.
RANSAC으로 바닥을 찾은 프레임에서 바닥 근처 점(바닥 위 높이 |h| < 8cm, 장애물 덩어리·벽 아님)의 높이를 모아
  ① 사진 위치(32px 칸)별 평균 높이, ② 위에서 본 자리(앞·옆 10cm 칸)별 평균 높이, ③ 앞 거리별 평균·분포를 낸다.
평평한 바닥이면 어디서나 0 근처여야 한다. 모양으로 원인을 가른다: 동심원 = 렌즈 왜곡, 한 방향 경사 = 기울기 추정,
특정 거리 띠 = 깊이 센서 거리 오차.
인자: --sessions <기록 폴더...> --out <폴더> [--step 3]
"""
import argparse
import glob
import json
import os

import cv2
import numpy as np
import yaml
from PIL import Image, ImageDraw, ImageFont

from amr_vision.obstacles import ObstacleConfig, detect_obstacles, floor_plane_optical
from amr_vision.objects3d import floor_axes
import eval_unify as E

FONT = ImageFont.truetype("/mnt/c/Windows/Fonts/malgunbd.ttf", 16)
FONT_S = ImageFont.truetype("/mnt/c/Windows/Fonts/malgun.ttf", 13)
CELL_PX, CELL_M, LIM = 32, 0.1, 0.08


def colorize(mean, count, vmax=0.04, min_count=30):
    """평균 높이(m) → 색(파랑 = 가라앉음, 흰색 = 0, 빨강 = 뜸). 점이 적은 칸은 회색."""
    t = np.clip(mean / vmax, -1, 1)
    img = np.zeros(mean.shape + (3,), np.uint8)
    pos, neg = t > 0, t <= 0
    img[..., 0] = np.where(pos, 255, 255 * (1 + t)).astype(np.uint8)
    img[..., 1] = (255 * (1 - np.abs(t))).astype(np.uint8)
    img[..., 2] = np.where(neg, 255, 255 * (1 - t)).astype(np.uint8)
    img[count < min_count] = (70, 70, 70)
    return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--step", type=int, default=3)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
    base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in ObstacleConfig.__dataclass_fields__}
    summary = {}
    for folder in a.sessions:
        name = os.path.basename(folder.rstrip("/"))
        recs = []
        for p in glob.glob(os.path.join(folder, "*_scene.json")):
            try:
                recs.append(json.load(open(p)))
            except ValueError:
                pass
        recs = sorted(recs, key=lambda r: r["stamp_ns"])[:: a.step]
        W, H = 640 // CELL_PX, 480 // CELL_PX
        img_sum, img_cnt = np.zeros((H, W)), np.zeros((H, W))
        nx, nz = 60, 50                       # 옆 ±3m, 앞 0~5m (10cm 칸)
        top_sum, top_cnt = np.zeros((nz, nx)), np.zeros((nz, nx))
        zb = np.arange(0.3, 5.01, 0.1)
        z_vals = [[] for _ in zb[:-1]]
        used, cams = 0, []
        for seq, r in enumerate(recs):
            oc = r["obstacle_config"]
            cfg = ObstacleConfig(**dict(base, camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"],
                                        camera_roll_deg=oc["camera_roll_deg"])).validate()
            depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
            res = detect_obstacles(depth, [float(v) for v in r["camera_k"]], cfg, seed=seq, debug=True)
            if res["floor"]["source"] != "ransac":
                continue
            d = res["debug"]
            up, _ = floor_plane_optical(res["floor"], cfg)
            axes = floor_axes(up)
            sel = (np.abs(d["above"]) < LIM) & (d["cluster"] < 0) & (d["wall"] < 0)
            h = d["above"][sel].astype(np.float64)
            cu, cv = (d["u"][sel] // CELL_PX).astype(int), (d["v"][sel] // CELL_PX).astype(int)
            np.add.at(img_sum, (cv, cu), h)
            np.add.at(img_cnt, (cv, cu), 1)
            fl = d["points"][sel].astype(np.float64) @ axes[:2].T       # (앞, 왼쪽)
            iz, ix = np.floor(fl[:, 0] / CELL_M).astype(int), np.floor(-fl[:, 1] / CELL_M).astype(int) + nx // 2
            ok = (iz >= 0) & (iz < nz) & (ix >= 0) & (ix < nx)
            np.add.at(top_sum, (iz[ok], ix[ok]), h[ok])
            np.add.at(top_cnt, (iz[ok], ix[ok]), 1)
            bi = np.digitize(fl[:, 0], zb) - 1
            for b in np.unique(bi):
                if 0 <= b < len(z_vals):
                    z_vals[b].append(h[bi == b][:: 4])
            used += 1
            cams.append(res["floor"]["camera_height_m"])
        img_mean = img_sum / np.maximum(img_cnt, 1)
        top_mean = top_sum / np.maximum(top_cnt, 1)
        zs = []
        for b, chunks in enumerate(z_vals):
            v = np.concatenate(chunks) if chunks else np.zeros(0)
            if len(v) > 200:
                zs.append(dict(z=round(float(zb[b] + 0.05), 2), mean=round(float(v.mean()), 4), p95=round(float(np.percentile(v, 95)), 4),
                               above3=round(float((v > 0.03).mean()), 4), above2=round(float((v > 0.02).mean()), 4), n=int(len(v))))
        summary[name] = dict(frames=used, cam=round(float(np.median(cams)), 3) if cams else None, z=zs)
        # 그림: [사진 위치별(평균 높이)] [위에서 본 자리별] [거리별 평균·95%]
        a_img = Image.fromarray(cv2.resize(colorize(img_mean, img_cnt), (640, 480), interpolation=cv2.INTER_NEAREST))
        dr = ImageDraw.Draw(a_img)
        for y in range(H):
            for x in range(W):
                if img_cnt[y, x] >= 30:
                    dr.text((x * CELL_PX + 2, y * CELL_PX + 8), f"{img_mean[y, x] * 100:.0f}", font=FONT_S, fill=(0, 0, 0))
        dr.rectangle([0, 0, 640, 24], fill=(0, 0, 0))
        dr.text((8, 3), "사진 위치별 바닥 높이(cm) · 빨강 = 뜸, 파랑 = 가라앉음", font=FONT, fill=(255, 255, 255))
        b_arr = colorize(top_mean[::-1], top_cnt[::-1])
        b_img = Image.fromarray(cv2.resize(b_arr, (480, 400), interpolation=cv2.INTER_NEAREST))
        db = ImageDraw.Draw(b_img)
        for m in range(1, 5):
            y = 400 - m * 80
            db.line([0, y, 480, y], fill=(40, 40, 40))
            db.text((4, y - 16), f"{m}m", font=FONT_S, fill=(0, 0, 0))
        db.polygon([(240, 400), (232, 386), (248, 386)], fill=(0, 0, 0))
        db.rectangle([0, 0, 480, 24], fill=(0, 0, 0))
        db.text((8, 3), "위에서 본 바닥 높이(카메라 = 아래 가운데)", font=FONT_S, fill=(255, 255, 255))
        c_img = Image.new("RGB", (480, 400), (255, 255, 255))
        dc = ImageDraw.Draw(c_img)
        X = lambda z: 40 + (z - 0.3) / 4.7 * 420
        Yc = lambda v: 200 - v / 0.06 * 170
        for v in (-0.04, -0.02, 0, 0.02, 0.04):
            dc.line([40, Yc(v), 460, Yc(v)], fill=(220, 220, 220) if v else (120, 120, 120))
            dc.text((2, Yc(v) - 8), f"{v * 100:+.0f}", font=FONT_S, fill=(90, 90, 90))
        for z in range(1, 6):
            dc.text((X(z) - 8, 372), f"{z}m", font=FONT_S, fill=(90, 90, 90))
        for key, col in (("mean", (31, 95, 191)), ("p95", (201, 58, 50))):
            pts = [(X(s["z"]), Yc(s[key])) for s in zs]
            if len(pts) > 1:
                dc.line(pts, fill=col, width=3)
        dc.rectangle([0, 0, 480, 24], fill=(0, 0, 0))
        dc.text((8, 3), "앞 거리별 바닥 높이(cm) · 파랑 평균, 빨강 95%", font=FONT_S, fill=(255, 255, 255))
        sheet = Image.new("RGB", (640 + 480 + 480, 480), (0, 0, 0))
        sheet.paste(a_img, (0, 0)); sheet.paste(b_img, (640, 40)); sheet.paste(c_img, (1120, 40))
        ImageDraw.Draw(sheet).text((650, 450), f"{name} · 바닥 찾은 {used}장 · 카메라 {summary[name]['cam']}m", font=FONT_S, fill=(220, 220, 220))
        sheet.save(os.path.join(a.out, f"res_{name[:15]}.jpg"), quality=85)
        np.savez(os.path.join(a.out, f"res_{name[:15]}.npz"), img_mean=img_mean, img_cnt=img_cnt, top_mean=top_mean, top_cnt=top_cnt)
        print(name, used, "장 | 거리별 평균·95%(cm):", " ".join(f"{s['z']:.1f}:{s['mean'] * 100:+.1f}/{s['p95'] * 100:+.1f}" for s in zs[::3]), flush=True)
    json.dump(summary, open(os.path.join(a.out, "floor_residual.json"), "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
