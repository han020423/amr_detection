"""앞 통로 막힘 판정(/amr/vision/path_block, 2026-11-13 VLM 합의 A안: amr이 판정, VLM은 결과만 받음).

장애물 점구름(obstacles.obstacle_cloud 결과)으로 판정한다. 물체 목록은 "무엇이 막았나" 설명용(object_ids)으로만 쓴다.
기록 13개 재현(experiments/obstacle_cloud/block_replay.py Judge2): 물체 상자 방식보다 막힘·풀림이 덜 번갈아 나오고,
0.3m까지 다가와 물체 목록에서 빠진 장애물도 잡는다.
"""
import math
from dataclasses import dataclass

import numpy as np
from scipy.spatial import cKDTree

CLEAR, CAUTION, BLOCKED = 0, 1, 2


@dataclass
class PathBlockConfig:
    ahead_m: float = 0.8          # 통로 길이(카메라 앞)
    half_m: float = 0.45          # 통로 반폭(로봇 0.70m/2 + 여유 0.1m)
    need_gap_m: float = 0.9       # 이 폭 넘는 빈 틈이 보이면 막힘 아님
    min_points: int = 5           # 통로 안 이 점 수 이상이면 장애물 있음
    lonely_m: float = 0.10        # 이 거리 안에 다른 점이 없으면 외톨이(잡음)로 뺀다
    hold_s: float = 1.0           # 막힘 후보가 이만큼 이어지면 BLOCKED
    blind_keep_s: float = 3.0     # 사각 근처에서 사라진 장애물은 이만큼 BLOCKED 유지
    blind_margin_m: float = 0.15  # 사각 + 이 거리 안에서 사라지면 사각 유지
    release_margin_m: float = 0.1 # 막힘 중에는 빈 틈이 need_gap + 이 값 이상 벌어져야 풀림(경계에서 깜빡임 방지)
    gap_bin_m: float = 0.05
    # 2026-11-18 가짜 막힘 줄이기. min_area_m2: 통로 안 장애물 점(칸)들이 덮는 실제 면적 합이 이 이상이어야 장애물 있음(0이면 안 봄).
    #   칸 수만 세면 가는 검은 의자 다리·기둥의 거리를 0.3m대로 잘못 잰 점(실제 면적 약 20cm²)도 여러 칸에 걸쳐 5칸을 넘는다.
    #   진짜 물체는 의자 다리 하나(2.5×40cm)도 약 100cm². 기록 4개에서 거리 오류·늘어진 케이블·최소 거리 끝 잡음은 2~21cm².
    # caution_keep_s: 장애물이 마지막으로 보인 뒤 이 시간 동안 CAUTION 유지(CLEAR↔CAUTION 깜빡임·block_id 남발 방지, 0이면 끔).
    min_area_m2: float = 0.0
    caution_keep_s: float = 0.0

    def validate(self):
        if not (self.ahead_m > 0 and self.half_m > 0 and self.need_gap_m > 0 and self.min_points >= 1 and self.lonely_m > 0
                and self.hold_s >= 0 and self.blind_keep_s >= 0 and self.blind_margin_m >= 0 and self.gap_bin_m > 0
                and self.release_margin_m >= 0 and self.min_area_m2 >= 0 and self.caution_keep_s >= 0):
            raise ValueError("path_block 설정(ahead·half·need_gap·min_points·lonely·hold·blind_keep·blind_margin)을 확인하세요.")
        return self


def free_gap(lateral, half_view, bin_m=0.05):
    """보이는 옆 범위(±half_view)에서 점들의 옆 좌표 칸을 막힌 칸으로 보고 가장 긴 빈 구간(m)."""
    n = max(1, int(round(2 * half_view / bin_m)))
    occ = np.zeros(n, bool)
    idx = np.floor((np.asarray(lateral, float) + half_view) / bin_m).astype(int)
    occ[idx[(idx >= 0) & (idx < n)]] = True
    best = run = 0
    for o in occ:
        run = 0 if o else run + 1
        best = max(best, run)
    return best * bin_m


def blind_distance(k, height_m, up, forward_axis, image_w, image_h):
    """화면 맨 아래 가운데 화소의 광선이 바닥에 닿는 앞 거리(카메라 사각). k: 3×3 행 우선 9개."""
    ray = np.array([(image_w / 2 - k[2]) / k[0], (image_h - k[5]) / k[4], 1.0])
    down = -float(np.dot(up, ray))
    if down <= 1e-6:
        return float("inf")
    return float(np.dot(forward_axis, ray * (height_m / down)))


def measure(points, labels, axes, config, k, image_w, height_m, up, image_h, areas=None):
    """점구름 한 장 → 판정 재료. points: (N,3) 광학 좌표, labels: 0 장애물/1 벽, axes: floor_axes(up)(앞·왼쪽·위).
    areas: 칸마다 실제 면적(m², obstacle_cloud). 주면 통로 안 면적 합이 config.min_area_m2 이상이어야 hit.
    반환 dict(hit, cand, points, area, nearest, gap, half_view, blind, wall)."""
    half_view = config.ahead_m * min(k[2], image_w - k[2]) / k[0]
    blind = blind_distance(k, height_m, np.asarray(up, float), axes[0], image_w, image_h)
    P = np.asarray(points, np.float64).reshape(-1, 3)
    if len(P) == 0:
        return dict(hit=False, cand=False, points=0, area=0.0, nearest=float("nan"), gap=2 * half_view, half_view=half_view, blind=blind, wall=False)
    lonely = np.fromiter((len(x) == 1 for x in cKDTree(P).query_ball_point(P, config.lonely_m)), bool, len(P))
    fl = P @ np.asarray(axes, float)[:2].T                       # (앞, 왼쪽)
    band = (~lonely) & (fl[:, 0] > 0) & (fl[:, 0] <= config.ahead_m)
    corr = band & (np.abs(fl[:, 1]) <= config.half_m)
    n = int(corr.sum())
    gap = free_gap(fl[band, 1], half_view, config.gap_bin_m)
    area = float(np.asarray(areas, np.float64).reshape(-1)[corr].sum()) if areas is not None else float("nan")
    hit = n >= config.min_points and (areas is None or area >= config.min_area_m2)
    lab = np.asarray(labels).reshape(-1)
    return dict(hit=hit, cand=hit and gap < config.need_gap_m, points=n, area=area,
                nearest=float(fl[corr, 0].min()) if n else float("nan"), gap=gap, half_view=half_view, blind=blind,
                wall=bool(n and (lab[corr] == 1).mean() > 0.5))


class PathBlockJudge:
    """판정 상태(시각 순서대로 step). CAUTION = 장애물 있음, BLOCKED = 막힘 후보 hold_s 이상.
    막힘은 장애물이 보이는 동안 빈 틈이 need_gap + release_margin 이상 벌어지면 풀린다(CAUTION).
    장애물이 사라졌을 때(통로 안 점 min_points 미만)만, 직전 가장 가까운 거리가 사각 + blind_margin 안이었으면
    blind_keep_s까지 BLOCKED 유지(사각 유지). m: measure() 결과(hit, cand, nearest, gap, blind)."""

    def __init__(self, config):
        self.config = config
        self.state, self.state_since, self.block_id = CLEAR, None, 0
        self.last_hit = None
        self.cand_since, self.blocked, self.lost, self.last_near, self.blind_hold = None, False, None, None, False

    def step(self, t, m):
        c = self.config
        self.blind_hold = False
        if m["cand"]:
            self.lost, self.last_near = None, m["nearest"]
            if self.cand_since is None:
                self.cand_since = t
            if t - self.cand_since >= c.hold_s:
                self.blocked = True
        else:
            self.cand_since = None
            if self.blocked and m["hit"]:
                # 장애물은 보이는데 빈 틈이 열림: 여유(release_margin)를 넘게 벌어져야 풀림
                self.lost = None
                if m["gap"] >= c.need_gap_m + c.release_margin_m:
                    self.blocked = False
                else:
                    self.last_near = m["nearest"]
            elif self.blocked:
                near = self.last_near
                if near is not None and math.isfinite(near) and near <= m["blind"] + c.blind_margin_m:
                    if self.lost is None:
                        self.lost = t
                    if t - self.lost <= c.blind_keep_s:
                        self.blind_hold = True
                if not self.blind_hold:
                    self.blocked, self.lost = False, None
        if m["hit"]:
            self.last_hit = t
        # 장애물이 잠깐 안 보여도 caution_keep_s 동안은 CAUTION(CLEAR로 갔다 다시 오면 block_id가 새로 생김)
        kept = self.last_hit is not None and t - self.last_hit <= c.caution_keep_s
        state = BLOCKED if self.blocked else (CAUTION if m["hit"] or kept else CLEAR)
        if state != self.state or self.state_since is None:
            if self.state == CLEAR and state != CLEAR:
                self.block_id += 1
            self.state, self.state_since = state, t
        return dict(state=state, block_id=self.block_id, held_s=t - self.state_since, blind_hold=self.blind_hold)


def box_corners(box):
    """3D 상자(center·axes·size, 광학 좌표) → 8 꼭짓점. 점으로 만든 상자가 아니면 None."""
    if not box or box.get("method") != "points" or box.get("center") is None:
        return None
    axes, center, half = np.asarray(box["axes"], float), np.asarray(box["center"], float), np.asarray(box["size"], float) / 2
    signs = np.array([(a, b, c) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)], float)
    return center + (signs * half) @ axes


def objects_in_corridor(objects, axes, config):
    """물체 상자들 중 통로에 걸친 것의 id. objects: [(id, 8×3 꼭짓점 광학 좌표)]."""
    out = []
    A = np.asarray(axes, float)[:2].T
    for ident, corners in objects:
        fp = np.asarray(corners, float) @ A
        if fp[:, 0].max() > 0 and fp[:, 0].min() <= config.ahead_m and fp[:, 1].max() >= -config.half_m and fp[:, 1].min() <= config.half_m:
            out.append(ident)
    return out
