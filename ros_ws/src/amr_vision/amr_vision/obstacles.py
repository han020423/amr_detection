"""정렬 깊이에서 장애물 박스를 만든다. ROS 없이 검사 가능한 numpy/scipy 처리.

처리 순서: 깊이(m)+컬러 K → 점 → 카메라 기울기 보정 → 바닥 제거(RANSAC 수평면 또는
고정 높이) → 앞 거리·바닥 위 높이 범위 자르기 → voxel 연결 성분(유클리드 클러스터링,
거리 허용치≈voxel 한 칸) → 덩어리별 컬러 영상 박스와 가장 가까운 점.
참고: Pires et al., Machines 2022, 10(5), 332 (1.5~5m, 7cm voxel, RANSAC ±6°).
실내 원거리에서 천장 점이 장애물로 잡히는 문제가 있어 높이 상한을 둔다.

좌표: 광학 좌표계(x 오른쪽, y 아래, z 앞). 수평 좌표는 설정한 pitch/roll만 보정한
(X 오른쪽, Y 아래, Z 앞 수평) 좌표다. 결과 위치는 광학 좌표계로 돌려준다.
안전 판정용으로 검증한 값이 아니다. 검정·반사·얇은 물체는 깊이가 없을 수 있다.
"""
from dataclasses import dataclass, asdict, replace
import math
import statistics
import time

import numpy as np
from scipy import ndimage
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


@dataclass(frozen=True)
class ObstacleConfig:
    stride: int = 4                     # 깊이 픽셀 간격(1=전체). 4면 640×480에서 약 1.9만 점
    min_range_m: float = 0.3            # 앞 방향 수평 거리 하한
    max_range_m: float = 5.0            # 앞 방향 수평 거리 상한
    min_height_m: float = 0.05          # 바닥 위 높이 하한(바닥 잡음 제거)
    max_height_m: float = 1.8           # 바닥 위 높이 상한(천장·높은 선반 제외). 벽 찾기·점구름(막힘 판정)이 쓰는 높이
    # 장애물 상자(덩어리)만 쓰는 높이 상한(2026-11-17 사용자 결정). 0이면 max_height_m과 같다. 더 높으면 벽은 max_height_m 아래
    # 점으로 지금처럼 찾고, 찾은 벽 평면 위로 이어진 윗부분(max_height_m~이 값)은 벽에 붙이고, 나머지 윗점만 덩어리에 더한다.
    box_max_height_m: float = 0.0
    voxel_m: float = 0.07
    voxel_min_points: int = 2           # 점이 이보다 적은 voxel은 잡음으로 버림
    # 먼 거리는 점 간격(거리×stride/fx)이 넓어 voxel당 점이 적다(4m·stride4·fx369 → 4.3cm 간격).
    # far_range_m보다 먼 voxel에는 voxel_min_points_far를 쓴다. 기본은 같은 값(차이 없음).
    voxel_min_points_far: int = 2
    far_range_m: float = 2.5
    cluster_min_voxels: int = 8         # 이보다 작은 덩어리는 버림
    max_clusters: int = 20              # 가까운 순으로 이 개수까지만
    floor_mode: str = "ransac"          # ransac: 수평면 추정, 실패 시 fixed / fixed: 장착값만
    camera_height_m: float = 0.55       # 바닥~카메라 광학 중심
    camera_pitch_deg: float = 0.0       # 아래로 숙이면 양수
    camera_roll_deg: float = 0.0        # 광학 z축 회전
    ransac_iterations: int = 60
    ransac_distance_m: float = 0.03     # 바닥 평면 inlier 거리
    ransac_max_tilt_deg: float = 6.0    # 장착 기준 수평에서 허용하는 평면 기울기
    ransac_height_tolerance_m: float = 0.15  # 장착 높이 기준 바닥 후보 범위·평면 높이 허용차
    ransac_min_points: int = 300        # 바닥 후보·inlier 최소 점 수
    # 바닥 후보: band=장착 높이 ±tolerance 안의 점만 / all=모든 점(Pires et al. 2022처럼 각도 조건만,
    # 가장 큰 평면). all은 카메라 아래 floor_height_min~max 높이의 평면만 받는다(천장·책상면 제외).
    floor_search: str = "band"
    floor_height_min_m: float = 0.15
    floor_height_max_m: float = 1.0
    # 직전 바닥 이어 쓰기: 직전에 찾은 평면 ±track_distance 안 점에서, 기울기 변화 track_max_change 이내로 찾는다.
    # 못 찾으면 floor_hold_s 동안 직전 평면을 그대로 쓰고, 그 뒤에는 처음처럼(floor_search) 다시 찾는다.
    floor_tracking: bool = False
    floor_track_distance_m: float = 0.08
    floor_track_max_change_deg: float = 3.0
    floor_hold_s: float = 1.0
    max_grid_cells: int = 4_000_000     # 연결 성분 격자 상한(메모리 보호)
    # 벽 구분(Holz et al. 2011처럼 큰 평면을 먼저 떼고 나머지를 물체로): 바닥에 수직인 평면에서
    # 폭 wall_min_width·높이 폭 wall_min_height 이상으로 이어진 부분을 벽으로 표시하고 장애물 덩어리에서 뺀다.
    # voxel(voxel_m) 중심 단위로 계산한다(find_walls).
    wall_enable: bool = False
    wall_distance_m: float = 0.05       # 벽 평면 inlier 거리(voxel 중심 기준)
    wall_absorb_m: float = 0.10         # 벽 범위 안에서 이 거리 안 voxel도 벽(틀·걸레받이)
    wall_max_tilt_deg: float = 10.0     # 바닥 수직에서 허용하는 기울기
    wall_min_width_m: float = 1.0
    wall_min_height_m: float = 0.8
    wall_min_fill: float = 0.6          # 벽 사각형 안 채움 비율 하한
    wall_max_planes: int = 4            # 프레임당 찾을 평면 수 상한
    wall_iterations: int = 100
    wall_min_cells: int = 30            # 평면·벽 덩어리 최소 voxel 수
    wall_sample_points: int = 4000      # 가설 점수 계산에 쓰는 voxel 수 상한
    # 벽 여유(2026-11-11, 상자 크기는 Jetson 5184043과 같은 값): 벽 상자를 가로·높이 wall_margin_m, 두께 max(벽 두께, base + per×거리)로
    # 넓히고, 장애물 덩어리 점의 wall_margin_min_frac 이상이 그 안이면 덩어리째 벽 조각으로 본다(깊이 흔들림으로 벽 앞뒤에 남는 조각).
    # 덩어리 단위라 벽에 붙은 물체(상자·소화기)는 잘리지 않는다(칸 단위로 했을 때 판지 옆 상자가 반쯤 잘림, 11/10 기록 #258).
    wall_margin_m: float = 0.0          # 0 = 끔
    wall_margin_min_frac: float = 0.7
    # 가까운 덩어리(가장 가까운 점이 이보다 가까움)에는 쓰지 않는다: 깊이 흔들림 조각은 먼 곳에서 생기고, 가까이 벽 옆에 놓인
    # 물체(판지 옆 상자 1.3m)가 통째로 빠지던 것 방지(11/10 기록: 1.5m 안에서 빠진 11개 중 8개가 그 상자).
    wall_margin_min_range_m: float = 2.0
    wall_margin_thick_base_m: float = 0.1
    wall_margin_thick_per_m: float = 0.1
    # 사람 영역 빼기(2026-11-11, Jetson person_remove box와 같은 목적): detect_obstacles(people=...)로 받은 YOLO 사람 박스 안에서
    # 사람 거리 ±max(person_band_m, 10%) 점은 장애물 덩어리·벽에서 뺀다(사람과 뒤·옆 물체가 한 덩어리로 묶여 사람을 삼키는 박스 방지).
    # 사람 거리가 없으면 박스 안 전부. 점구름(obstacle_cloud)은 people을 주지 않아 사람 점이 그대로 남는다.
    person_exclude: bool = False
    person_band_m: float = 0.3
    # 맞닿은 물체 나누기(split_touching): voxel 덩어리 안을 화면 격자 이웃 연결(organized segmentation 계열)로 다시 나눠
    # 7cm 칸 split_min_voxels 이상 큰 조각이 둘 이상일 때만 분리, 작은 조각은 가장 가까운 큰 조각에 다시 붙인다.
    # 이웃 허용 거리 = split_a × 점 간격(z·stride/fx) + split_k × z² (스테레오 깊이 잡음 ∝ z²).
    # False면 장애물 덩어리(박스)를 만들지 않는다. 바닥·벽만 계산(2026-11-04 VLM 요청: Jetson이 물체를 직접 묶음).
    boxes_enable: bool = True
    split_enable: bool = False
    split_a: float = 2.0
    split_k: float = 0.003
    split_min_voxels: int = 20
    # 위아래로 쌓인 덩어리 합치기(2026-11-12): 카메라가 의자 좌판 높이면 좌판 앞 모서리와 그 뒤 기둥·바퀴 받침 사이 깊이가
    # 끊겨(나누기 단계 또는 가는 기둥의 빈 칸) 의자가 위·아래 두 물체가 된다. 덩어리를 다 만든 뒤, 위에서 본 자리(수평 7cm 칸)가
    # 겹치고 높이로는 위·아래로 쌓인 두 덩어리를 한 물체로 합친다.
    # 겹침 = 작은 덩어리 자리 칸 중 큰 덩어리 자리(한 칸 넓힘) 안에 드는 비율 ≥ stack_merge_overlap(0이면 끔).
    # 쌓임 = 아래 덩어리 꼭대기 ≤ 위 덩어리 바닥 + stack_merge_gap_m(높이가 겹치는 앞뒤·옆 물체는 합치지 않음).
    # 합친 결과의 위에서 본 크기(수평 x·z 범위)가 stack_merge_max_m를 넘으면 합치지 않는다(큰 책상 상판 밑 의자·물건은 따로).
    stack_merge_overlap: float = 0.0
    stack_merge_gap_m: float = 0.1
    stack_merge_max_m: float = 1.2

    def validate(self):
        values = asdict(self)
        for key, value in values.items():
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"obstacle 설정 {key}는 유한한 값이어야 합니다.")
        if self.floor_mode not in ("ransac", "fixed"):
            raise ValueError("obstacle_floor_mode는 ransac 또는 fixed만 지원합니다.")
        if self.floor_search not in ("band", "all"):
            raise ValueError("obstacle_floor_search는 band 또는 all만 지원합니다.")
        if not (0 < self.floor_height_min_m < self.floor_height_max_m and self.floor_track_distance_m > 0 and
                0 < self.floor_track_max_change_deg < 45 and self.floor_hold_s >= 0):
            raise ValueError("obstacle_floor_height_min/max·track·hold 설정을 확인하세요.")
        if not (1 <= self.stride <= 16 and 0 < self.min_range_m < self.max_range_m and
                self.min_height_m < self.max_height_m and 0.01 <= self.voxel_m <= 0.5 and
                (self.box_max_height_m == 0 or self.box_max_height_m >= self.max_height_m) and
                self.voxel_min_points >= 1 and self.voxel_min_points_far >= 1 and self.far_range_m > 0 and
                self.cluster_min_voxels >= 1 and self.max_clusters >= 1 and
                self.camera_height_m > 0 and abs(self.camera_pitch_deg) < 60 and abs(self.camera_roll_deg) < 30 and
                self.ransac_iterations >= 1 and self.ransac_distance_m > 0 and
                0 < self.ransac_max_tilt_deg < 45 and self.ransac_height_tolerance_m > 0 and
                self.ransac_min_points >= 3 and self.max_grid_cells > 0):
            raise ValueError("obstacle 범위/voxel/바닥/카메라 장착 설정을 확인하세요.")
        if not (self.wall_distance_m > 0 and self.wall_absorb_m >= self.wall_distance_m and
                0 < self.wall_max_tilt_deg < 45 and self.wall_min_width_m > 0 and self.wall_min_height_m > 0 and
                0 <= self.wall_min_fill <= 1 and self.wall_max_planes >= 1 and self.wall_iterations >= 1 and
                self.wall_min_cells >= 3 and self.wall_sample_points >= 100 and self.wall_margin_m >= 0 and
                0 < self.wall_margin_min_frac <= 1 and self.wall_margin_min_range_m >= 0 and
                self.wall_margin_thick_base_m >= 0 and self.wall_margin_thick_per_m >= 0 and self.person_band_m >= 0):
            raise ValueError("obstacle_wall_* 설정을 확인하세요.")
        if not (self.split_a > 0 and self.split_k >= 0 and self.split_min_voxels >= self.cluster_min_voxels):
            raise ValueError("obstacle_split_a(>0)/split_k(≥0)/split_min_voxels(≥cluster_min_voxels)를 확인하세요.")
        if not (0.0 <= self.stack_merge_overlap <= 1.0 and self.stack_merge_gap_m >= 0 and self.stack_merge_max_m > 0):
            raise ValueError("obstacle_stack_merge_overlap(0~1)/stack_merge_gap_m(≥0)/stack_merge_max_m(>0)을 확인하세요.")
        return self


def level_rotation(pitch_deg, roll_deg):
    """광학 좌표 → 수평 좌표 회전. R = Rx(pitch)·Rz(roll).

    pitch 양수(아래로 숙임)일 때 광학 축(0,0,1)은 수평 좌표에서 (0, sin p, cos p),
    즉 아래쪽을 향한다. 높이 = 카메라 높이 - Y.
    """
    p, r = math.radians(pitch_deg), math.radians(roll_deg)
    rx = np.array([[1, 0, 0], [0, math.cos(p), math.sin(p)], [0, -math.sin(p), math.cos(p)]])
    rz = np.array([[math.cos(r), -math.sin(r), 0], [math.sin(r), math.cos(r), 0], [0, 0, 1]])
    return rx @ rz


def back_project(depth_m, k, stride):
    """stride 간격 픽셀의 유효 깊이를 광학 좌표 점으로. 반환: 점(N,3), u(N), v(N)."""
    fx, cx, fy, cy = float(k[0]), float(k[2]), float(k[4]), float(k[5])
    if not (fx > 0 and fy > 0 and all(math.isfinite(v) for v in (fx, fy, cx, cy))):
        raise ValueError("유효한 컬러 카메라 K가 필요합니다.")
    sub = depth_m[::stride, ::stride]
    vv, uu = np.nonzero(np.isfinite(sub) & (sub > 0))
    z = sub[vv, uu].astype(np.float32)
    u, v = (uu * stride).astype(np.int32), (vv * stride).astype(np.int32)
    points = np.empty((z.size, 3), np.float32)
    points[:, 0] = (u - cx) * z / fx
    points[:, 1] = (v - cy) * z / fy
    points[:, 2] = z
    return points, u, v


UP = np.array([0.0, -1.0, 0.0])  # 수평 좌표의 위쪽


def ransac_plane(candidates, rng, iterations, distance, min_points, axis, max_tilt_deg, height_ok, prefilter=True):
    """후보 점에서 axis와 max_tilt 이내이고 height_ok(d)인 평면 중 inlier가 가장 많은 평면.

    prefilter=False면 높이 조건을 표본 가설에는 쓰지 않고 마지막 평면에만 확인한다(band 방식의 기존 동작).
    반환: (normal(axis 쪽), d, inlier 수) 또는 None. 점 p의 평면 위 높이 = normal·p + d.
    """
    if len(candidates) < min_points:
        return None
    pick = rng.integers(0, len(candidates), size=(iterations, 3))
    a, b, c = candidates[pick[:, 0]], candidates[pick[:, 1]], candidates[pick[:, 2]]
    normals = np.cross(b - a, c - a).astype(np.float64)
    norms = np.linalg.norm(normals, axis=1)
    ok = norms > 1e-9
    normals[ok] /= norms[ok, None]
    normals[normals @ axis < 0] *= -1
    tilt_cos = math.cos(math.radians(max_tilt_deg))
    ok &= normals @ axis >= tilt_cos
    offsets = -(normals * a).sum(1)
    if prefilter:
        ok &= height_ok(offsets)
    if not ok.any():
        return None
    normals, offsets = normals[ok], offsets[ok]
    counts = (np.abs(candidates @ normals.T + offsets) <= distance).sum(0)
    best = int(np.argmax(counts))
    inliers = candidates[np.abs(candidates @ normals[best] + offsets[best]) <= distance]
    if len(inliers) < min_points:
        return None
    # inlier 최소제곱 평면으로 다듬은 뒤 기울기·높이를 다시 확인한다.
    center = inliers.mean(0)
    normal = np.linalg.svd(inliers - center, full_matrices=False)[2][-1]
    if normal @ axis < 0:
        normal = -normal
    d = -float(normal @ center)
    if normal @ axis < tilt_cos or not bool(height_ok(np.array([d]))[0]):
        return None
    return normal, d, len(inliers)


def fit_floor(level, config, rng):
    """처음 찾기(직전 바닥 없음). floor_search=band: 장착 높이 ±tolerance 안 점만 후보,
    all: 모든 점을 후보로 하고 카메라 아래 floor_height_min~max 평면만 받는다."""
    if config.floor_search == "band":
        candidates = level[np.abs(config.camera_height_m - level[:, 1]) <= config.ransac_height_tolerance_m]
        height_ok = lambda d: np.abs(d - config.camera_height_m) <= config.ransac_height_tolerance_m
    else:
        candidates = level
        height_ok = lambda d: (d >= config.floor_height_min_m) & (d <= config.floor_height_max_m)
    return ransac_plane(candidates, rng, config.ransac_iterations, config.ransac_distance_m,
                        config.ransac_min_points, UP, config.ransac_max_tilt_deg, height_ok,
                        prefilter=config.floor_search == "all")


def track_floor(level, config, rng, prior):
    """직전 평면 근처 점에서 기울기 변화가 작은 평면을 찾는다. 장착 기준 절대 제한도 함께 지킨다."""
    normal, d = np.asarray(prior["normal"], float), float(prior["d"])
    candidates = level[np.abs(level @ normal + d) <= config.floor_track_distance_m]
    if config.floor_search == "band":
        limit = lambda x: np.abs(x - config.camera_height_m) <= config.ransac_height_tolerance_m
    else:
        limit = lambda x: (x >= config.floor_height_min_m) & (x <= config.floor_height_max_m)
    plane = ransac_plane(candidates, rng, config.ransac_iterations, config.ransac_distance_m,
                         config.ransac_min_points, normal, config.floor_track_max_change_deg,
                         lambda x: (np.abs(x - d) <= config.floor_track_distance_m) & limit(x))
    if plane is not None and plane[0] @ UP < math.cos(math.radians(config.ransac_max_tilt_deg)):
        return None
    return plane


def floor_plane_optical(floor, config):
    """detect_obstacles 결과 floor → 광학 좌표(노드 내부 정방향 영상) 평면 (normal, d).

    floor.plane은 장착 pitch/roll(config)로 돌린 수평 좌표 기준이다(수평 = R·광학, R = level_rotation).
    n_수평·(R·p) + d = (Rᵀ·n_수평)·p + d 이므로 n_광학 = Rᵀ·n_수평, d는 같다. 법선은 실제 위쪽을 향하고
    d는 바닥 위 카메라 높이(m). 평면이 없으면(fixed·fixed_fallback) 장착값 평면(수평 좌표 위쪽, camera_height_m).
    광학 좌표 점 p가 바닥 위 h(m)이면 normal·p + d = h.
    """
    rotation = level_rotation(config.camera_pitch_deg, config.camera_roll_deg)
    if floor.get("plane") is not None:
        normal_level, d = np.asarray(floor["plane"]["normal"], float), float(floor["plane"]["d"])
    else:
        normal_level, d = UP.copy(), float(floor["camera_height_m"])
    return rotation.T @ normal_level, d


def estimate_mount(depth_m, k, config, seed=0, height_tolerance_m=0.35, max_tilt_deg=25.0, iterations=300):
    """한 프레임에서 카메라 장착값(바닥 위 높이·pitch·roll)을 추정한다.

    설정 장착값을 탐색 중심으로, 높이 ±height_tolerance·기울기 ±max_tilt 안에서 바닥 평면을 찾고
    그 법선을 광학 좌표로 바꿔 각도를 구한다. 2026-10-22 고정 장착 기록에서 설정(0.55m·0°)과
    실제(0.37m·위 14°)가 달라도 시작 5장 중앙값이 0.372~0.374m·위 13.9~14.3°로 나왔다.
    반환: dict(camera_height_m, camera_pitch_deg, camera_roll_deg, inliers) 또는 None(바닥을 못 찾음).
    """
    points, _, _ = back_project(depth_m, k, config.stride)
    rotation = level_rotation(config.camera_pitch_deg, config.camera_roll_deg)
    level = points @ rotation.T.astype(np.float32)
    wide = replace(config, floor_search="band", ransac_height_tolerance_m=height_tolerance_m,
                   ransac_max_tilt_deg=max_tilt_deg, ransac_iterations=iterations)
    plane = fit_floor(level, wide, np.random.default_rng(seed))
    if plane is None:
        return None
    # level_rotation 정의에서 광학 좌표의 위쪽 = (-cos p·sin r, -cos p·cos r, -sin p)
    n = rotation.T @ plane[0]
    return dict(camera_height_m=float(plane[1]),
                camera_pitch_deg=float(math.degrees(math.atan2(-n[2], math.hypot(n[0], n[1])))),
                camera_roll_deg=float(math.degrees(math.atan2(-n[0], -n[1]))), inliers=int(plane[2]))


def combine_mount(estimates, min_agree, max_height_dev_m, max_angle_dev_deg):
    """여러 프레임 추정의 중앙값. 중앙값에서 허용차 안에 드는 추정이 min_agree개 이상일 때만 채택.

    로봇이 움직이거나 바닥이 일부만 보여 값이 흩어지면 None(더 모은다).
    """
    if len(estimates) < min_agree:
        return None
    median = {key: statistics.median(e[key] for e in estimates)
              for key in ("camera_height_m", "camera_pitch_deg", "camera_roll_deg")}
    agree = [e for e in estimates
             if abs(e["camera_height_m"] - median["camera_height_m"]) <= max_height_dev_m
             and abs(e["camera_pitch_deg"] - median["camera_pitch_deg"]) <= max_angle_dev_deg
             and abs(e["camera_roll_deg"] - median["camera_roll_deg"]) <= max_angle_dev_deg]
    if len(agree) < min_agree:
        return None
    return dict({key: statistics.median(e[key] for e in agree) for key in median}, frames=len(agree))


def find_walls(centers, above, up, config, rng):
    """장애물 후보 voxel 중심(수평 좌표 centers, 바닥 위 높이 above)에서 벽을 찾는다. up = 바닥 법선(위쪽).

    voxel 중심을 쓰면 거리와 상관없이 면적당 개수가 같아(가까운 벽이 점 수로 이기지 않음) 채움 비율을 비교할 수 있고 빠르다.
    두 중심과 up으로 정확히 수직인 평면 가설을 만들고(2점 RANSAC) inlier 최소제곱으로 다듬는다.
    평면 위 voxel을 (벽 가로, 높이) 격자에 놓고, 2칸 이하 틈은 이어서(기둥 이음매·작은 가림) 덩어리로 나눈다.
    폭·높이 폭이 기준 이상이고 덩어리 사각형 안 채움 비율이 wall_min_fill 이상이면 벽이다(어수선한 물체들이
    우연히 한 평면에 걸친 경우는 채움이 낮음). 벽 평면에서 wall_absorb_m 안이고 그 벽 범위 안의 voxel(틀·걸레받이 등
    튀어나온 부분)도 벽에 넣는다. 벽이 아닌 부분은 장애물로 남는다. 찾은 평면의 voxel은 다음 평면 탐색에서 뺀다.
    반환: (voxel별 벽 번호(-1=벽 아님), 벽 목록 dict(normal, width_m, height_range_m, fill)).
    """
    wall_id = np.full(len(centers), -1, np.int32)
    centers = centers.astype(np.float64)
    remaining = np.arange(len(centers))
    walls = []
    up = np.asarray(up, np.float64)
    sin_tilt = math.sin(math.radians(config.wall_max_tilt_deg))
    cell = config.voxel_m
    for _ in range(config.wall_max_planes):
        if len(remaining) < config.wall_min_cells:
            break
        pts = centers[remaining]
        sample = pts if len(pts) <= config.wall_sample_points else \
            pts[rng.choice(len(pts), config.wall_sample_points, replace=False)]
        pick = rng.integers(0, len(pts), size=(config.wall_iterations, 2))
        a = pts[pick[:, 0]]
        normals = np.cross(pts[pick[:, 1]] - a, up)
        norms = np.linalg.norm(normals, axis=1)
        ok = norms > 2 * cell  # 두 중심이 수평으로 2칸 이상 떨어진 가설만
        if not ok.any():
            break
        normals, a = normals[ok] / norms[ok, None], a[ok]
        offsets = -(normals * a).sum(1)
        best = int(np.argmax((np.abs(sample @ normals.T + offsets) <= config.wall_distance_m).sum(0)))
        inlier = np.abs(pts @ normals[best] + offsets[best]) <= config.wall_distance_m
        if inlier.sum() < config.wall_min_cells:
            break
        center = pts[inlier].mean(0)
        normal = np.linalg.svd(pts[inlier] - center, full_matrices=False)[2][-1]
        offset = -float(normal @ center)
        if abs(float(normal @ up)) <= sin_tilt:
            inlier = np.abs(pts @ normal + offset) <= config.wall_distance_m
            index = remaining[inlier]
            across = np.cross(up, normal)
            across /= np.linalg.norm(across)
            s0, h0 = float((centers[index] @ across).min()), float(above[index].min())
            to_cell = lambda idx: np.stack([np.floor((centers[idx] @ across - s0) / cell + .5),
                                            np.floor((above[idx] - h0) / cell + .5)], 1).astype(np.int64)
            keys = to_cell(index)
            grid = np.zeros(tuple(keys.max(0) + 1), bool)
            grid[keys[:, 0], keys[:, 1]] = True
            bridged = ndimage.binary_closing(np.pad(grid, 2), structure=np.ones((3, 3), bool), iterations=1)[2:-2, 2:-2] | grid
            labels, count = ndimage.label(bridged, structure=np.ones((3, 3), bool))
            cell_label = labels[keys[:, 0], keys[:, 1]]
            # 높고 빈틈 적은 부분만 벽 조각 후보. 한 평면 위 조각들의 폭 합이 wall_min_width 이상이면 모두 벽
            # (칸막이 판 여러 장이 틀 때문에 끊겨 보여도 같은 벽. 한 장만 있는 캐비닛 옆면 등은 장애물로 남음).
            pieces = []
            for label in range(1, count + 1):
                member = cell_label == label
                if member.sum() < config.wall_min_cells:
                    continue
                ks = keys[member]
                width, rise = float(np.ptp(ks[:, 0]) + 1) * cell, float(np.ptp(ks[:, 1]) + 1) * cell
                fill = float(grid[labels == label].sum()) / ((np.ptp(ks[:, 0]) + 1) * (np.ptp(ks[:, 1]) + 1))
                if rise >= config.wall_min_height_m and fill >= config.wall_min_fill:
                    pieces.append((label, member, width, fill))
            if sum(piece[2] for piece in pieces) < config.wall_min_width_m:
                pieces = []
            for label, member, width, fill in pieces:
                number = len(walls)
                wall_id[index[member]] = number
                # 벽 범위(한 칸 넓힘) 안에서 평면 가까이 있는 다른 voxel도 벽으로(튀어나온 틀·걸레받이)
                near = np.nonzero((wall_id < 0) & (np.abs(centers @ normal + offset) <= config.wall_absorb_m))[0]
                if len(near):
                    nk = to_cell(near)
                    region = ndimage.binary_dilation(labels == label, structure=np.ones((3, 3), bool))
                    inside = (nk[:, 0] >= 0) & (nk[:, 1] >= 0) & (nk[:, 0] < region.shape[0]) & (nk[:, 1] < region.shape[1])
                    inside[inside] = region[nk[inside, 0], nk[inside, 1]]
                    wall_id[near[inside]] = number
                along = centers[wall_id == number] @ across
                walls.append(dict(normal=[float(x) for x in normal], width_m=width, fill=round(fill, 2),
                                  height_range_m=[float(above[wall_id == number].min()), float(above[wall_id == number].max())],
                                  plane=(normal.copy(), offset, across.copy(), float(along.min()), float(along.max()))))
        else:
            inlier = np.abs(pts @ normals[best] + offsets[best]) <= config.wall_distance_m
        remaining = remaining[~inlier & (wall_id[remaining] < 0)]
    return wall_id, walls


def wall_box(points, normal, up, min_thickness_m=0.02):
    """벽 점들(광학 좌표)을 감싸는 벽 방향 3D 상자. 축: x = 벽 가로, y = 위쪽, z = 벽 법선(모두 광학 좌표 단위벡터).

    반환 dict(center=[3], axes=[[3]×3](행 = 상자 x·y·z축), size=[가로, 높이, 두께]).
    광학 좌표 점 p가 벽 상자 안: |axes·(p - center)| ≤ size/2. 두께는 벽 평면에서 흡수한 범위(wall_absorb_m)만큼.
    """
    n = np.asarray(normal, float); n /= np.linalg.norm(n)
    y = np.asarray(up, float) - float(np.dot(up, n)) * n
    y /= np.linalg.norm(y)
    x = np.cross(y, n)
    axes = np.stack([x, y, n])
    pts = np.asarray(points, float)
    coords = pts @ axes.T
    low, high = coords.min(0), coords.max(0)
    size = high - low
    size[2] = max(size[2], min_thickness_m)
    center = axes.T @ ((low + high) / 2)
    return dict(center=[float(c) for c in center], axes=[[float(c) for c in row] for row in axes],
                size=[float(c) for c in size])


def obstacle_cloud(depth_m, k, config, voxel_m=0.05, max_range_m=4.0, seed=0, prior=None, time_s=None):
    """주행 보조용 장애물 점구름: 바닥을 뺀 점(장애물 + 벽)을 voxel_m 간격으로 줄인 광학 좌표 점.

    detect_obstacles와 같은 바닥 찾기·높이 범위(min_height~max_height)·앞 거리 범위를 쓰고, 덩어리(박스)는 만들지 않는다.
    max_range_m: 앞 거리 상한(config.max_range_m보다 작으면 이 값). 칸마다 점들의 평균 하나, 벽 점이 섞인 칸은 벽.
    반환 dict(points=(N,3) float32 광학 좌표, heights=(N,) float32 바닥 위 높이(m, 칸 평균), labels=(N,) uint8 0 장애물/1 벽,
    areas=(N,) float32 칸에 든 화소들이 덮는 실제 면적(m², 화소마다 (z·stride/fx)²), floor, walls, stats).
    높이는 이 프레임에 찾은 바닥 평면 기준(못 찾으면 장착값 바닥). areas는 막힘 판정이 깊이 오류로 생긴 작은 점 묶음
    (가는 검은 다리·기둥의 거리를 0.3m대로 잘못 잰 것)을 거르는 데 쓴다(PointCloud2에는 싣지 않음).
    """
    started = time.perf_counter()
    cfg = replace(config, boxes_enable=False, box_max_height_m=0.0)   # 점구름·막힘 판정은 max_height_m까지만
    res = detect_obstacles(depth_m, k, cfg, seed=seed, debug=True, prior=prior, time_s=time_s)
    d = res["debug"]
    use = d["keep"] & (d["forward"] <= max_range_m)
    pts = d["points"][use].astype(np.float64)
    above = d["above"][use].astype(np.float64)
    wall = (d["wall"][use] >= 0).astype(np.float64)
    if len(pts):
        keys = np.floor(pts / voxel_m).astype(np.int64)
        _, inverse, counts = np.unique(keys, axis=0, return_inverse=True, return_counts=True)
        inverse = inverse.ravel()
        cloud = np.stack([np.bincount(inverse, pts[:, i]) for i in range(3)], 1) / counts[:, None]
        heights = np.bincount(inverse, above) / counts
        labels = (np.bincount(inverse, wall) > 0).astype(np.uint8)
        areas = np.bincount(inverse, (pts[:, 2] * cfg.stride / float(k[0])) ** 2)
    else:
        cloud, heights, labels, areas = np.zeros((0, 3)), np.zeros(0), np.zeros(0, np.uint8), np.zeros(0)
    stats = dict(res["stats"], cloud_points=int(len(cloud)), cloud_ms=(time.perf_counter() - started) * 1000.0)
    return dict(points=cloud.astype(np.float32), heights=heights.astype(np.float32), labels=labels,
                areas=areas.astype(np.float32), floor=res["floor"], walls=res["walls"], stats=stats)


def split_touching(points, u, v, cell, group, shape, config, fx, first_new_id):
    """voxel 덩어리(group, 1부터; 0 = 덩어리 아님)를 맞닿은 물체 단위로 나눈다. 반환: (새 무리 번호, 나눈 덩어리 수).
    first_new_id: 나눈 조각에 붙일 첫 번호. 기존 덩어리 번호(크기 미달로 버린 것 포함)와 겹치지 않아야 한다.

    points/u/v/cell(voxel 선형 번호)/group은 벽이 아닌 장애물 후보 점 전체(덩어리에 안 든 점도 연결 다리로 쓴다).
    1) 화면 stride 격자에서 바로 이웃(8방향)인 점끼리, 3D 거리 ≤ split_a·z·stride/fx + split_k·z²일 때만 잇는다
       (화면에서 떨어져 있으면 3D로 가까워도 잇지 않음 → 바닥 위로 맞닿은 물체가 갈라짐).
       조각 = 이 연결 성분을 각 voxel 덩어리 안으로 자른 것.
    2) 덩어리 안에서 7cm 칸 split_min_voxels 이상인 큰 조각이 둘 이상이면 큰 조각마다 새 무리.
       작은 조각은 버리지 않고 통째로 가장 가까운 큰 조각 하나에 붙인다(조각의 칸 중 큰 조각 칸까지 거리가 가장 짧은 것 기준,
       칸 격자 유클리드 거리). 칸마다 따로 붙이면 한 조각이 여러 물체로 흩어져 박스가 늘어나므로 조각 단위로 붙인다.
       큰 조각이 하나면 그대로.
    """
    stride = config.stride
    rows, cols = v // stride, u // stride
    h, w = int(rows.max()) + 1, int(cols.max()) + 1
    index = np.full((h, w), -1, np.int64)
    index[rows, cols] = np.arange(len(points))
    src, dst = [], []
    for dr, dc in ((0, 1), (1, 0), (1, 1), (1, -1)):
        if dc >= 0:
            i0, i1 = index[:h - dr, :w - dc], index[dr:, dc:]
        else:
            i0, i1 = index[:h - dr, 1:], index[dr:, :w - 1]
        pair = (i0 >= 0) & (i1 >= 0)
        a, b = i0[pair], i1[pair]
        z = np.maximum(points[a, 2], points[b, 2])
        near = np.linalg.norm(points[a] - points[b], axis=1) <= config.split_a * z * stride / fx + config.split_k * z * z
        src.append(a[near]); dst.append(b[near])
    src, dst = np.concatenate(src), np.concatenate(dst)
    graph = coo_matrix((np.ones(len(src), np.int8), (src, dst)), shape=(len(points), len(points)))
    _, component = connected_components(graph, directed=False)
    # 조각 = (덩어리, 연결 성분) 쌍. 덩어리에 든 점만 다룬다.
    inside = np.nonzero(group > 0)[0]
    _, part_in = np.unique(group[inside].astype(np.int64) * len(points) + component[inside], return_inverse=True)
    part = np.full(len(points), -1, np.int64)
    part[inside] = part_in
    n_parts = int(part_in.max()) + 1 if len(inside) else 0
    # 조각별 차지하는 칸 수(덩어리 안 점들만)
    n_cells = int(np.prod(shape))
    pair_key = np.unique(part_in.astype(np.int64) * n_cells + cell[inside])
    part_cells = np.bincount(pair_key // n_cells, minlength=n_parts)
    big = part_cells >= config.split_min_voxels
    part_group = np.zeros(n_parts, np.int64)
    part_group[part_in] = group[inside]
    big_parts = np.nonzero(big)[0]
    big_count = np.bincount(part_group[big_parts], minlength=int(group.max()) + 1)
    new_group = group.copy()
    next_id = int(first_new_id)
    split_groups = np.nonzero(big_count >= 2)[0]
    for g in split_groups:
        members = np.nonzero(group == g)[0]
        parts = big_parts[part_group[big_parts] == g]
        part_id = np.zeros(n_parts, np.int64)
        part_id[parts] = np.arange(next_id, next_id + len(parts))
        next_id += len(parts)
        coords = np.stack(np.unravel_index(cell[members], shape), 1)
        local = coords - coords.min(0)
        sub = np.zeros(tuple(local.max(0) + 1), np.int64)
        mp = part[members]
        in_big = part_id[mp] > 0
        sub[tuple(local[in_big].T)] = part_id[mp[in_big]]
        # 큰 조각 칸까지 거리·가장 가까운 큰 조각 칸
        dist, nearest = ndimage.distance_transform_edt(sub == 0, return_indices=True)
        cell_dist = dist[tuple(local.T)]
        cell_near = sub[tuple(nearest[(slice(None),) + tuple(local.T)])]
        # 작은 조각마다 거리가 가장 짧은 칸의 큰 조각에 통째로 붙인다.
        small = ~in_big
        order = np.lexsort((cell_dist[small], mp[small]))
        small_parts, first = np.unique(mp[small][order], return_index=True)
        part_id[small_parts] = cell_near[small][order][first]
        new_group[members] = part_id[mp]
    return new_group, len(split_groups)


def merge_stacked(point_label, cell, shape, voxel_counts, above, config):
    """위에서 본 자리가 겹치고 위·아래로 쌓인 덩어리를 합친다. 반환: (새 점 번호, 새 무리별 칸 수, 합친 횟수).

    point_label: 후보 점마다 무리 번호(0 = 없음), cell: 점마다 voxel 선형 번호, above: 점마다 바닥 위 높이(m).
    크기 기준(cluster_min_voxels)을 넘은 무리만 다룬다. 자리 = 무리가 차지한 수평 (x, z) 칸.
    합친 묶음의 자리 범위(x 또는 z 칸 수 × voxel_m)가 stack_merge_max_m를 넘으면 합치지 않는다.
    """
    labels = np.nonzero(voxel_counts >= config.cluster_min_voxels)[0]
    labels = labels[labels > 0]
    if len(labels) < 2:
        return point_label, voxel_counts, 0
    n_cells = int(np.prod(shape))
    use = np.isin(point_label, labels)
    pair = np.unique(point_label[use].astype(np.int64) * n_cells + cell[use])
    pair_label, pair_cell = pair // n_cells, pair % n_cells
    x, _, z = np.unravel_index(pair_cell, shape)
    span = int(shape[2]) + 2
    flat = (x.astype(np.int64) + 1) * span + z + 1
    grow = np.array([dx * span + dz for dx in (-1, 0, 1) for dz in (-1, 0, 1)], np.int64)
    foot, wide, low, high, box = [], [], [], [], []
    for label in labels:
        f = np.unique(flat[pair_label == label])
        foot.append(f)
        wide.append(np.unique((f[:, None] + grow[None, :]).ravel()))
        h = above[point_label == label]
        low.append(float(np.percentile(h, 2)))
        high.append(float(np.percentile(h, 98)))
        fx, fz = f // span, f % span
        box.append((fx.min(), fx.max(), fz.min(), fz.max()))
    root = list(range(len(labels)))
    extent = {i: list(b) for i, b in enumerate(box)}   # 묶음(대표 번호)별 자리 범위(칸)
    max_cells = config.stack_merge_max_m / config.voxel_m

    def find(i):
        while root[i] != i:
            root[i] = root[root[i]]
            i = root[i]
        return i

    merged = 0
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            bi, bj = box[i], box[j]
            if bi[1] + 1 < bj[0] or bj[1] + 1 < bi[0] or bi[3] + 1 < bj[2] or bj[3] + 1 < bi[2]:
                continue
            lower, upper = (i, j) if low[i] + high[i] <= low[j] + high[j] else (j, i)
            if high[lower] > low[upper] + config.stack_merge_gap_m:
                continue
            a, b = (i, j) if len(foot[i]) <= len(foot[j]) else (j, i)
            ri, rj = find(i), find(j)
            if ri == rj or np.isin(foot[a], wide[b]).mean() < config.stack_merge_overlap:
                continue
            ei, ej = extent[ri], extent[rj]
            joined = [min(ei[0], ej[0]), max(ei[1], ej[1]), min(ei[2], ej[2]), max(ei[3], ej[3])]
            if max(joined[1] - joined[0] + 1, joined[3] - joined[2] + 1) > max_cells:
                continue
            root[rj] = ri
            extent[ri] = joined
            merged += 1
    if not merged:
        return point_label, voxel_counts, 0
    remap = np.arange(int(point_label.max()) + 1)
    for i, label in enumerate(labels):
        remap[label] = labels[find(i)]
    point_label = remap[point_label]
    pair = np.unique(point_label.astype(np.int64) * n_cells + cell)
    voxel_counts = np.bincount(pair // n_cells, minlength=int(point_label.max()) + 1)
    voxel_counts[0] = 0
    return point_label, voxel_counts, merged


def detect_obstacles(depth_m, k, config, seed=0, debug=False, prior=None, time_s=None, preview=False, people=None):
    """깊이(m, H×W) + 컬러 K(3×3 행 우선 9개) → 장애물 덩어리 목록(가까운 순).

    덩어리 항목: box_xyxy(컬러 픽셀), nearest_xyz(광학 m), nearest_m, points, voxels,
    height_range_m, forward_range_m. floor에는 바닥 기준과 추정 높이·기울기·평면(normal, d).
    floor.source: ransac(새로 찾음) / tracked(직전 바닥 이어 찾음) / held(못 찾아 직전 평면 유지) /
    fixed_fallback(못 찾아 장착값) / fixed(floor_mode=fixed).
    prior: 직전에 찾은 평면 dict(normal, d, time_s). floor_tracking일 때만 쓴다. time_s는 이 프레임 촬영 시각(초).
    호출한 쪽이 결과 floor.plane(ransac/tracked일 때)을 다음 프레임 prior로 넘긴다.
    debug=True면 점별 픽셀(u,v)·바닥 위 높이·앞 거리·덩어리 번호를 함께 돌려준다(확인 그림용, 노드는 쓰지 않음).
    seed는 RANSAC 표본 선택용이다. 노드는 frame_sequence를 쓰므로 기록(prior 포함)으로 같은 결과를 다시 계산할 수 있다.
    people: YOLO 사람 [dict(box_xyxy, z_m)] — config.person_exclude면 그 영역 점을 장애물에서 뺀다(설명은 ObstacleConfig).
    """
    started = time.perf_counter()
    height, width = depth_m.shape
    points, u, v = back_project(depth_m, k, config.stride)
    rotation = level_rotation(config.camera_pitch_deg, config.camera_roll_deg)
    level = points @ rotation.T.astype(np.float32)
    floor = dict(source="fixed", camera_height_m=config.camera_height_m,
                 tilt_deg=None, inliers=0, plane=None)
    plane, source = None, "ransac"
    if config.floor_mode == "ransac":
        rng = np.random.default_rng(seed)
        usable = config.floor_tracking and prior is not None and time_s is not None
        if usable and time_s - prior["time_s"] <= config.floor_hold_s:
            plane, source = track_floor(level, config, rng, prior), "tracked"
            if plane is None:
                # 잠깐 바닥이 가려진 경우: 직전 평면을 그대로 쓴다(시각은 갱신하지 않음).
                plane, source = (np.asarray(prior["normal"], float), float(prior["d"]), 0), "held"
        else:
            plane = fit_floor(level, config, rng)
    if plane is not None:
        normal, offset, inliers = plane
        above = level @ normal + offset
        floor.update(source=source, camera_height_m=float(offset), inliers=int(inliers),
                     tilt_deg=float(math.degrees(math.acos(min(1.0, -normal[1])))),
                     plane=dict(normal=[float(x) for x in normal], d=float(offset)))
    else:
        above = config.camera_height_m - level[:, 1]
        if config.floor_mode == "ransac":
            floor["source"] = "fixed_fallback"
    forward = level[:, 2]
    # 상자 높이 상한(box_max_height_m)이 더 높으면 keep은 그 높이까지, 벽 찾기는 keep_low(max_height_m까지)만 쓴다.
    box_top = max(config.max_height_m, config.box_max_height_m) if config.boxes_enable else config.max_height_m
    in_range = (forward >= config.min_range_m) & (forward <= config.max_range_m) & (above >= config.min_height_m)
    keep = in_range & (above <= box_top)
    keep_low = in_range & (above <= config.max_height_m)
    if config.person_exclude and people:
        person = np.zeros(len(points), bool)
        for item in people:
            x1, y1, x2, y2 = item["box_xyxy"]
            inside = (u >= x1) & (u < x2) & (v >= y1) & (v < y2)
            z = item.get("z_m")
            if z is not None and math.isfinite(z):
                inside &= np.abs(points[:, 2] - z) <= max(config.person_band_m, 0.1 * z)
            person |= inside
        keep &= ~person
        keep_low &= ~person
    stats = dict(valid_points=int(points.shape[0]), kept_points=int(keep.sum()))
    tall = box_top > config.max_height_m
    clusters, walls, wall_margins = [], [], []
    point_cluster = np.full(points.shape[0], -1, np.int32)  # debug용: 최종 덩어리 번호(가까운 순), 없으면 -1
    point_wall = np.full(points.shape[0], -1, np.int32)     # debug용: 벽 번호, 없으면 -1
    if keep.any():
        keys = np.floor(level[keep] / config.voxel_m).astype(np.int64)
        low = keys.min(0)
        shape = tuple(int(s) for s in keys.max(0) - low + 1)
        if int(np.prod(shape)) > config.max_grid_cells:
            raise RuntimeError(f"장애물 격자가 너무 큽니다: {shape}. 범위 또는 voxel 설정 확인")
        linear = np.ravel_multi_index((keys - low).T, shape)

        def occupancy(counts, shape, low):
            occupied = (counts >= config.voxel_min_points).reshape(shape)
            if config.voxel_min_points_far != config.voxel_min_points:
                # 수평 좌표 Z(앞 방향) 칸 중심이 far_range_m보다 먼 voxel은 먼 거리 기준을 쓴다.
                forward_center = (np.arange(shape[2]) + low[2] + 0.5) * config.voxel_m
                far = forward_center > config.far_range_m
                occupied[:, :, far] = counts.reshape(shape)[:, :, far] >= config.voxel_min_points_far
            return occupied

        occupied = occupancy(np.bincount(linear, minlength=int(np.prod(shape))), shape, low)
        if config.wall_enable:
            wall_started = time.perf_counter()
            if tall and keep_low.any():
                # 벽 찾기는 max_height_m 아래 점만으로 지금과 같은 격자·순서로 한다(상자 높이를 올려도 벽 결과 그대로).
                keys_w = np.floor(level[keep_low] / config.voxel_m).astype(np.int64)
                low_w = keys_w.min(0)
                shape_w = tuple(int(s) for s in keys_w.max(0) - low_w + 1)
                linear_w = np.ravel_multi_index((keys_w - low_w).T, shape_w)
                occupied_w = occupancy(np.bincount(linear_w, minlength=int(np.prod(shape_w))), shape_w, low_w)
            elif tall:
                shape_w, low_w, occupied_w = shape, low, np.zeros(shape, bool)
            else:
                shape_w, low_w, occupied_w = shape, low, occupied
            cells_w = np.nonzero(occupied_w.ravel())[0]
            centers = (np.stack(np.unravel_index(cells_w, shape_w), 1) + low_w + 0.5) * config.voxel_m
            if plane is not None:
                up, cell_above = np.asarray(plane[0], float), centers @ np.asarray(plane[0], float) + plane[1]
            else:
                up, cell_above = UP, config.camera_height_m - centers[:, 1]
            cell_wall, found = find_walls(centers, cell_above, up, config, np.random.default_rng(seed + 1))
            voxel_wall = np.full(int(np.prod(shape)), -1, np.int32)
            if tall:
                # 벽 칸을 상자 격자 번호로 옮긴다(같은 절대 7cm 칸).
                abs_keys = np.stack(np.unravel_index(cells_w, shape_w), 1) + low_w
                voxel_wall[np.ravel_multi_index((abs_keys - low).T, shape)] = cell_wall
                # 벽 평면 위로 이어진 윗부분(max_height_m~box_top): 그 벽 평면에서 wall_absorb_m 안이고 벽 가로 범위(한 칸 넓힘) 안이면 벽.
                high = np.nonzero(occupied.ravel() & (voxel_wall < 0))[0]
                if len(high) and found:
                    hc = (np.stack(np.unravel_index(high, shape), 1) + low + 0.5) * config.voxel_m
                    h_above = hc @ np.asarray(plane[0], float) + plane[1] if plane is not None else config.camera_height_m - hc[:, 1]
                    upper = h_above > config.max_height_m - config.voxel_m
                    for number, wall in enumerate(found):
                        n, off, across, s_min, s_max = wall["plane"]
                        s = hc @ across
                        hit = (upper & (voxel_wall[high] < 0) & (np.abs(hc @ n + off) <= config.wall_absorb_m)
                               & (s >= s_min - config.voxel_m) & (s <= s_max + config.voxel_m))
                        voxel_wall[high[hit]] = number
                        stats["wall_upper_cells"] = stats.get("wall_upper_cells", 0) + int(hit.sum())
            else:
                voxel_wall[cells_w] = cell_wall
            occupied.ravel()[voxel_wall >= 0] = False  # 벽 voxel은 장애물 덩어리에서 뺀다
            kept_index = np.nonzero(keep)[0]
            point_wall[kept_index] = voxel_wall[linear]
            distances_all = np.linalg.norm(points, axis=1)
            up_optical = rotation.T @ np.asarray(up, float)
            for number, wall in enumerate(found):
                index = np.nonzero(point_wall == number)[0]
                wu, wv = u[index], v[index]
                nearest = index[int(np.argmin(distances_all[index]))]
                walls.append(dict(box_optical=wall_box(points[index], rotation.T @ np.asarray(wall["normal"], float), up_optical),
                    box_xyxy=[float(wu.min()), float(wv.min()),
                              float(min(width, wu.max() + config.stride)), float(min(height, wv.max() + config.stride))],
                    nearest_xyz=[float(x) for x in points[nearest]], nearest_m=float(distances_all[nearest]),
                    points=int(len(index)), voxels=int((cell_wall == number).sum()), width_m=wall["width_m"],
                    height_range_m=wall["height_range_m"], fill=wall["fill"],
                    forward_range_m=[float(forward[index].min()), float(forward[index].max())], normal=wall["normal"]))
            if config.wall_margin_m > 0:
                # 벽 여유 상자(광학 좌표): 덩어리를 만들 때 덩어리 단위로 쓴다.
                for wall in walls:
                    box = wall["box_optical"]
                    center, axes, size = np.asarray(box["center"]), np.asarray(box["axes"]), np.asarray(box["size"])
                    thick = max(size[2], config.wall_margin_thick_base_m + config.wall_margin_thick_per_m * float(np.linalg.norm(center)))
                    wall_margins.append((center, axes, np.array([size[0] / 2 + config.wall_margin_m, size[1] / 2 + config.wall_margin_m, thick / 2])))
            stats.update(walls=len(walls), wall_points=int((point_wall >= 0).sum()),
                         wall_ms=(time.perf_counter() - wall_started) * 1000.0)
        if config.boxes_enable:
            labels, count = ndimage.label(occupied, structure=np.ones((3, 3, 3), bool))
            point_label = labels.ravel()[linear]
            voxel_counts = np.bincount(labels.ravel(), minlength=count + 1)
            kept_points, kept_u, kept_v = points[keep], u[keep], v[keep]
            kept_above, kept_forward = above[keep], forward[keep]
            if config.split_enable:
                split_started = time.perf_counter()
                # 벽이 아닌 후보 점 전체를 연결 다리로 쓰고, 나누는 대상은 크기 기준을 넘은 덩어리 점만.
                idx = np.nonzero(point_wall[keep] < 0)[0]
                in_cluster = (point_label[idx] > 0) & (voxel_counts[point_label[idx]] >= config.cluster_min_voxels)
                if in_cluster.any():
                    new_label, split = split_touching(kept_points[idx], kept_u[idx], kept_v[idx], linear[idx],
                                                      np.where(in_cluster, point_label[idx], 0), shape, config, float(k[0]),
                                                      first_new_id=count + 1)
                    point_label = point_label.copy()
                    point_label[idx[in_cluster]] = new_label[in_cluster]
                    idx = idx[in_cluster]
                    new_label = new_label[in_cluster]
                    # 나눈 무리까지 포함해 무리별 칸 수를 다시 센다(안 나눈 덩어리는 기존 값과 같음).
                    n_cells = int(np.prod(shape))
                    pair = np.unique(new_label.astype(np.int64) * n_cells + linear[idx])
                    voxel_counts = np.bincount(pair // n_cells, minlength=int(point_label.max()) + 1)
                    stats["split_clusters"] = split
                stats["split_ms"] = (time.perf_counter() - split_started) * 1000.0
            if config.stack_merge_overlap > 0:
                stack_started = time.perf_counter()
                point_label, voxel_counts, stack_merged = merge_stacked(point_label, linear, shape, voxel_counts, kept_above, config)
                stats.update(stack_merged=stack_merged, stack_ms=(time.perf_counter() - stack_started) * 1000.0)
            distances = np.linalg.norm(kept_points, axis=1)
            for label in np.nonzero(voxel_counts >= config.cluster_min_voxels)[0]:
                if label == 0:
                    continue
                member = point_label == label
                if wall_margins and np.min(distances[member]) >= config.wall_margin_min_range_m:
                    inside = [np.mean(np.all(np.abs((kept_points[member] - c) @ a.T) <= h, 1)) for c, a, h in wall_margins]
                    if max(inside) >= config.wall_margin_min_frac:
                        # 벽 앞뒤에 남은 조각: 덩어리째 그 벽으로 표시(점구름 라벨도 벽)
                        point_wall[kept_index[member]] = int(np.argmax(inside))
                        stats["wall_margin_clusters"] = stats.get("wall_margin_clusters", 0) + 1
                        continue
                cu, cv = kept_u[member], kept_v[member]
                nearest = int(np.argmin(np.where(member, distances, np.inf)))
                box = [float(cu.min()), float(cv.min()),
                       float(min(width, cu.max() + config.stride)), float(min(height, cv.max() + config.stride))]
                clusters.append(dict(
                    label=int(label),
                    box_xyxy=box, nearest_xyz=[float(x) for x in kept_points[nearest]],
                    nearest_m=float(distances[nearest]), points=int(member.sum()), voxels=int(voxel_counts[label]),
                    height_range_m=[float(kept_above[member].min()), float(kept_above[member].max())],
                    forward_range_m=[float(kept_forward[member].min()), float(kept_forward[member].max())]))
            clusters.sort(key=lambda c: c["nearest_m"])
            stats["clusters_before_limit"] = len(clusters)
            clusters = clusters[:config.max_clusters]
            if debug:
                kept_index = np.nonzero(keep)[0]
                for order, cluster in enumerate(clusters):
                    point_cluster[kept_index[point_label == cluster["label"]]] = order
    for cluster in clusters:
        cluster.pop("label")
    stats["obstacle_ms"] = (time.perf_counter() - started) * 1000.0
    result = dict(clusters=clusters, walls=walls, floor=floor, stats=stats)
    if walls:
        # 화면 표시용 벽 픽셀(stride 간격). 기록에는 넣지 않는다.
        result["wall_pixels"] = (u[point_wall >= 0], v[point_wall >= 0], config.stride)
    if preview:
        # 화면 표시용 바닥 픽셀: 이번 프레임에 쓴 바닥 평면에서 ±ransac_distance 안 점(바닥을 맞게 잡았는지 눈으로 확인).
        on_floor = np.abs(above) <= config.ransac_distance_m
        result["floor_pixels"] = (u[on_floor], v[on_floor], config.stride)
    if debug:
        result["debug"] = dict(u=u, v=v, above=above, forward=forward, keep=keep, cluster=point_cluster, wall=point_wall,
                               points=points)
    return result
