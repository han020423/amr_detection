"""AMR_IPC_INT8_WBF_RAG 장면 기능의 ROS 없는 단위 검사.

합성 깊이(바닥·상자·천장)는 처리 규칙 검사에만 쓴다. 실제 카메라 장애물 검출률은
이 테스트로 확인하지 않으며 기록 모드 자료로 따로 평가한다.
MobileCLIP2-S0 검사는 VLM 프로젝트의 ONNX와 검증 입력·임베딩이 있을 때만 실행한다.
"""
from dataclasses import replace
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
# 2026-10-29 Git 전환 후 코드 원본은 ros_ws(artifacts 전달본은 Git 제외).
sys.path.insert(0, str(ROOT / "ros_ws/src/amr_vision"))
from amr_vision import obstacles, orientation, registry, scene  # noqa: E402
from amr_vision.obstacle_tracks import ObstacleTracker, RegistryLabels  # noqa: E402
from amr_vision.embedding import crop_box  # noqa: E402

K = [380.0, 0.0, 320.0, 0.0, 380.0, 240.0, 0.0, 0.0, 1.0]
MOBILECLIP = Path(r"C:\Users\RND-001\prj\vlm\models\mobileclip2_s0_onnx_20261013_v3")
if not MOBILECLIP.exists():
    MOBILECLIP = Path("/mnt/c/Users/RND-001/prj/vlm/models/mobileclip2_s0_onnx_20261013_v3")


def render(camera_height=0.55, pitch_deg=0.0, box=(-0.2, 0.2, 2.0, 0.5), ceiling=2.5, size=(480, 640), roll_deg=0.0,
           wall_x=None, extra_boxes=()):
    """수평 바닥 + 바닥에 놓인 상자 앞면(x1,x2,앞거리,높이) + 천장을 광선 교차로 그린 깊이(m).
    wall_x: 주면 x=wall_x(m) 위치에 앞으로 뻗은 옆벽(바닥~천장)을 더한다. extra_boxes: 상자 앞면을 더 그린다."""
    h, w = size
    v, u = np.mgrid[0:h, 0:w].astype(np.float64)
    rays = np.stack([(u - K[2]) / K[0], (v - K[5]) / K[4], np.ones_like(u)], -1)
    level = rays @ obstacles.level_rotation(pitch_deg, roll_deg).T  # 수평 좌표의 광선 방향
    depth = np.full((h, w), np.inf)
    with np.errstate(divide="ignore", invalid="ignore"):
        t_floor = np.where(level[..., 1] > 0, camera_height / level[..., 1], np.inf)
        t_ceiling = np.where(level[..., 1] < 0, -(ceiling - camera_height) / level[..., 1], np.inf)
        t_box = np.full((h, w), np.inf)
        for x1, x2, forward, top in (box,) + tuple(extra_boxes):
            t = np.where(level[..., 2] > 0, forward / level[..., 2], np.inf)
            hit_x, hit_y = level[..., 0] * t, level[..., 1] * t
            t = np.where((hit_x >= x1) & (hit_x <= x2) & (hit_y >= camera_height - top) &
                         (hit_y <= camera_height), t, np.inf)
            t_box = np.minimum(t_box, t)
    t = np.minimum(np.minimum(t_floor, t_ceiling), t_box)  # 광선 길이 단위(z=1 정규화)
    if wall_x is not None:
        with np.errstate(divide="ignore", invalid="ignore"):
            t_wall = np.where(level[..., 0] * wall_x > 0, wall_x / level[..., 0], np.inf)
            t_wall = np.where(level[..., 1] * t_wall <= camera_height, t_wall, np.inf)  # 바닥 위만
        t = np.minimum(t, t_wall)
    depth = np.where(np.isfinite(t) & (t < 20), t, 0.0).astype(np.float32)  # 광학 z = t
    return depth


class ObstacleTests(unittest.TestCase):
    def test_box_on_level_floor(self):
        result = obstacles.detect_obstacles(render(), K, obstacles.ObstacleConfig().validate())
        self.assertEqual(result["floor"]["source"], "ransac")
        self.assertAlmostEqual(result["floor"]["camera_height_m"], 0.55, delta=0.01)
        self.assertEqual(len(result["clusters"]), 1, result["clusters"])
        cluster = result["clusters"][0]
        # 상자 앞면: u 282~358, v 바닥 위 5cm까지 → 약 250~335. stride 4 오차 허용.
        x1, y1, x2, y2 = cluster["box_xyxy"]
        self.assertTrue(abs(x1 - 282) <= 5 and abs(x2 - 358) <= 5, cluster["box_xyxy"])
        self.assertTrue(abs(y1 - 250) <= 5 and abs(y2 - 335) <= 6, cluster["box_xyxy"])
        self.assertAlmostEqual(cluster["nearest_xyz"][2], 2.0, delta=0.01)
        self.assertLessEqual(cluster["height_range_m"][1], 0.5 + 0.01)

    def test_ceiling_removed_by_height_limit_and_kept_without(self):
        config = obstacles.ObstacleConfig(max_range_m=6.0)
        clusters = obstacles.detect_obstacles(render(ceiling=1.6), K, config.validate())["clusters"]
        # 천장 1.6m < 상한 1.8m → 장애물로 남음(먼 천장은 stride 간격 때문에 여러 덩어리로 나뉨)
        self.assertGreaterEqual(len(clusters), 2)
        self.assertTrue(any(c["height_range_m"][1] > 1.0 for c in clusters))
        clusters = obstacles.detect_obstacles(render(ceiling=2.5), K, config.validate())["clusters"]
        self.assertEqual(len(clusters), 1)

    def test_ransac_absorbs_small_unknown_pitch(self):
        # 실제 3° 숙였지만 설정은 0°: RANSAC 바닥이면 상자만, 고정 높이면 먼 바닥이 장애물로 남는다.
        depth = render(pitch_deg=3.0)
        ransac = obstacles.detect_obstacles(depth, K, obstacles.ObstacleConfig().validate())
        self.assertEqual(ransac["floor"]["source"], "ransac")
        self.assertAlmostEqual(ransac["floor"]["tilt_deg"], 3.0, delta=0.3)
        self.assertEqual(len(ransac["clusters"]), 1)
        fixed = obstacles.detect_obstacles(depth, K, obstacles.ObstacleConfig(floor_mode="fixed").validate())
        self.assertGreater(len(fixed["clusters"]), 1)

    def test_wall_marked_and_box_kept(self):
        # 오른쪽 0.8m 옆벽 + 앞 2m 상자: 벽 구분을 켜면 벽 1개로 표시되고 장애물은 상자만 남는다.
        depth = render(wall_x=0.8)
        config = obstacles.ObstacleConfig(stride=2)
        plain = obstacles.detect_obstacles(depth, K, config.validate())
        self.assertGreaterEqual(len(plain["clusters"]), 2)
        self.assertEqual(plain["walls"], [])
        found = obstacles.detect_obstacles(depth, K, replace(config, wall_enable=True).validate())
        self.assertEqual(len(found["walls"]), 1, found["walls"])
        wall = found["walls"][0]
        self.assertGreater(wall["box_xyxy"][0], 320)  # 화면 오른쪽
        self.assertLess(abs(wall["normal"][0]), 1.01)
        self.assertGreater(abs(wall["normal"][0]), 0.98)  # 법선이 옆(x) 방향
        self.assertEqual(len(found["clusters"]), 1, found["clusters"])
        self.assertAlmostEqual(found["clusters"][0]["nearest_xyz"][2], 2.0, delta=0.02)

    def test_wall_box_for_topic(self):
        # /amr/vision/walls용 벽 방향 3D 상자: 벽 점은 상자 안, 앞 상자(장애물)는 밖, 축은 직교·법선은 옆(x).
        depth = render(wall_x=0.8, pitch_deg=5.0)
        config = obstacles.ObstacleConfig(stride=2, camera_pitch_deg=5.0, wall_enable=True).validate()
        found = obstacles.detect_obstacles(depth, K, config, debug=True)
        box = found["walls"][0]["box_optical"]
        axes, center, half = np.array(box["axes"]), np.array(box["center"]), np.array(box["size"]) / 2
        np.testing.assert_allclose(axes @ axes.T, np.eye(3), atol=1e-9)
        self.assertGreater(abs(axes[2][0]), 0.98)          # 법선 = 광학 x
        self.assertGreater(box["size"][1], 0.8)             # 높이
        points, _, _ = obstacles.back_project(depth, K, config.stride)
        inside = lambda p: np.all(np.abs((p - center) @ axes.T) <= half + 1e-6, axis=-1)
        wall_points = points[found["debug"]["wall"] >= 0]
        self.assertTrue(inside(wall_points).all())
        self.assertFalse(inside(np.array(found["clusters"][0]["nearest_xyz"])))  # 앞 2m 상자는 벽 아님
        # 쿼터니언: 상자 좌표 → 광학 좌표 회전이 axes와 같아야 한다(180° 원본 변환 포함)
        for rotation in (0, 180):
            rot_axes = np.array(orientation.axes_to_source(box["axes"], rotation))
            x, y, z, w = orientation.quaternion_from_axes(rot_axes)
            m = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                          [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                          [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
            np.testing.assert_allclose(m, rot_axes.T, atol=1e-9)
            self.assertAlmostEqual(x * x + y * y + z * z + w * w, 1.0, places=9)

    def test_box_height_above_wall_height(self):
        """상자 높이 상한(box_max_height_m 1.5)만 올림: 벽은 1.0m 아래 점으로 그대로 찾고 벽 윗부분은 벽에 붙이며,
        높은 물체 상자만 1.5m까지 커진다. 점구름(막힘 판정 입력)은 1.0m 그대로(2026-11-17)."""
        depth = render(wall_x=0.8, ceiling=3.0, extra_boxes=((-0.7, -0.4, 2.5, 1.4),))   # 옆벽 + 높이 1.4m 키오스크 같은 상자
        low = obstacles.ObstacleConfig(stride=2, max_height_m=1.0, wall_enable=True).validate()
        tall = replace(low, box_max_height_m=1.5).validate()
        a = obstacles.detect_obstacles(depth, K, low, debug=True)
        b = obstacles.detect_obstacles(depth, K, tall, debug=True)
        # 벽: 수·폭·높이 범위 같음, 윗부분(1.0~1.5m)은 벽 점으로 붙음(장애물 덩어리로 안 나옴)
        self.assertEqual([(w["width_m"], w["height_range_m"]) for w in a["walls"]], [(w["width_m"], w["height_range_m"]) for w in b["walls"]])
        self.assertEqual(len(a["walls"]), 1)
        self.assertGreater(b["stats"]["wall_points"], a["stats"]["wall_points"])
        self.assertGreater(b["stats"].get("wall_upper_cells", 0), 0)
        self.assertEqual(len(a["clusters"]), len(b["clusters"]), (a["clusters"], b["clusters"]))
        top = lambda r: max(c["height_range_m"][1] for c in r["clusters"])
        self.assertLessEqual(top(a), 1.0 + 1e-6)
        self.assertGreater(top(b), 1.3)                                  # 높은 상자는 1.4m까지
        self.assertLessEqual(top(b), 1.5 + 1e-6)
        # 점구름은 상자 높이와 무관(1.0m까지)
        ca = obstacles.obstacle_cloud(depth, K, low, 0.05, 4.0)
        cb = obstacles.obstacle_cloud(depth, K, tall, 0.05, 4.0)
        np.testing.assert_allclose(ca["points"], cb["points"])
        self.assertLessEqual(float(cb["heights"].max()), 1.0 + 1e-6)
        with self.assertRaises(ValueError):
            replace(low, box_max_height_m=0.8).validate()                # 상자 높이는 max_height_m 이상

    def test_boxes_off_keeps_floor_and_walls(self):
        # obstacle_boxes_enable false: 장애물 덩어리만 없고 바닥·벽(토픽 상자 포함)은 그대로.
        depth = render(wall_x=0.8)
        config = obstacles.ObstacleConfig(stride=2, wall_enable=True, split_enable=True).validate()
        on = obstacles.detect_obstacles(depth, K, config, debug=True)
        off = obstacles.detect_obstacles(depth, K, replace(config, boxes_enable=False).validate(), debug=True)
        self.assertGreaterEqual(len(on["clusters"]), 1)
        self.assertEqual(off["clusters"], [])
        self.assertEqual(off["floor"], on["floor"])
        self.assertEqual([w["box_optical"] for w in off["walls"]], [w["box_optical"] for w in on["walls"]])
        self.assertTrue((off["debug"]["cluster"] == -1).all())

    def test_obstacle_cloud(self):
        # 주행 보조 점구름: 바닥 점 없음, 상자·벽 점 있음, 벽 표시, 5cm 칸에 1점, 4m 상한.
        depth = render(wall_x=0.8)
        config = obstacles.ObstacleConfig(stride=2, wall_enable=True, split_enable=True).validate()
        cloud = obstacles.obstacle_cloud(depth, K, config, voxel_m=0.05, max_range_m=4.0)
        pts, labels = cloud["points"], cloud["labels"]
        self.assertGreater(len(pts), 50)
        height = config.camera_height_m - pts[:, 1]                     # 수평 장착(pitch 0)이라 광학 y = 아래
        self.assertGreaterEqual(height.min(), config.min_height_m - 0.03)  # 바닥 점 없음
        np.testing.assert_allclose(cloud["heights"], height, atol=0.03)    # 점마다 바닥 위 높이
        box_top = cloud["heights"][(labels == 0) & (np.abs(pts[:, 2] - 2.0) < 0.05)].max()
        self.assertAlmostEqual(box_top, 0.5, delta=0.05)                   # 상자 높이 0.5m
        self.assertLessEqual(pts[:, 2].max(), 4.0 + 1e-6)
        self.assertTrue((labels == 1).any() and (labels == 0).any())
        box = (labels == 0) & (np.abs(pts[:, 2] - 2.0) < 0.05)          # 앞 2m 상자 앞면
        self.assertGreater(box.sum(), 10)
        keys = np.floor(pts / 0.05).astype(int)
        self.assertGreaterEqual(len(np.unique(keys, axis=0)), 0.99 * len(pts))  # 칸마다 1점(칸 경계 반올림 몇 개 제외)
        self.assertTrue((pts[labels == 1][:, 0] > 0.7).all())            # 벽 점은 오른쪽 0.8m 옆벽

    def test_wide_low_box_is_not_wall(self):
        # 폭 1.6m·높이 0.5m 상자 앞면: 넓어도 높이 폭 0.8m 미만이라 벽이 아니다.
        depth = render(box=(-0.8, 0.8, 2.0, 0.5))
        found = obstacles.detect_obstacles(depth, K, obstacles.ObstacleConfig(stride=2, wall_enable=True).validate())
        self.assertEqual(found["walls"], [])
        self.assertEqual(len(found["clusters"]), 1)

    def test_split_touching_boxes(self):
        # 4m 앞에 6cm 틈을 두고 나란히 선 두 상자(폭 0.42m·높이 0.4m): 7cm voxel은 한 덩어리로 잇지만
        # 화면에서는 틈(바닥)이 있어 격자 연결로 갈라진다. 나누기를 켜면 두 덩어리.
        # 오른쪽 멀리 크기 미달(덩어리 기준 미만) 작은 물체도 둔다: 나눈 조각 번호가 그 덩어리 번호와 겹치면
        # 작은 물체 점이 섞여 박스가 늘어나는 버그가 있었다(2026-10-26).
        depth = render(box=(-0.45, -0.03, 4.0, 0.4), extra_boxes=[(0.03, 0.45, 4.0, 0.4), (1.0, 1.04, 4.0, 0.12)])
        config = obstacles.ObstacleConfig(stride=2, voxel_min_points_far=1)
        merged = obstacles.detect_obstacles(depth, K, config.validate())
        self.assertEqual(len(merged["clusters"]), 1, merged["clusters"])
        split = obstacles.detect_obstacles(depth, K, replace(config, split_enable=True).validate())
        self.assertEqual(len(split["clusters"]), 2, split["clusters"])
        left, right = sorted(split["clusters"], key=lambda c: c["box_xyxy"][0])
        self.assertLess(left["box_xyxy"][2], 320)
        self.assertGreater(right["box_xyxy"][0], 320)
        self.assertLess(right["box_xyxy"][2], 380)  # 작은 물체(u≈415)가 섞이지 않음
        self.assertEqual(split["stats"]["split_clusters"], 1)
        # 점을 잃지 않음: 나눈 두 덩어리 점 수 합 = 원래 덩어리 점 수
        self.assertEqual(left["points"] + right["points"], merged["clusters"][0]["points"])

    def test_stack_merge(self):
        # 위아래로 쌓인 두 덩어리(같은 자리, 높이 0.05~0.25m와 0.40~0.80m, 사이 빈 높이 0.15m)는 합치고
        # 옆으로 떨어진 같은 높이 물체는 그대로 둔다(2026-11-12 의자 좌판·받침 분리).
        base = obstacles.ObstacleConfig(stride=2, voxel_min_points_far=1, camera_height_m=0.5, camera_pitch_deg=0.0, floor_mode="fixed")
        depth, z = np.zeros((480, 640), np.float32), 2.0
        # 카메라 높이 0.5m, 2m 앞 정면 판: (왼쪽 x, 오른쪽 x, 바닥 위 아래 높이, 위 높이)
        for x0, x1, h0, h1 in ((-0.25, 0.25, 0.05, 0.25), (-0.25, 0.25, 0.40, 0.80), (0.8, 1.2, 0.05, 0.60)):
            u0, u1 = (int(round(x * K[0] / z + K[2])) for x in (x0, x1))
            v0, v1 = (int(round((0.5 - h) * K[4] / z + K[5])) for h in (h1, h0))
            depth[v0:v1, u0:u1] = z
        apart = obstacles.detect_obstacles(depth, K, base.validate())
        self.assertEqual(len(apart["clusters"]), 3, apart["clusters"])
        joined = obstacles.detect_obstacles(depth, K, replace(base, stack_merge_overlap=0.4).validate())
        self.assertEqual(len(joined["clusters"]), 2, joined["clusters"])
        self.assertEqual(joined["stats"]["stack_merged"], 1)
        chair = min(joined["clusters"], key=lambda c: c["box_xyxy"][0])
        self.assertLess(chair["height_range_m"][0], 0.1)
        self.assertGreater(chair["height_range_m"][1], 0.7)

    def test_split_keeps_single_object(self):
        # 한 물체는 나누지 않는다(기존 상자 장면, 나누기 켬).
        config = obstacles.ObstacleConfig(stride=2, split_enable=True).validate()
        result = obstacles.detect_obstacles(render(), K, config)
        self.assertEqual(len(result["clusters"]), 1)
        self.assertEqual(result["stats"]["split_clusters"], 0)

    def test_floor_plane_optical(self):
        # 실제 6° 숙임·설정 pitch 2°: 수평 좌표 평면을 광학 좌표로 바꾸면 광학 좌표 바닥 점이 평면 위에 있어야 한다.
        depth = render(pitch_deg=6.0)
        config = obstacles.ObstacleConfig(camera_pitch_deg=2.0).validate()
        result = obstacles.detect_obstacles(depth, K, config, debug=True)
        self.assertEqual(result["floor"]["source"], "ransac")
        normal, d = obstacles.floor_plane_optical(result["floor"], config)
        self.assertAlmostEqual(d, 0.55, delta=0.01)
        expected = obstacles.level_rotation(6.0, 0.0).T @ obstacles.UP  # 실제 위쪽 방향(광학 좌표)
        self.assertGreater(float(normal @ expected), 0.9995)
        points, _, _ = obstacles.back_project(depth, K, 4)
        floor_points = points[np.abs(result["debug"]["above"]) < 0.01]
        self.assertLess(float(np.abs(floor_points @ normal + d).max()), 0.02)
        # 평면이 없으면 장착값 평면
        normal, d = obstacles.floor_plane_optical(dict(plane=None, camera_height_m=0.4), config)
        self.assertAlmostEqual(d, 0.4)
        self.assertGreater(float(normal @ (obstacles.level_rotation(2.0, 0.0).T @ obstacles.UP)), 0.9999)

    def test_no_floor_falls_back_to_fixed(self):
        depth = render()
        depth[240:] = 0  # 바닥이 안 보임
        result = obstacles.detect_obstacles(depth, K, obstacles.ObstacleConfig().validate())
        self.assertEqual(result["floor"]["source"], "fixed_fallback")

    def test_all_search_finds_floor_outside_height_band(self):
        # 실제 높이 0.37m, 설정 0.55m: band(±0.15m)는 0.40m 밑을 후보로 못 쓰지만 all은 높이 조건 없이 찾는다.
        depth = render(camera_height=0.37, box=(-0.2, 0.2, 2.0, 0.3))
        config = obstacles.ObstacleConfig(camera_height_m=0.55, ransac_height_tolerance_m=0.15)
        band = obstacles.detect_obstacles(depth, K, config.validate())
        self.assertEqual(band["floor"]["source"], "fixed_fallback")
        found = obstacles.detect_obstacles(depth, K, replace(config, floor_search="all").validate())
        self.assertEqual(found["floor"]["source"], "ransac")
        self.assertAlmostEqual(found["floor"]["camera_height_m"], 0.37, delta=0.01)
        self.assertEqual(len(found["clusters"]), 1)

    def test_tracking_follows_lift_and_holds(self):
        # 리프트처럼 높이가 0.30 → 0.40m로 2cm씩 바뀌는 프레임을 이어 쓰기로 따라간다.
        config = obstacles.ObstacleConfig(camera_height_m=0.35, floor_tracking=True).validate()
        prior, sources = None, []
        for i, h in enumerate(np.arange(0.30, 0.401, 0.02)):
            res = obstacles.detect_obstacles(render(camera_height=float(h)), K, config, seed=i, prior=prior, time_s=i * 0.1)
            sources.append(res["floor"]["source"])
            self.assertAlmostEqual(res["floor"]["camera_height_m"], float(h), delta=0.01)
            prior = dict(res["floor"]["plane"], time_s=i * 0.1)
        self.assertEqual(sources[0], "ransac")
        self.assertTrue(all(s == "tracked" for s in sources[1:]), sources)
        blind = render(camera_height=0.40)
        blind[240:] = 0  # 바닥이 가려짐 → 직전 평면 유지
        held = obstacles.detect_obstacles(blind, K, config, prior=prior, time_s=prior["time_s"] + 0.5)
        self.assertEqual(held["floor"]["source"], "held")
        expired = obstacles.detect_obstacles(blind, K, config, prior=prior, time_s=prior["time_s"] + 1.5)
        self.assertEqual(expired["floor"]["source"], "fixed_fallback")

    def test_estimate_mount_from_wrong_initial(self):
        # 실제: 0.37m, 위 14°, roll 3° / 설정(탐색 중심): 0.35m, 위 5°, roll 0 → 추정 후 상자만 장애물.
        depth = render(camera_height=0.37, pitch_deg=-14.0, roll_deg=3.0, box=(-0.2, 0.2, 2.0, 0.3))
        initial = obstacles.ObstacleConfig(camera_height_m=0.35, camera_pitch_deg=-5.0).validate()
        estimate = obstacles.estimate_mount(depth, K, initial)
        self.assertAlmostEqual(estimate["camera_height_m"], 0.37, delta=0.01)
        self.assertAlmostEqual(estimate["camera_pitch_deg"], -14.0, delta=0.3)
        self.assertAlmostEqual(estimate["camera_roll_deg"], 3.0, delta=0.3)
        fixed = replace(initial, **{k: estimate[k] for k in ("camera_height_m", "camera_pitch_deg", "camera_roll_deg")})
        result = obstacles.detect_obstacles(depth, K, fixed.validate())
        self.assertEqual(result["floor"]["source"], "ransac")
        self.assertEqual(len(result["clusters"]), 1)

    def test_combine_mount_requires_agreement(self):
        base = dict(camera_height_m=0.37, camera_pitch_deg=-14.0, camera_roll_deg=0.0)
        steady = [dict(base, camera_height_m=0.37 + 0.005 * i) for i in range(5)]
        self.assertAlmostEqual(obstacles.combine_mount(steady, 4, 0.03, 2.0)["camera_height_m"], 0.38, delta=0.001)
        moving = [dict(base, camera_pitch_deg=-14.0 + 4 * i) for i in range(5)]
        self.assertIsNone(obstacles.combine_mount(moving, 4, 0.03, 2.0))
        self.assertIsNone(obstacles.combine_mount(steady[:3], 4, 0.03, 2.0))

    def test_invalid_config_rejected(self):
        with self.assertRaises(ValueError):
            obstacles.ObstacleConfig(min_height_m=2.0, max_height_m=1.0).validate()
        with self.assertRaises(ValueError):
            obstacles.ObstacleConfig(floor_mode="plane").validate()


class PathBlockTests(unittest.TestCase):
    """앞 통로 막힘 판정(2026-11-13): 바닥 축 = 광학 좌표 그대로(앞 z, 왼쪽 -x, 위 -y)로 둔 단순 장면."""

    AXES = np.array([[0.0, 0.0, 1.0], [-1.0, 0.0, 0.0], [0.0, -1.0, 0.0]])   # 앞·왼쪽·위
    UP = np.array([0.0, -1.0, 0.0])

    def wall_points(self, z, x0, x1, step=0.04):
        """앞 z m에 옆 x0~x1(광학 x) 판(높이 0.1~0.5m, 카메라 높이 0.3m)."""
        return np.array([(x, y, z) for x in np.arange(x0, x1, step) for y in np.arange(-0.2, 0.2, step)])

    def measure(self, pts, labels=None):
        from amr_vision import path_block as pb
        labels = np.zeros(len(pts), np.uint8) if labels is None else labels
        return pb.measure(pts, labels, self.AXES, pb.PathBlockConfig().validate(), K, 640, 0.3, self.UP, 480)

    def test_measure(self):
        from amr_vision import path_block as pb
        empty = self.measure(np.zeros((0, 3)))
        self.assertFalse(empty["hit"])
        self.assertAlmostEqual(empty["half_view"], 0.8 * 320 / 380.0, places=3)
        # 0.6m 앞을 옆 ±0.5m로 가로막은 판: 통로 안 장애물, 빈 틈은 양쪽 끝(0.17m씩)뿐 → 막힘 후보
        full = self.measure(self.wall_points(0.6, -0.5, 0.5))
        self.assertTrue(full["hit"] and full["cand"])
        self.assertAlmostEqual(full["nearest"], 0.6, places=3)
        self.assertLess(full["gap"], 0.9)
        # 왼쪽 반만 막은 판(광학 x -0.6~-0.2): 통로(±0.45)에 걸치지만 오른쪽에 0.9m 넘는 틈이 보임 → 주의만
        half = self.measure(self.wall_points(0.6, -0.6, -0.2))
        self.assertTrue(half["hit"])
        self.assertFalse(half["cand"])
        self.assertGreaterEqual(half["gap"], 0.9)
        # 외톨이 점 몇 개는 장애물이 아님
        lonely = self.measure(np.array([[0.0, 0.0, 0.5], [0.3, 0.0, 0.7], [-0.3, 0.1, 0.4]]))
        self.assertFalse(lonely["hit"])
        # 벽 표시 점이 대부분이면 wall
        pts = self.wall_points(0.6, -0.5, 0.5)
        self.assertTrue(self.measure(pts, np.ones(len(pts), np.uint8))["wall"])
        # 사각: 카메라 높이 0.3m, 화면 아래 가장자리 광선(아래로 atan(240/380)) → 앞 0.3/0.632 ≈ 0.475m
        self.assertAlmostEqual(full["blind"], 0.3 / (240 / 380.0), places=2)
        self.assertEqual(pb.free_gap([], 0.5), 1.0)

    def test_judge(self):
        from amr_vision import path_block as pb
        judge = pb.PathBlockJudge(pb.PathBlockConfig().validate())
        m = lambda hit, cand, near=0.6, gap=None: dict(hit=hit, cand=cand, nearest=near, blind=0.45,
                                                       gap=(0.5 if cand else 1.2) if gap is None else gap)
        states = [judge.step(t, mm) for t, mm in [(0.0, m(False, False)), (1.0, m(True, False)), (1.2, m(True, True)),
                                                 (2.0, m(True, True)), (2.3, m(True, True))]]
        self.assertEqual([s["state"] for s in states], [pb.CLEAR, pb.CAUTION, pb.CAUTION, pb.CAUTION, pb.BLOCKED])
        self.assertEqual(states[-1]["block_id"], 1)                 # CLEAR → CAUTION에서 1번 구간 시작, BLOCKED도 같은 번호
        # 가까이(0.55m, 사각 0.45 + 0.15 안) 있다가 사라짐 → 3초까지 사각 유지
        judge.step(2.5, m(True, True, near=0.55))
        held = judge.step(3.0, m(False, False))
        self.assertEqual(held["state"], pb.BLOCKED)
        self.assertTrue(held["blind_hold"])
        self.assertEqual(judge.step(5.4, m(False, False))["state"], pb.BLOCKED)
        cleared = judge.step(6.1, m(False, False))
        self.assertEqual(cleared["state"], pb.CLEAR)
        self.assertFalse(cleared["blind_hold"])
        # 다음 구간은 2번. 멀리(0.75m) 있다가 사라지면 바로 풀림
        judge.step(7.0, m(True, True, near=0.75))
        self.assertEqual(judge.step(8.1, m(True, True, near=0.75))["block_id"], 2)
        self.assertEqual(judge.step(8.5, m(False, False))["state"], pb.CLEAR)
        # 장애물이 보이는 채로 빈 틈이 경계(0.9~1.0m)면 막힘 유지, 1.0m 넘게 벌어지면 CAUTION(사각 유지 없음)
        judge.step(9.0, m(True, True, near=0.5))
        self.assertEqual(judge.step(10.1, m(True, True, near=0.5))["state"], pb.BLOCKED)
        edge = judge.step(10.3, m(True, False, near=0.5, gap=0.95))
        self.assertEqual(edge["state"], pb.BLOCKED)
        self.assertFalse(edge["blind_hold"])
        opened = judge.step(10.5, m(True, False, near=0.5, gap=1.05))
        self.assertEqual(opened["state"], pb.CAUTION)
        self.assertFalse(opened["blind_hold"])

    def test_min_area_and_caution_keep(self):
        """가짜 막힘 줄이기(2026-11-18): 통로 안 면적 합이 작으면 장애물 아님, 사라져도 1초 동안 CAUTION 유지."""
        from amr_vision import path_block as pb
        cfg = pb.PathBlockConfig(min_area_m2=0.003, caution_keep_s=1.0).validate()
        pts = self.wall_points(0.6, -0.5, 0.5)
        run = lambda areas: pb.measure(pts, np.zeros(len(pts), np.uint8), self.AXES, cfg, K, 640, 0.3, self.UP, 480, areas=areas)
        small = run(np.full(len(pts), 0.002 / len(pts)))           # 칸은 많아도 다 합쳐 20cm²(깊이 오류로 생긴 점 묶음)
        self.assertFalse(small["hit"] or small["cand"])
        self.assertLess(small["area"], 0.002)                      # 통로(±0.45m) 안 칸만 더함
        big = run(np.full(len(pts), 0.0025))
        self.assertTrue(big["hit"] and big["cand"])
        self.assertTrue(run(None)["hit"])                          # 면적을 안 주면 칸 수만 봄(예전 그대로)
        with self.assertRaises(ValueError):
            pb.PathBlockConfig(min_area_m2=-1.0).validate()
        judge = pb.PathBlockJudge(cfg)
        m = lambda hit: dict(hit=hit, cand=False, nearest=0.6 if hit else float("nan"), blind=0.45, gap=1.2)
        states = [judge.step(t, m(h)) for t, h in [(0.0, True), (0.4, False), (0.8, True), (1.0, False), (1.7, False), (1.9, False)]]
        self.assertEqual([s["state"] for s in states], [pb.CAUTION] * 5 + [pb.CLEAR])
        self.assertEqual(states[-2]["block_id"], 1)                # 깜빡여도 한 구간
        self.assertEqual(judge.step(2.5, m(True))["block_id"], 2)

    def test_objects_in_corridor(self):
        from amr_vision import path_block as pb
        inside = pb.box_corners(dict(method="points", center=[0.0, 0.0, 0.6], axes=self.AXES.tolist(), size=[0.2, 0.2, 0.4]))
        aside = pb.box_corners(dict(method="points", center=[1.2, 0.0, 0.6], axes=self.AXES.tolist(), size=[0.2, 0.2, 0.4]))
        self.assertIsNone(pb.box_corners(dict(method="ray", center=None)))
        ids = pb.objects_in_corridor([("o1", inside), ("o2", aside)], self.AXES, pb.PathBlockConfig())
        self.assertEqual(ids, ["o1"])


class PreviewTests(unittest.TestCase):
    def test_entry_label_scores(self):
        """화면 글씨에 YOLO 검출 점수·등록 이름 유사도(2026-11-17)."""
        from amr_vision.preview import entry_label
        yolo = dict(kind="yolo", class_id="person", score=0.873, track_id=3, position=[0.0, 0.0, 2.0])
        self.assertEqual(entry_label(yolo), "person 0.87 ID:3 2.0m")
        named = dict(yolo, class_id="registered:our_amr", score=0.71, yolo_class="forklift", yolo_score=0.8, track_id=5)
        self.assertEqual(entry_label(named), "registered:our_amr 0.71 (forklift 0.80) ID:5 2.0m")
        reg = dict(kind="registered", class_id="registered:kiosk", score=0.66, position=[0.0, 0.0, 1.5])
        self.assertEqual(entry_label(reg), "registered:kiosk 0.66 1.5m")
        self.assertEqual(entry_label(dict(kind="obstacle", class_id="obstacle", score=1.0, position=[0.0, 0.0, 3.0])), "3.0m")

    def test_draw_segments(self):
        # 화면 3D 분할: 물체 점은 그 물체 색(YOLO 초록, 등록 분홍, 장애물 팔레트)으로 칠하고, 3D 상자 선을 그리며,
        # 상자 없는 물체는 2D 사각형으로 대신한다.
        from amr_vision import preview
        canvas = np.zeros((480, 640, 3), np.uint8)
        debug = dict(u=np.array([100, 102, 300, 302, 500, 502]), v=np.array([200, 200, 240, 240, 220, 220]))
        entries = [dict(kind="yolo", box_xyxy=[480, 150, 520, 300], position=[1.0, 0.0, 2.0], class_id="person", track_id=3),
                   dict(kind="obstacle", box_xyxy=[90, 150, 120, 260], position=[-0.6, 0.0, 2.0], class_id="obstacle"),
                   dict(kind="registered", box_xyxy=[280, 180, 330, 300], position=[0.0, 0.0, 2.0], class_id="registered:chair")]
        selections = [np.array([False, False, False, False, True, True]), np.array([0, 1]), np.array([2, 3])]
        segments = preview.segment_points(debug, selections)
        self.assertEqual(segments["owner"].tolist(), [1, 1, 2, 2, 0, 0])
        box = dict(method="points", center=[-0.6, 0.0, 2.0], axes=np.eye(3).tolist(), size=[0.3, 0.6, 0.3])
        preview.draw_segments(canvas, segments, entries, [None, box, None], K, 2, alpha=1.0)
        self.assertEqual(tuple(canvas[200, 100]), tuple(int(c) for c in preview.PALETTE[0]))   # 첫 장애물 = 팔레트 첫 색
        self.assertEqual(tuple(canvas[220, 500]), preview.YOLO)
        self.assertEqual(tuple(canvas[240, 300]), preview.REGISTERED)
        u, v = preview.box_corners_px(box, K)[0]
        self.assertGreater(canvas[max(0, v - 1):v + 2, max(0, u - 1):u + 2].sum(), 0)   # 상자 꼭짓점에 선
        self.assertEqual(tuple(canvas[290, 330]), preview.REGISTERED)                  # 상자 없는 물체는 2D 사각형


class OrientationTests(unittest.TestCase):
    """카메라 180° 뒤집힘: 내부(정방향) 처리 결과를 원본 영상·광학 좌표로 정확히 되돌리는지."""

    def test_projection_consistency(self):
        source_k = [380.0, 0.0, 330.5, 0.0, 381.0, 250.25, 0.0, 0.0, 1.0]
        internal_k = orientation.rotate_k(source_k, 640, 480, 180)
        rng = np.random.default_rng(0)
        for _ in range(20):
            p = [rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(0.5, 5)]
            u, v = source_k[0] * p[0] / p[2] + source_k[2], source_k[4] * p[1] / p[2] + source_k[5]
            q = orientation.point_to_source(p, 180)  # 원본 → 내부도 같은 변환(자기 역변환)
            ui, vi = internal_k[0] * q[0] / q[2] + internal_k[2], internal_k[4] * q[1] / q[2] + internal_k[5]
            self.assertAlmostEqual(ui, 639 - u, places=6)
            self.assertAlmostEqual(vi, 479 - v, places=6)
            self.assertEqual(orientation.point_to_source(q, 180), [float(x) for x in p])

    def test_box_and_image(self):
        image = np.zeros((480, 640), np.uint16)
        image[10:20, 30:50] = 7  # 원본 박스 [30,10,50,20]
        rotated = orientation.rotate_image(image, 180)
        ys, xs = np.nonzero(rotated)
        internal_box = [xs.min(), ys.min(), xs.max() + 1, ys.max() + 1]
        self.assertEqual(orientation.box_to_source(internal_box, 640, 480, 180), [30, 10, 50, 20])
        self.assertEqual(orientation.box_to_source([1, 2, 3, 4], 640, 480, 0), [1, 2, 3, 4])
        with self.assertRaises(ValueError):
            orientation.check(90)

    def test_obstacle_from_upside_down_camera(self):
        # 정방향 장면을 뒤집힌 카메라가 찍은 원본으로 만들고, 노드와 같은 순서로 처리한다.
        source_k = orientation.rotate_k(K, 640, 480, 180)
        source_depth = orientation.rotate_image(render(), 180)
        internal_depth = orientation.rotate_image(source_depth, 180)
        internal_k = orientation.rotate_k(source_k, 640, 480, 180)
        result = obstacles.detect_obstacles(internal_depth, internal_k, obstacles.ObstacleConfig().validate())
        self.assertEqual(result["floor"]["source"], "ransac")
        self.assertEqual(len(result["clusters"]), 1)
        cluster = result["clusters"][0]
        x1, y1, x2, y2 = orientation.box_to_source(cluster["box_xyxy"], 640, 480, 180)
        self.assertLess(y2, 240)  # 뒤집힌 원본에서는 상자가 영상 위쪽에 있다
        self.assertAlmostEqual(float(source_depth[int((y1 + y2) / 2), int((x1 + x2) / 2)]), 2.0, delta=0.01)
        p = orientation.point_to_source(cluster["nearest_xyz"], 180)
        u, v = source_k[0] * p[0] / p[2] + source_k[2], source_k[4] * p[1] / p[2] + source_k[5]
        self.assertTrue(x1 - 1 <= u <= x2 + 1 and y1 - 1 <= v <= y2 + 1, (u, v, (x1, y1, x2, y2)))
        self.assertLess(p[1], 0.0)  # 뒤집힌 카메라의 광학 y는 위를 향하므로 카메라보다 낮은 점은 음수


def yolo_item(box,name="cart", conf=0.9, track=7, z=None):
    return dict(class_name=name, confidence=conf, box_xyxy=box, track_id=track,
                depth=dict(z_m=z, status="roi_estimate" if z else "insufficient_depth"))


class DepthEstimateTests(unittest.TestCase):
    """YOLO 박스 거리(legacy_core.estimate_depth): 섞임→가까운 층, 작은 먼 박스, 카메라 최소 거리 이내."""

    def setUp(self):
        from types import SimpleNamespace
        from amr_vision import legacy_core
        self.core = legacy_core
        self.args = SimpleNamespace(min_depth=0.3, max_depth=20.0, roi_fraction=0.4)

    def test_mixed_depth_uses_near_layer(self):
        depth = np.full((480, 640), 3.0, np.float32)
        depth[100:400, 200:440:2] = 0.6  # 사람 몸(0.6m) 사이로 배경(3m)이 줄무늬로 보임
        result = self.core.estimate_depth(depth, (200, 100, 440, 400), self.args)
        self.assertEqual(result["status"], "roi_near")
        self.assertAlmostEqual(result["z_m"], 0.6, places=3)

    def test_small_far_box_measured(self):
        depth = np.zeros((480, 640), np.float32)
        depth[50:67, 300:310] = 7.4  # 10×17px 먼 사람: ROI 4×6 = 24칸 미만이어도 유효 비율로 잰다
        result = self.core.estimate_depth(depth, (300, 50, 310, 67), self.args)
        self.assertEqual(result["status"], "roi_estimate")
        self.assertAlmostEqual(result["z_m"], 7.4, places=3)

    def test_too_close_reports_min_depth(self):
        depth = np.full((480, 640), 2.0, np.float32)
        depth[40:470, 150:560] = 0.0          # 렌즈 바로 앞 물체: 깊이 없음
        depth[300:305, 300:305] = 0.25        # 최소 거리 안쪽 값 몇 개
        result = self.core.estimate_depth(depth, (150, 40, 560, 470), self.args)
        self.assertEqual(result["status"], "too_close")
        self.assertEqual(result["z_m"], 0.3)
        self.assertEqual(self.core.z_label(result), "Z<0.3m")

    def test_far_dark_object_not_too_close(self):
        depth = np.zeros((480, 640), np.float32)
        depth[60:80, 300:320] = 1.6           # 검은 옷 사람(1.6m): 얼굴 일부만 깊이
        result = self.core.estimate_depth(depth, (150, 40, 560, 470), self.args)
        self.assertEqual(result["status"], "insufficient_depth")
        self.assertIsNone(result["z_m"])
        self.assertEqual(self.core.z_label(result), "Z:N/A")


class Objects3DTests(unittest.TestCase):
    """YOLO 객체 3D(objects3d.yolo_objects_3d): 물체 점 중심·바닥 기준 상자, 점 부족하면 광선 위치."""

    def run_case(self, box_xyxy, z, status="roi_estimate", pitch=0.0):
        from amr_vision.objects3d import yolo_objects_3d
        # 앞 2m, 폭 0.4m(x -0.2~0.2), 높이 1.2m 판(사람 대신) + 뒤 4m 벽(배경)
        depth = render(camera_height=0.4, pitch_deg=pitch, box=(-0.2, 0.2, 2.0, 1.2), ceiling=3.0,
                       extra_boxes=((-3.0, 3.0, 4.0, 2.9),))
        config = obstacles.ObstacleConfig(stride=2, camera_height_m=0.4, camera_pitch_deg=pitch, max_height_m=1.8).validate()
        res = obstacles.detect_obstacles(depth, K, config, debug=True)
        up, _ = obstacles.floor_plane_optical(res["floor"], config)
        item = dict(box_xyxy=box_xyxy, depth=dict(z_m=z, status=status))
        return yolo_objects_3d(res["debug"], [item], up, config.min_height_m)[0]

    def test_object_points_center_and_size(self):
        # YOLO 박스는 판보다 넓게(배경 벽·바닥 포함) 잡혔다고 가정
        obj = self.run_case([230, 40, 410, 330], 2.0, pitch=4.0)
        self.assertEqual(obj["method"], "points")
        self.assertGreater(obj["points"], 200)
        np.testing.assert_allclose(obj["position"][0], 0.0, atol=0.03)        # 좌우 중앙(위치 = 상자 중심)
        self.assertEqual(obj["position"], obj["center"])
        self.assertAlmostEqual(obj["position"][2], 2.0, delta=0.05)            # 앞 2m(배경 4m 벽은 빠짐)
        self.assertAlmostEqual(obj["nearest"][2], 2.0, delta=0.05)
        self.assertEqual(obj["yaw_deg"], 0.0)                                  # 정면 판은 돌리지 않음
        axes = np.array(obj["axes"])
        np.testing.assert_allclose(axes @ axes.T, np.eye(3), atol=1e-9)
        self.assertAlmostEqual(np.linalg.det(axes), 1.0, places=9)            # 오른손 좌표(x 앞·y 왼쪽·z 위)
        self.assertAlmostEqual(obj["size"][1], 0.4 * 0.9, delta=0.06)          # 폭(5~95% 범위)
        low, high = obj["height_range_m"]
        self.assertLess(low, 0.15)
        self.assertGreater(high, 1.0)                                          # 높이 1.2m 판(5~95%)

    def test_ray_when_no_points_or_too_close(self):
        self.assertEqual(self.run_case([230, 100, 410, 330], 3.0)["method"], "ray")   # 3m엔 점 없음(판 2m·벽 4m)
        too_close = self.run_case([230, 100, 410, 330], 0.3, status="too_close")
        self.assertEqual((too_close["method"], too_close["size"]), ("ray", [0.0, 0.0, 0.0]))
        self.assertIsNone(self.run_case([230, 100, 410, 330], None))

    def test_obstacle_box_from_cluster_points(self):
        from amr_vision.objects3d import obstacle_objects_3d
        # YOLO 없음: 앞 2m 판(폭 0.4·높이 1.2)이 깊이 장애물 하나로 나오고, 덩어리 점으로 3D 상자를 만든다.
        depth = render(camera_height=0.4, pitch_deg=4.0, box=(-0.2, 0.2, 2.0, 1.2), ceiling=3.0)
        config = obstacles.ObstacleConfig(stride=2, camera_height_m=0.4, camera_pitch_deg=4.0, max_height_m=1.8).validate()
        res = obstacles.detect_obstacles(depth, K, config, debug=True)
        up, _ = obstacles.floor_plane_optical(res["floor"], config)
        _, obs = scene.merge([], res["clusters"], K, 0.5)
        obs = scene.merge_nested(obs, 0.8, 0.3)
        self.assertEqual([o["cluster_indices"] for o in obs], [[0]])
        obj = obstacle_objects_3d(res["debug"], obs, up)[0]
        self.assertEqual(obj["method"], "points")
        self.assertEqual(obj["nearest"], obs[0]["position"])                   # 가장 가까운 점 = detections 위치
        self.assertAlmostEqual(obj["center"][0], 0.0, delta=0.03)
        self.assertAlmostEqual(obj["size"][1], 0.4, delta=0.06)               # 폭(2~98%)
        low, high = obj["height_range_m"]
        self.assertLess(low, 0.15)
        self.assertGreater(high, 1.1)
        # 덩어리 정보가 없는 항목은 광선(size 0)
        self.assertEqual(obstacle_objects_3d(res["debug"], [dict(position=[0, 0, 1.0])], up)[0]["method"], "ray")

    def test_box_follows_slanted_object(self):
        from amr_vision.objects3d import obstacle_objects_3d
        # 위에서 보면 카메라 정면에서 30° 돌아간 길이 1.2m·두께 0.1m 판(높이 0~0.6m). 광학 좌표: x 오른쪽, y 아래, z 앞.
        rng = np.random.default_rng(0)
        n = 3000
        along, across, h = rng.uniform(-0.6, 0.6, n), rng.uniform(-0.05, 0.05, n), rng.uniform(0.0, 0.6, n)
        yaw = math.radians(30)
        fwd = 2.0 + along * math.cos(yaw) - across * math.sin(yaw)      # 앞
        left = along * math.sin(yaw) + across * math.cos(yaw)           # 왼쪽
        points = np.stack([-left, 0.4 - h, fwd], 1)                      # 카메라 높이 0.4m, 바닥 y = 0.4
        debug = dict(points=points, above=h, cluster=np.zeros(n, np.int32))
        obj = obstacle_objects_3d(debug, [dict(position=points[np.argmin(points[:, 2])].tolist(), cluster_indices=[0])],
                                  [0.0, -1.0, 0.0])[0]
        self.assertAlmostEqual(obj["yaw_deg"], 30.0, delta=2.1)
        self.assertAlmostEqual(obj["size"][0], 1.2, delta=0.06)           # 길이(2~98%)
        self.assertLess(obj["size"][1], 0.12)                             # 두께(돌리지 않으면 약 0.65m)
        np.testing.assert_allclose(obj["center"], [0.0, 0.1, 2.0], atol=0.03)

    def test_nested_merge_keeps_cluster_indices(self):
        ob = lambda box, near, rng, index: dict(kind="obstacle", class_id="obstacle", score=1.0, box_xyxy=box, track_id=None,
                                                position=[0, 0, near], position_source="obstacle_nearest", nearest_m=near,
                                                forward_range_m=rng, merged_obstacles=1, cluster_indices=[index])
        merged = scene.merge_nested([ob([100, 100, 300, 200], 3.5, [3.4, 4.1], 0), ob([150, 150, 200, 200], 3.3, [3.3, 3.6], 1)],
                                    0.8, 0.3)
        self.assertEqual(sorted(merged[0]["cluster_indices"]), [0, 1])

    def test_drop_contained_keeps_front_objects(self):
        # A2 규칙: 큰 박스 안 70%↑ 박스는 뺌. 단 감싸는 박스보다 0.5m↑ 가까우면(책상 앞 의자) 남김.
        ob = lambda box, near: dict(box_xyxy=box, nearest_m=near, position=[0, 0, near])
        desk = ob([100, 100, 400, 300], 3.0)
        piece = ob([150, 150, 250, 250], 3.2)      # 책상 조각(뒤·같은 거리) → 뺌
        chair = ob([300, 200, 380, 290], 1.5)      # 책상 앞 의자 → 남김
        side = ob([450, 100, 500, 200], 2.0)       # 겹치지 않음 → 남김
        kept = scene.drop_contained([piece, chair, desk, side], 0.7, 0.5)
        self.assertEqual([o["nearest_m"] for o in kept], [1.5, 2.0, 3.0])
        self.assertEqual(len(scene.drop_contained([piece, chair, desk, side], 0.7, None)), 2)   # 보호 없으면 의자도 빠짐
        # 넓이: 100×100 화소, 2m, 초점 500 → 0.4×0.4 = 0.16m²
        self.assertAlmostEqual(scene.front_area_m2(ob([0, 0, 100, 100], 2.0), [500, 0, 320, 0, 500, 240, 0, 0, 1]), 0.16)

    def test_nested_merge_needs_footprint_near(self):
        from amr_vision.objects3d import footprint_near
        # 사진에서는 판넬(앞 2.5m) 박스 안에 뒤 물체(3.3m) 박스가 들어가지만 위에서 보면 0.8m 떨어짐 → 합치지 않음.
        # 같은 판넬의 두 조각(0.1m 간격)은 합침.
        ob = lambda box, near, rng, index: dict(kind="obstacle", class_id="obstacle", score=1.0, box_xyxy=box, track_id=None,
                                                position=[0, 0, near], position_source="obstacle_nearest", nearest_m=near,
                                                forward_range_m=rng, merged_obstacles=1, cluster_indices=[index])
        n = 200
        line = lambda x0, z0, z1: np.column_stack([np.full(n, x0), np.full(n, 0.2), np.linspace(z0, z1, n)])
        points = np.vstack([line(-1.0, 2.5, 3.2), line(-1.0, 4.0, 4.3), line(-1.0, 3.3, 3.5)])
        debug = dict(points=points, cluster=np.repeat([0, 1, 2], n).astype(np.int32))
        near = footprint_near(debug, [0.0, -1.0, 0.0], 0.3)
        panel = ob([0, 100, 80, 300], 2.5, [2.5, 3.2], 0)
        behind = ob([10, 120, 60, 200], 4.0, [4.0, 4.3], 1)          # 앞뒤 범위는 margin(0.8) 안, 위에서 보면 0.8m 떨어짐
        piece = ob([20, 150, 70, 250], 3.3, [3.3, 3.5], 2)           # 판넬 끝(3.2m)에서 0.1m
        merged = scene.merge_nested([panel, behind, piece], 0.8, 0.8, near=near)
        groups = sorted(sorted(o["cluster_indices"]) for o in merged)
        self.assertEqual(groups, [[0, 2], [1]])
        self.assertEqual(len(scene.merge_nested([panel, behind, piece], 0.8, 0.8)), 1)   # 거리 조건 없으면 다 합침


class SceneTests(unittest.TestCase):
    def setUp(self):
        self.clusters = [
            dict(box_xyxy=[100, 100, 200, 300], nearest_xyz=[0.1, 0.2, 1.5], nearest_m=1.52, forward_range_m=[1.5, 1.9]),
            dict(box_xyxy=[400, 200, 450, 260], nearest_xyz=[0.5, 0.1, 3.0], nearest_m=3.04, forward_range_m=[3.0, 3.2])]

    def test_merge_into_overlapping_yolo(self):
        items = [yolo_item([90, 90, 210, 310]), yolo_item([500, 50, 600, 100], name="person", track=None, z=4.0)]
        yolo, rest = scene.merge(items, self.clusters, K, 0.5)
        self.assertEqual(yolo[0]["position"], [0.1, 0.2, 1.5])
        self.assertEqual(yolo[0]["position_source"], "obstacle_nearest")
        self.assertEqual(yolo[1]["position_source"], "roi_median")
        self.assertAlmostEqual(yolo[1]["position"][2], 4.0)
        self.assertEqual(len(rest), 1)
        self.assertEqual(rest[0]["class_id"], "obstacle")
        self.assertEqual(rest[0]["score"], 1.0)
        ids = scene.detection_ids(yolo + rest)
        self.assertEqual(ids, ["t7", "f1", "f2"])
        # 추적 ID와 배열 위치가 같은 숫자여도 겹치지 않는다
        same = scene.detection_ids([dict(track_id=1), dict(track_id=None)])
        self.assertEqual(same, ["t1", "f1"])
        self.assertEqual(len(set(same)), 2)

    def test_person_uses_own_points(self):
        # 사람 박스와 겹친 덩어리(사람 뒤 물체 1.5m)가 있어도 사람 자기 점의 가장 가까운 점(0.9m)을 쓴다.
        person = yolo_item([90, 90, 210, 310], name="person", z=1.0)
        cart = yolo_item([90, 90, 210, 310], name="cart", z=1.0)
        own = [0.05, 0.1, 0.9]
        yolo, rest = scene.merge([person], self.clusters, K, 0.5, own_points=[own])
        self.assertEqual((yolo[0]["position"], yolo[0]["position_source"]), (own, "person_points"))
        self.assertEqual(len(rest), 1)                                   # 겹친 덩어리는 여전히 사람에 합쳐짐(따로 안 나감)
        # 사람인데 자기 점이 없으면 덩어리 대신 ROI 거리
        yolo, _ = scene.merge([person], self.clusters, K, 0.5, own_points=[None])
        self.assertEqual(yolo[0]["position_source"], "roi_median")
        # 사람이 아니면 지금처럼 덩어리 가장 가까운 점
        yolo, _ = scene.merge([cart], self.clusters, K, 0.5, own_points=[None])
        self.assertEqual(yolo[0]["position_source"], "obstacle_nearest")
        # 자기 점 계산: 박스 안 사람 거리 띠(±0.3m) 점 중 가장 가까운 점, 띠 밖 뒤 물체는 무시
        from amr_vision.objects3d import nearest_own_point
        pts = np.array([[0.0, 0.0, 1.0], [0.0, 0.1, 0.95], [0.1, 0.0, 1.1], [0.0, 0.0, 1.05], [0.05, 0.0, 1.2], [0.0, 0.0, 2.5]])
        debug = dict(points=pts, u=np.full(6, 150), v=np.full(6, 200), above=np.full(6, 0.5))
        item = dict(box_xyxy=[100, 100, 200, 300], depth=dict(z_m=1.0))
        self.assertEqual(nearest_own_point(debug, item), [0.0, 0.1, 0.95])
        self.assertIsNone(nearest_own_point(debug, item, min_points=6))
        self.assertIsNone(nearest_own_point(debug, dict(item, depth=dict(z_m=None))))

    def test_too_close_wins_over_obstacle_behind(self):
        item = yolo_item([90, 90, 210, 310])
        item["depth"] = dict(z_m=0.3, status="too_close")
        near = dict(item, depth=dict(z_m=0.62, status="roi_near"), box_xyxy=[395, 195, 455, 265])
        yolo, _ = scene.merge([item, dict(near, box_xyxy=[500, 50, 600, 100])], self.clusters, K, 0.5)
        self.assertEqual(yolo[0]["position_source"], "too_close")
        self.assertAlmostEqual(yolo[0]["position"][2], 0.3)
        self.assertEqual(yolo[1]["position_source"], "roi_near")

    def test_small_overlap_not_merged_and_no_depth_is_nan(self):
        items = [yolo_item([190, 290, 260, 330], z=None)]
        yolo, rest = scene.merge(items, self.clusters, K, 0.5)
        self.assertEqual(len(rest), 2)
        self.assertTrue(all(math.isnan(v) for v in yolo[0]["position"]))

    def test_merge_nested_boxes(self):
        def ob_entry(box, near, rng):
            return dict(kind="obstacle", class_id="obstacle", score=1.0, box_xyxy=box, track_id=None,
                        position=[0, 0, near], position_source="obstacle_nearest", nearest_m=near,
                        forward_range_m=rng, merged_obstacles=1)
        table = ob_entry([100, 100, 300, 200], 3.5, [3.4, 4.1])
        chair = ob_entry([150, 150, 200, 200], 3.3, [3.3, 3.6])      # 안에 있고 거리 비슷 → 합침
        wall = ob_entry([0, 0, 640, 480], 0.6, [0.6, 0.9])            # 다른 박스를 다 덮지만 거리가 다름
        far_box = ob_entry([110, 110, 140, 140], 6.0, [6.0, 6.3])     # 테이블 안이지만 거리 차 큼 → 안 합침
        side = ob_entry([400, 100, 450, 200], 3.5, [3.5, 3.7])        # 겹치지 않음
        merged = scene.merge_nested([table, chair, wall, far_box, side], 0.8, 0.3)
        self.assertEqual(len(merged), 4)
        group = next(o for o in merged if o["merged_obstacles"] == 2)
        self.assertEqual(group["box_xyxy"], [100, 100, 300, 200])
        self.assertEqual(group["nearest_m"], 3.3)
        self.assertEqual(group["forward_range_m"], [3.3, 4.1])
        self.assertEqual([o["nearest_m"] for o in merged], sorted(o["nearest_m"] for o in merged))
        # 입력 목록은 바꾸지 않는다
        self.assertEqual(table["merged_obstacles"], 1)
        # 복도 벽: 앞뒤로 길게(0.5~3.5m) 뻗어 그 앞 2.5m 물체와 거리 범위가 겹쳐도, 제한을 두면 흡수하지 않는다.
        corridor_wall = ob_entry([300, 0, 640, 480], 0.5, [0.5, 3.5])
        shelf_item = ob_entry([500, 200, 540, 260], 2.5, [2.5, 2.6])
        self.assertEqual(len(scene.merge_nested([corridor_wall, shelf_item], 0.8, 0.3)), 1)
        limited = scene.merge_nested([corridor_wall, shelf_item, table, chair], 0.8, 0.3, 0.25 * 640 * 480, 1.5)
        self.assertEqual(len(limited), 3)  # 벽·선반 물체는 따로, 책상+의자는 합침

    def test_candidates_and_threshold(self):
        _, rest = scene.merge([], self.clusters, K, 0.5)
        chosen = scene.search_candidates(rest, max_crops=4, min_box_px=55)
        self.assertEqual(chosen, [0])  # 두 번째는 짧은 변 50px
        scene.apply_matches(rest, chosen, [[("blue_tugger", 0.81), ("rack", 0.4)]], threshold=0.8)
        self.assertEqual(rest[0]["class_id"], "registered:blue_tugger")
        self.assertAlmostEqual(rest[0]["score"], 0.81)
        _, rest = scene.merge([], self.clusters, K, 0.5)
        scene.apply_matches(rest, [0], [[("blue_tugger", 0.79)]], threshold=0.8)
        self.assertEqual(rest[0]["class_id"], "obstacle")


def obstacle(box, near, x=0.0):
    return dict(kind="obstacle", class_id="obstacle", score=1.0, box_xyxy=list(box), track_id=None,
                position=[x, 0.0, near], position_source="obstacle_nearest", nearest_m=near,
                forward_range_m=[near, near + 0.3], merged_obstacles=1)


class ObstacleTrackTests(unittest.TestCase):
    def test_tracks_link_new_and_expire(self):
        tracker = ObstacleTracker(iou_min=0.3, dist_max_m=0.5, max_age_s=1.0)
        a = [obstacle([100, 100, 200, 200], 2.0), obstacle([400, 100, 450, 180], 3.5, x=1.0)]
        tracker.update(a, 0.0)
        first = [o["obstacle_track_id"] for o in a]
        self.assertEqual(len(set(first)), 2)
        # 조금 움직임(IoU 큼) + 새 물체 하나: 기존 ID 유지, 새 ID 추가
        b = [obstacle([110, 105, 210, 205], 1.9), obstacle([402, 98, 452, 182], 3.45, x=1.0), obstacle([0, 300, 60, 360], 1.0, x=-1.0)]
        tracker.update(b, 0.1)
        self.assertEqual([o["obstacle_track_id"] for o in b[:2]], first)
        self.assertNotIn(b[2]["obstacle_track_id"], first)
        # 박스가 크게 바뀌어도 가장 가까운 점이 가까우면 같은 추적
        c = [obstacle([60, 60, 260, 260], 1.95)]
        ended = tracker.update(c, 0.2)
        self.assertEqual(c[0]["obstacle_track_id"], first[0])
        self.assertEqual(ended, [])
        # max_age 지나면 끝남
        ended = tracker.update([], 1.5)
        self.assertEqual(len(ended), 3)  # 처음 둘 + 새로 생긴 하나
        self.assertEqual(tracker.tracks, {})

    def test_confirm_after_consecutive_frames(self):
        tracker = ObstacleTracker(max_age_s=1.0, confirm_frames=3)
        box = lambda: [obstacle([100, 100, 200, 200], 2.0)]
        states = []
        for t in (0.0, 0.1, 0.2):
            frame = box()
            tracker.update(frame, t)
            states.append(frame[0]["obstacle_track_confirmed"])
        self.assertEqual(states, [False, False, True])
        track_id = frame[0]["obstacle_track_id"]
        # 확정된 추적은 잠깐 안 보여도(max_age 안) 같은 ID로 이어진다
        tracker.update([], 0.3)
        again = box()
        tracker.update(again, 0.4)
        self.assertEqual(again[0]["obstacle_track_id"], track_id)
        self.assertTrue(again[0]["obstacle_track_confirmed"])

    def test_tentative_dropped_when_missed(self):
        # 한 프레임 나왔다 사라지는 덩어리: 확정 전 놓치면 바로 지우고, 다시 나오면 처음부터 센다
        tracker = ObstacleTracker(max_age_s=1.0, confirm_frames=3)
        first = [obstacle([100, 100, 200, 200], 2.0)]
        tracker.update(first, 0.0)
        ended = tracker.update([], 0.1)
        self.assertEqual(ended, [first[0]["obstacle_track_id"]])
        back = [obstacle([100, 100, 200, 200], 2.0)]
        tracker.update(back, 0.2)
        self.assertFalse(back[0]["obstacle_track_confirmed"])
        self.assertNotEqual(back[0]["obstacle_track_id"], first[0]["obstacle_track_id"])

    def test_time_going_back_resets(self):
        tracker = ObstacleTracker()
        a = [obstacle([100, 100, 200, 200], 2.0)]
        tracker.update(a, 10.0)
        b = [obstacle([100, 100, 200, 200], 2.0)]
        ended = tracker.update(b, 5.0)
        self.assertEqual(ended, [a[0]["obstacle_track_id"]])
        self.assertNotEqual(b[0]["obstacle_track_id"], a[0]["obstacle_track_id"])

    @staticmethod
    def obstacle3d(box, fwd, left, half=(0.2, 0.2)):
        # 바닥 기준 자리(앞·왼쪽)를 가진 장애물(objects3d.obstacle_objects_3d 결과의 floor_center·floor_half)
        o = obstacle(box, fwd, x=-left)
        o["box3d"] = dict(method="points", floor_center=[fwd, left], floor_half=list(half))
        return o

    def test_3d_keeps_objects_apart_when_boxes_overlap_in_image(self):
        # 앞 2m 물체 A, 뒤 3.5m 물체 B가 사진에서 겹쳐 보임. 다음 프레임에 A가 안 보이고 B 박스가 A 자리와 같아도
        # 위에서 보면 1.5m 떨어져 있으니 B는 B 추적으로 이어진다(사진 IoU 방식이면 A 추적에 붙음).
        tracker = ObstacleTracker(max_age_s=1.0)
        first = [self.obstacle3d([100, 100, 200, 300], 2.0, 0.0), self.obstacle3d([120, 110, 190, 290], 3.5, 0.1)]
        tracker.update(first, 0.0)
        a_id, b_id = (o["obstacle_track_id"] for o in first)
        nxt = [self.obstacle3d([100, 100, 200, 300], 3.5, 0.1)]
        tracker.update(nxt, 0.1)
        self.assertEqual(nxt[0]["obstacle_track_id"], b_id)
        legacy = ObstacleTracker(max_age_s=1.0)
        old = [obstacle([100, 100, 200, 300], 2.0), obstacle([120, 110, 190, 290], 3.5, x=-0.1)]
        legacy.update(old, 0.0)
        new = [obstacle([100, 100, 200, 300], 3.5, x=-0.1)]
        legacy.update(new, 0.1)
        self.assertEqual(new[0]["obstacle_track_id"], old[0]["obstacle_track_id"])   # 예전 방식은 A로 잘못 이음

    def test_3d_check_only_blocks_iou_matches(self):
        # 같은 물체의 덩어리 경계가 바뀌어 3D 중심이 1m 넘게 움직여도 가장 가까운 점이 가까우면 이어진다(3D 확인은 IoU로만 붙는 경우만).
        tracker = ObstacleTracker(max_age_s=1.0)
        first = [self.obstacle3d([100, 100, 300, 300], 2.0, 0.0, half=(0.3, 0.3))]
        tracker.update(first, 0.0)
        grown = [obstacle([100, 100, 400, 300], 2.05)]                       # 가장 가까운 점은 그대로(0.05m)
        grown[0]["box3d"] = dict(method="points", floor_center=[2.05, -1.2], floor_half=[0.3, 0.3])   # 중심만 1.2m 튐
        tracker.update(grown, 0.1)
        self.assertEqual(grown[0]["obstacle_track_id"], first[0]["obstacle_track_id"])

    def test_detection_ids_with_obstacle_tracks(self):
        entries = [dict(track_id=1), dict(track_id=None, obstacle_track_id=1), dict(track_id=None)]
        self.assertEqual(scene.detection_ids(entries), ["t1", "o1", "f2"])


class HintTests(unittest.TestCase):
    """Jetson 힌트(hints.py)와 칸 번호 영상(objects3d.label_grid): 깊이 물체 IPC 일원화."""

    @staticmethod
    def scene():
        # 덩어리 0: 화면 왼쪽(u 100~200) 앞 2m 판, 덩어리 1: 오른쪽(u 400~450) 앞 3m 판
        u = np.concatenate([np.repeat(np.arange(100, 200, 2), 20), np.repeat(np.arange(400, 450, 2), 20)]).astype(float)
        v = np.concatenate([np.tile(np.arange(200, 240, 2), 50), np.tile(np.arange(200, 240, 2), 25)]).astype(float)
        z = np.where(u < 300, 2.0, 3.0)
        points = np.column_stack([(u - 320) * z / 500, (v - 240) * z / 500, z])
        cluster = np.where(u < 300, 0, 1).astype(np.int32)
        return dict(points=points, u=u, v=v, cluster=cluster, above=np.full(len(u), 0.5))

    @staticmethod
    def entries():
        a = obstacle([100, 200, 200, 240], 2.0)
        b = obstacle([400, 200, 450, 240], 3.0)
        a.update(obstacle_track_id=12, cluster_indices=[0])
        b.update(obstacle_track_id=7, cluster_indices=[1])
        return [a, b]

    def test_store_expiry_stamp_and_rotation(self):
        from amr_vision.hints import CLEAR_NAME, MERGE, NAME, SPLIT, HintStore, track_number
        self.assertEqual([track_number(x) for x in ("o12", "o7-2", "t3", "f1", None)], [12, 7, None, None, None])
        store = HintStore(name_age_s=3.0, shape_age_s=2.0, rotation=180)
        items = [dict(id="o12", action=NAME, name="our_amr", score=0.7),
                 dict(id="o7-1", action=SPLIT, parts=[[0, 0, 10, 10], [10, 0, 20, 10]]),
                 dict(id="o3", action=MERGE, merge_with="o4"), dict(id="t1", action=NAME, name="x"),
                 dict(id="o5", action=SPLIT, parts=[[0, 0, 1, 1]]), dict(id="t2", action=SPLIT, parts=[[0, 0, 1, 1], [1, 0, 2, 1]]),
                 dict(id="f3", action=NAME, name="y")]
        self.assertEqual(store.update(10.0, items), 4)                  # 기한은 힌트 stamp(10초)부터. t1 이름은 받음(11-16)
        self.assertEqual(store.invalid, 3)                              # 조각 1개, t 번호 나누기, f 번호 이름은 버림
        self.assertEqual(store.snapshot(10.5, 640, 480)["names"]["t1"], ("x", 0.0))
        snap = store.snapshot(11.0, 640, 480)
        self.assertEqual(snap["names"]["o12"], ("our_amr", 0.7))            # 이름 키 = 힌트 id(조각 단위)
        self.assertEqual(snap["splits"][7][0], [630, 470, 640, 480])    # 180° 장착: 원본 → 내부 좌표
        self.assertEqual(snap["merges"][3], 4)
        snap = store.snapshot(12.5, 640, 480)                            # 2.5초: 나누기·합치기 끝, 이름은 남음
        self.assertEqual((snap["splits"], snap["merges"], sorted(snap["names"])), ({}, {}, ["o12", "t1"]))
        store.update(12.6, [dict(id="o12", action=CLEAR_NAME)])
        self.assertEqual(store.snapshot(12.7, 640, 480)["names"]["o12"], (None, 0.0))
        # 조각마다 이름이 따로: o12-1 = our_amr, o12-2 = 이름 지움
        store.update(13.0, [dict(id="o12-1", action=NAME, name="our_amr", score=0.8), dict(id="o12-2", action=CLEAR_NAME)])
        names = store.snapshot(13.1, 640, 480)["names"]
        self.assertEqual((names["o12-1"], names["o12-2"]), (("our_amr", 0.8), (None, 0.0)))

    def test_apply_split_merge_name(self):
        from amr_vision.hints import apply_hints
        debug = self.scene()
        # 이름 + 나누기(왼쪽 판을 둘로)
        # 이름은 조각 단위: o12-1만 our_amr, o12-2는 부모(o12) 이름을 물려받지 않음
        hints = dict(names={"o12-1": ("our_amr", 0.71), "o12": ("kiosk", 0.6), "o7": (None, 0.2)},
                     splits={12: [[100, 200, 150, 240], [150, 200, 200, 240]]}, merges={})
        out, changed = apply_hints(self.entries(), debug, hints, stride=2)
        ids = scene.detection_ids(out)
        self.assertEqual(sorted(ids), ["o12-1", "o12-2", "o7"])                   # 가까운 순 정렬
        self.assertEqual({i: o["class_id"] for i, o in zip(ids, out)},
                         {"o12-1": "registered:our_amr", "o12-2": "obstacle", "o7": "obstacle"})
        # 나누지 않은 추적은 o12 이름
        whole, _ = apply_hints(self.entries(), debug, dict(names={"o12": ("kiosk", 0.6)}, splits={}, merges={}), stride=2)
        self.assertEqual(next(o for o in whole if o["obstacle_track_id"] == 12)["class_id"], "registered:kiosk")
        self.assertEqual(len(changed), 2)
        self.assertEqual(next(o for o in out if o.get("sub_id") == 1)["box_xyxy"], [100.0, 200.0, 150.0, 240.0])
        # 합치기
        out, changed = apply_hints(self.entries(), debug, dict(names={}, splits={}, merges={7: 12}), stride=2)
        self.assertEqual(scene.detection_ids(out), ["o7"])
        self.assertEqual(out[0]["box_xyxy"], [100.0, 200.0, 450.0, 240.0])
        self.assertAlmostEqual(out[0]["nearest_m"], np.linalg.norm(debug["points"][debug["u"] < 300], axis=1).min())
        # 3D 상자도 조각 점으로 만든다
        from amr_vision.objects3d import obstacle_objects_3d
        piece = next(o for o in apply_hints(self.entries(), debug, hints, stride=2)[0] if o.get("sub_id") == 1)
        box = obstacle_objects_3d(debug, [piece], [0.0, -1.0, 0.0])[0]
        self.assertEqual(box["points"], int(((debug["u"] >= 100) & (debug["u"] < 150)).sum()))

    @staticmethod
    def yolo(box, name="forklift", track=5, z=2.0, score=0.8):
        return dict(kind="yolo", class_id=name, score=score, box_xyxy=list(box), track_id=track,
                    position=[0.0, 0.0, z], position_source="obstacle_nearest", merged_clusters=0)

    def test_yolo_names(self):
        """YOLO 추적(t<n>)도 등록 이름을 받는다(사람 제외). 원래 종류는 yolo_class로 남고 kind는 yolo 그대로."""
        from amr_vision.hints import apply_yolo_names
        items = [self.yolo([0, 0, 100, 100]), self.yolo([200, 0, 300, 100], name="person", track=6),
                 self.yolo([400, 0, 500, 100], track=8), self.yolo([0, 200, 50, 250], track=None)]
        names = {"t5": ("our_amr", 0.7), "t6": ("someone", 0.9), "t8": (None, 0.0)}
        self.assertEqual(apply_yolo_names(items, names), 1)
        a, person, cleared, untracked = items
        self.assertEqual((a["kind"], a["class_id"], a["score"], a["yolo_class"], a["yolo_score"]),
                         ("yolo", "registered:our_amr", 0.7, "forklift", 0.8))
        self.assertEqual(person["class_id"], "person")                   # 사람은 이름 안 받음
        self.assertEqual((cleared["class_id"], cleared.get("hint_name")), ("forklift", True))   # 지움: YOLO 종류 그대로
        self.assertEqual(untracked["class_id"], "forklift")
        self.assertEqual(scene.detection_ids(items), ["t5", "t6", "t8", "f3"])   # id는 그대로

    def test_name_carry(self):
        """이름 넘겨주기: 이름 붙은 물체(YOLO·장애물)가 사라지고 1초 안에 같은 자리에 이름 없는 YOLO가 나오면 이름을 이어 붙인다.
        받는 쪽은 YOLO만(깊이 장애물은 받지 않음, 11-16 시험)."""
        from amr_vision.hints import NameCarry
        carry = NameCarry(gap_s=1.0, carry_s=3.0)
        named = self.yolo([100, 100, 200, 300])
        named.update(class_id="registered:our_amr", score=0.7, yolo_class="forklift", yolo_score=0.8)
        self.assertEqual(carry.step([named], 10.0, {"t5"}), 0)          # Jetson 이름(t5) 기억
        # YOLO가 놓침 → 같은 자리 깊이 장애물 o12는 이름을 받지 않음
        o12 = obstacle([110, 150, 190, 300], 2.1); o12["obstacle_track_id"] = 12
        self.assertEqual(carry.step([o12], 10.4, set()), 0)
        self.assertEqual(o12["class_id"], "obstacle")
        # YOLO가 새 추적 번호(t9)로 다시 잡음 → 이름을 받음, 원래 종류는 남음, 다른 자리 YOLO는 안 받음
        t9 = self.yolo([105, 100, 205, 300], track=9)
        far = self.yolo([400, 100, 500, 300], track=10)
        self.assertEqual(carry.step([t9, far], 10.8, set()), 1)
        self.assertEqual((t9["class_id"], t9["yolo_class"], t9["kind"], t9.get("name_carried")), ("registered:our_amr", "forklift", "yolo", True))
        self.assertEqual(far["class_id"], "forklift")
        # 다음 장에도 이어서 씀(Jetson이 t9에 판단을 보내기 전까지), 넘긴 시각(10.8초)부터 3초까지만
        t9b = self.yolo([108, 100, 208, 300], track=9)
        carry.step([t9b], 13.0, set())
        self.assertEqual(t9b["class_id"], "registered:our_amr")
        t9c = self.yolo([108, 100, 208, 300], track=9)
        carry.step([t9c], 13.9, set())
        self.assertEqual(t9c["class_id"], "forklift")
        # 넘겨받은 이름(t9)은 다른 번호로 다시 넘기지 않음
        carry2 = NameCarry()
        src = self.yolo([100, 100, 200, 300], track=1); src.update(class_id="registered:kiosk", score=0.6, yolo_class="cart", yolo_score=0.5)
        carry2.step([src], 0.0, {"t1"})
        t2 = self.yolo([100, 100, 200, 300], track=2)
        carry2.step([t2], 0.3, set())
        self.assertEqual(t2["class_id"], "registered:kiosk")
        t3 = self.yolo([100, 100, 200, 300], track=3)
        t2b = self.yolo([100, 100, 200, 300], track=2)
        carry2.step([t2b], 0.9, set())                                   # t2는 계속 넘겨받은 이름
        carry2.step([t3], 1.2, set())                                    # 원래 t1은 1초 넘음, t2(넘겨받음)가 사라져도 t3는 안 받음
        self.assertEqual(t3["class_id"], "forklift")
        # 장애물 이름 → YOLO로 넘김, Jetson 힌트(이름·지움)가 있는 번호는 받지 않음
        carry5 = NameCarry()
        so = obstacle([100, 100, 200, 300], 2.0); so.update(obstacle_track_id=3, kind="registered", class_id="registered:kiosk", score=0.6)
        carry5.step([so], 0.0, {"o3"})
        hinted = self.yolo([105, 100, 205, 300], track=12)
        carry5.step([hinted], 0.3, {"t12"})
        self.assertEqual(hinted["class_id"], "forklift")
        ty = self.yolo([105, 100, 205, 300], track=11)
        carry5.step([ty], 0.4, set())
        self.assertEqual((ty["class_id"], ty["yolo_class"]), ("registered:kiosk", "forklift"))

    def test_name_carry_not_when_source_visible_or_late(self):
        from amr_vision.hints import NameCarry
        def source():
            c = NameCarry(gap_s=1.0, carry_s=3.0)
            src = obstacle([100, 100, 200, 300], 2.0); src.update(obstacle_track_id=1, kind="registered", class_id="registered:kiosk", score=0.6)
            c.step([src], 0.0, {"o1"})
            return c, src
        # 원래 물체가 아직 보이면 같은 자리의 YOLO에 넘기지 않음(같은 물체를 YOLO와 장애물이 둘 다 잡은 경우)
        carry, src = source(); y = self.yolo([100, 100, 200, 300], track=3)
        carry.step([dict(src), y], 0.3, {"o1"})
        self.assertEqual(y["class_id"], "forklift")
        # 사라지고 1초 넘게 지나면 넘기지 않음
        carry, _ = source(); late = self.yolo([100, 100, 200, 300], track=4)
        carry.step([late], 1.5, set())
        self.assertEqual(late["class_id"], "forklift")
        # 같은 화소 자리여도 거리가 0.5m 넘게 다르면 넘기지 않음(앞뒤 다른 물체)
        carry, _ = source(); behind = self.yolo([100, 100, 200, 300], track=5, z=3.0)
        carry.step([behind], 0.4, set())
        self.assertEqual(behind["class_id"], "forklift")
        # 큰 덩어리 안의 작은 물체(넓이 비 25% 미만)에는 넘기지 않음(겹침은 100%여도)
        carry4 = NameCarry()
        big = obstacle([100, 100, 340, 210], 2.0); big.update(obstacle_track_id=1, kind="registered", class_id="registered:curtain", score=0.6)
        carry4.step([big], 0.0, {"o1"})
        small = self.yolo([240, 160, 340, 210], track=6)                 # 100×50 / 240×110 ≈ 19%
        carry4.step([small], 0.3, set())
        self.assertEqual(small["class_id"], "forklift")
        # 사람에게는 넘기지 않음
        carry, _ = source(); p = self.yolo([100, 100, 200, 300], name="person", track=2)
        carry.step([p], 0.4, set())
        self.assertEqual(p["class_id"], "person")

    def test_named_yolo_message(self):
        """발행: 등록 이름 붙은 YOLO는 results[0] registered:<이름>, results[1] 원래 YOLO 종류."""
        try:
            from amr_vision.node import VisionNode
            from std_msgs.msg import Header
        except ImportError as exc:                                       # ROS 메시지가 없는 환경
            self.skipTest(f"ROS 없음: {exc}")
        a = self.yolo([0, 0, 100, 100]); a.update(class_id="registered:our_amr", score=0.7, yolo_class="forklift", yolo_score=0.8)
        b = self.yolo([200, 0, 300, 100], track=6)
        msg = VisionNode.detections_message(Header(), [a, b], 640, 480, 0)
        r = [[(x.hypothesis.class_id, round(x.hypothesis.score, 2)) for x in d.results] for d in msg.detections]
        self.assertEqual(r, [[("registered:our_amr", 0.7), ("forklift", 0.8)], [("forklift", 0.8)]])
        self.assertEqual([d.id for d in msg.detections], ["t5", "t6"])
        box = dict(method="points", center=[0.0, 0.0, 2.0], axes=[[1, 0, 0], [0, 1, 0], [0, 0, 1]], size=[0.5, 0.5, 0.5])
        m3 = VisionNode.objects3d_message(Header(), [a], ["t5"], [box], 0)
        self.assertEqual([x.hypothesis.class_id for x in m3.detections[0].results], ["registered:our_amr", "forklift"])

    def test_label_grid_nearer_wins(self):
        from amr_vision.objects3d import label_grid
        debug = self.scene()
        far_all = np.ones(len(debug["u"]), bool)                         # 먼 물체(5m)가 모든 점을 차지한다고 해도
        near_left = debug["u"] < 300                                     # 가까운 물체(2m)가 겹친 칸을 가져감
        grid = label_grid(debug, [far_all, near_left, None], [5.0, 2.0, None], 640, 480)
        self.assertEqual(grid.shape, (120, 160))
        self.assertEqual(int(grid[50, 30]), 2)                           # u 120 → 칸 30, v 200 → 칸 50
        self.assertEqual(int(grid[50, 105]), 1)                          # 오른쪽 판 칸은 먼 물체
        self.assertEqual(int(grid[0, 0]), 0)


class RegistryLabelTests(unittest.TestCase):
    def test_remember_expire_and_switch(self):
        labels = RegistryLabels(switch_confirm=2)
        obs = [obstacle([0, 0, 100, 100], 2.0)]
        obs[0]["obstacle_track_id"] = 7
        labels.update(7, [("chair", 0.8), ("kiosk", 0.3)], threshold=0.5, checked_s=10.0)
        ages = labels.attach(obs, now_s=11.0, max_age_s=3.0)
        self.assertEqual(obs[0]["class_id"], "registered:chair")
        self.assertAlmostEqual(obs[0]["score"], 0.8)
        self.assertEqual(obs[0]["search_top"][0], dict(name="chair", score=0.8))
        self.assertAlmostEqual(ages[0], 1000.0)
        # 오래되면 이름을 쓰지 않음(obstacle 그대로)
        stale = [obstacle([0, 0, 100, 100], 2.0)]
        stale[0]["obstacle_track_id"] = 7
        self.assertEqual(labels.attach(stale, now_s=13.5, max_age_s=3.0), [])
        self.assertEqual(stale[0]["class_id"], "obstacle")
        # 다른 이름 한 번은 무시, 두 번 연속이면 바뀜(switch_confirm=2)
        labels.update(7, [("kiosk", 0.7)], 0.5, 12.0)
        self.assertEqual(labels.labels[7]["name"], "chair")
        labels.update(7, [("kiosk", 0.72)], 0.5, 12.5)
        self.assertEqual(labels.labels[7]["name"], "kiosk")
        # 기준값 미만이면 이름 없음(None)도 같은 규칙
        labels.update(7, [("kiosk", 0.2)], 0.5, 13.0)
        labels.update(7, [("kiosk", 0.2)], 0.5, 13.5)
        self.assertIsNone(labels.labels[7]["name"])
        labels.drop([7])
        self.assertEqual(labels.labels, {})

    def test_candidate_order(self):
        labels = RegistryLabels()
        obs = [obstacle([0, 0, 100, 100], 3.0), obstacle([200, 0, 300, 100], 1.0), obstacle([400, 0, 500, 100], 2.0),
               obstacle([0, 200, 100, 300], 1.5), obstacle([300, 300, 310, 310], 0.5)]  # 마지막은 너무 작음
        for i, o in enumerate(obs):
            o["obstacle_track_id"] = i + 1
        labels.update(3, [("a", 0.9)], 0.5, checked_s=8.0)   # 재확인 시각 지남(가장 오래됨)
        labels.update(4, [("a", 0.9)], 0.5, checked_s=9.0)   # 재확인 시각 지남
        labels.update(1, [("a", 0.9)], 0.5, checked_s=11.5)  # 아직 재확인 전
        chosen, waiting = labels.candidates(obs, now_s=12.0, recheck_s=2.0, max_crops=3, min_box_px=24)
        # 새 추적(2) → 오래된 재확인(3, 4) 순, 작은 박스(5) 제외, 최근 비교(1) 제외
        self.assertEqual(chosen, [1, 2, 3])
        self.assertEqual(waiting, 3)


class ColorEmbedder:
    """색 평균을 벡터로 쓰는 시험용 임베더(검색·색인 규칙 검사용, 실제 모델 아님)."""
    dimension = 3
    identity = dict(name="color-mean", version="test", sha256="0" * 64, dimension=3, preprocess={})
    label = "color-mean@test"

    def embed(self, crops):
        vectors = np.array([c.reshape(-1, 3).mean(0) + 1.0 for c in crops], np.float32)
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True), 0.0


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "registry"
        self.photos = self.tmp / "photos"
        self.photos.mkdir()
        for name, color in (("red", (0, 0, 250)), ("blue", (250, 0, 0))):
            for i in range(2):
                image = np.zeros((120, 160, 3), np.uint8)
                image[20:100, 30:130] = color
                cv2.imwrite(str(self.photos / f"{name}_{i}.png"), image)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def add(self, name, files, box=(30, 20, 130, 100)):
        return registry.add_object(self.root, name, "obstacle", f"a {name} plastic box on the floor",
                                   [(self.photos / f, list(box)) for f in files])

    def test_register_index_search_and_info(self):
        self.add("red_box", ["red_0.png", "red_1.png"])
        self.add("blue_box", ["blue_0.png", "blue_1.png"])
        meta = json.loads((self.root / "objects/red_box/meta.json").read_text(encoding="utf-8"))
        self.assertEqual([i["file"] for i in meta["images"]], ["001.jpg", "002.jpg"])
        index = registry.build_index(self.root, ColorEmbedder(), 0.1)
        self.assertEqual(len(index["rows"]), 4)
        gallery = registry.load_gallery(self.root, ColorEmbedder.identity, 0.1)
        query = np.zeros((50, 50, 3), np.uint8)
        query[:] = (240, 5, 5)
        top = gallery.search(ColorEmbedder().embed([query])[0], top_k=2)[0]
        self.assertEqual(top[0][0], "blue_box")
        self.assertGreater(top[0][1], top[1][1])
        info = gallery.info("color-mean@test")
        self.assertEqual(info["schema_version"], 1)
        self.assertEqual([o["name"] for o in info["objects"]], ["blue_box", "red_box"])
        self.assertEqual(info["objects"][0]["images"], 2)
        json.dumps(info, allow_nan=False)

    def test_stale_index_model_and_padding_rejected(self):
        self.add("red_box", ["red_0.png"])
        registry.build_index(self.root, ColorEmbedder(), 0.1)
        self.add("blue_box", ["blue_0.png"])
        with self.assertRaisesRegex(ValueError, "reindex"):
            registry.load_gallery(self.root, ColorEmbedder.identity, 0.1)
        registry.build_index(self.root, ColorEmbedder(), 0.1)
        with self.assertRaisesRegex(ValueError, "모델"):
            registry.load_gallery(self.root, dict(ColorEmbedder.identity, sha256="1" * 64), 0.1)
        with self.assertRaisesRegex(ValueError, "crop"):
            registry.load_gallery(self.root, ColorEmbedder.identity, 0.2)

    def test_copy_folder_is_portable_and_empty_gallery(self):
        self.add("red_box", ["red_0.png"])
        registry.build_index(self.root, ColorEmbedder(), 0.1)
        moved = self.tmp / "other_ipc" / "registry"
        shutil.copytree(self.root, moved)
        self.assertEqual(registry.load_gallery(moved, ColorEmbedder.identity, 0.1).names, ["red_box"])
        registry.remove_object(moved, "red_box")
        empty = registry.load_gallery(moved, ColorEmbedder.identity, 0.1)
        self.assertEqual(empty.names, [])
        self.assertEqual(empty.info("x")["objects"], [])

    def test_leftover_staging_folder_ignored(self):
        # 등록 도중 중단돼 임시 폴더가 남아도 갤러리를 계속 읽을 수 있어야 한다.
        self.add("red_box", ["red_0.png"])
        registry.build_index(self.root, ColorEmbedder(), 0.1)
        staging = self.root / "objects" / ".blue_box.staging"
        (staging / "images").mkdir(parents=True)
        (staging / "meta.json").write_text(json.dumps(dict(schema_version=1, name="blue_box")), encoding="utf-8")
        self.assertEqual([m["name"] for m in registry.load_objects(self.root)], ["red_box"])
        self.assertEqual(registry.load_gallery(self.root, ColorEmbedder.identity, 0.1).names, ["red_box"])
        # 같은 이름으로 다시 등록하면 남은 임시 폴더를 지우고 정상 등록된다.
        self.add("blue_box", ["blue_0.png"])
        self.assertFalse(staging.exists())

    def test_validation(self):
        with self.assertRaises(ValueError):
            self.add("Red Box", ["red_0.png"])
        with self.assertRaises(ValueError):
            registry.add_object(self.root, "red", "vehicle", "a red box", [(self.photos / "red_0.png", None)])
        with self.assertRaises(ValueError):
            registry.add_object(self.root, "red", "obstacle", "빨간 상자", [(self.photos / "red_0.png", None)])
        with self.assertRaises(ValueError):
            self.add("red", ["red_0.png"], box=(0, 0, 500, 100))
        self.add("red", ["red_0.png"])
        with self.assertRaises(FileExistsError):
            self.add("red", ["red_1.png"])
        self.add_replace = registry.add_object(self.root, "red", "obstacle", "a red box",
                                               [(self.photos / "red_1.png", None)], replace=True)
        self.assertEqual(len(self.add_replace["images"]), 1)

    def test_crop_padding_clipped(self):
        image = np.zeros((100, 100, 3), np.uint8)
        self.assertEqual(crop_box(image, [10, 10, 50, 30], 0.1).shape, (24, 48, 3))
        self.assertEqual(crop_box(image, [0, 0, 100, 100], 0.5).shape, (100, 100, 3))
        self.assertEqual(crop_box(image, None, 0.1).shape, (100, 100, 3))


@unittest.skipUnless((MOBILECLIP / "image_encoder.onnx").exists(), "MobileCLIP2-S0 ONNX 없음")
class MobileClipOpenVinoTests(unittest.TestCase):
    """OpenVINO 경로가 VLM 프로젝트 내보내기 검증 임베딩과 같은지(전처리 제외)."""

    def test_matches_export_validation_embeddings(self):
        from amr_vision.embedding import Embedder
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            shutil.copy(MOBILECLIP / "image_encoder.onnx", folder / "image_encoder.onnx")
            (folder / "embedding.json").write_text(json.dumps(dict(
                schema_version=1, name="MobileCLIP2-S0", version="test-onnx", model_file="image_encoder.onnx",
                input_size=256, resize="shortest_side_center_crop", interpolation="area", color_order="RGB",
                scale=255.0, mean=[0, 0, 0], std=[1, 1, 1])), encoding="utf-8")
            embedder = Embedder(folder, "intel:cpu", 2)
            inputs = np.load(MOBILECLIP / "validation_inputs.npy")
            expected = np.load(MOBILECLIP / "validation_embeddings.npy")
            for i in range(len(inputs)):
                vector = embedder.embed_tensor(inputs[i:i + 1].astype(np.float32))
                reference = expected[i] / np.linalg.norm(expected[i])
                self.assertGreater(float(vector @ reference), 0.999, i)
            self.assertEqual(embedder.dimension, 512)
            crop = np.zeros((90, 300, 3), np.uint8)
            self.assertEqual(embedder.preprocess(crop).shape, (1, 3, 256, 256))


VLM_LAUNCH = Path(r"C:\Users\RND-001\prj\vlm\launch\vlm.launch.py")
if not VLM_LAUNCH.exists():
    VLM_LAUNCH = Path("/mnt/c/Users/RND-001/prj/vlm/launch/vlm.launch.py")


@unittest.skipUnless(VLM_LAUNCH.exists(), "VLM 프로젝트 없음")
class CameraConfigTests(unittest.TestCase):
    """VLM이 없는 PC용 카메라 설정 복사본이 VLM 원본 CAMERA_ARGS와 같은지."""

    def test_fallback_matches_vlm(self):
        from amr_vision.camera_config import FALLBACK, read_camera_args
        self.assertEqual(FALLBACK, read_camera_args(VLM_LAUNCH))

    def test_rotation_option(self):
        from amr_vision import camera_config
        for rotation in ("0", "180"):
            args, _ = camera_config.camera_args(rotation)
            self.assertEqual((args["color_rotation"], args["depth_rotation"]), (rotation, rotation))
            self.assertEqual(args["color_format"], "RGB")  # MJPG면 드라이버가 회전을 무시
        with self.assertRaises(ValueError):
            camera_config.camera_args("90")


if __name__ == "__main__":
    unittest.main()
