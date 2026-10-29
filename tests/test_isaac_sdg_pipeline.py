"""Isaac Sim 없이 Replicator→YOLO 변환과 감사 핵심을 검증한다."""

from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from scripts.apply_isaac_camera_degradation import degrade_image, process_directory
from scripts.audit_isaac_sdg import (
    audit,
    evenly_spaced_samples,
    is_blank_render,
    is_implausible_top_crop,
    read_boxes,
)
from scripts.convert_isaac_replicator_to_yolo import (
    convert,
    convert_frame,
    maximum_pairwise_intersection_over_smaller,
    has_implausible_top_crop,
    split_by_frame_group,
)
from scripts.generate_isaac_sdg import (
    build_asset_trajectory,
    build_camera_trajectory,
    build_negative_sequence,
    build_visibility_sequence,
    camera_intrinsics,
    enforce_visibility_targets,
    expand_asset_instances,
    fill_noncolliding_visibility,
    frames_for_shard,
    load_config,
    move_invisible_instances_out_of_scene,
    pack_visible_positions_camera_relative,
    resolve_asset_url,
    sample_zone_points,
    select_asset_shard,
    select_smoke_test_assets,
    suppress_colliding_instances,
    suppress_projected_overlaps,
    validate_static_structures,
    visibility_choices,
)


class IsaacSdgPipelineTest(unittest.TestCase):
    def test_hard_v2_extends_base_without_losing_assets(self) -> None:
        root = Path(__file__).resolve().parents[1]
        config = load_config(root / "configs/isaac_sdg_hard_v2.yaml")
        self.assertEqual(config["name"], "isaac_sdg_hard_v2")
        self.assertEqual(config["output"]["image_format"], "png")
        self.assertGreaterEqual(len(config["assets"]), 20)
        self.assertIn("hard_occlusion", config["scenarios"])
        self.assertEqual(
            config["scenarios"]["hard_lowlight"]["lighting"]["dome_intensity"],
            180.0,
        )

    def test_ultra_complex_appends_real_structures_and_expands_instances(self) -> None:
        root = Path(__file__).resolve().parents[1]
        config = load_config(root / "configs/isaac_sdg_ultra_complex.yaml")
        self.assertGreater(len(config["site"]["structures"]), 25)
        scenario = config["scenarios"]["ultra_cross_traffic"]
        assets = expand_asset_instances(
            [
                {"name": "amr", "class": "AMR"},
                {"name": "person", "class": "person"},
            ],
            {"class_instance_pool_size": {"AMR": 2, "person": 4}},
        )
        self.assertEqual(sum(asset["class"] == "AMR" for asset in assets), 2)
        self.assertEqual(sum(asset["class"] == "person" for asset in assets), 4)
        self.assertEqual(scenario["minimum_targets_per_frame"], 11)

    def test_visibility_density_and_collision_safe_refill(self) -> None:
        assets = [
            {"name": f"person_{index}", "class": "person"} for index in range(4)
        ] + [{"name": f"cart_{index}", "class": "cart"} for index in range(4)]
        visibility = [[False] for _ in assets]
        feasibility = [[True] for _ in assets]
        scenario = {
            "minimum_targets_per_frame": 6,
            "maximum_targets_per_frame": 7,
            "minimum_class_targets_per_frame": {"person": 2, "cart": 2},
            "maximum_class_targets_per_frame": {"person": 4, "cart": 4},
            "class_collision_radius_m": {"person": 0.2, "cart": 0.3},
            "inter_object_clearance_m": 0.0,
        }
        dense = enforce_visibility_targets(
            assets, visibility, feasibility, [True], scenario, 12
        )
        self.assertGreaterEqual(sum(values[0] for values in dense), 6)
        positions = [[(float(index) * 2.0, 0.0, 0.0)] for index in range(8)]
        sparse = [[index < 3] for index in range(8)]
        refilled, added = fill_noncolliding_visibility(
            assets, positions, sparse, feasibility, scenario, 13
        )
        self.assertEqual(sum(values[0] for values in refilled), 6)
        self.assertEqual(added, 3)

    def test_camera_relative_packing_spreads_dense_targets_without_collision(self) -> None:
        assets = [
            {"name": f"cart_{index}", "class": "cart", "_runtime_distance_band_m": (3.0, 9.0)}
            for index in range(6)
        ]
        positions = [[(4.0, 0.0, 0.0)] for _ in assets]
        packed, count = pack_visible_positions_camera_relative(
            {"site": {"width_m": 30.0, "depth_m": 14.0}},
            assets,
            positions,
            [[True] for _ in assets],
            [(0.0, 0.0, 0.3)],
            [(2.0, 0.0, 0.3)],
            {
                "camera_relative_packing": True,
                "packing_depths_m": [4.0, 6.0, 8.0],
                "packing_bearings_degrees": [-30, -15, 0, 15, 30],
                "class_collision_radius_m": {"cart": 0.4},
                "inter_object_clearance_m": 0.05,
            },
            21,
        )
        self.assertEqual(count, 6)
        points = [values[0] for values in packed]
        for left in range(len(points)):
            for right in range(left + 1, len(points)):
                self.assertGreaterEqual(
                    math.hypot(
                        points[left][0] - points[right][0],
                        points[left][1] - points[right][1],
                    ),
                    0.85,
                )

    def test_camera_degradation_is_deterministic_and_keeps_geometry(self) -> None:
        image = np.full((80, 128, 3), 127, dtype=np.uint8)
        import random

        first, first_params = degrade_image(image, "sensor", random.Random(9))
        second, second_params = degrade_image(image, "sensor", random.Random(9))
        self.assertEqual(first.shape, image.shape)
        self.assertTrue(np.array_equal(first, second))
        self.assertEqual(first_params, second_params)
        self.assertFalse(np.array_equal(first, image))

    def test_camera_degradation_refuses_duplicate_application(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image = np.full((40, 64, 3), 160, dtype=np.uint8)
            self.assertTrue(cv2.imwrite(str(root / "rgb_0000.png"), image))
            result = process_directory(root, "lowlight", 7)
            self.assertEqual(result["image_count"], 1)
            self.assertFalse(result["geometry_changed"])
            with self.assertRaises(FileExistsError):
                process_directory(root, "lowlight", 7)

    def test_evenly_spaced_samples_cover_full_range(self) -> None:
        self.assertEqual(evenly_spaced_samples(list(range(10)), 4), [0, 3, 6, 9])
        self.assertEqual(evenly_spaced_samples([1, 2], 4), [1, 2])
        self.assertEqual(evenly_spaced_samples([1, 2], 0), [])

    def test_converter_detects_implausible_top_crop(self) -> None:
        self.assertTrue(
            has_implausible_top_crop(
                ["0 0.68554688 0.17000000 0.62734375 0.34000000"]
            )
        )
        self.assertFalse(
            has_implausible_top_crop(
                ["0 0.50000000 0.30000000 0.40000000 0.40000000"]
            )
        )

    def test_implausible_top_crop_detection(self) -> None:
        self.assertTrue(is_implausible_top_crop((1, 0.5, 0.10, 0.8, 0.20)))
        self.assertFalse(is_implausible_top_crop((1, 0.5, 0.30, 0.2, 0.20)))
        self.assertFalse(is_implausible_top_crop((2, 0.67, 0.283, 0.442, 0.566)))

    def test_profile_frames_are_distributed_across_asset_shards(self) -> None:
        self.assertEqual([frames_for_shard(20, 4, index) for index in range(4)], [5] * 4)
        self.assertEqual(
            [frames_for_shard(22, 4, index) for index in range(4)], [6, 6, 5, 5]
        )

    def test_gemini_335l_nominal_intrinsics(self) -> None:
        intrinsics = camera_intrinsics(1280, 800, 94.0, 68.0)
        self.assertAlmostEqual(intrinsics["fx"], 596.81, places=1)
        self.assertAlmostEqual(intrinsics["fy"], 593.02, places=1)
        self.assertEqual(intrinsics["cx"], 640)
        self.assertEqual(intrinsics["cy"], 400)

    def test_asset_url_resolution_keeps_external_catalog(self) -> None:
        root = "https://example.test/Assets/Isaac/6.1"
        self.assertEqual(
            resolve_asset_url(root, "/Isaac/Robots/robot.usd"),
            "https://example.test/Assets/Isaac/6.1/Isaac/Robots/robot.usd",
        )
        external = "https://assets.example.test/cart.usd"
        self.assertEqual(resolve_asset_url(root, external), external)

    def test_static_structures_require_real_usd_and_valid_transform(self) -> None:
        config = {
            "scenarios": {"complex": {"structures": ["complex"]}},
            "site": {
                "structures": [
                    {
                        "name": "conveyor",
                        "group": "complex",
                        "kind": "usd_array",
                        "usd": "/Isaac/SimReady/conveyor.usd",
                        "count": 1,
                        "origin": [0, 0, 0],
                        "spacing": [0, 0, 0],
                    }
                ]
            },
        }
        validate_static_structures(config)
        config["site"]["structures"][0]["usd"] = "PLACEHOLDER_CONVEYOR"
        with self.assertRaisesRegex(Exception, "실제 USD 경로"):
            validate_static_structures(config)

    def test_smoke_selection_keeps_both_amrs_and_one_other_class(self) -> None:
        assets = [
            {"name": "amr_a", "class": "AMR"},
            {"name": "amr_b", "class": "AMR"},
            {"name": "cart_a", "class": "cart"},
            {"name": "cart_b", "class": "cart"},
            {"name": "person_a", "class": "person"},
        ]
        selected = select_smoke_test_assets(assets)
        self.assertEqual(
            [asset["name"] for asset in selected],
            ["amr_a", "amr_b", "cart_a", "person_a"],
        )

    def test_asset_shards_cover_all_variants_and_keep_every_class(self) -> None:
        assets = [
            {"name": f"cart_{index}", "class": "cart"} for index in range(5)
        ] + [
            {"name": "amr_a", "class": "AMR"},
            {"name": "amr_b", "class": "AMR"},
            {"name": "person", "class": "person"},
        ]
        shards = [
            select_asset_shard(assets, ["AMR", "cart", "person"], 4, index)
            for index in range(4)
        ]
        for shard in shards:
            self.assertEqual({asset["class"] for asset in shard}, {"AMR", "cart", "person"})
        covered_carts = {
            asset["name"]
            for shard in shards
            for asset in shard
            if asset["class"] == "cart"
        }
        self.assertEqual(covered_carts, {f"cart_{index}" for index in range(5)})

    def test_asset_shards_skip_classes_removed_by_only_class_filter(self) -> None:
        assets = [{"name": f"cart_{index}", "class": "cart"} for index in range(3)]
        selected = select_asset_shard(
            assets, ["AMR", "cart", "forklift", "palletjack", "person"], 3, 1
        )
        self.assertEqual(selected, [{"name": "cart_1", "class": "cart"}])

    def test_visibility_probability_and_hard_negatives(self) -> None:
        values = visibility_choices(0.30, 1.25)
        self.assertEqual(len(values), 100)
        self.assertEqual(sum(values), 38)
        negatives = build_negative_sequence(20, 0.05, 42)
        self.assertEqual(negatives.count(False), 1)
        visibility = build_visibility_sequence(20, 0.50, 1.0, negatives, 42)
        self.assertEqual(sum(visibility), 10)
        self.assertTrue(
            all(
                not visible
                for visible, enabled in zip(visibility, negatives)
                if not enabled
            )
        )

    def test_visibility_excludes_infeasible_frames(self) -> None:
        visibility = build_visibility_sequence(
            5,
            1.0,
            1.0,
            [True] * 5,
            7,
            [True, False, True, False, True],
        )
        self.assertEqual(visibility, [True, False, True, False, True])

    def test_colliding_instances_are_not_visible_together(self) -> None:
        assets = [
            {"name": "amr", "class": "AMR"},
            {"name": "cart", "class": "cart"},
            {"name": "person", "class": "person"},
        ]
        positions = [
            [(0.0, 0.0, 0.0), (0.0, 0.0, 0.0)],
            [(0.5, 0.0, 0.0), (4.0, 0.0, 0.0)],
            [(4.0, 0.0, 0.0), (8.0, 0.0, 0.0)],
        ]
        visibility, suppressed = suppress_colliding_instances(
            assets,
            positions,
            [[True, True], [True, True], [True, True]],
            {
                "inter_object_clearance_m": 0.1,
                "class_collision_radius_m": {
                    "AMR": 0.6,
                    "cart": 0.7,
                    "person": 0.35,
                },
            },
            42,
        )
        self.assertEqual(suppressed, 1)
        self.assertFalse(visibility[0][0] and visibility[1][0])
        self.assertTrue(visibility[0][1] and visibility[1][1] and visibility[2][1])

    def test_projected_overlaps_are_suppressed(self) -> None:
        assets = [
            {"name": "near", "class": "cart", "_runtime_horizontal_radius_m": 0.6},
            {"name": "same_ray", "class": "AMR", "_runtime_horizontal_radius_m": 0.5},
            {"name": "separate", "class": "person", "_runtime_horizontal_radius_m": 0.3},
        ]
        positions = [
            [(5.0, 0.0, 0.0)],
            [(9.0, 0.1, 0.0)],
            [(6.0, 3.0, 0.0)],
        ]
        visibility, suppressed = suppress_projected_overlaps(
            assets,
            positions,
            [[True], [True], [True]],
            [(0.0, 0.0, 0.3)],
            [(2.0, 0.0, 0.3)],
            {
                "maximum_targets_per_frame": 3,
                "maximum_projected_overlap_fraction": 0.25,
                "minimum_screen_separation_degrees": 2.0,
                "class_collision_radius_m": {},
            },
            42,
        )
        self.assertEqual(suppressed, 1)
        self.assertEqual(sum(values[0] for values in visibility), 2)
        self.assertTrue(visibility[2][0])

    def test_invisible_instances_are_moved_out_of_scene(self) -> None:
        positions = [[(1.0, 2.0, 0.0), (3.0, 4.0, 0.0)]]
        result = move_invisible_instances_out_of_scene(
            positions, [[True, False]], hidden_position=(0.0, 0.0, -100.0)
        )
        self.assertEqual(result, [[(1.0, 2.0, 0.0), (0.0, 0.0, -100.0)]])

    def test_zone_sampling_and_low_camera_trajectory_are_deterministic(self) -> None:
        config = {
            "spawn_zones": {
                "lane": {"x": [-2.0, 2.0], "y": [1.0, 2.0]},
            }
        }
        asset = {"name": "test", "class": "person", "zones": ["lane"], "z": 0.0}
        scenario = {"position_jitter_m": 0.0}
        first = sample_zone_points(config, asset, scenario, 10, 7)
        second = sample_zone_points(config, asset, scenario, 10, 7)
        self.assertEqual(first, second)
        self.assertTrue(all(-2.0 <= x <= 2.0 and 1.0 <= y <= 2.0 for x, y, _ in first))

        camera = {
            "height_m": 0.30,
            "height_jitter_m": 0.01,
            "pitch_jitter_degrees": 2.0,
            "look_ahead_m": 2.0,
            "route": [[-2.0, 0.0], [2.0, 0.0], [2.0, 2.0]],
        }
        positions, targets = build_camera_trajectory(camera, scenario, 12, 11)
        self.assertEqual(len(positions), 12)
        self.assertEqual(len(targets), 12)
        self.assertTrue(all(0.29 <= z <= 0.31 for _, _, z in positions))
        self.assertTrue(all(target != position for position, target in zip(positions, targets)))

    def test_asset_trajectory_stays_ahead_and_clear_of_camera(self) -> None:
        config = {
            "spawn_zones": {
                "lane": {"x": [1.0, 8.0], "y": [-2.0, 2.0]},
            }
        }
        asset = {
            "name": "test",
            "class": "person",
            "zones": ["lane"],
            "z": 0.0,
        }
        scenario = {
            "position_jitter_m": 0.0,
            "camera_clearance_m": 1.2,
            "target_max_distance_m": 8.0,
            "horizontal_fov_fraction": 0.8,
        }
        camera = {"horizontal_fov_degrees": 94.0, "vertical_fov_degrees": 68.0, "height_m": 0.3}
        camera_positions = [(0.0, 0.0, 0.3)] * 5
        camera_targets = [(2.0, 0.0, 0.3)] * 5
        trajectory = build_asset_trajectory(
            config, asset, scenario, camera, camera_positions, camera_targets, 7
        )
        self.assertEqual(len(trajectory), 5)
        self.assertTrue(all(x >= 1.2 for x, _, _ in trajectory))
        self.assertTrue(all(math.hypot(x, y) <= 8.0 for x, y, _ in trajectory))

    def test_asset_trajectory_uses_class_max_distance(self) -> None:
        config = {
            "spawn_zones": {"lane": {"x": [1.0, 12.0], "y": [-1.0, 1.0]}}
        }
        asset = {"name": "small_amr", "class": "AMR", "zones": ["lane"], "z": 0.0}
        scenario = {
            "position_jitter_m": 0.0,
            "camera_clearance_m": 1.0,
            "target_max_distance_m": 12.0,
            "class_target_max_distance_m": {"AMR": 6.0},
            "horizontal_fov_fraction": 0.8,
        }
        camera = {"horizontal_fov_degrees": 94.0, "vertical_fov_degrees": 68.0, "height_m": 0.3}
        positions = [(0.0, 0.0, 0.3)] * 10
        targets = [(2.0, 0.0, 0.3)] * 10
        trajectory = build_asset_trajectory(
            config, asset, scenario, camera, positions, targets, 17
        )
        self.assertTrue(all(math.hypot(x, y) <= 6.0 for x, y, _ in trajectory))

    def test_convert_frame_clips_and_filters(self) -> None:
        dtype = np.dtype(
            [
                ("semanticId", "<u4"),
                ("x_min", "<i4"),
                ("y_min", "<i4"),
                ("x_max", "<i4"),
                ("y_max", "<i4"),
                ("occlusionRatio", "<f4"),
            ]
        )
        boxes = np.array(
            [
                (0, -10, 100, 330, 420, 0.1),
                (1, 20, 20, 22, 22, 0.0),
                (1, 50, 50, 100, 100, 0.99),
            ],
            dtype=dtype,
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bbox_path = root / "bbox.npy"
            mapping_path = root / "labels.json"
            np.save(bbox_path, boxes)
            mapping_path.write_text(
                json.dumps({"0": {"class": "cart"}, "1": {"class": "forklift"}}),
                encoding="utf-8",
            )
            lines, counts, rejected, ignored = convert_frame(
                bbox_path,
                mapping_path,
                640,
                640,
                {"cart": 1, "forklift": 2},
                minimum_pixels=4,
                maximum_occlusion=0.95,
            )
        self.assertEqual(counts, {"cart": 1})
        self.assertEqual(rejected, 2)
        self.assertEqual(ignored, {})
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("1 "))

    def test_convert_frame_uses_loose_bbox_occlusion_when_tight_is_unknown(self) -> None:
        dtype = np.dtype(
            [
                ("semanticId", "<u4"),
                ("x_min", "<i4"),
                ("y_min", "<i4"),
                ("x_max", "<i4"),
                ("y_max", "<i4"),
                ("occlusionRatio", "<f4"),
            ]
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tight_path = root / "bounding_box_2d_tight_0000.npy"
            loose_path = root / "bounding_box_2d_loose_0000.npy"
            mapping_path = root / "bounding_box_2d_tight_labels_0000.json"
            np.save(tight_path, np.array([(1, 10, 10, 80, 90, -1.0)], dtype=dtype))
            np.save(loose_path, np.array([(1, 0, 0, 100, 100, 0.85)], dtype=dtype))
            mapping_path.write_text(
                json.dumps({"1": {"class": "cart", "asset_instance": "cart_1"}}),
                encoding="utf-8",
            )
            lines, counts, rejected, ignored = convert_frame(
                tight_path,
                mapping_path,
                100,
                100,
                {"cart": 0},
                minimum_pixels=4,
                maximum_occlusion=0.70,
                visibility_bbox_path=loose_path,
            )
            self.assertEqual(lines, [])
            self.assertEqual(counts, {})
            self.assertEqual(rejected, 1)
            self.assertEqual(ignored, {})

    def test_convert_frame_rejects_small_visible_fraction_of_loose_bbox(self) -> None:
        dtype = np.dtype(
            [
                ("semanticId", "<u4"),
                ("x_min", "<i4"),
                ("y_min", "<i4"),
                ("x_max", "<i4"),
                ("y_max", "<i4"),
                ("occlusionRatio", "<f4"),
            ]
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tight_path = root / "bounding_box_2d_tight_0000.npy"
            loose_path = root / "bounding_box_2d_loose_0000.npy"
            mapping_path = root / "bounding_box_2d_tight_labels_0000.json"
            np.save(tight_path, np.array([(1, 10, 10, 30, 30, -1.0)], dtype=dtype))
            np.save(loose_path, np.array([(1, 0, 0, 100, 100, -1.0)], dtype=dtype))
            mapping_path.write_text(
                json.dumps({"1": {"class": "cart", "asset_instance": "cart_1"}}),
                encoding="utf-8",
            )
            lines, counts, rejected, _ = convert_frame(
                tight_path,
                mapping_path,
                100,
                100,
                {"cart": 0},
                minimum_pixels=4,
                maximum_occlusion=0.70,
                visibility_bbox_path=loose_path,
                minimum_projected_visibility=0.30,
            )
            self.assertEqual(lines, [])
            self.assertEqual(counts, {})
            self.assertEqual(rejected, 1)

    def test_convert_frame_can_ignore_environment_semantics(self) -> None:
        dtype = np.dtype(
            [
                ("semanticId", "<u4"),
                ("x_min", "<i4"),
                ("y_min", "<i4"),
                ("x_max", "<i4"),
                ("y_max", "<i4"),
                ("occlusionRatio", "<f4"),
            ]
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bbox_path = root / "bbox.npy"
            mapping_path = root / "labels.json"
            np.save(
                bbox_path,
                np.array([(0, 10, 10, 40, 40, -1.0)], dtype=dtype),
            )
            mapping_path.write_text(
                json.dumps({"0": {"class": "wall"}}), encoding="utf-8"
            )
            lines, counts, rejected, ignored = convert_frame(
                bbox_path,
                mapping_path,
                64,
                64,
                {"cart": 1},
                minimum_pixels=4,
                maximum_occlusion=0.95,
                ignore_unmapped_semantics=True,
            )
        self.assertEqual(lines, [])
        self.assertEqual(counts, {})
        self.assertEqual(rejected, 0)
        self.assertEqual(ignored, {"wall": 1})

    def test_convert_frame_filters_tiny_background_without_rejecting_frame(self) -> None:
        dtype = np.dtype(
            [
                ("semanticId", "<u4"),
                ("x_min", "<i4"),
                ("y_min", "<i4"),
                ("x_max", "<i4"),
                ("y_max", "<i4"),
                ("occlusionRatio", "<f4"),
            ]
        )
        boxes = np.array(
            [(0, 10, 10, 20, 20, 0.0), (1, 30, 30, 70, 70, 0.0)],
            dtype=dtype,
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bbox_path = root / "bbox.npy"
            mapping_path = root / "labels.json"
            np.save(bbox_path, boxes)
            mapping_path.write_text(
                json.dumps(
                    {
                        "0": {"class": "cart"},
                        "1": {"class": "AMR", "asset_instance": "asset_00_amr"},
                    }
                ),
                encoding="utf-8",
            )
            lines, counts, rejected, ignored = convert_frame(
                bbox_path,
                mapping_path,
                1280,
                800,
                {"AMR": 0, "cart": 1},
                minimum_pixels=4,
                maximum_occlusion=0.95,
                require_asset_instance=True,
                allow_missing_instance_classes={"cart"},
                background_minimum_pixels=16,
            )
        self.assertEqual(len(lines), 1)
        self.assertEqual(counts, {"AMR": 1})
        self.assertEqual(rejected, 0)
        self.assertEqual(ignored, {"cart:below_background_minimum": 1})

    def test_convert_frame_matches_replicator_lowercase_amr(self) -> None:
        dtype = np.dtype(
            [
                ("semanticId", "<u4"),
                ("x_min", "<i4"),
                ("y_min", "<i4"),
                ("x_max", "<i4"),
                ("y_max", "<i4"),
                ("occlusionRatio", "<f4"),
            ]
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bbox_path = root / "bbox.npy"
            mapping_path = root / "labels.json"
            np.save(bbox_path, np.array([(0, 8, 8, 56, 56, 0.0)], dtype=dtype))
            mapping_path.write_text(
                json.dumps({"0": {"class": "amr"}}), encoding="utf-8"
            )
            lines, counts, rejected, ignored = convert_frame(
                bbox_path,
                mapping_path,
                64,
                64,
                {"AMR": 0},
                minimum_pixels=4,
                maximum_occlusion=0.95,
            )
        self.assertEqual(len(lines), 1)
        self.assertEqual(counts, {"AMR": 1})
        self.assertEqual(rejected, 0)
        self.assertEqual(ignored, {})

    def test_convert_frame_merges_parts_from_same_asset_instance(self) -> None:
        dtype = np.dtype(
            [
                ("semanticId", "<u4"),
                ("x_min", "<i4"),
                ("y_min", "<i4"),
                ("x_max", "<i4"),
                ("y_max", "<i4"),
                ("occlusionRatio", "<f4"),
            ]
        )
        boxes = np.array(
            [(7, 10, 20, 50, 80, -1.0), (7, 45, 15, 90, 70, -1.0)],
            dtype=dtype,
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bbox_path = root / "bbox.npy"
            mapping_path = root / "labels.json"
            np.save(bbox_path, boxes)
            mapping_path.write_text(
                json.dumps(
                    {"7": {"class": "cart", "asset_instance": "asset_03_cart"}}
                ),
                encoding="utf-8",
            )
            lines, counts, rejected, ignored = convert_frame(
                bbox_path,
                mapping_path,
                100,
                100,
                {"cart": 1},
                minimum_pixels=4,
                maximum_occlusion=0.95,
            )
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0], "1 0.50000000 0.47500000 0.80000000 0.65000000")
        self.assertEqual(counts, {"cart": 1})
        self.assertEqual(rejected, 0)
        self.assertEqual(ignored, {})

    def test_convert_frame_can_require_target_instance(self) -> None:
        dtype = np.dtype(
            [
                ("semanticId", "<u4"),
                ("x_min", "<i4"),
                ("y_min", "<i4"),
                ("x_max", "<i4"),
                ("y_max", "<i4"),
                ("occlusionRatio", "<f4"),
            ]
        )
        boxes = np.array(
            [(0, 5, 5, 20, 20, 0.0), (1, 25, 25, 55, 55, 0.0)], dtype=dtype
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bbox_path = root / "bbox.npy"
            mapping_path = root / "labels.json"
            np.save(bbox_path, boxes)
            mapping_path.write_text(
                json.dumps(
                    {
                        "0": {"class": "cart"},
                        "1": {
                            "class": "cart",
                            "asset_instance": "asset_00_cart",
                        },
                    }
                ),
                encoding="utf-8",
            )
            lines, counts, rejected, ignored = convert_frame(
                bbox_path,
                mapping_path,
                64,
                64,
                {"cart": 1},
                minimum_pixels=4,
                maximum_occlusion=0.95,
                require_asset_instance=True,
            )
        self.assertEqual(len(lines), 1)
        self.assertEqual(counts, {"cart": 1})
        self.assertEqual(rejected, 0)
        self.assertEqual(ignored, {"cart:missing_asset_instance": 1})

    def test_convert_frame_allows_verified_environment_cart(self) -> None:
        dtype = np.dtype(
            [
                ("semanticId", "<u4"),
                ("x_min", "<i4"),
                ("y_min", "<i4"),
                ("x_max", "<i4"),
                ("y_max", "<i4"),
                ("occlusionRatio", "<f4"),
            ]
        )
        boxes = np.array(
            [(20, 5, 5, 20, 20, -1.0), (20, 30, 30, 55, 55, -1.0)],
            dtype=dtype,
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bbox_path = root / "bbox.npy"
            mapping_path = root / "labels.json"
            np.save(bbox_path, boxes)
            mapping_path.write_text(
                json.dumps({"20": {"class": "cart"}}), encoding="utf-8"
            )
            lines, counts, rejected, ignored = convert_frame(
                bbox_path,
                mapping_path,
                64,
                64,
                {"cart": 1},
                minimum_pixels=4,
                maximum_occlusion=0.95,
                require_asset_instance=True,
                allow_missing_instance_classes={"cart"},
            )
        self.assertEqual(len(lines), 2)
        self.assertEqual(counts, {"cart": 2})
        self.assertEqual(rejected, 0)
        self.assertEqual(ignored, {})

    def test_pairwise_intersection_over_smaller_detects_containment(self) -> None:
        lines = [
            "0 0.50000000 0.50000000 0.40000000 0.40000000",
            "1 0.50000000 0.50000000 0.10000000 0.10000000",
        ]
        self.assertAlmostEqual(maximum_pairwise_intersection_over_smaller(lines), 1.0)
        separated = [
            "0 0.20000000 0.50000000 0.10000000 0.10000000",
            "1 0.80000000 0.50000000 0.10000000 0.10000000",
        ]
        self.assertEqual(maximum_pairwise_intersection_over_smaller(separated), 0.0)

    def test_group_split_keeps_neighboring_frames_together(self) -> None:
        dummy = Path("dummy")
        frames = [(frame, dummy, dummy, dummy) for frame in range(30)]
        result = split_by_frame_group(frames, 0.2, 10, 42)
        self.assertEqual(len({result[frame] for frame in range(0, 10)}), 1)
        self.assertEqual(len({result[frame] for frame in range(10, 20)}), 1)
        self.assertEqual(len({result[frame] for frame in range(20, 30)}), 1)

    def test_read_boxes_accepts_valid_yolo(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            label = Path(directory) / "sample.txt"
            label.write_text("1 0.25 0.50 0.50 1.00\n", encoding="utf-8")
            boxes = read_boxes(label, {0: "AMR", 1: "cart"})
        self.assertEqual(len(boxes), 1)

    def test_blank_render_detection(self) -> None:
        self.assertTrue(is_blank_render(Image.new("RGB", (4, 4), (0, 0, 0))))
        self.assertFalse(is_blank_render(Image.new("RGB", (4, 4), (20, 0, 0))))

    def test_end_to_end_with_padded_frame_names(self) -> None:
        dtype = np.dtype(
            [
                ("semanticId", "<u4"),
                ("x_min", "<i4"),
                ("y_min", "<i4"),
                ("x_max", "<i4"),
                ("y_max", "<i4"),
                ("occlusionRatio", "<f4"),
            ]
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw = root / "raw"
            output = root / "yolo"
            raw.mkdir()
            for frame_id in range(20):
                token = f"{frame_id:04d}"
                Image.new("RGB", (64, 64), (frame_id + 10, 0, 0)).save(
                    raw / f"rgb_{token}.png"
                )
                np.save(
                    raw / f"bounding_box_2d_tight_{token}.npy",
                    np.array([(0, 8, 8, 56, 56, 0.0)], dtype=dtype),
                )
                (raw / f"bounding_box_2d_tight_labels_{token}.json").write_text(
                    json.dumps({"0": {"class": "cart"}}), encoding="utf-8"
                )
            config = root / "config.yaml"
            config.write_text(
                "\n".join(
                    [
                        "seed: 42",
                        "classes:",
                        "  0: AMR",
                        "  1: cart",
                        "  2: forklift",
                        "  3: palletjack",
                        "  4: person",
                        "output:",
                        "  audit_fraction: 0.10",
                        "  split_group_size: 10",
                        "conversion:",
                        "  minimum_bbox_pixels: 4",
                        "  maximum_occlusion_ratio: 0.95",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            convert(raw, output, config, None)
            report = root / "audit.md"
            audit(output, report, root / "figures", sample_count=2)
            self.assertTrue(report.is_file())
            self.assertEqual(len(list((output / "images/train").glob("*.png"))), 10)
            self.assertEqual(len(list((output / "images/audit").glob("*.png"))), 10)

    def test_rejected_target_drops_whole_frame_when_enabled(self) -> None:
        dtype = np.dtype(
            [
                ("semanticId", "<u4"),
                ("x_min", "<i4"),
                ("y_min", "<i4"),
                ("x_max", "<i4"),
                ("y_max", "<i4"),
                ("occlusionRatio", "<f4"),
            ]
        )
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            raw, output = root / "raw", root / "yolo"
            raw.mkdir()
            for frame_id, coordinates in enumerate(((8, 8, 56, 56), (8, 8, 10, 10))):
                Image.new("RGB", (64, 64), (20, 0, 0)).save(
                    raw / f"rgb_{frame_id:04d}.png"
                )
                np.save(
                    raw / f"bounding_box_2d_tight_{frame_id:04d}.npy",
                    np.array([(0, *coordinates, 0.0)], dtype=dtype),
                )
                (raw / f"bounding_box_2d_tight_labels_{frame_id:04d}.json").write_text(
                    json.dumps({"0": {"class": "AMR", "asset_instance": "amr_0"}}),
                    encoding="utf-8",
                )
            config = root / "config.yaml"
            config.write_text(
                "\n".join(
                    [
                        "seed: 42",
                        "classes:",
                        "  0: AMR",
                        "output:",
                        "  audit_fraction: 0.0",
                        "  split_group_size: 10",
                        "conversion:",
                        "  minimum_bbox_pixels: 4",
                        "  maximum_occlusion_ratio: 0.95",
                        "  drop_frames_with_rejected_target_bbox: true",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            convert(raw, output, config, None)
            summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["source_frames"], 2)
            self.assertEqual(summary["frames"], 1)
            self.assertEqual(summary["dropped_frames"], 1)
            dropped = (output / "dropped_frames.csv").read_text(encoding="utf-8-sig")
            self.assertIn("rejected_target_bbox", dropped)


if __name__ == "__main__":
    unittest.main()
