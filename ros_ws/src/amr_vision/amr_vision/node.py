"""ROS2 영상→기존 YOLO/깊이/BoT-SORT→IPC 결과 토픽.

카메라를 직접 열지 않는다. 드라이버가 정렬·타임스탬프·원시 깊이를 제공한다.
ROS callback은 최신 프레임 한 쌍만 보관하고 단일 worker가 순서대로 추론하여
추적 상태의 동시 접근을 막는다. 처리보다 영상이 빨라도 과거 프레임을 누적하지
않는다. 안전 제어/최단거리/3D 객체 크기/로봇 기준 좌표를 추정하는 노드는 아니다.

detections_enable이면 YOLO worker가 처리한 프레임을 장면 worker에 넘긴다(최신 하나만).
장면 worker는 YOLO와 따로 detections_max_rate_hz 이하로 깊이 장애물·등록 물체 검색을
하고 같은 프레임의 YOLO+등록 물체+미등록 장애물을 /amr/vision/detections로 한 번 발행한다.
기능을 모두 끄면(기본) 기존 /amr/vision/objects 동작과 같다.
"""
from copy import deepcopy
from datetime import datetime
import json
import math
import os
import queue
import signal
import sys
from pathlib import Path
import threading
import time
from types import SimpleNamespace
import uuid

import cv2
import numpy as np
import message_filters
import rclpy
from rclpy.node import Node
from rclpy.executors import ExternalShutdownException
from rcl_interfaces.msg import ParameterDescriptor
from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy, HistoryPolicy
from sensor_msgs.msg import Image, CameraInfo, PointCloud2, PointField
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus, KeyValue
from std_msgs.msg import String
from std_srvs.srv import Trigger
from vision_msgs.msg import Detection2D, Detection2DArray, Detection3D, Detection3DArray, ObjectHypothesisWithPose
from cv_bridge import CvBridge
from ultralytics import YOLO
from amr_vision_msgs.msg import ObjectHintArray, PathBlock, TrackedObject, TrackedObjectArray
from . import legacy_core as core
from . import scene
from . import orientation
from . import display
from dataclasses import replace
from .hints import HintStore, NameCarry, apply_hints, apply_yolo_names, entry_points
from .objects3d import floor_axes, footprint_near, label_grid, nearest_own_point, obstacle_objects_3d, yolo_objects_3d, yolo_points
from .path_block import PathBlockConfig, PathBlockJudge, box_corners, measure as path_measure, objects_in_corridor
from .obstacles import obstacle_cloud, ObstacleConfig, combine_mount, detect_obstacles, estimate_mount, floor_plane_optical
from .obstacle_tracks import ObstacleTracker, RegistryLabels
from .preview import draw_segments, segment_points
from .validation import depth_in_meters, stamp_ns, validate_pair
from .inference import load_detector, load_fusion_detector

# 장면(깊이 장애물·등록 검색·기록) 설정. vision.yaml에서 바꾼다. 실행 중 변경은 받지 않는다.
SCENE_DEFAULTS = dict(
    detections_enable=False, detections_topic="/amr/vision/detections", detections_max_rate_hz=10.,
    detections_qos_depth=5, merge_min_overlap=.5,
    nested_merge_enable=True, nested_merge_min_overlap=.8, nested_merge_depth_margin_m=.3,
    nested_merge_max_container_area_ratio=.25, nested_merge_max_container_span_m=1.5, nested_merge_max_gap_m=.3,
    obstacle_boxes_enable=True, obstacle_stride=4, obstacle_min_range_m=.3, obstacle_max_range_m=5., obstacle_min_height_m=.05,
    obstacle_max_height_m=1.8, obstacle_box_max_height_m=0., obstacle_voxel_m=.07, obstacle_voxel_min_points=2,
    obstacle_voxel_min_points_far=2, obstacle_far_range_m=2.5,
    obstacle_cluster_min_voxels=8, obstacle_max_clusters=20, obstacle_floor_mode="ransac",
    camera_height_m=.55, camera_pitch_deg=0., camera_roll_deg=0., obstacle_ransac_iterations=60,
    obstacle_ransac_distance_m=.03, obstacle_ransac_max_tilt_deg=6., obstacle_ransac_height_tolerance_m=.15,
    obstacle_ransac_min_points=300, obstacle_floor_search="band", obstacle_floor_height_min_m=.15,
    obstacle_floor_height_max_m=1., obstacle_floor_tracking=False, obstacle_floor_track_distance_m=.08,
    obstacle_floor_track_max_change_deg=3., obstacle_floor_hold_s=1.,
    # 벽 구분: 바닥에 수직인 큰 평면을 벽으로 표시하고 장애물 박스·detections·등록 비교에서 뺀다(화면·기록에만).
    obstacle_wall_enable=False, obstacle_wall_distance_m=.05, obstacle_wall_absorb_m=.1, obstacle_wall_max_tilt_deg=10.,
    obstacle_wall_min_width_m=1., obstacle_wall_min_height_m=.8, obstacle_wall_min_fill=.6,
    obstacle_wall_max_planes=4, obstacle_wall_iterations=100, obstacle_wall_min_cells=30,
    obstacle_wall_sample_points=4000, obstacle_wall_margin_m=0., obstacle_wall_margin_min_frac=.7, obstacle_wall_margin_min_range_m=2., obstacle_wall_margin_thick_base_m=.1,
    obstacle_wall_margin_thick_per_m=.1, obstacle_person_exclude=False, obstacle_person_band_m=.3,
    # 맞닿은 물체 나누기: voxel 덩어리 안을 화면 격자 이웃 연결로 다시 나눠 큰 조각이 둘 이상이면 분리(obstacles.split_touching).
    obstacle_split_enable=False, obstacle_split_a=2., obstacle_split_k=.003, obstacle_split_min_voxels=20,
    obstacle_stack_merge_overlap=0., obstacle_stack_merge_gap_m=.1, obstacle_stack_merge_max_m=1.2,
    # 시작 시 장착값 자동 추정: camera_height_m/pitch/roll을 탐색 중심으로 넓게 찾아 프레임별 추정이
    # 일치하면 그 값으로 바꾼다. 바뀌기 전에는 vision.yaml 값을 쓴다.
    obstacle_auto_mount=True, obstacle_auto_mount_frames=5, obstacle_auto_mount_min_agree=4,
    obstacle_auto_mount_height_tolerance_m=.35, obstacle_auto_mount_max_tilt_deg=25.,
    obstacle_auto_mount_max_height_dev_m=.03, obstacle_auto_mount_max_angle_dev_deg=2.,
    floor_recalibrate_service="/amr/vision/floor/recalibrate",
    registry_enable=False, registry_path="~/amr_vision_registry", registry_threshold=-1.,
    registry_max_crops=4, registry_min_box_px=24, registry_crop_padding=.1, registry_top_k=3,
    # 등록 비교는 장면 발행과 분리된 worker에서 최신 프레임만 이 주기 이하로 한다(느린 임베딩이 장애물 발행을 막지 않게).
    registry_max_rate_hz=2., registry_label_max_age_s=3., registry_recheck_s=2., registry_switch_confirm=1,
    # 깊이 장애물 프레임 간 추적(이름 기억용): 박스 IoU 또는 가장 가까운 점 거리로 매칭.
    obstacle_track_iou=.3, obstacle_track_dist_m=.5, obstacle_track_max_age_s=1., obstacle_track_split_m=1.,
    # 새 장애물은 이 프레임 수 연속 보여야 발행·등록 비교(1이면 바로). 짧은 변이 이보다 작은 장애물 박스는 발행 안 함.
    obstacle_track_confirm_frames=1, detections_min_box_px=0,
    detections_contain_ioa=0., detections_contain_keep_front_m=.5, detections_min_area_m2=0.,
    registry_info_topic="/amr/vision/registry_info", registry_reload_service="/amr/vision/registry/reload",
    # 바닥 평면 발행(std_msgs/String JSON, 발행 컬러 영상의 광학 좌표). 0이면 발행 안 함.
    floor_plane_topic="/amr/vision/floor_plane", floor_plane_max_rate_hz=2.,
    walls_enable=True, walls_topic="/amr/vision/walls",
    objects3d_enable=True, objects3d_topic="/amr/vision/objects3d", objects3d_min_points=20,
    object_labels_enable=True, object_labels_topic="/amr/vision/object_labels",
    hints_enable=False, hints_topic="/vlm_live/object_hints", hints_name_age_s=3., hints_shape_age_s=2.,
    hints_carry_gap_s=1., hints_carry_s=3.,
    obstacle_points_enable=False, obstacle_points_topic="/amr/vision/obstacle_points", obstacle_points_max_rate_hz=15.,
    obstacle_points_voxel_m=.05, obstacle_points_max_range_m=4.,
    # 앞 통로 막힘 판정(path_block.py): 점구름 경로에서 점구름을 낼 때마다 판정해 낸다.
    path_block_enable=False, path_block_topic="/amr/vision/path_block", path_block_ahead_m=.8, path_block_half_m=.45,
    path_block_need_gap_m=.9, path_block_min_points=5, path_block_lonely_m=.1, path_block_hold_s=1., path_block_blind_keep_s=3.,
    path_block_blind_margin_m=.15, path_block_release_margin_m=.1, path_block_min_area_m2=0., path_block_caution_keep_s=0.,
    embedding_model_path="", embedding_device="intel:cpu", embedding_num_threads=2,
    record_enable=False, record_dir="~/amr_vision_records", record_max_rate_hz=1.)


MOUNT_NAMES = {"camera_height_m", "camera_pitch_deg", "camera_roll_deg"}


def obstacle_config(s):
    """vision.yaml의 obstacle_*/camera_* 값 → ObstacleConfig(자동 추정 설정은 노드가 따로 쓴다)."""
    fields = ObstacleConfig.__dataclass_fields__
    values = {key if key in MOUNT_NAMES else key[len("obstacle_"):]: s[key]
              for key in SCENE_DEFAULTS if key.startswith("obstacle_") or key in MOUNT_NAMES}
    return ObstacleConfig(**{key: value for key, value in values.items() if key in fields}).validate()


def config_params(config):
    """ObstacleConfig → vision.yaml 이름(기록용). 자동 추정으로 바뀐 장착값도 실제 쓴 값으로 남는다."""
    return {(key if key in MOUNT_NAMES else "obstacle_" + key): value
            for key, value in vars(config).items() if key != "max_grid_cells"}


def default_embedding_path():
    from ament_index_python.packages import get_package_share_directory
    return str(Path(get_package_share_directory("amr_vision")) / "models" / "embedding")


def finite_or_none(value):
    return float(value) if value is not None and math.isfinite(value) else None


class VisionNode(Node):
    """추론은 단일 worker, 상태 heartbeat는 executor. ID는 session 내부에서만 유효."""
    def __init__(self):
        super().__init__("amr_vision")
        # person_fusion: wbf=기존 모델+COCO 사람 WBF 결합(이 전달본 기본), off=기존 모델 단독.
        defaults = dict(model_path="", coco_model_path="", person_fusion="off", backend="pt", ov_precision="auto", inference_num_threads=0, device="auto", confidence=.25, min_depth_m=.3, max_depth_m=20.,
            roi_fraction=.4, sync_slop_ms=15., max_source_age_ms=500., stale_timeout_ms=1000.,
            depth_16u_scale_m=.001, publish_annotated=True, show_window=False, show_segments=True,
            display_style="names_ko", display_font_path="", display_font_size=20,
            snapshot_dir="~/amr_vision_ws/captures", color_topic="/camera/color/image_raw",
            depth_topic="/camera/depth/image_raw", color_info_topic="/camera/color/camera_info",
            depth_info_topic="/camera/depth/camera_info", objects_topic="/amr/vision/objects",
            status_topic="/amr/vision/status", annotated_topic="/amr/vision/image_annotated")
        defaults.update(SCENE_DEFAULTS)
        # 카메라를 광학축 기준 180° 뒤집어 달면 180. 내부 처리는 정방향, 발행 좌표는 원본 기준(orientation.py).
        defaults.update(image_rotation_deg=0)
        # 시작 설정만 지원한다. ros2 param set이 성공했는데 실제 추론에는 반영되지
        # 않는 상태를 피하기 위해 실행 중 변경은 명시적으로 거부한다.
        for name, value in defaults.items():
            self.declare_parameter(name, value, ParameterDescriptor(read_only=True))
        self.settings = {name: self.get_parameter(name).value for name in defaults}
        s = self.settings
        if s["show_window"] and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            raise RuntimeError("로컬 화면 출력에 DISPLAY/Wayland가 필요합니다. 화면 없는 IPC는 show_window:=false 사용")
        for key in ("confidence", "min_depth_m", "max_depth_m", "roi_fraction", "sync_slop_ms",
                    "max_source_age_ms", "stale_timeout_ms", "depth_16u_scale_m"):
            if not math.isfinite(s[key]): raise ValueError("수치 설정은 유한한 값이어야 함")
        if not (0 < s["confidence"] <= 1 and 0 < s["min_depth_m"] < s["max_depth_m"] and
                0 < s["roi_fraction"] <= 1 and 0 < s["sync_slop_ms"] < 1000 and
                min(s["max_source_age_ms"], s["stale_timeout_ms"], s["depth_16u_scale_m"]) > 0):
            raise ValueError("임계값/시간/거리 범위를 확인하세요")
        if s["person_fusion"] not in ("wbf", "off"):
            raise ValueError("person_fusion은 wbf 또는 off만 지원합니다.")
        if s["display_style"] not in display.STYLES or not 8 <= s["display_font_size"] <= 96:
            raise ValueError(f"display_style은 {'/'.join(display.STYLES)}, display_font_size는 8~96만 지원합니다.")
        # 화면 이름 글씨(names_ko). 글꼴·Pillow가 없으면 경고 한 번 하고 영어 이름으로 그린다(멈추지 않음).
        self.painter = display.TextPainter(s["display_font_path"], s["display_font_size"],
                                           warn=self.get_logger().warning) if s["display_style"] == "names_ko" else None
        if self.painter is not None and self.painter.korean:
            self.get_logger().info(f"화면 표시 names_ko: 한글 글꼴 {self.painter.font_path}")
        self.rotation = orientation.check(s["image_rotation_deg"])
        # 장면 설정은 YOLO 모델을 열기 전에 검사한다(잘못된 설정으로 긴 모델 준비를 하지 않음).
        self.obstacle_config = obstacle_config(s) if s["detections_enable"] else None
        if (s["registry_enable"] or s["record_enable"]) and not s["detections_enable"]:
            raise ValueError("registry_enable/record_enable은 detections_enable:=true와 함께 사용하세요.")
        if s["obstacle_points_enable"] and not s["detections_enable"]:
            # 점구름은 장면 설정(바닥·장착값)을 같이 쓴다. vision.yaml 기본이 켬(2026-11-13)이라 YOLO만 쓰는 실행에서
            # 멈추지 않도록 끄고 알린다.
            s["obstacle_points_enable"] = False
            self.get_logger().warning("detections_enable:=false라 장애물 점구름(obstacle_points)도 끕니다.")
        if s["path_block_enable"] and not s["obstacle_points_enable"]:
            # 막힘 판정은 점구름 경로에서 계산한다.
            s["path_block_enable"] = False
            self.get_logger().warning("obstacle_points_enable이 꺼져 있어 앞 통로 막힘 판정(path_block)도 끕니다.")
        self.path_block_config = PathBlockConfig(
            ahead_m=s["path_block_ahead_m"], half_m=s["path_block_half_m"], need_gap_m=s["path_block_need_gap_m"],
            min_points=s["path_block_min_points"], lonely_m=s["path_block_lonely_m"], hold_s=s["path_block_hold_s"],
            blind_keep_s=s["path_block_blind_keep_s"], blind_margin_m=s["path_block_blind_margin_m"],
            release_margin_m=s["path_block_release_margin_m"], min_area_m2=s["path_block_min_area_m2"],
            caution_keep_s=s["path_block_caution_keep_s"]).validate()
        if s["obstacle_points_enable"] and not (s["obstacle_points_max_rate_hz"] > 0 and s["obstacle_points_voxel_m"] > 0
                                                and s["obstacle_points_max_range_m"] > 0):
            raise ValueError("obstacle_points_max_rate_hz·voxel_m·max_range_m은 0보다 커야 합니다.")
        if s["registry_enable"] and not s["obstacle_boxes_enable"]:
            raise ValueError("등록 비교는 장애물 박스가 필요합니다. registry_enable:=false로 하거나 obstacle_boxes_enable을 켜세요.")
        if s["detections_enable"] and not (0 < s["detections_max_rate_hz"] <= 30 and 1 <= s["detections_qos_depth"] <= 10
                                           and 0 < s["merge_min_overlap"] <= 1):
            raise ValueError("detections_max_rate_hz(0~30)/detections_qos_depth(1~10)/merge_min_overlap(0~1] 확인")
        if s["detections_enable"] and not (0 < s["nested_merge_min_overlap"] <= 1 and s["nested_merge_depth_margin_m"] >= 0
                                           and 0 < s["nested_merge_max_container_area_ratio"] <= 1
                                           and s["nested_merge_max_container_span_m"] > 0 and s["nested_merge_max_gap_m"] >= 0):
            raise ValueError("nested_merge_* 설정 확인(min_overlap·area_ratio (0~1], depth_margin ≥0, span >0, max_gap ≥0)")
        if s["registry_enable"] and not (0 < s["registry_threshold"] <= 1):
            raise ValueError("registry_threshold를 PoC에서 정한 값(0~1]으로 설정하세요. 기본 -1은 미설정입니다.")
        if s["registry_enable"] and not (s["registry_max_crops"] >= 1 and s["registry_min_box_px"] >= 2 and
                                         0 <= s["registry_crop_padding"] <= 1 and s["registry_top_k"] >= 1 and
                                         0 < s["registry_max_rate_hz"] <= 30 and s["registry_label_max_age_s"] > 0 and
                                         s["registry_recheck_s"] > 0 and s["registry_switch_confirm"] >= 1):
            raise ValueError("registry_max_crops/min_box_px/crop_padding/top_k/max_rate_hz/label_max_age_s/recheck_s/switch_confirm 확인")
        if s["detections_enable"] and not (0 <= s["obstacle_track_iou"] <= 1 and s["obstacle_track_dist_m"] >= 0
                                           and s["obstacle_track_max_age_s"] > 0 and s["obstacle_track_confirm_frames"] >= 1
                                           and s["detections_min_box_px"] >= 0 and s["obstacle_track_split_m"] >= 0):
            raise ValueError("obstacle_track_iou(0~1)/obstacle_track_dist_m·split_m(≥0)/obstacle_track_max_age_s(>0)/"
                             "obstacle_track_confirm_frames(≥1)/detections_min_box_px(≥0) 확인")
        if not (0 <= s["detections_contain_ioa"] <= 1 and s["detections_contain_keep_front_m"] >= 0 and s["detections_min_area_m2"] >= 0):
            raise ValueError("detections_contain_ioa(0~1)·detections_contain_keep_front_m(≥0)·detections_min_area_m2(≥0) 확인")
        if s["hints_enable"] and not (s["hints_name_age_s"] > 0 and s["hints_shape_age_s"] > 0
                                      and s["hints_carry_gap_s"] >= 0 and s["hints_carry_s"] >= 0):
            raise ValueError("hints_name_age_s·hints_shape_age_s는 양수, hints_carry_gap_s·hints_carry_s는 0 이상이어야 합니다.")
        if s["record_enable"] and not s["record_max_rate_hz"] > 0:
            raise ValueError("record_max_rate_hz는 양수여야 합니다.")
        weight = Path(s["model_path"]).expanduser().resolve()
        if s["person_fusion"] == "wbf":
            # 사람은 두 모델 결합, 나머지4종은 기존 모델. 결과 메시지 규격은 동일하다.
            self.model, self.device, self.inference_details = load_fusion_detector(
                weight, Path(s["coco_model_path"]).expanduser().resolve(),
                s["backend"], s["device"], s["confidence"], s["ov_precision"], num_threads=s["inference_num_threads"])
        else:
            self.model, self.device, self.inference_details = load_detector(
                weight, s["backend"], s["device"], s["confidence"], s["ov_precision"], num_threads=s["inference_num_threads"])
            self.inference_details["person_fusion"] = "off"
        # 전달본의 상태 토픽에는 긴 레이어 목록 대신 검증된 정수 연산 개수만 싣는다.
        # 모델 검증 자체는 loader에서 수행하며 객체/거리/추적 결과 규격은 바꾸지 않는다.
        integer_layers = self.inference_details.pop("integer_compute_layers", None)
        if integer_layers is not None:
            self.inference_details["integer_compute_layer_count"] = len(integer_layers)
        self.args = SimpleNamespace(conf=s["confidence"], min_depth=s["min_depth_m"],
                                   max_depth=s["max_depth_m"], roi_fraction=s["roi_fraction"])
        self.tracker, self.track_state = core.create_tracker(self.args), core.new_tracking_state()
        self.bridge, self.session = CvBridge(), str(uuid.uuid4())
        # 입력은 센서 QoS, 출력은 짧은 Reliable/Volatile 큐. IPC도 동일 출력 QoS로 구독.
        sensor_qos = QoSProfile(depth=5, reliability=ReliabilityPolicy.BEST_EFFORT,
                               durability=DurabilityPolicy.VOLATILE)
        result_qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE,
                               durability=DurabilityPolicy.VOLATILE, history=HistoryPolicy.KEEP_LAST)
        self.objects_pub = self.create_publisher(TrackedObjectArray, s["objects_topic"], result_qos)
        self.status_pub = self.create_publisher(DiagnosticArray, s["status_topic"], result_qos)
        self.image_pub = self.create_publisher(Image, s["annotated_topic"], sensor_qos)
        self.condition = threading.Condition()
        self.pair = None
        # 장애물 점구름 경로(obstacle_points_enable일 때 setup_scene에서 시작)
        self.cloud_pair, self.cloud_condition, self.cloud_prior, self.cloud_worker = None, threading.Condition(), None, None
        # 로컬 창은 결과 영상을 큰 ROS 메시지로 다시 받아오지 않는다. 추론 worker가
        # 같은 프레임의 RGB/Depth/객체를 한 묶음으로 넘기고 GUI 주 스레드가 표시한다.
        # 최신 묶음 하나만 보관하며 미탐/지연 프레임에 과거 Depth를 결합하지 않는다.
        self.preview_packet = None
        self.preview_shown, self.preview_sequence = 0, 0
        self.preview_scene_shown = 0   # 그중 장면 결과(같은 프레임 장애물·3D 분할)로 그린 장 수
        self.preview_overlay, self.preview_stale = False, False
        self.preview_segments = bool(s["show_segments"])  # 화면 RGB 쪽: True=3D 분할(물체 점·3D 상자), False=2D 사각형. O 키로 바꿈
        self.preview_canvas = None
        self.preview_times = []
        self.window_open = False
        self.window_name = "Gemini 335L | ROS2 YOLO + Depth + BoT-SORT | D:overlay S:save Q:quit"
        self.infos = {"color": None, "depth": None}
        self.received, self.processed, self.dropped, self.errors = 0, 0, 0, 0
        self.last_result_time, self.last_error, self.processing_ms = None, "input_wait", 0.
        self.started = time.monotonic()
        self.stop_event = threading.Event()
        self.setup_scene()
        self.info_subs =[self.create_subscription(CameraInfo, s[f"{kind}_info_topic"],
                         lambda msg, key=kind: self.info_received(key, msg), sensor_qos) for kind in ("color", "depth")]
        self.color_sub = message_filters.Subscriber(self, Image, s["color_topic"], qos_profile=sensor_qos)
        self.depth_sub = message_filters.Subscriber(self, Image, s["depth_topic"], qos_profile=sensor_qos)
        self.synchronizer = message_filters.ApproximateTimeSynchronizer(
            [self.color_sub, self.depth_sub], queue_size=5, slop=s["sync_slop_ms"]/1000., allow_headerless=False)
        self.synchronizer.registerCallback(self.pair_received)
        self.status_timer = self.create_timer(1., self.publish_status)
        self.worker = threading.Thread(target=self.work, name="vision_inference", daemon=True)
        self.worker.start()
        self.get_logger().info(f"device={self.device}, model={weight.name}, session={self.session}; show_window={s['show_window']}; Python={sys.executable}, venv={sys.prefix!=sys.base_prefix}; inference={self.inference_details}")
        if self.rotation:
            self.get_logger().info(f"카메라 {self.rotation}° 장착: 내부 처리는 정방향, 발행 박스·위치는 원본 영상·광학 좌표 기준")
        if s["detections_enable"]:
            self.get_logger().info(f"detections:{s['detections_topic']} <= {s['detections_max_rate_hz']}Hz, "
                                   f"floor={s['obstacle_floor_mode']}, registry={self.registry_state}, record={s['record_enable']}")

    def setup_scene(self):
        """장면 worker·등록 갤러리·기록 writer 준비. detections_enable=false면 아무것도 만들지 않는다."""
        s = self.settings
        self.scene_condition = threading.Condition()
        self.scene_packet, self.scene_preview, self.scene_yolo = None, None, None
        # 화면용 장면 결과(2026-11-13): 장면 처리가 끝난 프레임의 영상·YOLO·장애물을 한 묶음으로 둔다(update_preview가 읽음).
        self.scene_view = None
        self.scene_stats = dict(detections_published=0, detections_stale=0, detections_stale_last_age_ms=0., scene_errors=0, scene_ms=0.,
                                obstacle_ms=0., embedding_ms=0., clusters_last=0, walls_last=0, floor_source_last="",
                                obstacles_small_last=0, obstacles_tentative_last=0,
                                record_saved=0, record_dropped=0)
        self.last_scene_error = ""
        self.scene_error_log = {}  # 오류 문구 → (마지막 로그 시각, 그 뒤 건너뛴 횟수)
        self.floor_prior = None
        self.mount_estimates, self.mount_state, self.mount_result = [], "off", None
        self.mount_recalibrate, self.mount_pending_since = False, time.monotonic()
        self.embedder, self.gallery, self.registry_state = None, None, "disabled"
        self.scene_worker = self.record_worker = self.registry_worker = None
        # 장애물 추적(장면 worker만 씀)과 추적별 이름 기억(장면·등록 worker가 registry_lock으로 같이 씀).
        self.obstacle_tracker = ObstacleTracker(s["obstacle_track_iou"], s["obstacle_track_dist_m"],
                                                s["obstacle_track_max_age_s"], s["obstacle_track_confirm_frames"],
                                                s["obstacle_track_split_m"])
        self.registry_labels, self.registry_lock = RegistryLabels(s["registry_switch_confirm"]), threading.Lock()
        self.registry_condition, self.registry_job, self.labels_gallery_version = threading.Condition(), None, None
        self.registry_stats = dict(registry_queue=0, registry_ms=0., registry_crops=0, registry_runs=0,
                                   label_age_ms=-1., obstacle_tracks=0)
        if not s["detections_enable"]:
            return
        if s["obstacle_auto_mount"]:
            if not (1 <= s["obstacle_auto_mount_min_agree"] <= s["obstacle_auto_mount_frames"] <= 50 and
                    s["obstacle_auto_mount_height_tolerance_m"] > 0 and 0 < s["obstacle_auto_mount_max_tilt_deg"] < 45 and
                    s["obstacle_auto_mount_max_height_dev_m"] > 0 and s["obstacle_auto_mount_max_angle_dev_deg"] > 0):
                raise ValueError("obstacle_auto_mount_* 설정을 확인하세요.")
            self.mount_state = "pending"
            self.recalibrate_service = self.create_service(Trigger, s["floor_recalibrate_service"], self.request_recalibrate)
        self.detections_pub = self.create_publisher(Detection2DArray, s["detections_topic"], QoSProfile(
            depth=s["detections_qos_depth"], reliability=ReliabilityPolicy.RELIABLE,
            durability=DurabilityPolicy.VOLATILE, history=HistoryPolicy.KEEP_LAST))
        # YOLO 객체 3D(2026-11-11): detections의 YOLO 항목과 같은 id·header, 바닥 기준 3D 상자.
        self.objects3d_pub = self.create_publisher(Detection3DArray, s["objects3d_topic"], QoSProfile(
            depth=s["detections_qos_depth"], reliability=ReliabilityPolicy.RELIABLE,
            durability=DurabilityPolicy.VOLATILE, history=HistoryPolicy.KEEP_LAST)) if s["objects3d_enable"] else None
        # 칸 번호 영상(2026-11-11 깊이 물체 IPC 일원화): 4×4 화소 칸마다 detections 순서 + 1(0 = 없음). Jetson이 물체 후보로 쓴다.
        self.labels_pub = self.create_publisher(Image, s["object_labels_topic"], QoSProfile(
            depth=s["detections_qos_depth"], reliability=ReliabilityPolicy.RELIABLE,
            durability=DurabilityPolicy.VOLATILE, history=HistoryPolicy.KEEP_LAST)) if s["object_labels_enable"] else None
        # Jetson 힌트(등록 이름·나누기·합치기, hints.py). 켜면 등록 이름은 Jetson이 붙인다(registry_enable은 끄는 것을 권장).
        self.hints = None
        if s["hints_enable"]:
            self.hints = HintStore(s["hints_name_age_s"], s["hints_shape_age_s"], self.rotation)
            # 이름 넘겨주기: YOLO가 놓쳐 깊이 장애물만 남거나 새 추적 번호가 생겨도 Jetson이 다시 판단할 때까지 이름 유지(0이면 끔)
            self.name_carry = NameCarry(s["hints_carry_gap_s"], s["hints_carry_s"]) if s["hints_carry_s"] > 0 else None
            self.hints_sub = self.create_subscription(ObjectHintArray, s["hints_topic"], self.on_hints, QoSProfile(
                depth=5, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.VOLATILE,
                history=HistoryPolicy.KEEP_LAST))
        # 벽(2026-11-02 VLM 요청: Jetson 물체 나누기에서 벽 조각 거르기). detections와 같은 header·QoS, 벽이 없어도 빈 배열.
        self.walls_pub = self.create_publisher(Detection3DArray, s["walls_topic"], QoSProfile(
            depth=s["detections_qos_depth"], reliability=ReliabilityPolicy.RELIABLE,
            durability=DurabilityPolicy.VOLATILE, history=HistoryPolicy.KEEP_LAST)) if s["walls_enable"] else None
        # 바닥 평면(VLM 주행 영역 칠하기용, 2026-10-27 VLM 요청). 늦게 시작한 구독자도 마지막 값을 받게 TRANSIENT_LOCAL.
        self.floor_plane_pub = self.create_publisher(String, s["floor_plane_topic"], QoSProfile(
            depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL,
            history=HistoryPolicy.KEEP_LAST)) if s["floor_plane_max_rate_hz"] > 0 else None
        self.floor_plane_next = 0.
        if s["registry_enable"]:
            from .embedding import Embedder
            # 모델은 시작 설정이다. 모델 오류는 시작을 거부하고, 갤러리 오류는 reload로 고칠 수 있게 둔다.
            model_path = s["embedding_model_path"] or default_embedding_path()
            self.embedder = Embedder(model_path, s["embedding_device"], s["embedding_num_threads"])
            self.inference_details.update(self.embedder.details)
            self.registry_info_pub = self.create_publisher(String, s["registry_info_topic"], QoSProfile(
                depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                history=HistoryPolicy.KEEP_LAST))
            self.reload_service = self.create_service(Trigger, s["registry_reload_service"], self.reload_registry)
            ok, message = self.load_registry()
            (self.get_logger().info if ok else self.get_logger().warning)(f"등록 갤러리: {message}")
            self.registry_worker = threading.Thread(target=self.registry_work, name="vision_registry", daemon=True)
            self.registry_worker.start()
        if s["record_enable"]:
            folder = datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + self.session[:8]
            self.record_dir = Path(s["record_dir"]).expanduser().resolve() / folder
            self.record_dir.mkdir(parents=True, exist_ok=False)
            self.record_queue, self.record_next = queue.Queue(maxsize=4), 0.
            self.record_worker = threading.Thread(target=self.record_work, name="vision_record", daemon=True)
            self.record_worker.start()
            self.get_logger().info(f"기록 모드: {self.record_dir}")
        self.scene_worker = threading.Thread(target=self.scene_work, name="vision_scene", daemon=True)
        self.scene_worker.start()
        # 주행 보조 장애물 점구름(2026-11-10): YOLO를 기다리지 않는 별도 경로. 카메라 쌍이 올 때 깊이만 받아 처리한다.
        self.cloud_stats = dict(cloud_published=0, cloud_skipped_stale=0, cloud_errors=0, cloud_ms=0., cloud_points_last=0,
                                cloud_age_ms_last=0., cloud_floor_source_last="")
        if s["obstacle_points_enable"]:
            # 센서 표준 QoS(BEST_EFFORT): Nav2 장애물 층·rviz(best effort 설정) 모두 받을 수 있다.
            self.cloud_pub = self.create_publisher(PointCloud2, s["obstacle_points_topic"], QoSProfile(
                depth=2, reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.VOLATILE,
                history=HistoryPolicy.KEEP_LAST))
            self.cloud_worker = threading.Thread(target=self.cloud_work, name="vision_cloud", daemon=True)
            self.cloud_worker.start()
            self.get_logger().info(f"장애물 점구름: {s['obstacle_points_topic']} <= {s['obstacle_points_max_rate_hz']}Hz, "
                                   f"{s['obstacle_points_voxel_m']}m 간격, {s['obstacle_points_max_range_m']}m 이내")
        # 앞 통로 막힘 판정(2026-11-13 VLM 합의 A안). 판정할 때마다 내고 장애물이 없어도 CLEAR로 계속 낸다.
        self.path_pub, self.path_judge, self.path_objects = None, None, None
        self.path_stats = dict(path_block_published=0, path_block_state_last=0, path_block_id_last=0)
        if s["path_block_enable"]:
            self.path_pub = self.create_publisher(PathBlock, s["path_block_topic"], QoSProfile(
                depth=10, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.VOLATILE,
                history=HistoryPolicy.KEEP_LAST))
            self.path_judge = PathBlockJudge(self.path_block_config)
            c = self.path_block_config
            self.get_logger().info(f"앞 통로 막힘 판정: {s['path_block_topic']} (앞 {c.ahead_m}m·폭 {2 * c.half_m:.2f}m, "
                                   f"빈 틈 {c.need_gap_m}m 미만 {c.hold_s}초면 BLOCKED)")

    def load_registry(self):
        """갤러리를 읽어 바꾸고 registry_info를 발행한다. 실패 시 기존 갤러리를 유지한다."""
        from .registry import load_gallery
        s = self.settings
        try:
            gallery = load_gallery(s["registry_path"], self.embedder.identity, s["registry_crop_padding"])
        except Exception as exc:
            message = f"{type(exc).__name__}: {exc}"
            if self.gallery is None:
                self.registry_state = "error: " + message
                # 갤러리가 없다는 것도 알린다(VLM 쪽이 오래된 목록을 쓰지 않게).
                self.publish_registry_info(dict(schema_version=1, gallery_version=None,
                                                embedding_model=self.embedder.label, objects=[]))
            return False, message + (" (기존 갤러리 유지)" if self.gallery is not None else "")
        self.gallery, self.registry_state = gallery, "ok"
        info = gallery.info(self.embedder.label)
        self.publish_registry_info(info)
        return True, f"gallery_version={gallery.version}, objects={len(info['objects'])}, images={len(gallery.index['rows'])}"

    @staticmethod
    def floor_plane_message(floor, config, rotation, source_ns, frame_id, source_k, width, height):
        """/amr/vision/floor_plane JSON. 장면 기록의 floor.plane은 장착 pitch/roll을 보정한 수평 좌표라서
        광학 좌표로 바꾼다: 수평 = R·광학이면 n_광학 = Rᵀ·n_수평, d는 같다. 영상을 노드에서 돌린 경우(image_rotation_deg 180)
        발행 컬러 영상 좌표로 한 번 더 돌린다(x, y 부호 반전). 법선은 실제 위쪽을 향하고 d = 바닥 위 카메라 높이(m).
        source: ransac(이번 프레임에서 찾음·이어 찾음) / prior(못 찾아 직전 평면 유지) / mount(장착값 평면, RANSAC 실패·fixed)."""
        normal_optical, d = floor_plane_optical(floor, config)
        normal = orientation.point_to_source(list(normal_optical), rotation)
        source = {"ransac": "ransac", "tracked": "ransac", "held": "prior"}.get(floor["source"], "mount")
        return dict(schema_version=1, stamp_ns=int(source_ns), frame_id=frame_id,
                    normal=[float(v) for v in normal], d=d, source=source, amr_floor_source=floor["source"],
                    camera_k=[float(v) for v in source_k], image_width=int(width), image_height=int(height),
                    camera_height_m=d)

    def publish_floor_plane(self, header, source_ns, floor, source_k, width, height):
        if self.floor_plane_pub is None or time.monotonic() < self.floor_plane_next:
            return
        self.floor_plane_next = time.monotonic() + 1. / self.settings["floor_plane_max_rate_hz"]
        data = self.floor_plane_message(floor, self.obstacle_config, self.rotation, source_ns, header.frame_id,
                                        source_k, width, height)
        self.floor_plane_pub.publish(String(data=json.dumps(data, allow_nan=False)))

    def publish_registry_info(self, info):
        self.registry_info_pub.publish(String(data=json.dumps(info, ensure_ascii=False, allow_nan=False)))

    def reload_registry(self, request, response):
        response.success, response.message = self.load_registry()
        (self.get_logger().info if response.success else self.get_logger().error)(f"갤러리 다시 읽기: {response.message}")
        return response

    def info_received(self, kind, msg):
        with self.condition: self.infos[kind] = msg

    def pair_received(self, color, depth):
        """오래된 대기 프레임 대신 최신 쌍을 넣는다. 추론은 여기에서 실행하지 않는다."""
        with self.condition:
            self.received += 1
            if self.pair is not None: self.dropped += 1
            self.pair = (color, depth, self.infos["color"], self.infos["depth"])
            self.condition.notify()
        if self.cloud_worker is not None:
            with self.cloud_condition:
                self.cloud_pair = (color.header, depth, self.infos["color"])
                self.cloud_condition.notify()

    def work(self):
        """원본 박스에서만 현재 Depth를 읽는다. 미탐/lost 트랙의 과거 거리를 발행하지 않음."""
        while not self.stop_event.is_set():
            with self.condition:
                self.condition.wait_for(lambda: self.pair is not None or self.stop_event.is_set(), timeout=.2)
                if self.stop_event.is_set(): return
                if self.pair is None: continue
                color_msg, depth_msg, color_info, depth_info = self.pair
                self.pair = None
            try:
                s = self.settings
                delta, _ = validate_pair(color_msg, depth_msg, color_info, depth_info,
                    self.get_clock().now().nanoseconds, s["max_source_age_ms"], s["sync_slop_ms"])
                # 뒤집어 단 카메라는 여기서 정방향으로 세운다. 이후 내부 좌표는 모두 정방향 영상 기준.
                color = orientation.rotate_image(self.bridge.imgmsg_to_cv2(color_msg, desired_encoding="bgr8"), self.rotation)
                raw = orientation.rotate_image(self.bridge.imgmsg_to_cv2(depth_msg, desired_encoding="passthrough"), self.rotation)
                depth = depth_in_meters(raw, depth_msg.encoding, s["depth_16u_scale_m"])
                start = time.perf_counter()
                # 0.1~0.25 후보는 기존 ID 연결에만 사용. 발행은 원본 conf0.25 이상.
                result = self.model.predict(color, imgsz=640, device=self.device,
                    conf=min(self.args.conf, self.tracker.args.track_low_thresh), iou=.7,
                    max_det=300, rect=False, quantize=32, augment=False, verbose=False)[0]
                items = core.collect_detections(result, color, depth, self.args, self.tracker,
                                               self.track_state, stamp_ns(color_msg.header.stamp)//1000)
                self.attach_sources(result, items)
                elapsed = (time.perf_counter()-start)*1000.
                # 큐 입력이 최신이어도 CPU 추론이 오래 걸리면 결과 자체가 stale일 수 있다.
                # 그런 프레임은 IPC에 현재 관측인 것처럼 내보내지 않는다.
                age = (self.get_clock().now().nanoseconds-stamp_ns(color_msg.header.stamp))/1e6
                if age > s["max_source_age_ms"]: raise ValueError("추론 완료 시 원본 프레임이 너무 오래됨")
                if self.stop_event.is_set(): return
                message = TrackedObjectArray(header=deepcopy(color_msg.header), depth_stamp=deepcopy(depth_msg.header.stamp),
                    session_id=self.session, frame_sequence=self.processed+1,
                    image_width=color_msg.width, image_height=color_msg.height,
                    sync_delta_ms=float(delta), processing_ms=float(elapsed), source_age_ms=float(age))
                for item in items:
                    z = item["depth"]
                    valid = z["z_m"] is not None and math.isfinite(z["z_m"])
                    message.objects.append(TrackedObject(class_id=int(item["class_id"]), class_name=item["class_name"],
                        confidence=float(item["confidence"]),
                        bbox_xyxy=orientation.box_to_source(item["box_xyxy"], color_msg.width, color_msg.height, self.rotation),
                        track_id=int(item["track_id"]) if item["track_id"] is not None else -1,
                        track_status=item["track_status"], distance_valid=valid,
                        depth_z_m=float(z["z_m"]) if valid else float("nan"), depth_status=z["status"],
                        depth_valid_fraction=float(z["valid_fraction"]), depth_valid_pixels=z["valid_pixels"],
                        depth_iqr_m=float(z["iqr_m"]) if z["iqr_m"] is not None else float("nan")))
                self.objects_pub.publish(message)
                if s["detections_enable"]:
                    # 장면 worker는 최신 프레임 하나만 받는다. YOLO worker는 기다리지 않는다.
                    with self.scene_condition:
                        self.scene_packet = dict(header=deepcopy(color_msg.header), color=color, depth=depth,
                            raw_depth=raw, depth_encoding=depth_msg.encoding, items=items,
                            k=orientation.rotate_k(color_info.k, color_msg.width, color_msg.height, self.rotation),
                            source_k=[float(v) for v in color_info.k], d=[float(v) for v in color_info.d],
                            yolo_ms=float(elapsed), sequence=message.frame_sequence,
                            message=message if s["show_window"] else None)
                        self.scene_condition.notify()
                if s["show_window"]:
                    h, w = depth.shape
                    reference = core.estimate_depth(depth, (w/2-25,h/2-25,w/2+25,h/2+25), self.args)
                    with self.condition:
                        self.preview_packet = (color, depth, items, reference, message, time.monotonic())
                if s["publish_annotated"] and self.image_pub.get_subscription_count():
                    self.publish_image(color, color_msg.header, items)
                self.processing_ms, self.last_result_time, self.last_error = elapsed, time.monotonic(), ""
                self.processed += 1
            except Exception as exc:
                self.errors += 1
                text = f"{type(exc).__name__}: {exc}"
                if text != self.last_error: self.get_logger().error(text)
                self.last_error = text

    def cloud_work(self):
        """장애물 점구름 경로: 최신 깊이 하나만 처리, 주기(1/max_rate) 제한. 바닥은 장면 경로와 따로 찾는다."""
        s = self.settings
        period, next_start = 1. / s["obstacle_points_max_rate_hz"], 0.
        while not self.stop_event.is_set():
            delay = next_start - time.monotonic()
            if delay > 0 and self.stop_event.wait(delay):
                return
            with self.cloud_condition:
                self.cloud_condition.wait_for(lambda: self.cloud_pair is not None or self.stop_event.is_set(), timeout=.2)
                if self.stop_event.is_set():
                    return
                pair, self.cloud_pair = self.cloud_pair, None
            if pair is None or pair[2] is None:
                continue
            next_start = time.monotonic() + period
            try:
                self.process_cloud(*pair)
            except Exception as exc:
                self.cloud_stats["cloud_errors"] += 1
                self.log_scene_error(f"장애물 점구름: {type(exc).__name__}: {exc}")

    def process_cloud(self, header, depth_msg, color_info):
        s, stats = self.settings, self.cloud_stats
        source_ns = stamp_ns(header.stamp)
        if (self.get_clock().now().nanoseconds - source_ns) / 1e6 > s["max_source_age_ms"]:
            stats["cloud_skipped_stale"] += 1
            return
        raw = orientation.rotate_image(self.bridge.imgmsg_to_cv2(depth_msg, desired_encoding="passthrough"), self.rotation)
        depth = depth_in_meters(raw, depth_msg.encoding, s["depth_16u_scale_m"])
        k = orientation.rotate_k(color_info.k, depth.shape[1], depth.shape[0], self.rotation)
        result = obstacle_cloud(depth, k, self.obstacle_config, s["obstacle_points_voxel_m"], s["obstacle_points_max_range_m"],
                                seed=depth_msg.header.stamp.nanosec, prior=self.cloud_prior, time_s=source_ns / 1e9)
        if result["floor"]["source"] in ("ransac", "tracked"):
            self.cloud_prior = dict(result["floor"]["plane"], time_s=source_ns / 1e9)
        if self.stop_event.is_set():
            return
        self.cloud_pub.publish(self.cloud_message(header, result["points"], result["labels"], self.rotation,
                                                  result["heights"]))
        if self.path_pub is not None:
            self.publish_path_block(header, source_ns, result, k, depth.shape[1], depth.shape[0])
        stats.update(cloud_published=stats["cloud_published"] + 1, cloud_ms=round(result["stats"]["cloud_ms"], 1),
                     cloud_points_last=result["stats"]["cloud_points"], cloud_floor_source_last=result["floor"]["source"],
                     cloud_age_ms_last=round((self.get_clock().now().nanoseconds - source_ns) / 1e6, 1))

    def publish_path_block(self, header, source_ns, result, k, width, height):
        """점구름 한 장으로 앞 통로 막힘을 판정해 /amr/vision/path_block을 낸다(점구름 worker에서만 호출)."""
        up, _ = floor_plane_optical(result["floor"], self.obstacle_config)
        axes = floor_axes(up)
        cam_h = result["floor"]["camera_height_m"] or self.obstacle_config.camera_height_m
        m = path_measure(result["points"], result["labels"], axes, self.path_block_config, k, width, cam_h, up, height,
                         areas=result.get("areas"))
        j = self.path_judge.step(source_ns / 1e9, m)
        ids = []
        latest = self.path_objects
        if j["state"] != 0 and latest is not None and abs(latest[0] - source_ns) <= 500_000_000:
            ids = objects_in_corridor(latest[1], axes, self.path_block_config)
        msg = PathBlock(header=deepcopy(header), state=j["state"], block_id=j["block_id"], held_s=float(j["held_s"]),
                        nearest_m=float(m["nearest"]), widest_gap_m=float(m["gap"]), visible_half_m=float(m["half_view"]),
                        blind_m=float(m["blind"]), points=m["points"], blind_hold=j["blind_hold"], wall=m["wall"], object_ids=ids)
        self.path_pub.publish(msg)
        self.path_stats.update(path_block_published=self.path_stats["path_block_published"] + 1,
                               path_block_state_last=j["state"], path_block_id_last=j["block_id"])

    @staticmethod
    def cloud_message(header, points, labels, rotation, heights=None):
        """/amr/vision/obstacle_points 규격(sensor_msgs/PointCloud2). header = 원본 컬러 영상(frame_id 광학 좌표).

        필드 x·y·z(float32, m, 원본 광학 좌표), height(float32, m, 그 프레임 바닥 평면 위 높이),
        label(uint8: 0 장애물, 1 벽). 점 20바이트, 정렬 없음(height 1).
        """
        pts = np.asarray(points, np.float32).reshape(-1, 3)
        if rotation == 180:
            pts = pts * np.array([-1, -1, 1], np.float32)
        row = np.dtype({"names": ["x", "y", "z", "height", "label"], "formats": [np.float32] * 4 + [np.uint8],
                        "offsets": [0, 4, 8, 12, 16], "itemsize": 20})
        data = np.zeros(len(pts), row)
        data["x"], data["y"], data["z"] = pts[:, 0], pts[:, 1], pts[:, 2]
        data["height"] = np.nan if heights is None else np.asarray(heights, np.float32).reshape(-1)
        data["label"] = np.asarray(labels, np.uint8).reshape(-1)
        fields = [PointField(name=n, offset=o, datatype=PointField.FLOAT32, count=1)
                  for n, o in (("x", 0), ("y", 4), ("z", 8), ("height", 12))]
        fields.append(PointField(name="label", offset=16, datatype=PointField.UINT8, count=1))
        return PointCloud2(header=deepcopy(header), height=1, width=len(pts), fields=fields, is_bigendian=False,
                           point_step=20, row_step=20 * len(pts), data=data.tobytes(), is_dense=True)

    def scene_work(self):
        """YOLO와 분리된 장면 처리. 한 번 처리한 뒤 주기(1/max_rate)가 지나야 다음 최신 프레임을 받는다."""
        period, next_start = 1. / self.settings["detections_max_rate_hz"], 0.
        while not self.stop_event.is_set():
            delay = next_start - time.monotonic()
            if delay > 0 and self.stop_event.wait(delay):
                return
            with self.scene_condition:
                self.scene_condition.wait_for(lambda: self.scene_packet is not None or self.stop_event.is_set(), timeout=.2)
                if self.stop_event.is_set():
                    return
                packet, self.scene_packet = self.scene_packet, None
            if packet is None:
                continue
            next_start = time.monotonic() + period
            try:
                self.process_scene(packet)
                self.last_scene_error = ""
            except Exception as exc:
                self.scene_stats["scene_errors"] += 1
                text = f"{type(exc).__name__}: {exc}"
                self.log_scene_error(text)
                self.last_scene_error = text

    def log_scene_error(self, text, interval_s=10.):
        """같은 장면 오류는 interval_s에 한 번만 로그에 남기고, 그 사이 건너뛴 횟수를 붙인다.

        부하로 오래된 프레임과 정상 프레임이 번갈아 나오면 오류가 초당 여러 번 반복되므로
        직전 오류와 같은지만 보는 방식으로는 로그가 넘친다. 횟수는 status의 scene_errors에도 있다.
        """
        now = time.monotonic()
        last_time, skipped = self.scene_error_log.get(text, (None, 0))
        if last_time is not None and now - last_time < interval_s:
            self.scene_error_log[text] = (last_time, skipped + 1)
            return
        suffix = f" (지난 {interval_s:.0f}초 동안 같은 오류 {skipped}회 더)" if skipped else ""
        self.get_logger().error(f"장면 처리: {text}{suffix}")
        self.scene_error_log[text] = (now, 0)

    def process_scene(self, packet):
        s, stats = self.settings, self.scene_stats
        started = time.perf_counter()
        header, k = packet["header"], packet["k"]
        source_ns = stamp_ns(header.stamp)
        if s["obstacle_auto_mount"]:
            self.update_mount(packet)
        # 직전 바닥 이어 쓰기: 장면 worker 한 스레드에서만 읽고 쓴다.
        prior = self.floor_prior
        obstacle = detect_obstacles(packet["depth"], k, self.obstacle_config, seed=packet["sequence"],
                                    prior=prior, time_s=source_ns / 1e9, preview=s["show_window"], debug=True,
                                    people=[dict(box_xyxy=item["box_xyxy"], z_m=item["depth"].get("z_m"))
                                            for item in packet["items"] if item["class_name"] == "person"])
        obstacle["floor_prior"] = prior
        if obstacle["floor"]["source"] in ("ransac", "tracked"):
            self.floor_prior = dict(obstacle["floor"]["plane"], time_s=source_ns / 1e9)
        self.publish_floor_plane(header, source_ns, obstacle["floor"], packet["source_k"],
                                 packet["color"].shape[1], packet["color"].shape[0])
        # 사람 위치는 사람 자기 점(박스 안 사람 거리 띠)의 가장 가까운 점. 사람 점은 장애물 덩어리에서 빠져 있어
        # 겹친 덩어리로 위치를 잡으면 사람 뒤 물체 거리가 된다(2026-11-13 리뷰).
        own = [nearest_own_point(obstacle["debug"], item, self.obstacle_config.min_height_m)
               if item["class_name"] in scene.PERSON_CLASSES else None for item in packet["items"]]
        yolo, obstacles = scene.merge(packet["items"], obstacle["clusters"], k, s["merge_min_overlap"], own_points=own)
        # 바닥 법선(광학 좌표): 3D 거리 조건·장애물 3D 상자·추적·objects3d가 같이 쓴다.
        up, _ = floor_plane_optical(obstacle["floor"], self.obstacle_config)
        if s["nested_merge_enable"]:
            height, width = packet["color"].shape[:2]
            near = footprint_near(obstacle["debug"], up, s["nested_merge_max_gap_m"]) if s["nested_merge_max_gap_m"] > 0 else None
            obstacles = scene.merge_nested(obstacles, s["nested_merge_min_overlap"], s["nested_merge_depth_margin_m"],
                                           s["nested_merge_max_container_area_ratio"] * width * height,
                                           s["nested_merge_max_container_span_m"], near=near)
        # 장애물 프레임 간 추적 → 추적별로 기억한 등록 이름을 붙인다. 등록 비교(임베딩)는 별도 worker가
        # 최신 프레임으로만 하므로 여기서 기다리지 않는다(느린 비교가 장애물 발행을 늦추거나 버리지 않게).
        now_s, gallery = source_ns / 1e9, self.gallery
        # 너무 작은 박스(먼 물체 조각)는 VLM이 알아볼 수 없어 발행하지 않는다(기록 clusters에는 남음).
        min_px = s["detections_min_box_px"]
        short_side = lambda o: min(o["box_xyxy"][2] - o["box_xyxy"][0], o["box_xyxy"][3] - o["box_xyxy"][1])
        small = [o for o in obstacles if short_side(o) < min_px]
        obstacles = [o for o in obstacles if short_side(o) >= min_px]
        # A2와 같은 발행 전 정리(2026-11-11 사용자 요청: 박스 수 A2 수준): 실제 넓이 기준 → 큰 박스 안 박스 빼기(앞 물체는 남김).
        # 빠진 장애물도 점구름(obstacle_points)에는 그대로 있다.
        if s["detections_min_area_m2"] > 0:
            obstacles = [o for o in obstacles if scene.front_area_m2(o, k) >= s["detections_min_area_m2"]]
        if s["detections_contain_ioa"] > 0:
            obstacles = scene.drop_contained(obstacles, s["detections_contain_ioa"], s["detections_contain_keep_front_m"])
        # 장애물 3D 상자(덩어리 점, 바닥 기준 자리 포함): 추적이 앞뒤 물체 구분에 쓰고, objects3d가 그대로 쓴다.
        for entry, box3d in zip(obstacles, obstacle_objects_3d(obstacle["debug"], obstacles, up)):
            entry["box3d"] = box3d
        self.obstacle_tracker.update(obstacles, now_s)
        # 확정 전 추적(나온 지 confirm_frames 프레임 미만)은 발행·등록 비교하지 않는다.
        tentative = sum(1 for o in obstacles if not o["obstacle_track_confirmed"])
        obstacles = [o for o in obstacles if o["obstacle_track_confirmed"]]
        stats.update(obstacles_small_last=len(small), obstacles_tentative_last=tentative)
        with self.registry_lock:
            self.registry_labels.drop([t for t in list(self.registry_labels.labels) if t not in self.obstacle_tracker.tracks])
            ages = self.registry_labels.attach(obstacles, now_s, s["registry_label_max_age_s"])
        self.registry_stats.update(obstacle_tracks=len(self.obstacle_tracker.tracks),
                                   label_age_ms=round(max(ages), 1) if ages else -1.)
        if self.hints is not None:
            # Jetson 힌트: 추적 번호로 이름·나누기·합치기를 붙인다(등록 비교 이름보다 우선). 바뀐 항목은 3D 상자를 다시 만든다.
            height, width = packet["color"].shape[:2]
            snapshot = self.hints.snapshot(now_s, width, height)
            obstacles, changed = apply_hints(obstacles, obstacle["debug"], snapshot, self.obstacle_config.stride)
            for entry, box3d in zip(changed, obstacle_objects_3d(obstacle["debug"], changed, up)):
                entry["box3d"] = box3d
            # YOLO 항목(t<n>, 사람 제외)도 등록 이름을 받는다(2026-11-16): class_id registered:<이름>, YOLO 종류는 results[1].
            yolo_named = apply_yolo_names(yolo, snapshot["names"])
            carried = self.name_carry.step(yolo + obstacles, now_s, set(snapshot["names"])) if self.name_carry is not None else 0
            stats.update(hints_received=self.hints.received, hints_invalid=self.hints.invalid,
                         hints_applied_last=len(changed) + sum(1 for o in obstacles if o.get("hint_name")) + yolo_named,
                         names_carried_last=carried)
        if gallery is not None and gallery.names and obstacles:
            with self.registry_condition:
                self.registry_job = dict(color=packet["color"], obstacles=[dict(o) for o in obstacles], time_s=now_s)
                self.registry_condition.notify()
        embedding_ms = self.registry_stats["registry_ms"]
        entries = yolo + obstacles
        scene_ms = (time.perf_counter() - started) * 1000.
        age = (self.get_clock().now().nanoseconds - source_ns) / 1e6
        stats.update(scene_ms=scene_ms, obstacle_ms=obstacle["stats"]["obstacle_ms"], embedding_ms=embedding_ms,
                     clusters_last=len(obstacle["clusters"]), walls_last=len(obstacle["walls"]),
                     floor_source_last=obstacle["floor"]["source"])
        if age > s["max_source_age_ms"]:
            # objects와 같은 기준: 처리 끝에 오래된 프레임은 현재 관측처럼 내보내지 않는다.
            # 오류 문구는 고정해 같은 오류가 이어질 때 한 번만 로그에 남긴다. 나이는 status에서 본다.
            # 화면은 멈추지 않게 이 프레임도 그린다("발행 안 함" 표시).
            self.set_scene_view(packet, obstacle, yolo, obstacles, entries, k, up, source_ns, published=False)
            stats["detections_stale"] += 1
            stats["detections_stale_last_age_ms"] = round(age, 1)
            raise ValueError("장면 처리 완료 시 원본 프레임이 너무 오래됨(status의 detections_stale_last_age_ms 참고)")
        if self.stop_event.is_set():
            return
        height, width = packet["color"].shape[:2]
        self.detections_pub.publish(self.detections_message(header, entries, width, height, self.rotation))
        stats["detections_published"] += 1
        if self.walls_pub is not None:
            self.walls_pub.publish(self.walls_message(header, obstacle["walls"], self.rotation))
        if self.objects3d_pub is not None:
            # YOLO 물체 + 깊이 장애물(발행한 것과 같은 목록·같은 id). 장애물은 덩어리 점으로 상자를 만든다.
            objects = (yolo_objects_3d(obstacle["debug"], packet["items"], up, self.obstacle_config.min_height_m,
                                       min_points=s["objects3d_min_points"]) +
                       [o["box3d"] for o in obstacles])
            obstacle["objects3d"] = objects
            if getattr(self, "path_pub", None) is not None:   # 장면 worker가 점구름 설정보다 먼저 시작할 수 있음
                # 막힘 판정의 "무엇이 막았나"(object_ids)용: 발행한 id와 3D 상자 꼭짓점(점구름 worker가 읽음)
                self.path_objects = (source_ns, [(i, c) for i, c in zip(scene.detection_ids(entries), map(box_corners, objects))
                                                 if c is not None])
            self.objects3d_pub.publish(self.objects3d_message(header, entries, scene.detection_ids(entries),
                                                              objects, self.rotation))
        if self.labels_pub is not None:
            height, width = packet["color"].shape[:2]
            selections = ([yolo_points(obstacle["debug"], item, self.obstacle_config.min_height_m) for item in packet["items"]] +
                          [entry_points(o, obstacle["debug"]) for o in obstacles])
            grid = label_grid(obstacle["debug"], selections, [e["position"][2] for e in entries], width, height)
            if self.rotation == 180:
                grid = np.ascontiguousarray(grid[::-1, ::-1])
            self.labels_pub.publish(Image(header=deepcopy(header), height=grid.shape[0], width=grid.shape[1], encoding="16UC1",
                                          is_bigendian=0, step=grid.shape[1] * 2, data=grid.tobytes()))
        # 벽은 발행하지 않고 화면·기록에만 남긴다.
        self.set_scene_view(packet, obstacle, yolo, obstacles, entries, k, up, source_ns, published=True)
        if s["record_enable"]:
            self.enqueue_record(packet, obstacle, entries, gallery, dict(
                yolo_ms=packet["yolo_ms"], scene_ms=scene_ms, obstacle_ms=obstacle["stats"]["obstacle_ms"],
                registry_ms_last=embedding_ms, source_age_ms=age))

    def set_scene_view(self, packet, obstacle, yolo, obstacles, entries, k, up, source_ns, published):
        """화면용 장면 결과. 장면 처리가 끝난 프레임의 영상과 그 프레임의 YOLO·장애물·3D 분할을 한 묶음(scene_view)으로 둔다.
        화면은 이 묶음만으로 그려 상자와 영상이 항상 같은 프레임이다(2026-11-13: 다음 YOLO 프레임에 0.3초 안 장면만
        겹치던 방식은 노트북 부하에서 장애물·3D 분할이 44% 장에서 빠졌다). published=False는 오래돼 발행하지 않은 프레임."""
        s = self.settings
        # 화면: ROI 깊이가 없던 YOLO 박스도 발행한 거리(겹친 장애물 등)를 보이게 한다.
        # 이름(class_id)은 화면 names_ko용: YOLO 물체에 등록 이름(registered:<이름>)이 붙었으면 그 이름으로 쓴다.
        scene_yolo = (source_ns, [(e["track_id"], e["box_xyxy"], e["position"], e["position_source"], e["class_id"])
                                  for e in entries if e["kind"] == "yolo"])
        # 화면 3D 분할용: 장애물마다 점(화면 entries와 같은 순서)과 3D 상자. 창을 켰을 때만 만든다.
        segments = None
        if s["show_window"]:
            # YOLO 물체(점·3D 상자, objects3d와 같은 계산) 다음 장애물: entries 순서(yolo + obstacles)와 같다.
            debug = obstacle["debug"]
            yolo_boxes = obstacle["objects3d"][:len(yolo)] if "objects3d" in obstacle else yolo_objects_3d(
                debug, packet["items"], up, self.obstacle_config.min_height_m, min_points=s["objects3d_min_points"])
            selections = ([yolo_points(debug, item, self.obstacle_config.min_height_m) for item in packet["items"]] +
                          [entry_points(o, debug) for o in obstacles])
            segments = dict(segment_points(debug, selections), entries=yolo + obstacles,
                            boxes=list(yolo_boxes) + [o.get("box3d") for o in obstacles], k=list(k),
                            stride=self.obstacle_config.stride)
        scene_preview = (source_ns, [e for e in entries if e["kind"] != "yolo"] +
                         [dict(kind="wall", box_xyxy=w["box_xyxy"], width_m=w["width_m"]) for w in obstacle["walls"]],
                         obstacle.get("wall_pixels"), obstacle.get("floor_pixels"), segments)
        self.scene_yolo, self.scene_preview = scene_yolo, scene_preview
        if s["show_window"] and packet.get("message") is not None:
            color, depth = packet["color"], packet["depth"]
            h, w = depth.shape
            reference = core.estimate_depth(depth, (w/2-25, h/2-25, w/2+25, h/2+25), self.args)
            view = dict(color=color, depth=depth, items=packet["items"], reference=reference, message=packet["message"],
                        received_at=time.monotonic(), preview=scene_preview, yolo=scene_yolo, published=published)
            with self.condition:
                self.scene_view = view

    def registry_work(self):
        """등록 비교 worker. 장면 worker가 넘긴 최신 장애물 목록에서 비교할 추적을 골라 임베딩·검색하고
        추적별 이름 기억을 갱신한다. registry_max_rate_hz 이하, 밀린 프레임은 쌓지 않고 최신 것만 쓴다.

        비교 순서: 아직 비교 안 한 새 추적 → registry_recheck_s가 지난 추적 중 가장 오래된 것, 같으면 가까운 순.
        """
        from .embedding import crop_box
        s = self.settings
        period, next_start = 1. / s["registry_max_rate_hz"], 0.
        while not self.stop_event.is_set():
            delay = next_start - time.monotonic()
            if delay > 0 and self.stop_event.wait(delay):
                return
            with self.registry_condition:
                self.registry_condition.wait_for(lambda: self.registry_job is not None or self.stop_event.is_set(), timeout=.2)
                if self.stop_event.is_set():
                    return
                job, self.registry_job = self.registry_job, None
            gallery = self.gallery
            if job is None or gallery is None or not gallery.names:
                continue
            try:
                with self.registry_lock:
                    if self.labels_gallery_version != gallery.version:
                        # 갤러리가 바뀌면(reload) 예전 이름은 버리고 다시 비교한다.
                        self.registry_labels.clear()
                        self.labels_gallery_version = gallery.version
                    chosen, waiting = self.registry_labels.candidates(
                        job["obstacles"], job["time_s"], s["registry_recheck_s"], s["registry_max_crops"], s["registry_min_box_px"])
                self.registry_stats["registry_queue"] = waiting
                if not chosen:
                    continue
                next_start = time.monotonic() + period
                started = time.perf_counter()
                crops = [crop_box(job["color"], job["obstacles"][i]["box_xyxy"], s["registry_crop_padding"]) for i in chosen]
                vectors, _ = self.embedder.embed(crops)
                results = gallery.search(vectors, s["registry_top_k"])
                with self.registry_lock:
                    for i, top in zip(chosen, results):
                        self.registry_labels.update(job["obstacles"][i]["obstacle_track_id"], top,
                                                    s["registry_threshold"], job["time_s"])
                stats = self.registry_stats
                stats.update(registry_ms=round((time.perf_counter() - started) * 1000., 1),
                             registry_crops=stats["registry_crops"] + len(chosen), registry_runs=stats["registry_runs"] + 1)
            except Exception as exc:
                self.scene_stats["scene_errors"] += 1
                self.log_scene_error(f"등록 비교: {type(exc).__name__}: {exc}")

    def update_mount(self, packet):
        """장착값 자동 추정(장면 worker에서만 호출). 최근 auto_mount_frames 프레임의 추정이 일치하면 채택한다.

        탐색 중심은 항상 vision.yaml 값이다. 채택 전에는 그때까지 쓰던 값으로 장애물을 계산한다:
        시작 직후에는 vision.yaml 값, recalibrate 뒤에는 직전에 채택한 추정값.
        """
        s = self.settings
        if self.mount_recalibrate:
            self.mount_recalibrate, self.mount_estimates, self.mount_state = False, [], "pending"
            self.mount_pending_since = time.monotonic()
        if self.mount_state != "pending":
            return
        initial = obstacle_config(s)
        estimate = estimate_mount(packet["depth"], packet["k"], initial, seed=packet["sequence"],
                                  height_tolerance_m=s["obstacle_auto_mount_height_tolerance_m"],
                                  max_tilt_deg=s["obstacle_auto_mount_max_tilt_deg"])
        if estimate is None:
            return
        self.mount_estimates = (self.mount_estimates + [estimate])[-s["obstacle_auto_mount_frames"]:]
        if len(self.mount_estimates) < s["obstacle_auto_mount_frames"]:
            return
        mount = combine_mount(self.mount_estimates, s["obstacle_auto_mount_min_agree"],
                              s["obstacle_auto_mount_max_height_dev_m"], s["obstacle_auto_mount_max_angle_dev_deg"])
        if mount is None:
            return
        try:
            config = replace(initial, camera_height_m=mount["camera_height_m"], camera_pitch_deg=mount["camera_pitch_deg"],
                             camera_roll_deg=mount["camera_roll_deg"]).validate()
        except ValueError as exc:
            self.get_logger().warning(f"장착값 추정 결과가 허용 범위 밖이라 쓰지 않음: {mount} ({exc})")
            self.mount_estimates = []
            return
        self.obstacle_config, self.floor_prior, self.mount_result, self.mount_state = config, None, mount, "ok"
        self.get_logger().info(f"장착값 자동 추정: 높이 {mount['camera_height_m']:.3f}m, pitch {mount['camera_pitch_deg']:.1f}° "
                               f"(아래 +), roll {mount['camera_roll_deg']:.1f}°, 일치 {mount['frames']}/{len(self.mount_estimates)}프레임")

    def request_recalibrate(self, request, response):
        """/amr/vision/floor/recalibrate: 카메라를 다시 달았거나 리프트·각도를 바꾼 뒤 장착값을 다시 추정한다."""
        self.mount_recalibrate = True
        response.success, response.message = True, "장착값 다시 추정 시작(바닥이 보이게 정지한 상태에서 몇 초 대기)"
        self.get_logger().info(response.message)
        return response

    def on_hints(self, msg):
        """ObjectHintArray → HintStore. 조각 상자(BoundingBox2D 중심·크기) → xyxy."""
        items = [dict(id=h.id, action=h.action, name=h.name, score=h.score, merge_with=h.merge_with,
                      parts=[[p.center.position.x - p.size_x / 2, p.center.position.y - p.size_y / 2,
                              p.center.position.x + p.size_x / 2, p.center.position.y + p.size_y / 2] for p in h.parts])
                 for h in msg.hints]
        self.hints.update(stamp_ns(msg.header.stamp) / 1e9, items)

    @staticmethod
    def objects3d_message(header, entries, ids, objects, rotation):
        """/amr/vision/objects3d 규격(vision_msgs/Detection3DArray). header·id·항목은 /amr/vision/detections와 같다
        (YOLO 물체 + 깊이 장애물, 2026-11-11 제어 쪽 전달용으로 장애물 추가).

        항목마다 Detection3D: results[0] class_id = detections와 같은 이름(YOLO 종류 / obstacle / registered:<이름>),
        score = 신뢰도(장애물 1, 등록 물체는 유사도). 등록 이름이 붙은 YOLO 물체는 results[1] = 원래 YOLO 종류·신뢰도. results[0].pose.pose.position = 상자 중심(= bbox.center.position,
        vision_msgs 관례: 물체의 고정 기준점, 2026-11-11 VLM 협의). 가장 가까운 거리는 /amr/vision/detections 위치(같은 id).
        원본 광학 좌표 m.
        bbox = 바닥 기준 상자: center.orientation = 상자 x·y·z축(z = 위(바닥 법선), x·y는 위에서 본 점 모양에 맞춰
        위쪽 축 기준으로 돌림, x는 카메라 정면 ±45° 안), size = x 길이·y 폭·높이.
        YOLO 물체 점이 부족하거나 카메라 바로 앞이면 위치는 detections와 같은 값(박스 중심 광선)이고 size = 0.
        거리가 없는 YOLO 항목은 넣지 않는다.
        """
        message = Detection3DArray(header=deepcopy(header))
        for entry, identifier, obj in zip(entries, ids, objects):
            if obj is None:
                continue
            center = obj["center"] if obj["method"] == "points" else entry["position"]
            if center is None or not all(math.isfinite(v) for v in center):
                continue
            detection = Detection3D(header=deepcopy(header), id=identifier)
            qx, qy, qz, qw = orientation.quaternion_from_axes(orientation.axes_to_source(obj["axes"], rotation))
            pose = detection.bbox.center
            pose.position.x, pose.position.y, pose.position.z = orientation.point_to_source(center, rotation)
            pose.orientation.x, pose.orientation.y, pose.orientation.z, pose.orientation.w = qx, qy, qz, qw
            detection.bbox.size.x, detection.bbox.size.y, detection.bbox.size.z = (float(v) for v in obj["size"])
            result = ObjectHypothesisWithPose()
            result.hypothesis.class_id, result.hypothesis.score = entry["class_id"], float(entry["score"])
            point = result.pose.pose.position
            point.x, point.y, point.z = orientation.point_to_source(center, rotation)
            detection.results.append(result)
            if entry.get("yolo_class") is not None:
                second = ObjectHypothesisWithPose()
                second.hypothesis.class_id, second.hypothesis.score = entry["yolo_class"], float(entry["yolo_score"])
                second.pose.pose.position = deepcopy(point)
                detection.results.append(second)
            message.detections.append(detection)
        return message

    @staticmethod
    def walls_message(header, walls, rotation):
        """/amr/vision/walls 규격(vision_msgs/Detection3DArray). header는 원본 컬러 영상(= detections와 같은 stamp).

        벽마다 Detection3D: id "w<번호>", class_id "wall", score = 채움 비율, bbox = 원본 광학 좌표(m)의 벽 방향 상자
        (center.orientation: 상자 x = 벽 가로, y = 위쪽, z = 벽 법선). 광학 좌표 점 p가 벽:
        상자 좌표 q = Rᵀ·(p - center)에서 |q| ≤ size/2. 두께(size.z)는 벽 평면 ±wall_absorb_m 안 점까지.
        """
        message = Detection3DArray(header=deepcopy(header))
        for number, wall in enumerate(walls):
            box = wall["box_optical"]
            detection = Detection3D(header=deepcopy(header), id=f"w{number}")
            center = orientation.point_to_source(box["center"], rotation)
            qx, qy, qz, qw = orientation.quaternion_from_axes(orientation.axes_to_source(box["axes"], rotation))
            pose = detection.bbox.center
            pose.position.x, pose.position.y, pose.position.z = center
            pose.orientation.x, pose.orientation.y, pose.orientation.z, pose.orientation.w = qx, qy, qz, qw
            detection.bbox.size.x, detection.bbox.size.y, detection.bbox.size.z = box["size"]
            result = ObjectHypothesisWithPose()
            result.hypothesis.class_id, result.hypothesis.score = "wall", float(wall["fill"])
            detection.results.append(result)
            message.detections.append(detection)
        return message

    @staticmethod
    def detections_message(header, entries, width, height, rotation):
        """/amr/vision/detections 규격. header·bbox는 원본 컬러 영상 기준, 위치는 원본 광학 좌표(m).

        entries는 내부(정방향) 좌표다. 카메라를 뒤집어 달았으면 여기서 원본 좌표로 되돌린다.
        """
        message = Detection2DArray(header=deepcopy(header))
        for entry, identifier in zip(entries, scene.detection_ids(entries)):
            detection = Detection2D(header=deepcopy(header), id=identifier)
            x1, y1, x2, y2 = orientation.box_to_source(entry["box_xyxy"], width, height, rotation)
            detection.bbox.center.position.x, detection.bbox.center.position.y = (x1 + x2) / 2., (y1 + y2) / 2.
            detection.bbox.size_x, detection.bbox.size_y = x2 - x1, y2 - y1
            result = ObjectHypothesisWithPose()
            result.hypothesis.class_id, result.hypothesis.score = entry["class_id"], float(entry["score"])
            point = result.pose.pose.position
            point.x, point.y, point.z = orientation.point_to_source(entry["position"], rotation)
            detection.results.append(result)
            if entry.get("yolo_class") is not None:
                # 등록 이름이 붙은 YOLO 물체: results[0] registered:<이름>, results[1] 원래 YOLO 종류·신뢰도(같은 위치)
                second = ObjectHypothesisWithPose()
                second.hypothesis.class_id, second.hypothesis.score = entry["yolo_class"], float(entry["yolo_score"])
                second.pose.pose.position = deepcopy(point)
                detection.results.append(second)
            message.detections.append(detection)
        return message

    def enqueue_record(self, packet, obstacle, entries, gallery, timing):
        """평가용 기록: 원본 RGB·깊이와 장애물·검색·발행 결과. 쓰기는 별도 스레드, 밀리면 버린다."""
        s, now = self.settings, time.monotonic()
        if now < self.record_next:
            return
        self.record_next = now + 1. / s["record_max_rate_hz"]
        header = packet["header"]
        clean = lambda values: [finite_or_none(v) for v in values]
        # 기록의 영상·박스·점·camera_k는 모두 내부(정방향) 기준이다. 임베딩 PoC crop도 정방향이어야 한다.
        # 발행 토픽 좌표 = 기록 좌표를 image_rotation_deg만큼 되돌린 값(orientation.py).
        record = dict(
            record="amr_vision_scene", schema_version=1, session_id=self.session, frame_sequence=packet["sequence"],
            stamp_ns=stamp_ns(header.stamp), frame_id=header.frame_id, image_width=packet["color"].shape[1],
            image_height=packet["color"].shape[0], image_rotation_deg=self.rotation,
            coordinates="upright_internal" if self.rotation else "source",
            camera_k=packet["k"], camera_k_source=packet["source_k"], camera_d=packet["d"],
            depth_encoding=packet["depth_encoding"], depth_16u_scale_m=s["depth_16u_scale_m"],
            # 실제로 쓴 설정(자동 추정된 장착값 포함). 기록으로 같은 결과를 다시 계산할 때 쓴다.
            obstacle_config=config_params(self.obstacle_config),
            mount=dict(state=self.mount_state, result=self.mount_result,
                       yaml=dict(camera_height_m=s["camera_height_m"], camera_pitch_deg=s["camera_pitch_deg"],
                                 camera_roll_deg=s["camera_roll_deg"])),
            merge_min_overlap=s["merge_min_overlap"],
            nested_merge=dict(enable=s["nested_merge_enable"], min_overlap=s["nested_merge_min_overlap"],
                              depth_margin_m=s["nested_merge_depth_margin_m"],
                              max_container_area_ratio=s["nested_merge_max_container_area_ratio"],
                              max_container_span_m=s["nested_merge_max_container_span_m"],
                              max_gap_m=s["nested_merge_max_gap_m"]),
            floor=obstacle["floor"], floor_prior=obstacle["floor_prior"],
            obstacle_stats=obstacle["stats"],
            clusters=obstacle["clusters"],
            walls=obstacle["walls"],  # 벽(박스·폭·높이·법선·광학 3D 상자). /amr/vision/walls로도 발행(walls_enable)
            objects3d=obstacle.get("objects3d"),  # YOLO 물체·장애물 3D(entries 순서, 내부 정방향 광학 좌표). /amr/vision/objects3d로 발행
            yolo=[dict(class_name=i["class_name"], confidence=i["confidence"], box_xyxy=i["box_xyxy"],
                       track_id=i["track_id"], depth_z_m=i["depth"]["z_m"], depth_status=i["depth"]["status"])
                  for i in packet["items"]],
            registry=dict(enabled=s["registry_enable"], state=self.registry_state,
                          gallery_version=gallery.version if gallery is not None else None,
                          embedding_model=self.embedder.label if self.embedder is not None else None,
                          threshold=s["registry_threshold"], crop_padding=s["registry_crop_padding"],
                          max_rate_hz=s["registry_max_rate_hz"], label_max_age_s=s["registry_label_max_age_s"],
                          recheck_s=s["registry_recheck_s"], switch_confirm=s["registry_switch_confirm"],
                          comparisons_total=self.registry_stats["registry_crops"],
                          queue=self.registry_stats["registry_queue"]),
            obstacle_tracking=dict(iou=s["obstacle_track_iou"], dist_m=s["obstacle_track_dist_m"], split_m=s["obstacle_track_split_m"],
                                   max_age_s=s["obstacle_track_max_age_s"], confirm_frames=s["obstacle_track_confirm_frames"],
                                   detections_min_box_px=s["detections_min_box_px"],
                                   small_dropped=self.scene_stats["obstacles_small_last"],
                                   tentative=self.scene_stats["obstacles_tentative_last"],
                                   active=self.registry_stats["obstacle_tracks"]),
            detections=[dict(id=identifier, class_id=e["class_id"], score=e["score"], box_xyxy=e["box_xyxy"],
                             position_xyz=clean(e["position"]), position_source=e["position_source"],
                             obstacle_track_id=e.get("obstacle_track_id"), label_age_ms=e.get("label_age_ms"),
                             search_top=e.get("search_top"))
                        for e, identifier in zip(entries, scene.detection_ids(entries))],
            timing_ms=timing)
        try:
            self.record_queue.put_nowait((packet["color"], packet["raw_depth"], record))
        except queue.Full:
            self.scene_stats["record_dropped"] += 1

    def record_work(self):
        while not self.stop_event.is_set():
            try:
                color, raw_depth, record = self.record_queue.get(timeout=.2)
            except queue.Empty:
                continue
            prefix = self.record_dir / str(record["stamp_ns"])
            try:
                if not cv2.imwrite(str(prefix) + "_rgb.png", color):
                    raise OSError("RGB 저장 실패")
                if raw_depth.dtype == np.uint16:
                    # 드라이버가 보낸 16UC1 원본 값 그대로(무손실). 단위는 depth_16u_scale_m.
                    if not cv2.imwrite(str(prefix) + "_depth.png", raw_depth):
                        raise OSError("깊이 저장 실패")
                    record["depth_file"] = prefix.name + "_depth.png"
                else:
                    np.save(str(prefix) + "_depth_m.npy", raw_depth, allow_pickle=False)
                    record["depth_file"] = prefix.name + "_depth_m.npy"
                record["rgb_file"] = prefix.name + "_rgb.png"
                with open(str(prefix) + "_scene.json", "x", encoding="utf-8") as stream:
                    json.dump(record, stream, ensure_ascii=False, indent=1, allow_nan=False)
                self.scene_stats["record_saved"] += 1
            except Exception as exc:
                self.scene_stats["record_dropped"] += 1
                self.get_logger().error(f"기록 저장 실패: {type(exc).__name__}: {exc}")

    def draw_scene(self, canvas, frame_stamp_ns, width, preview=None):
        """로컬 창에 최근 장면 결과(바닥·미등록 장애물·등록 물체·발행 안 하는 벽)를 겹친다. 0.3초보다 다른 프레임이면 그리지 않는다.
        preview_segments(기본)면 왼쪽 RGB에는 3D 분할(YOLO 물체·장애물 점 색칠·3D 상자·이름·거리), 오른쪽 깊이에는 2D 사각형.
        끄면(O 키) 양쪽 모두 2D 사각형."""
        preview = self.scene_preview if preview is None else preview
        if preview is None:
            return
        stamp, entries, wall_pixels, floor_pixels, segments = preview
        if abs(stamp - frame_stamp_ns) > 300_000_000:
            return
        # 바닥은 반투명 초록, 벽은 반투명 파랑으로 칠한다(stride 간격 점을 칸으로 채움).
        for pixels, tint in ((floor_pixels, (0, 100, 0)), (wall_pixels, (127, 60, 0))):
            if pixels is None:
                continue
            pu, pv, step = pixels
            for du in range(step):
                for dv in range(step):
                    vv = np.clip(pv + dv, 0, canvas.shape[0] - 1)
                    for offset in (0, width):
                        uu = np.clip(pu + du + offset, 0, canvas.shape[1] - 1)
                        canvas[vv, uu] = (canvas[vv, uu] // 2 + np.array(tint, np.uint8))
        segmented = self.preview_segments and segments is not None
        names = self.settings["display_style"] == "names_ko"
        if segmented:
            left = np.ascontiguousarray(canvas[:, :width])
            if names:
                # 이름 있는 물체(YOLO·등록 이름)만 점·3D 상자·한글 이름. 이름 없는 장애물 점은 칠하지 않는다.
                shown = display.named_segments(segments)
                draw_segments(left, shown, shown["entries"], shown["boxes"], shown["k"], shown["stride"],
                              label=display.entry_name_label, painter=self.painter,
                              fallback=lambda e: display.object_name(e["class_id"], e.get("yolo_class")))
            else:
                draw_segments(left, segments, segments["entries"], segments["boxes"], segments["k"], segments["stride"])
            canvas[:, :width] = left
        if names:
            # 등록 이름이 붙은 장애물만 상자 + 한글 이름. 이름 없는 장애물·벽 상자는 그리지 않는다.
            display.draw_entries(canvas, entries, self.painter, offsets=(width,) if segmented else (0, width))
            return
        for entry in entries:
            x1, y1, x2, y2 = (int(round(v)) for v in entry["box_xyxy"])
            if entry["kind"] == "wall":
                for offset in (0, width):
                    cv2.rectangle(canvas, (x1 + offset, y1), (x2 + offset, y2), (255, 160, 0), 2)
                    cv2.putText(canvas, f"WALL {entry['width_m']:.1f}m", (x1 + offset + 4, min(canvas.shape[0] - 6, y2 - 6)),
                                cv2.FONT_HERSHEY_SIMPLEX, .6, (255, 255, 255), 2, cv2.LINE_AA)
                continue
            tint = (255, 0, 255) if entry["kind"] == "registered" else (0, 165, 255)
            distance = math.sqrt(sum(v * v for v in entry["position"]))
            label = (f"{entry['class_id']} {entry['score']:.2f}" if entry["kind"] == "registered" else "obstacle") + \
                (f" {distance:.2f}m" if math.isfinite(distance) else "")
            for offset in ((width,) if segmented else (0, width)):
                cv2.rectangle(canvas, (x1 + offset, y1), (x2 + offset, y2), tint, 2)
                cv2.putText(canvas, label, (x1 + offset + 2, min(canvas.shape[0] - 4, y2 - 4)),
                            cv2.FONT_HERSHEY_SIMPLEX, .45, tint, 1, cv2.LINE_AA)

    def attach_sources(self, result, items):
        """WBF 결합 시 각 사람 박스를 어느 모델이 찾았는지 표시/캡처 기록용으로 붙인다.

        legacy_core.collect_detections는 결과 박스 순서대로 conf 이상만 항목으로 만든다.
        같은 순서·같은 기준으로 출처를 맞추며, 개수가 다르면 잘못 붙이지 않고 오류로 처리한다.
        결과 메시지(TrackedObject) 규격에는 넣지 않는다.
        """
        sources = getattr(result, "detector_sources", None)
        if sources is None:
            return
        rows = result.boxes.data.cpu().numpy()
        kept = [s for s, row in zip(sources, rows) if float(row[4]) >= self.args.conf]
        if len(kept) != len(items):
            raise RuntimeError("검출 출처와 표시 항목 수가 다릅니다.")
        for item, source in zip(items, kept):
            item["detector_source"] = source

    def with_scene_distance(self, items, frame_stamp_ns, scene=None):
        """화면용 복사본: YOLO 박스 거리를 장면 처리에서 발행한 거리(Z 성분·출처)로 바꾼다(화면 = 발행).
        장면 결과가 0.3초 안 프레임일 때만, 같은 추적 ID(없으면 같은 박스)로 맞춘다. 못 맞추면 ROI 값 그대로."""
        scene = self.scene_yolo if scene is None else scene
        if scene is None or abs(scene[0] - frame_stamp_ns) > 300_000_000:
            return items
        shown = []
        for item in items:
            match = name = None
            for track_id, box, position, source, class_id in scene[1]:
                same = track_id == item["track_id"] if item["track_id"] is not None else                     all(abs(a - b) < 0.5 for a, b in zip(box, item["box_xyxy"]))
                if not same:
                    continue
                name = name or class_id
                if position[2] is not None and math.isfinite(position[2]):
                    match = (position[2], source)
                    break
            item = dict(item, depth=dict(item["depth"], z_m=match[0], status=match[1])) if match else item
            # 화면 names_ko는 등록 이름(display_class)을 YOLO 종류 대신 쓴다. detail 화면은 class_name 그대로.
            shown.append(dict(item, display_class=name) if name is not None and name != item["class_name"] else item)
        return shown

    @staticmethod
    def labeled(items):
        """화면용 복사본에만 사람 출처를 붙인다. 예: person[FT+COCO], person[COCO]."""
        return [dict(item, class_name=f"{item['class_name']}[{item['detector_source']}]")
                if item.get("detector_source") and item["class_name"] == "person" else item
                for item in items]

    def publish_image(self, color, header, items):
        """화면 창 대신 확인용 영상 토픽. 구독자가 있을 때만 그림을 만들어 비용 절감.

        사람이 보는 영상이므로 image_rotation_deg 적용 후 정방향 영상에 그린다(원본과 방향이 다를 수 있음).
        """
        canvas = color.copy()
        if self.settings["display_style"] == "names_ko":
            # YOLO 물체는 모두 이름이 있다: 상자 + 한글 이름만(확인용 토픽은 YOLO 단계라 등록 이름·장애물 없음, 예전과 같음).
            display.draw_items(canvas, items, self.painter)
        else:
            for item in self.labeled(items):
                points = [entry["center_xy"] for entry in item["observed_history"]]
                if len(points) > 1:
                    cv2.polylines(canvas, [np.asarray(points, dtype=np.int32).reshape(-1,1,2)], False, (0,220,0), 1)
                x1,y1,x2,y2 = [round(v) for v in item["box_xyxy"]]
                cv2.rectangle(canvas, (x1,y1), (x2,y2), (0,220,0), 2)
                text = f"{item['class_name']} ID:{item['track_id']} {item['confidence']:.2f} " + core.z_label(item["depth"])
                cv2.putText(canvas, text, (x1,max(16,y1-4)), cv2.FONT_HERSHEY_SIMPLEX,.45,(0,220,0),1)
        msg = self.bridge.cv2_to_imgmsg(canvas, encoding="bgr8")
        msg.header = deepcopy(header)
        self.image_pub.publish(msg)

    def update_preview(self):
        """원본과 같은 RGB+컬러Depth 창. GUI 호출은 반드시 ROS 주 스레드에서 수행.

        영상 토픽을 구독하는 외부 rqt를 우회하므로 표시용 큰 DDS 영상의 수신 손실이
        이 창에는 추가되지 않는다. 카메라→노드의 ROS 수신 문제까지 해결한 것은 아니다.
        창이 갱신되지 않으면 마지막 그림에 STALE을 표시해 현재 관측으로 오해하지 않게 한다.
        D:Depth 중첩, O:RGB 쪽 3D 분할(기본)↔2D 사각형, S:현재 동기화 묶음 저장, Q/Esc/창닫기:노드 종료.
        """
        with self.condition: packet, view = self.preview_packet, self.scene_view
        if packet is None: return True
        now = time.monotonic()
        timeout = self.settings["stale_timeout_ms"]
        # 장면 처리를 켰으면 장면 결과 묶음(영상·YOLO·장애물이 같은 프레임)으로 그린다. 장면 결과가 아직 없거나
        # stale_timeout 넘게 안 오는데 YOLO는 새로 오면 YOLO만 그리고 'SCENE STALE'을 표시한다.
        yolo_fresh = (now-packet[5])*1000 <= timeout
        scene_fresh = view is not None and (now-view["received_at"])*1000 <= timeout
        use_scene = self.settings["detections_enable"] and view is not None and (scene_fresh or not yolo_fresh)
        if use_scene:
            color, depth, items, reference, message, received_at = (view["color"], view["depth"], view["items"],
                                                                    view["reference"], view["message"], view["received_at"])
        else:
            color, depth, items, reference, message, received_at = packet
        stale = (now-received_at)*1000 > timeout
        scene_missing = self.settings["detections_enable"] and not use_scene and view is not None
        new_frame = message.frame_sequence != self.preview_sequence
        if not self.window_open:
            cv2.namedWindow(self.window_name, cv2.WINDOW_NORMAL)
            cv2.resizeWindow(self.window_name, color.shape[1]*2, color.shape[0])
            self.window_open = True
            self.get_logger().info("RGB+Depth 로컬 창 열림. D:중첩 O:3D 분할/2D 사각형 S:캡처 Q:종료")
        if new_frame or stale != self.preview_stale or self.preview_canvas is None:
            scene_yolo, preview = (view["yolo"], view["preview"]) if use_scene else (None, None)
            if new_frame:
                self.preview_shown += 1
                self.preview_scene_shown += int(use_scene)
                self.preview_times = (self.preview_times+[now])[-30:]
            fps = (len(self.preview_times)-1)/(self.preview_times[-1]-self.preview_times[0]) if len(self.preview_times)>1 else 0.
            shown = self.with_scene_distance(items, stamp_ns(message.header.stamp), scene_yolo) if use_scene else items
            # 3D 분할을 그릴 수 있는 프레임이면 YOLO 2D 박스는 오른쪽 깊이에만(왼쪽은 draw_scene이 YOLO도 3D로 그림).
            segmented = (self.preview_segments and self.settings["detections_enable"] and preview is not None and
                         preview[4] is not None and abs(preview[0] - stamp_ns(message.header.stamp)) <= 300_000_000)
            names = self.settings["display_style"] == "names_ko"
            # names_ko: 깊이 색·십자·Center Z 글씨는 그대로 두고 YOLO 상자만 한글 이름으로 따로 그린다(거리 표본 칸·지나온 선 없음).
            canvas = core.draw_frame(color, depth, [] if names else self.labeled(shown), reference, self.args,
                                     self.preview_overlay, boxes_on_left=not segmented)
            if names:
                display.draw_items(canvas, shown, self.painter,
                                   offsets=(color.shape[1],) if segmented else (0, color.shape[1]))
            if use_scene:
                self.draw_scene(canvas, stamp_ns(message.header.stamp), color.shape[1], preview)
            mode ="person WBF" if self.settings["person_fusion"] == "wbf" else "single"
            status = f"{mode} | Device:{self.device} | viewFPS:{fps:.1f} | infer+track+Z:{message.processing_ms:.1f}ms | BoT-SORT"
            cv2.putText(canvas, status, (8,23), cv2.FONT_HERSHEY_SIMPLEX,.5,(0,255,255),1)
            if stale:
                cv2.putText(canvas,"STALE - no fresh result",(8,70),cv2.FONT_HERSHEY_SIMPLEX,.7,(0,0,255),2)
            elif scene_missing:
                cv2.putText(canvas,"SCENE STALE - YOLO only",(8,70),cv2.FONT_HERSHEY_SIMPLEX,.7,(0,0,255),2)
            elif use_scene and not view["published"]:
                cv2.putText(canvas,"OLD FRAME - not published",(8,70),cv2.FONT_HERSHEY_SIMPLEX,.7,(0,140,255),2)
            self.preview_canvas, self.preview_sequence, self.preview_stale = canvas, message.frame_sequence, stale
            cv2.imshow(self.window_name, canvas)
        key = cv2.waitKey(1) & 0xFF
        if key in (ord("d"),ord("D")):
            self.preview_overlay = not self.preview_overlay
            self.preview_canvas = None  # 같은 프레임이어도 다음 화면 갱신 때 중첩을 반영.
        elif key in (ord("o"),ord("O")):
            self.preview_segments = not self.preview_segments
            self.preview_canvas = None
        elif key in (ord("s"),ord("S")):
            if stale or self.last_error:
                self.get_logger().warning("오래되거나 오류 상태인 결과는 현재 관측으로 저장하지 않습니다")
            elif self.preview_canvas is not None:
                # 원본 SDK device timestamp가 아니라 실제 ROS 촬영 header를 기록.
                record = dict(source="ROS2 real synchronized RGB-D",session_id=self.session,
                    frame_sequence=message.frame_sequence,frame_id=message.header.frame_id,
                    color_ros_stamp_ns=stamp_ns(message.header.stamp),depth_ros_stamp_ns=stamp_ns(message.depth_stamp),
                    depth_unit="meters",alignment="ROS Orbbec SW D2C with color undistortion",
                    distance_kind="camera_optical_axis_Z_ROI_estimate",processing_ms=float(message.processing_ms),
                    confidence_threshold=self.args.conf,device=self.device,model_input=640,
                    center_reference_not_object=reference,detections=items,
                    image_rotation_deg=self.rotation,
                    coordinates="upright_internal (토픽은 원본 기준)" if self.rotation else "source",
                    warning="ROI는 배경/가림을 포함할 수 있음. 안전 판정이 아님.")
                try: core.save_snapshot(Path(self.settings["snapshot_dir"]),self.preview_canvas,color,depth,record)
                except Exception as exc: self.get_logger().error(f"캡처 저장 실패: {exc}")
        try: closed = cv2.getWindowProperty(self.window_name,cv2.WND_PROP_VISIBLE)<1
        except cv2.error: closed = True
        return not (closed or key in (ord("q"),ord("Q"),27))

    def publish_status(self):
        """별도1Hz heartbeat. 결과가 없다는 것과 카메라/추론 실패를 IPC가 구분한다."""
        now = time.monotonic()
        age = (now-self.last_result_time)*1000. if self.last_result_time is not None else float("inf")
        healthy = age <= self.settings["stale_timeout_ms"] and not self.last_error
        scene_problem = ""
        if self.settings["detections_enable"]:
            scene_problem = self.last_scene_error or (self.registry_state if self.registry_state.startswith("error") else "")
            if not scene_problem and self.mount_state == "pending" and now - self.mount_pending_since > 15.:
                # 15초 넘게 추정이 안 되면 지금 어떤 장착값으로 계산 중인지 알린다(바닥이 안 보이거나 흔들림).
                c = self.obstacle_config
                using = "직전 추정값" if self.mount_result is not None else "vision.yaml 값"
                scene_problem = (f"auto_mount pending: {using} 사용 중(높이 {c.camera_height_m:.2f}m, "
                                 f"pitch {c.camera_pitch_deg:.1f}°). 바닥이 보이게 정지 필요")
        state = DiagnosticStatus(name="amr_vision", hardware_id=self.session,
            level=DiagnosticStatus.OK if healthy and not scene_problem else DiagnosticStatus.WARN,
            message="processing" if healthy and not scene_problem else
                    (self.last_error or ("result_stale" if not healthy else "scene: " + scene_problem)))
        fields = dict(session_id=self.session, device=self.device, received_pairs=self.received,
            published_frames=self.processed, dropped_waiting_pairs=self.dropped, error_frames=self.errors,
            last_result_age_ms=age, processing_ms=self.processing_ms,
            average_output_fps=self.processed/max(now-self.started,.001), tracking_resets=self.track_state["resets"])
        fields.update(display_style=self.settings["display_style"],
                      display_font=(self.painter.font_path or self.painter.problem) if self.painter is not None else "")
        fields.update(show_window=self.settings["show_window"],preview_shown_frames=self.preview_shown,
                      preview_scene_frames=self.preview_scene_shown,
                      preview_sequence=self.preview_sequence,python_executable=sys.executable,
                      virtual_environment=sys.prefix!=sys.base_prefix)
        fields.update(self.inference_details)
        fields.update(detections_enabled=self.settings["detections_enable"], image_rotation_deg=self.rotation)
        if self.settings["detections_enable"]:
            if self.cloud_worker is not None:
                fields.update(self.cloud_stats)
                fields.update(self.path_stats)
            fields.update(self.scene_stats, detections_output_fps=self.scene_stats["detections_published"]/max(now-self.started,.001),
                          registry_state=self.registry_state,
                          gallery_version=self.gallery.version if self.gallery is not None else "",
                          last_scene_error=self.last_scene_error, mount_state=self.mount_state,
                          mount_height_m=self.obstacle_config.camera_height_m,
                          mount_pitch_deg=self.obstacle_config.camera_pitch_deg,
                          mount_roll_deg=self.obstacle_config.camera_roll_deg)
            # 등록 비교: 대기 수, 마지막 비교 시간, 최근 1초 비교(crop) 수/초, 활성 장애물 추적 수, 붙인 이름 나이.
            crops, (last_t, last_crops) = self.registry_stats["registry_crops"], getattr(self, "registry_rate_prev", (now, 0))
            fields.update(self.registry_stats, registry_rate=round((crops - last_crops) / max(now - last_t, .001), 2))
            self.registry_rate_prev = (now, crops)
        state.values =[KeyValue(key=key, value=str(value)) for key,value in fields.items()]
        msg = DiagnosticArray(status=[state])
        msg.header.stamp = self.get_clock().now().to_msg()
        self.status_pub.publish(msg)

    def close(self):
        self.stop_event.set()
        with self.condition: self.condition.notify_all()
        with self.scene_condition: self.scene_condition.notify_all()
        with self.registry_condition: self.registry_condition.notify_all()
        with self.cloud_condition: self.cloud_condition.notify_all()
        self.worker.join(timeout=5.)
        for thread in (self.scene_worker, self.record_worker, self.registry_worker, self.cloud_worker):
            if thread is not None: thread.join(timeout=5.)
        if self.window_open: cv2.destroyAllWindows()


def main(args=None):
    rclpy.init(args=args)
    node = None
    try:
        node = VisionNode()
        if node.settings["show_window"]:
            # GUI 이벤트 루프와 ROS 콜백을 주 스레드에서 번갈아 처리. 추론 worker와는 분리.
            while rclpy.ok() and not node.stop_event.is_set():
                rclpy.spin_once(node,timeout_sec=.005)
                if not node.update_preview(): break
        else:
            rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        # 터미널의 Ctrl+C와 launch의 자식 SIGINT 전달이 겹칠 수 있다. 종료를 이미
        # 시작한 뒤에는 두 번째 SIGINT가 subscription 정리를 중단하지 않게 한다.
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        if node is not None:
            node.close()
            node.destroy_node()
        if rclpy.ok(): rclpy.shutdown()
