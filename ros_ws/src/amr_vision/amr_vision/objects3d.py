"""YOLO 객체·깊이 장애물의 3D 위치·크기(ROS 의존 없음, 2026-11-11). /amr/vision/objects3d에 쓴다.

YOLO 박스 안 깊이 점 중 물체 점만 고른다: 바닥 위 min_height 이상, 박스 거리(legacy_core.estimate_depth 값) ±max(band_m, band_frac·거리).
뒤 배경·바닥은 빠지고, 같은 거리에 붙은 물체(앉은 사람의 의자 등)는 섞일 수 있다. 장애물은 덩어리 점 그대로 쓴다.
상자는 바닥 기준(z = 위, 바닥 법선)이고 위에서 본 점 모양에 맞춰 위쪽 축 기준으로 돌린다(fit_box): x = 상자 길이 방향(카메라 정면에서
±45° 안), y = 왼쪽. 크기 = 돌린 축 좌표 백분위 범위(YOLO 5~95%, 장애물 2~98%). 카메라에 보이는 면 점만 있어 앞뒤 길이는 실제보다 짧다.
위치(position) = 상자 중심(표준 관례), 가장 가까운 점(nearest)은 따로 둔다(장애물은 detections와 같은 점).
"""
import math

import numpy as np
from scipy.spatial import cKDTree

YAW_STEPS_DEG = np.arange(-44.0, 46.0, 2.0)  # 상자 방향 후보(카메라 정면 기준 ±45°, 2° 간격)


def floor_axes(up):
    """바닥 법선(광학 좌표, 위쪽) → 상자 축 행렬(행 = 앞·왼쪽·위)."""
    u = np.asarray(up, float)
    u = u / np.linalg.norm(u)
    f = np.array([0.0, 0.0, 1.0]) - u[2] * u
    f /= np.linalg.norm(f)
    return np.stack([f, np.cross(u, f), u])


def fit_box(op, axes, low_pct, high_pct, min_gain=0.8, max_search_points=500):
    """물체 점(광학 좌표 N×3) → 바닥 기준 상자(위쪽 축 기준 회전). 반환 dict(axes, center, size, yaw_deg).

    위에서 본 점(앞·왼쪽 좌표)의 백분위 범위 면적이 가장 작은 방향을 ±45°(2° 간격)에서 고른다(점이 많으면 고르게 줄여 검색).
    가장 작은 면적이 카메라 정면 상자 면적의 min_gain배 이하일 때만 돌린다 — 작거나 둥근 점 덩어리에서 방향이 프레임마다
    흔들리지 않게(돌리지 않으면 yaw 0 = 카메라 정면).
    """
    step = max(1, len(op) // max_search_points)
    sample = op[::step] @ axes[:2].T
    a, b = sample[:, :1], sample[:, 1:]
    rad = np.radians(YAW_STEPS_DEG)
    cos, sin = np.cos(rad), np.sin(rad)
    # 모든 방향의 앞·왼쪽 좌표 + 정면 좌표를 한 배열로 모아 백분위를 한 번에 구한다(시간 절약).
    q = np.percentile(np.hstack([a * cos + b * sin, b * cos - a * sin, a, b]), [low_pct, high_pct], axis=0)
    span = q[1] - q[0]
    n = len(rad)
    areas, front = span[:n] * span[n:2 * n], span[2 * n] * span[2 * n + 1]
    best = int(np.argmin(areas))
    yaw = float(YAW_STEPS_DEG[best]) if areas[best] <= min_gain * front else 0.0
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    box_axes = np.stack([c * axes[0] + s * axes[1], -s * axes[0] + c * axes[1], axes[2]])
    low, high = np.percentile(op @ box_axes.T, [low_pct, high_pct], axis=0)
    return dict(axes=box_axes, center=box_axes.T @ ((low + high) / 2), size=high - low, yaw_deg=yaw)


def floor_footprint(axes, center, size=(0.0, 0.0), yaw_deg=0.0):
    """바닥 기준(앞·왼쪽) 상자 중심과 축 정렬 반폭. 추적(obstacle_tracks)이 위에서 본 자리 겹침·거리를 잴 때 쓴다."""
    c, s = abs(math.cos(math.radians(yaw_deg))), abs(math.sin(math.radians(yaw_deg)))
    center2 = np.asarray(axes)[:2] @ np.asarray(center, float)
    return dict(floor_center=[float(v) for v in center2],
                floor_half=[float(c * size[0] / 2 + s * size[1] / 2), float(s * size[0] / 2 + c * size[1] / 2)])


def box_object(op, above, axes, low_pct, high_pct, nearest):
    box = fit_box(op, axes, low_pct, high_pct)
    hlow, hhigh = np.percentile(above, [low_pct, high_pct])
    center = box["center"].tolist()
    return dict(position=center, center=center, nearest=[float(v) for v in nearest], axes=box["axes"].tolist(),
                size=box["size"].tolist(), yaw_deg=box["yaw_deg"], height_range_m=[float(hlow), float(hhigh)],
                points=len(op), method="points", **floor_footprint(axes, center, box["size"], box["yaw_deg"]))


def footprint_near(debug, up, gap_m, cell_m=0.05):
    """scene.merge_nested의 near 조건: 두 장애물 항목(cluster_indices)의 위에서 본 점(바닥 기준 앞·왼쪽, cell_m 칸으로 줄임)
    사이 최소 거리가 gap_m 이하면 True. 덩어리 점이 없으면(판단 근거 없음) True. 칸은 필요한 덩어리만 계산해 기억한다.
    11-10 기록 120프레임: 추가 시간 중앙 0.56ms, 빈 공간 덮는 상자 23→14(experiments/obstacle_cloud/merge3d_proto.py).
    """
    axes2 = floor_axes(up)[:2]
    points, cluster = debug["points"], debug["cluster"]
    order = np.argsort(cluster, kind="stable")
    sorted_ids = cluster[order]
    cache = {}

    def cells(index):
        if index not in cache:
            idx = order[np.searchsorted(sorted_ids, index, "left"):np.searchsorted(sorted_ids, index, "right")]
            q = np.floor((points[idx] @ axes2.T) / cell_m).astype(np.int64)
            # 2열 unique(axis=0)는 느려 한 정수로 묶어 1차원 unique(칸 좌표 ±50000칸 = ±2.5km 안이면 겹치지 않음)
            u = np.unique(q[:, 0] * 100000 + q[:, 1] + 50000)
            cache[index] = (np.column_stack([u // 100000, u % 100000 - 50000]) + 0.5) * cell_m
        return cache[index]

    def near(a, b):
        pa = np.concatenate([cells(i) for i in a.get("cluster_indices") or []] or [np.zeros((0, 2))])
        pb = np.concatenate([cells(i) for i in b.get("cluster_indices") or []] or [np.zeros((0, 2))])
        if not len(pa) or not len(pb):
            return True
        d, _ = cKDTree(pa).query(pb, k=1, distance_upper_bound=gap_m + 1e-6)
        return bool(np.isfinite(d).any())
    return near


def yolo_points(debug, item, min_height_m=0.05, band_m=0.3, band_frac=0.1):
    """YOLO 박스 안 물체 점(bool, debug 배열 기준): 바닥 위 min_height 이상, 박스 거리 ±max(band_m, band_frac·거리). 거리 없으면 None."""
    z = item["depth"].get("z_m")
    if z is None or not math.isfinite(z):
        return None
    pts, u, v, above = debug["points"], debug["u"], debug["v"], debug["above"]
    x1, y1, x2, y2 = item["box_xyxy"]
    return ((pts[:, 2] > 0) & (above > min_height_m) & (u >= x1) & (u < x2) & (v >= y1) & (v < y2) &
            (np.abs(pts[:, 2] - z) <= max(band_m, band_frac * z)))


def nearest_own_point(debug, item, min_height_m=0.05, min_points=5):
    """YOLO 박스 안 그 물체 점(yolo_points: 박스 거리 ±max(0.3m, 10%)) 중 카메라에서 가장 가까운 점(광학 좌표 [x, y, z]).
    점이 min_points 미만이거나 거리가 없으면 None. 사람 영역 빼기로 사람 점이 장애물 덩어리에 없을 때 사람 위치로 쓴다."""
    mask = yolo_points(debug, item, min_height_m)
    if mask is None or int(mask.sum()) < min_points:
        return None
    pts = debug["points"][mask]
    return [float(v) for v in pts[int(np.argmin(np.linalg.norm(pts, axis=1)))]]


def label_grid(debug, selections, distances, width, height, cell=4):
    """/amr/vision/object_labels 칸 번호 영상(내부 정방향 영상 기준, uint16 (height/cell, width/cell)).

    selections: detections 순서의 물체 점(bool 또는 번호 배열, 없으면 None), distances: 같은 순서 거리(겹치면 가까운 물체).
    값 = 순서 + 1, 0 = 없음.
    """
    grid = np.zeros((height // cell, width // cell), np.uint16)
    order = sorted(range(len(selections)), key=lambda i: -(distances[i] if distances[i] is not None and math.isfinite(distances[i]) else 1e9))
    for i in order:
        sel = selections[i]
        if sel is None:
            continue
        index = np.nonzero(sel)[0] if np.asarray(sel).dtype == bool else np.asarray(sel, int)
        if not len(index):
            continue
        gu = np.clip((debug["u"][index] // cell).astype(int), 0, grid.shape[1] - 1)
        gv = np.clip((debug["v"][index] // cell).astype(int), 0, grid.shape[0] - 1)
        grid[gv, gu] = i + 1
    return grid


def yolo_objects_3d(debug, items, up, min_height_m=0.05, band_m=0.3, band_frac=0.1, min_points=20):
    """debug: detect_obstacles(debug=True)["debug"](points·u·v·above), items: YOLO 항목(box_xyxy, depth{z_m,status}).

    반환: items와 같은 순서 목록. 거리가 없으면 None, 있으면
    dict(position(=상자 중심), center, nearest, axes, size, yaw_deg, height_range_m, points, method).
    method "points": 물체 점으로 계산 / "ray": 점이 min_points 미만이거나 카메라 바로 앞(too_close)이라
    박스 중심 광선 위 거리 점만(position None — 노드가 detections 위치를 씀, size 0, height_range None).
    """
    axes = floor_axes(up)
    pts, above = debug["points"], debug["above"]
    out = []
    for item in items:
        depth = item["depth"]
        sel = yolo_points(debug, item, min_height_m, band_m, band_frac)
        if sel is None:
            out.append(None)
            continue
        count = int(sel.sum())
        if count < min_points or depth.get("status") == "too_close":
            out.append(dict(position=None, center=None, nearest=None, axes=axes.tolist(), size=[0.0, 0.0, 0.0], yaw_deg=0.0,
                            height_range_m=None, points=count, method="ray"))
            continue
        op = pts[sel].astype(np.float64)
        out.append(box_object(op, above[sel], axes, 5.0, 95.0, op[np.argmin(np.linalg.norm(op, axis=1))]))
    return out


def obstacle_objects_3d(debug, obstacles, up, low_pct=2.0, high_pct=98.0):
    """깊이 장애물 3D 상자(2026-11-11). obstacles: scene.merge(·merge_nested) 뒤 장애물 항목(cluster_indices).

    장애물 점 = debug["cluster"]가 cluster_indices에 드는 점(바닥·배경은 이미 빠진 덩어리라 YOLO보다 넓게 2~98%).
    nearest = detections와 같은 가장 가까운 점. 반환 형식은 yolo_objects_3d와 같고,
    덩어리 점이 없으면(합친 정보 없음) method "ray"(위치 = nearest, size 0).
    """
    axes = floor_axes(up)
    pts, above, cluster = debug["points"], debug["above"], debug["cluster"]
    out = []
    for entry in obstacles:
        if entry.get("point_index") is not None:   # Jetson 힌트로 나눈 조각(hints.apply_hints)
            sel = np.zeros(len(pts), bool)
            sel[np.asarray(entry["point_index"], int)] = True
        else:
            indices = entry.get("cluster_indices") or []
            sel = np.isin(cluster, indices) if indices else np.zeros(len(pts), bool)
        if not sel.any():
            out.append(dict(position=list(entry["position"]), center=None, nearest=list(entry["position"]), axes=axes.tolist(),
                            size=[0.0, 0.0, 0.0], yaw_deg=0.0, height_range_m=None, points=0, method="ray",
                            **floor_footprint(axes, entry["position"])))
            continue
        out.append(box_object(pts[sel].astype(np.float64), above[sel], axes, low_pct, high_pct, entry["position"]))
    return out
