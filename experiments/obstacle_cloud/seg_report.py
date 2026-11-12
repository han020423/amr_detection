"""점구름 물체 분할 점검(2026-11-12 노트북 기록).
기록의 실시간 발행 결과(detections[i] ↔ objects3d[i], Jetson 나누기·이름 반영)를 깊이 점구름 위에 올려 본다.
점구름(바닥 위 점·벽)은 기록 깊이를 노드와 같은 처리(eval_unify.Pipeline, 현재 vision.yaml)로 다시 만든 것이다.
  지표(프레임마다, 정답 없이 보는 대리 값): 발행 물체 수, 3m 안 바닥 위 점 중 어느 물체 상자에 든 비율(놓친 점),
  상자 채움(위에서 본 5cm 칸 중 점 있는 칸 비율), 큰 상자(한 변 >1.5m, 합침 의심), 붙은 쌍(두 상자 점 사이 <8cm, 쪼개짐 의심).
  추적: 같은 번호가 다음 기록에서 위에서 본 상자 중심이 얼마나 움직였나(카메라 좌표라 카메라가 움직이면 같이 커짐).
출력: <out>/frames.json, tracking.json, f<번호>.jpg(원본 · 분할 겹침 · 위에서 본 점구름).
인자: --session <기록 폴더> --out <폴더> [--pick 24] [--draw 번호 ...]
"""
import argparse
import colorsys
import glob
import json
import os

import cv2
import numpy as np
import yaml
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial import cKDTree

from amr_vision import legacy_core as core
from amr_vision.objects3d import floor_axes
import eval_unify as E

FONT = ImageFont.truetype("/mnt/c/Windows/Fonts/malgunbd.ttf", 15)
FONT_S = ImageFont.truetype("/mnt/c/Windows/Fonts/malgun.ttf", 13)
EDGES = [(0, 1), (1, 3), (3, 2), (2, 0), (4, 5), (5, 7), (7, 6), (6, 4), (0, 4), (1, 5), (2, 6), (3, 7)]
NEAR_M, CELL_M, BIG_M, TOUCH_M = 3.0, 0.05, 1.5, 0.08


def color(key):
    r, g, b = colorsys.hsv_to_rgb((key * 0.618) % 1.0, 0.75, 1.0)
    return int(r * 255), int(g * 255), int(b * 255)


def id_color(ident):
    head, *rest = ident.split("-")
    n = int("".join(ch for ch in head if ch.isdigit()) or 0)
    return color(n * 3 + (int(rest[0]) if rest and rest[0].isdigit() else 0))


def corners(box):
    ax, ctr, half = np.array(box["axes"]), np.array(box["center"]), np.array(box["size"]) / 2
    return np.array([ctr + ax.T @ (half * np.array([a, b, c])) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)])


def fill_ratio(pts, box):
    """위에서 본 상자 면 중 점이 있는 5cm 칸 비율(상자가 물체에 꼭 맞는지)."""
    ax = np.array(box["axes"])
    local = (pts - np.array(box["center"])) @ ax[:2].T
    half = np.array(box["size"][:2]) / 2
    inside = np.all(np.abs(local) <= half + 1e-6, axis=1)
    cells = np.unique(np.floor((local[inside] + half) / CELL_M).astype(int), axis=0)
    total = max(1, int(np.ceil(2 * half[0] / CELL_M)) * int(np.ceil(2 * half[1] / CELL_M)))
    return min(1.0, len(cells) / total)


def live_objects(r, P, above):
    """기록의 실시간 발행 결과: 상자 + 상자 안 바닥 위 점 번호."""
    out = []
    for det, box in zip(r["detections"], r["objects3d"]):
        cls = det["class_id"]
        depth_obj = cls == "obstacle" or cls.startswith("registered:")
        name = "" if cls == "obstacle" else cls.replace("registered:", "")
        index = np.zeros(0, int)
        if box and box.get("center") is not None and box.get("method") == "points":
            ax = np.array(box["axes"])
            local = (P.astype(np.float64) - np.array(box["center"])) @ ax.T
            index = np.nonzero(np.all(np.abs(local) <= np.array(box["size"]) / 2 + 0.03, axis=1) & above)[0]
        else:
            box = None
        pos = det.get("position_xyz") or [None] * 3
        dist = float(np.linalg.norm(pos)) if all(v is not None for v in pos) else float("nan")
        out.append(dict(id=det["id"], name=name, depth_obj=depth_obj, box=box, index=index, box_xyxy=det["box_xyxy"], dist=dist))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--pick", type=int, default=24)
    ap.add_argument("--draw", type=int, nargs="*", default=[])
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
    base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in E.ObstacleConfig.__dataclass_fields__}
    folder = a.session
    recs = sorted((json.load(open(p)) for p in glob.glob(os.path.join(folder, "*_scene.json"))), key=lambda r: r["stamp_ns"])
    pipe = E.Pipeline(E.settings("new", Y), base)
    t0 = recs[0]["stamp_ns"] / 1e9
    frames = []
    pick = set(np.linspace(0, len(recs) - 1, a.pick).astype(int).tolist()) | set(a.draw)
    for seq, r in enumerate(recs):
        depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
        oc = r["obstacle_config"]
        k = [float(v) for v in r["camera_k"]]
        items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y.get("track_id"),
                      depth=core.estimate_depth(depth, y["box_xyxy"], E.ARGS)) for y in (r.get("yolo") or [])]
        _, ms, floor_src = pipe.run(depth, k, items, dict(camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"],
                                                           camera_roll_deg=oc["camera_roll_deg"]), r.get("frame_sequence", seq), r["stamp_ns"] / 1e9)
        L = pipe.last
        d, cfg = L["res"]["debug"], L["cfg"]
        P, A = d["points"], d["above"]
        rng = np.linalg.norm(P, axis=1)
        above = (A > cfg.min_height_m) & (A < cfg.max_height_m) & (d["wall"] < 0) & (P[:, 2] > 0)
        live = live_objects(r, P, above)
        owner = np.full(len(P), -1)
        for i, o in enumerate(live):
            free = o["index"][owner[o["index"]] < 0]
            owner[free] = i
        near = above & (rng <= NEAR_M)
        objs, trees = [], []
        for o in live:
            if o["box"] is None or len(o["index"]) == 0:
                objs.append(None)
                trees.append(None)
                continue
            pts = P[o["index"]].astype(np.float64)
            size = [float(x) for x in o["box"]["size"]]
            objs.append(dict(id=o["id"], name=o["name"], depth_obj=o["depth_obj"], points=int(len(o["index"])), size=size,
                             yaw=float(o["box"].get("yaw_deg", 0.0)), dist=o["dist"], fill=round(fill_ratio(pts, o["box"]), 3),
                             big=bool(max(size[0], size[1]) > BIG_M)))
            trees.append(cKDTree(pts[:: max(1, len(pts) // 800)]))
        touch = []
        for i in range(len(live)):
            for j in range(i + 1, len(live)):
                if trees[i] is None or trees[j] is None:
                    continue
                dd, _ = trees[j].query(trees[i].data, k=1, distance_upper_bound=TOUCH_M)
                if np.isfinite(dd).any():
                    touch.append([live[i]["id"], live[j]["id"]])
        f = dict(seq=seq, t=round(r["stamp_ns"] / 1e9 - t0, 2), stamp=r["stamp_ns"], floor=floor_src, live_floor=r["floor"]["source"],
                 cam_h=r["floor"]["camera_height_m"], n=sum(o["depth_obj"] for o in live), n_all=len(live), n_replay=len(L["obs"]),
                 n_yolo=len(items), walls=len(r.get("walls") or []), near_pts=int(near.sum()), in_obj=int((near & (owner >= 0)).sum()),
                 ms=round(ms, 1), live_ms=r["timing_ms"].get("scene_ms"), objs=objs, touch=touch,
                 names=[o["name"] for o in live if o["name"]], split=sum("-" in o["id"] for o in live))
        frames.append(f)
        if seq in pick:
            draw(folder, r, L, live, owner, above, f, a.out)
        print(seq, f["n"], f["n_replay"], floor_src, f"{ms:.0f}ms", flush=True)
    json.dump(frames, open(os.path.join(a.out, "frames.json"), "w"), ensure_ascii=False)
    json.dump(sorted(pick), open(os.path.join(a.out, "drawn.json"), "w"))
    live_tracking(recs, a.out)


def live_tracking(recs, out):
    """실시간 결과 추적: 같은 번호 다음 등장까지 위에서 본 상자 중심 이동, 번호 수명(기록 장 수)."""
    last, moves, life = {}, [], {}
    for seq, r in enumerate(recs):
        t = r["stamp_ns"] / 1e9
        for det, ob in zip(r["detections"], r["objects3d"]):
            if not ob or ob.get("center") is None or not det["id"].startswith("o"):
                continue
            c = np.array(ob["center"]) @ np.array(ob["axes"])[:2].T
            tid = det["id"]
            life.setdefault(tid, []).append(seq)
            if tid in last:
                moves.append(dict(move=float(np.linalg.norm(c - last[tid][0])), dt=t - last[tid][1], gap=seq - last[tid][2]))
            last[tid] = (c, t, seq)
    m = np.array([x["move"] for x in moves])
    lens = np.array([len(v) for v in life.values()])
    json.dump(dict(links=len(m), same=int((m <= 0.5).sum()), mid=int(((m > 0.5) & (m <= 1)).sum()), far=int((m > 1).sum()),
                   ids=len(life), life_median=float(np.median(lens)), life_ge10=int((lens >= 10).sum()), life_1=int((lens == 1).sum()),
                   moves=[round(x, 3) for x in m.tolist()]), open(os.path.join(out, "tracking.json"), "w"))
    print("추적", len(m), "번호", len(life))


def draw(folder, r, L, live, owner, above, f, out):
    d, k, up = L["res"]["debug"], L["k"], L["up"]
    P, U, V = d["points"], d["u"], d["v"]
    axes = floor_axes(up)
    raw = cv2.cvtColor(cv2.imread(os.path.join(folder, r["rgb_file"])), cv2.COLOR_BGR2RGB)
    over = raw.copy()
    wall = d["wall"] >= 0
    for i in np.nonzero(wall)[0][::2]:
        cv2.circle(over, (int(U[i]), int(V[i])), 1, (80, 150, 255), -1)
    cols = [id_color(o["id"]) if o["depth_obj"] else (255, 255, 255) for o in live]
    for i in range(len(live)):
        for j in np.nonzero(owner == i)[0]:
            cv2.circle(over, (int(U[j]), int(V[j])), 2, cols[i], -1)
    photo = Image.fromarray(cv2.addWeighted(over, 0.6, raw, 0.4, 0))
    dr = ImageDraw.Draw(photo)
    S, PX = 520, 95
    top = Image.new("RGB", (S, S), (18, 20, 26))
    dt = ImageDraw.Draw(top)
    T = lambda fw, lf: (S / 2 - lf * PX, S - 24 - fw * PX)
    for m in range(1, 6):
        y = S - 24 - m * PX
        dt.line([0, y, S, y], fill=(48, 52, 62))
        dt.text((6, y - 17), f"{m}m", font=FONT_S, fill=(130, 136, 150))
    fl = P.astype(np.float64) @ axes[:2].T

    def dot(i, c, big=False):
        x, y = T(fl[i, 0], fl[i, 1])
        if 0 <= x < S - 1 and 0 <= y < S - 1:
            if big:
                dt.rectangle([x, y, x + 1, y + 1], fill=c)
            else:
                top.putpixel((int(x), int(y)), c)

    for i in np.nonzero(above & (owner < 0))[0][::2]:
        dot(i, (105, 108, 118))
    for i in np.nonzero(wall)[0][::3]:
        dot(i, (80, 150, 255))
    for i in range(len(live)):
        for j in np.nonzero(owner == i)[0]:
            dot(j, cols[i], True)
    cam = T(0, 0)
    dt.polygon([cam, (cam[0] - 8, cam[1] + 14), (cam[0] + 8, cam[1] + 14)], fill=(255, 255, 255))
    for i, o in enumerate(live):
        c = cols[i]
        tag = o["id"] + (f" {o['name']}" if o["name"] else "")
        if o["box"] is not None:
            cs = corners(o["box"])
            if (cs[:, 2] > 0.2).all():
                uv = [(p[0] * k[0] / p[2] + k[2], p[1] * k[4] / p[2] + k[5]) for p in cs]
                for p, q in EDGES:
                    dr.line([uv[p], uv[q]], fill=c, width=2)
            fp = cs @ axes[:2].T
            poly = [T(*fp[j]) for j in (0, 2, 6, 4)]
            dt.polygon(poly, outline=c, width=2)
            cx, cy = np.mean(poly, axis=0)
            dt.text((cx + 6, cy - 8), tag, font=FONT_S, fill=c)
        else:
            dr.rectangle(o["box_xyxy"], outline=c, width=2)
        label = f"{tag} {o['dist']:.1f}m"
        x1, y1 = o["box_xyxy"][:2]
        tw = dr.textlength(label, font=FONT)
        ty = max(26, y1 - 20)
        dr.rectangle([x1, ty, x1 + tw + 8, ty + 19], fill=(0, 0, 0))
        dr.text((x1 + 4, ty), label, font=FONT, fill=c)
    dr.rectangle([0, 0, 640, 24], fill=(0, 0, 0))
    dr.text((8, 3), f"분할 결과 · 깊이 물체 {f['n']}개 · 바닥 {f['floor']}", font=FONT, fill=(255, 255, 255))
    dt.rectangle([0, 0, S, 24], fill=(0, 0, 0))
    dt.text((8, 3), "위에서 본 점구름 · 색 = 물체 / 회색 = 물체 아님 / 파랑 = 벽", font=FONT_S, fill=(220, 220, 220))
    raw_img = Image.fromarray(raw)
    rd = ImageDraw.Draw(raw_img)
    rd.rectangle([0, 0, 640, 24], fill=(0, 0, 0))
    rd.text((8, 3), f"카메라 원본 · {f['t']:.0f}초", font=FONT, fill=(255, 255, 255))
    img = Image.new("RGB", (640 * 2 + 480, 480), (0, 0, 0))
    img.paste(raw_img, (0, 0))
    img.paste(photo, (640, 0))
    img.paste(top.resize((480, 480)), (1280, 0))
    img.save(os.path.join(out, f"f{f['seq']:03d}.jpg"), quality=84)


if __name__ == "__main__":
    main()
