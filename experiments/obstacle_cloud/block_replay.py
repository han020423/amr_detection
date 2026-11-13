"""막힘 판정 재생(2026-11-13): 기록을 노드와 같은 처리로 다시 돌려, VLM이 계획한 막힘 규칙이 언제 나오는지 본다.
규칙(VLM 세션 11-12 전달): 로봇 앞 0.8m·폭 0.9m(로봇 0.7m + 여유 0.1m씩) 통로 안에 장애물이 있고, 앞 0.8m 띠에서 보이는 범위 안에
0.9m 넘는 빈 틈이 없으면 '막힘 후보'. 2초 이상 이어지면 blocked, 후보가 아니게 되면 cleared.
  물체 방식(VLM 계획): 장애물 = 물체 상자(eval_unify.Pipeline = detections·objects3d) 바닥 자리. 같은 추적 번호가 2초 이상 통로 안.
  점구름 방식: 장애물 = /amr/vision/obstacle_points와 같은 점(obstacles.obstacle_cloud, 벽 포함). 이웃 10cm 안 점이 없는 외톨이 점은 빼고,
  통로 안 5점 이상일 때만. 2초 이상 이어지면 blocked.
기록은 약 1초 1장이라 "2초 이상" = 연속 장의 시각 차 ≥ 2초. 카메라 바로 앞(사각)은 보이지 않는다.
출력: <out>/block.json(장별 값·이벤트), <out>/b_<기록>_<번호>.jpg(막힘 시작 장면 그림)
인자: --sessions <기록 폴더...> --out <폴더> [--draw 4]
"""
import argparse
import glob
import json
import math
import os

import cv2
import numpy as np
import yaml
from PIL import Image
from scipy.spatial import cKDTree

from amr_vision import legacy_core as core
from amr_vision.objects3d import floor_axes, yolo_objects_3d
from amr_vision.obstacles import ObstacleConfig, floor_plane_optical, obstacle_cloud
from cloud_viz import blind_distance, corners, photo_panel, top_panel
from amr_vision import path_block as pb
import eval_unify as E

AHEAD, HALF, NEED_GAP, MIN_POINTS, HOLD_S = 0.8, 0.45, 0.9, 5, 2.0
NEW_HOLD_S, BLIND_KEEP_S, BLIND_MARGIN = 1.0, 3.0, 0.15   # 새 방식(2026-11-13): 막힘 1초, 사각으로 사라지면 최대 3초 유지
HFOV = math.atan(320 / 369.0)          # 가로 반시야각(카메라 K 기준 약 41°)
BIN = 0.05


def free_gap(intervals, half_view):
    """보이는 옆 범위(±half_view)에서 장애물 옆 구간들을 빼고 남은 가장 긴 빈 구간(m)."""
    edges = np.arange(-half_view, half_view + 1e-9, BIN)
    occ = np.zeros(len(edges) - 1, bool)
    for lo, hi in intervals:
        occ |= (edges[1:] > lo) & (edges[:-1] < hi)
    best = run = 0
    for o in occ:
        run = 0 if o else run + 1
        best = max(best, run)
    return best * BIN


class Judge:
    """후보가 HOLD_S 이상 이어지면 blocked. key가 주어지면 같은 key(추적 번호)가 이어져야 한다."""

    def __init__(self):
        self.since, self.key, self.blocked = None, None, False

    def step(self, t, cand, key=None):
        event = None
        if not cand:
            if self.blocked:
                event = "cleared"
            self.since, self.key, self.blocked = None, None, False
            return event
        if self.since is None or (key is not None and key != self.key):
            self.since, self.key = t, key
            if self.blocked:                      # 다른 물체로 바뀌면 다시 셈
                self.blocked = False
                event = "cleared"
        if not self.blocked and t - self.since >= HOLD_S:
            self.blocked = True
            event = "blocked"
        return event


class Judge2:
    """새 방식(점구름): 통로에 장애물이 들어오면 바로 caution, 막힘 후보가 NEW_HOLD_S 이상이면 blocked.
    막힘 중 후보가 사라졌는데 직전 가장 가까운 장애물이 사각 근처(사각 + BLIND_MARGIN 안)였으면 바로 풀지 않고
    BLIND_KEEP_S까지 막힘 유지(blind_hold). 그 안에 다시 보이면 막힘 그대로, 넘으면 cleared."""

    def __init__(self):
        self.since, self.blocked, self.caution, self.lost, self.last_near = None, False, False, None, None

    def step(self, t, hit, cand, near, blind):
        events = []
        if hit and not self.caution and not self.blocked:
            events.append("caution")
        self.caution = hit
        if cand:
            self.lost = None
            self.last_near = near
            if self.since is None:
                self.since = t
            if not self.blocked and t - self.since >= NEW_HOLD_S:
                self.blocked = True
                events.append("blocked")
            return events, False
        self.since = None
        if self.blocked:
            near_blind = self.last_near is not None and self.last_near <= blind + BLIND_MARGIN
            if near_blind:
                if self.lost is None:
                    self.lost = t
                if t - self.lost <= BLIND_KEEP_S:
                    return events, True                     # 사각으로 사라짐 → 막힘 유지
            self.blocked, self.lost = False, None
            events.append("cleared")
        return events, False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--draw", type=int, default=4)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    Y = list(yaml.safe_load(open(E.YAML)).values())[0]["ros__parameters"]
    base = {k[len("obstacle_"):]: v for k, v in Y.items() if k.startswith("obstacle_") and k[len("obstacle_"):] in ObstacleConfig.__dataclass_fields__}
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
        pipe = E.Pipeline(E.settings("new", Y), base)
        jc, jo, jn = Judge(), Judge(), pb.PathBlockJudge(pb.PathBlockConfig().validate())
        rows, events, drawn = [], [], 0
        for seq, r in enumerate(recs):
            t = r["stamp_ns"] / 1e9 - t0
            depth = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED).astype(np.float32) * r["depth_16u_scale_m"]
            oc = r["obstacle_config"]
            mount = dict(camera_height_m=oc["camera_height_m"], camera_pitch_deg=oc["camera_pitch_deg"], camera_roll_deg=oc["camera_roll_deg"])
            k = [float(v) for v in r["camera_k"]]
            items = [dict(class_name=y["class_name"], confidence=y["confidence"], box_xyxy=y["box_xyxy"], track_id=y.get("track_id"),
                          depth=core.estimate_depth(depth, y["box_xyxy"], E.ARGS)) for y in (r.get("yolo") or [])]
            pipe.run(depth, k, items, mount, seq, r["stamp_ns"] / 1e9)
            cfg = ObstacleConfig(**dict(base, **mount)).validate()
            cl = obstacle_cloud(depth, k, cfg, Y["obstacle_points_voxel_m"], Y["obstacle_points_max_range_m"], seed=seq)
            P = cl["points"].astype(np.float64)
            up, _ = floor_plane_optical(cl["floor"], cfg)
            axes = floor_axes(up)
            cam_h = cl["floor"]["camera_height_m"] or oc["camera_height_m"]
            blind = blind_distance(k, cam_h, np.asarray(up, float), axes)
            half_view = AHEAD * math.tan(HFOV)
            # 점구름 방식
            if len(P):
                lonely = np.array([len(x) == 1 for x in cKDTree(P).query_ball_point(P, 0.10)])
                fl = P @ axes[:2].T
            else:
                lonely, fl = np.zeros(0, bool), np.zeros((0, 2))
            band = (~lonely) & (fl[:, 0] > 0) & (fl[:, 0] <= AHEAD)
            corr = band & (np.abs(fl[:, 1]) <= HALF)
            c_near = float(fl[corr, 0].min()) if corr.any() else None
            c_gap = free_gap([(l - BIN / 2, l + BIN / 2) for l in fl[band, 1]], half_view)
            c_cand = int(corr.sum()) >= MIN_POINTS and c_gap < NEED_GAP
            # 물체 방식(물체 상자 바닥 자리, 같은 추적 번호)
            o_hit, o_iv, o_near = [], [], None
            # 물체 목록 = YOLO 물체(사람 등, 추적 t<번호>) + 깊이 장애물(o<번호>) — objects3d와 같은 구성
            L = pipe.last
            yb = yolo_objects_3d(L["res"]["debug"], items, L["up"], L["cfg"].min_height_m, min_points=Y["objects3d_min_points"])
            objs = [(f"t{it.get('track_id')}", b) for it, b in zip(items, yb) if b is not None] +                    [(f"o{o['obstacle_track_id']}", o["box3d"]) for o in L["obs"]]
            for key, b in objs:
                if b["method"] != "points" or b.get("center") is None:
                    continue
                fp = corners(b) @ axes[:2].T
                f_lo, f_hi, l_lo, l_hi = fp[:, 0].min(), fp[:, 0].max(), fp[:, 1].min(), fp[:, 1].max()
                if f_hi > 0 and f_lo <= AHEAD:
                    o_iv.append((l_lo, l_hi))
                    if l_hi >= -HALF and l_lo <= HALF:
                        o_hit.append(key)
                        o_near = f_lo if o_near is None else min(o_near, f_lo)
            o_gap = free_gap(o_iv, half_view)
            o_cand = bool(o_hit) and o_gap < NEED_GAP
            ec = jc.step(t, c_cand)
            eo = jo.step(t, o_cand, key=min(o_hit) if o_hit else None)   # 가장 앞 번호(문자열) 기준
            prev_state = jn.state
            jr = jn.step(t, dict(hit=int(corr.sum()) >= MIN_POINTS, cand=c_cand, nearest=c_near if c_near is not None else float('nan'),
                                 gap=c_gap, blind=blind))
            hold = jr["blind_hold"]
            if jr["state"] != prev_state:
                ev = {pb.CLEAR: "cleared", pb.CAUTION: "caution", pb.BLOCKED: "blocked"}[jr["state"]]
                events.append(dict(seq=seq, t=round(t, 1), method="새 방식", event=ev))
            for kind, ev in (("점구름", ec), ("물체", eo)):
                if ev:
                    events.append(dict(seq=seq, t=round(t, 1), method=kind, event=ev))
            rows.append(dict(seq=seq, t=round(t, 1), n_caution=jr["state"] == pb.CAUTION, n_blocked=jr["state"] == pb.BLOCKED, n_hold=hold, c_pts=int(corr.sum()), c_near=c_near, c_gap=round(c_gap, 2), c_cand=bool(c_cand),
                             c_blocked=jc.blocked, o_hit=len(o_hit), o_near=o_near, o_gap=round(o_gap, 2), o_cand=bool(o_cand),
                             o_blocked=jo.blocked, blind=round(blind, 2), floor=cl["floor"]["source"]))
            if ec == "blocked" and drawn < a.draw:
                raw = cv2.cvtColor(cv2.imread(os.path.join(folder, r["rgb_file"])), cv2.COLOR_BGR2RGB)
                lab, hts = cl["labels"], cl["heights"]
                boxes_fp = []
                for o in pipe.last["obs"]:
                    bb = o["box3d"]
                    if bb["method"] == "points" and bb.get("center") is not None:
                        f2 = corners(bb) @ axes[:2].T
                        boxes_fp.append([tuple(f2[j]) for j in (0, 2, 6, 4)])
                left = photo_panel(raw, P, lab, hts, k, f"{t:.0f}초 · 점구름 막힘 시작",
                                   f"통로 안 점 {int(corr.sum())} · 가장 가까운 {c_near:.2f} m · 보이는 빈 틈 {c_gap:.2f} m · 물체 방식 {'막힘' if jo.blocked else '아님'}")
                right = top_panel(fl, lab, hts, boxes_fp, blind, int(corr.sum()))
                img = Image.new("RGB", (1288, 480), (8, 10, 14))
                img.paste(left, (0, 0))
                img.paste(right, (648, 0))
                img.save(os.path.join(a.out, f"b_{name[:15]}_{seq:03d}.jpg"), quality=88)
                drawn += 1
        result[name] = dict(frames=len(rows), cam=round(float(np.median([x["blind"] for x in rows])), 2), rows=rows, events=events)
        nb = lambda key: sum(x[key] for x in rows)
        print(name, f"장 {len(rows)} | 점구름 후보 {nb('c_cand')} 막힘 {nb('c_blocked')} | 물체 후보 {nb('o_cand')} 막힘 {nb('o_blocked')} | "
              f"이벤트 {[(e['t'], e['method'], e['event']) for e in events][:12]}", flush=True)
    json.dump(result, open(os.path.join(a.out, "block.json"), "w"), ensure_ascii=False)


if __name__ == "__main__":
    main()
