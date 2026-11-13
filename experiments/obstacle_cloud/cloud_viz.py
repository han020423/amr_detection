"""장애물 점구름(/amr/vision/obstacle_points) 내용 그림(2026-11-13): 노드와 같은 함수(obstacles.obstacle_cloud, 현재 vision.yaml)로
기록 장면의 점구름을 만들어, 같은 장면의 물체 상자(eval_unify.Pipeline = detections·objects3d)와 함께 보고용으로 그린다.
왼쪽 = 사진 위 점구름(바닥 위 높이를 색으로, 벽은 하늘색). 오른쪽 = 위에서 본 점구름(같은 색), 물체 상자(흰 선),
실제 로봇 크기(폭 0.70 × 길이 0.85m, 카메라 = 앞 끝), 카메라 사각(바닥이 화면 밖인 가까운 구간), 앞 0.8m 통로(폭 0.7m+여유 0.1m씩).
인자: --session <기록 폴더> --out <폴더> --seq 84 170 ...
"""
import argparse
import glob
import json
import math
import os
import time

import cv2
import numpy as np
import yaml
from PIL import Image, ImageDraw, ImageFont

from amr_vision import legacy_core as core
from amr_vision.objects3d import floor_axes
from amr_vision.obstacles import ObstacleConfig, floor_plane_optical, obstacle_cloud
import eval_unify as E

FONT_DIR = "/mnt/c/Windows/Fonts/"
ROBOT_W, ROBOT_L, MARGIN, AHEAD = 0.70, 0.85, 0.10, 0.8
SS = 2   # 위에서 본 그림은 2배로 그려 줄여서 선을 매끄럽게
BG, GRID, INK, MUTED = (16, 19, 25), (40, 46, 56), (232, 236, 242), (140, 148, 162)
WALL = (140, 190, 235)
CORRIDOR = (245, 200, 70)


def font(size, bold=False):
    return ImageFont.truetype(FONT_DIR + ("malgunbd.ttf" if bold else "malgun.ttf"), size)


def height_colors(h):
    """바닥 위 높이(0~1m) → RGB(낮을수록 주황·빨강, 높을수록 노랑)."""
    t = np.clip(np.asarray(h, float), 0, 1)
    lut = cv2.applyColorMap(np.arange(256, dtype=np.uint8).reshape(-1, 1), cv2.COLORMAP_PLASMA)[:, 0, ::-1]
    return lut[(60 + t * 190).astype(int)]


def corners(b):
    ax, ctr, half = np.array(b["axes"]), np.array(b["center"]), np.array(b["size"]) / 2
    return np.array([ctr + ax.T @ (half * np.array([x, y, z])) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)])


def blind_distance(k, height_m, up, axes, image_w=640, image_h=480):
    """화면 맨 아래 가운데 화소의 광선이 바닥에 닿는 앞 거리(그 안 바닥은 화면 밖 = 카메라 사각).
    up: 바닥 위쪽 단위 벡터(광학 좌표), axes[0]: 바닥 기준 앞 방향."""
    ray = np.array([(image_w / 2 - k[2]) / k[0], (image_h - k[5]) / k[4], 1.0])
    down = -float(np.dot(up, ray))
    if down <= 1e-6:
        return float("inf")
    return float(np.dot(axes[0], ray * (height_m / down)))


def photo_panel(raw, P, lab, hts, k, title, sub):
    img = raw.copy()
    over = raw.copy()
    order = np.argsort(-P[:, 2])                       # 먼 점부터 그려 가까운 점이 위에
    cols = height_colors(hts)
    for i in order:
        x, y, z = P[i]
        if z <= 0.1:
            continue
        u, v = int(round(x * k[0] / z + k[2])), int(round(y * k[4] / z + k[5]))
        if 0 <= u < 640 and 0 <= v < 480:
            col = WALL if lab[i] else tuple(int(c) for c in cols[i])
            cv2.circle(over, (u, v), 2, col, -1, cv2.LINE_AA)
    img = cv2.addWeighted(over, 0.75, img, 0.25, 0)
    pil = Image.fromarray(img)
    band = Image.new("RGBA", (640, 52), (0, 0, 0, 170))
    pil.paste(band, (0, 0), band)
    d = ImageDraw.Draw(pil)
    d.text((14, 6), title, font=font(18, True), fill=INK)
    d.text((14, 30), sub, font=font(13), fill=(200, 205, 214))
    return pil


def top_panel(fl, lab, hts, boxes_fp, blind, n_corridor, W=640, H=480):
    """위에서 본 그림(앞 -1.0~4.0m, 옆 ±3.3m)."""
    s = SS
    img = Image.new("RGB", (W * s, H * s), BG)
    d = ImageDraw.Draw(img, "RGBA")
    px = (H - 80) / 5.0 * s                            # m당 화소
    ox, oy = W * s / 2, (H - 20) * s - 1.0 * px        # 카메라 자리
    T = lambda f, lf: (ox - lf * px, oy - f * px)
    for m in range(1, 5):
        y = oy - m * px
        d.line([0, y, W * s, y], fill=GRID, width=s)
        d.text((10 * s, y - 20 * s), f"{m} m", font=font(13 * s), fill=MUTED)
    for lf in (-2, -1, 1, 2):
        x = ox - lf * px
        d.line([x, 60 * s, x, oy + 1.0 * px], fill=(30, 35, 44), width=s)
    # 카메라 사각(바닥이 화면 밖): 시야각 안 가까운 구간
    hfov = math.atan(320 / 369.0)
    if blind < 3:
        reach = blind
        pts = [T(0, 0), T(reach, reach * math.tan(hfov)), T(reach, -reach * math.tan(hfov))]
        d.polygon(pts, fill=(255, 255, 255, 28))
        d.text((T(0, -(ROBOT_W / 2 + MARGIN))[0] + 12 * s, T(min(reach, AHEAD) / 2, 0)[1] - 14 * s),
               f"카메라 사각\n앞 ~{blind:.2f} m 바닥 안 보임", font=font(12 * s), fill=(190, 196, 206))
    # 시야 경계선
    for sign in (1, -1):
        d.line([T(0, 0), T(4.6, sign * 4.6 * math.tan(hfov))], fill=(70, 78, 92), width=s)
    # 앞 0.8m 통로
    half = ROBOT_W / 2 + MARGIN
    x1, y1 = T(AHEAD, half)
    x2, y2 = T(0, -half)
    d.rectangle([x1, y1, x2, y2], fill=CORRIDOR + (38,), outline=CORRIDOR + (220,), width=2 * s)
    d.text((x1 - 118 * s, y1), f"앞 {AHEAD} m 통로\n안 장애물 점 {n_corridor}", font=font(12 * s), fill=CORRIDOR)
    # 로봇(카메라 = 앞 끝 가운데)
    rx1, ry1 = T(0, ROBOT_W / 2)
    rx2, ry2 = T(-ROBOT_L, -ROBOT_W / 2)
    d.rounded_rectangle([rx1, ry1, rx2, ry2], radius=8 * s, fill=(60, 68, 82), outline=(170, 178, 192), width=2 * s)
    d.text(((rx1 + rx2) / 2 - 22 * s, (ry1 + ry2) / 2 - 9 * s), "로봇", font=font(13 * s, True), fill=INK)
    cx, cy = T(0, 0)
    d.ellipse([cx - 5 * s, cy - 5 * s, cx + 5 * s, cy + 5 * s], fill=(255, 255, 255))
    # 점(먼 점 먼저)
    cols = height_colors(hts)
    r = 2.2 * s
    for i in np.argsort(-fl[:, 0]):
        x, y = T(fl[i, 0], fl[i, 1])
        if 0 <= x < W * s and 60 * s <= y < H * s:
            col = WALL if lab[i] else tuple(int(c) for c in cols[i])
            d.ellipse([x - r, y - r, x + r, y + r], fill=col)
    for fp in boxes_fp:
        d.polygon([T(*p) for p in fp], outline=(255, 255, 255, 230), width=2 * s)
    # 머리글과 범례
    d.rectangle([0, 0, W * s, 56 * s], fill=(0, 0, 0, 150))
    d.text((14 * s, 6 * s), "위에서 본 점구름", font=font(18 * s, True), fill=INK)
    lx = 14 * s
    for i, h in enumerate(np.linspace(0, 1, 60)):
        c = tuple(int(v) for v in height_colors([h])[0])
        d.rectangle([lx + i * 2 * s, 34 * s, lx + (i + 1) * 2 * s, 44 * s], fill=c)
    d.text((lx, 44 * s - 1), "", font=font(11 * s), fill=MUTED)
    d.text((lx + 124 * s, 30 * s), "바닥 위 높이 0 → 1 m", font=font(12 * s), fill=(200, 205, 214))
    d.ellipse([lx + 270 * s, 34 * s, lx + 280 * s, 44 * s], fill=WALL)
    d.text((lx + 286 * s, 30 * s), "벽", font=font(12 * s), fill=(200, 205, 214))
    d.rectangle([lx + 318 * s, 33 * s, lx + 332 * s, 45 * s], outline=(255, 255, 255), width=2 * s)
    d.text((lx + 338 * s, 30 * s), "물체 상자", font=font(12 * s), fill=(200, 205, 214))
    return img.resize((W, H), Image.LANCZOS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--seq", type=int, nargs="+", required=True)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
    base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in ObstacleConfig.__dataclass_fields__}
    recs = []
    for p in glob.glob(os.path.join(a.session, "*_scene.json")):
        try:
            recs.append(json.load(open(p)))
        except ValueError:
            pass
    recs.sort(key=lambda r: r["stamp_ns"])
    t0 = recs[0]["stamp_ns"] / 1e9
    pipe = E.Pipeline(E.settings("new", Y), base)
    want, times = set(a.seq), []
    for seq, r in enumerate(recs):
        depth = cv2.imread(os.path.join(a.session, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
        oc = r["obstacle_config"]
        mount = dict(camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"], camera_roll_deg=oc["camera_roll_deg"])
        k = [float(v) for v in r["camera_k"]]
        items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y.get("track_id"),
                      depth=core.estimate_depth(depth, y["box_xyxy"], E.ARGS)) for y in (r.get("yolo") or [])]
        pipe.run(depth, k, items, mount, seq, r["stamp_ns"] / 1e9)
        if seq not in want:
            continue
        cfg = ObstacleConfig(**dict(base, **mount)).validate()
        t = time.perf_counter()
        cl = obstacle_cloud(depth, k, cfg, Y["obstacle_points_voxel_m"], Y["obstacle_points_max_range_m"], seed=seq)
        times.append((time.perf_counter() - t) * 1000)
        P, lab, hts = cl["points"].astype(np.float64), cl["labels"], cl["heights"]
        up, _ = floor_plane_optical(cl["floor"], cfg)
        axes = floor_axes(up)
        fl = P @ axes[:2].T                                   # (앞, 왼쪽)
        corridor = (fl[:, 0] > 0) & (fl[:, 0] <= AHEAD) & (np.abs(fl[:, 1]) <= ROBOT_W / 2 + MARGIN) & (lab == 0)
        cam_h = cl["floor"]["camera_height_m"] or oc["camera_height_m"]
        blind = blind_distance(k, cam_h, np.asarray(up, float), axes)
        boxes_fp = []
        for o in pipe.last["obs"]:
            b = o["box3d"]
            if b["method"] == "points" and b.get("center") is not None:
                fp = corners(b) @ axes[:2].T
                boxes_fp.append([tuple(fp[j]) for j in (0, 2, 6, 4)])
        raw = cv2.cvtColor(cv2.imread(os.path.join(a.session, r["rgb_file"])), cv2.COLOR_BGR2RGB)
        sec = r["stamp_ns"] / 1e9 - t0
        floor_txt = {"ransac": "바닥 찾음", "tracked": "바닥 이어 찾음", "fixed_fallback": "바닥 못 찾아 장착값"}.get(cl["floor"]["source"], cl["floor"]["source"])
        left = photo_panel(raw, P, lab, hts, k, f"{sec:.0f}초 · 점구름 {len(P):,}점",
                           f"카메라 높이 {cam_h:.2f} m · {floor_txt} · 벽 점 {int(lab.sum())} · 물체 상자 {len(boxes_fp)}개")
        right = top_panel(fl, lab, hts, boxes_fp, blind, int(corridor.sum()))
        img = Image.new("RGB", (1280 + 8, 480), (8, 10, 14))
        img.paste(left, (0, 0))
        img.paste(right, (648, 0))
        img.save(os.path.join(a.out, f"cv_{os.path.basename(a.session.rstrip('/'))[:15]}_{seq:03d}.jpg"), quality=90)
        print(seq, f"점 {len(P)} 벽 {int(lab.sum())} 통로 안 {int(corridor.sum())} 물체 {len(boxes_fp)} 사각 {blind:.2f}m", flush=True)
    print(f"obstacle_cloud ms: 평균 {np.mean(times):.1f} 최대 {np.max(times):.1f}")


if __name__ == "__main__":
    main()
