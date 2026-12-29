"""INT8 CPU + 사람 WBF 결합 + 깊이 장애물·등록 물체 검색(선택) 전달본 기본값.

설치 위치의 두 INT8 IR(기존 5종, COCO)을 OpenVINO CPU로 연다. 사람은 두 모델 결과를
WBF로 합치고 나머지4종은 기존 모델 결과를 쓴다. person_fusion:=off이면 기존 단독과 같다.
카메라 토픽·깊이·추적·결과 메시지는 기존 프로그램과 같은 구성을 사용한다.

카메라 방향(image_rotation_deg)은 장착에 따라 고정이므로 vision.yaml에서만 정한다.
설정 파일은 컴퓨터 이름으로 고른다(amr_vision/robot_config.py: 리프트형 vision.yaml, 컨베이어형 vision_conveyor.yaml).
params_file:=<파일>을 주면 그 파일을 쓴다. 컴퓨터 이름과 무관하게 정하려면 AMR_ROBOT=lift 또는 conveyor.
장면 기능은 vision.yaml에서 켜거나 아래 인자로 덮어쓴다(비우면 vision.yaml 값):
  detections_enable:=true  registry_enable:=true  registry_threshold:=0.xx  record_enable:=true
화면 표시(창·확인용 영상 토픽): display_style:=names_ko(기본, 이름 있는 물체만 상자+한글 이름) 또는 detail(예전 상세 표시)
카메라 토픽 앞머리(12/29): camera_prefix:=/ai/camera 이면 <앞머리>/color/image_raw·/color/camera_info·/depth/image_raw·
/depth/camera_info를 받는다(다리 노드 source:=driving_topics 출력). 비우면 vision.yaml 값(/camera/...). VLM camera_prefix와 같은 뜻.
"""
from pathlib import Path
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, LogInfo, RegisterEventHandler, EmitEvent, OpaqueFunction
from launch.conditions import IfCondition
from launch.event_handlers import OnProcessExit
from launch.events import Shutdown
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare
from launch_ros.parameter_descriptions import ParameterValue

from amr_vision.robot_config import LABELS, select

# 비어 있지 않을 때만 vision.yaml을 덮어쓰는 장면 인자와 형식.
SCENE_OVERRIDES = dict(detections_enable=bool, registry_enable=bool, record_enable=bool, obstacle_boxes_enable=bool, obstacle_points_enable=bool,
                       registry_threshold=float, registry_path=str, embedding_model_path=str,
                       embedding_device=str, record_dir=str, registry_max_crops=int, registry_max_rate_hz=float,
                       display_style=str, display_font_path=str)


def shutdown_if_running(context):
    """Ctrl+C 종료와 노드 종료 이벤트가 겹쳐 중복 Shutdown이 발생하지 않게 한다."""
    return [] if context.is_shutdown else [EmitEvent(event=Shutdown(reason="객체·거리·추적 노드 종료"))]


def as_type(name, text, kind):
    if kind is bool:
        if text.lower() not in ("true", "false"):
            raise ValueError(f"{name}:=true 또는 false")
        return text.lower() == "true"
    return kind(text)


def choose_params(context):
    """params_file:=가 있으면 그 파일, 없으면 컴퓨터 이름·AMR_ROBOT으로 고른 파일. 반환: (경로, 화면에 낼 문장 목록)."""
    given = LaunchConfiguration("params_file").perform(context).strip()
    if given:
        path, lines = Path(given).expanduser(), [f"설정 파일(직접 지정): {given}"]
    else:
        robot, name, reason, warning = select()
        path = Path(get_package_share_directory("amr_vision")) / "config" / name
        lines = [f"로봇: {LABELS[robot]}({reason}), 설정 파일: {name}"] + ([f"주의: {warning}"] if warning else [])
    if not path.is_file():
        raise RuntimeError(f"설정 파일이 없습니다: {path}. colcon build를 다시 실행했는지 확인하세요.")
    return str(path), lines


def vision_node(context):
    params_file, lines = choose_params(context)
    overrides = {}
    prefix = LaunchConfiguration("camera_prefix").perform(context).strip().rstrip("/")
    if prefix:
        if not prefix.startswith("/"):
            raise ValueError(f"camera_prefix는 /로 시작: {prefix!r}")
        overrides.update(color_topic=f"{prefix}/color/image_raw", depth_topic=f"{prefix}/depth/image_raw",
                         color_info_topic=f"{prefix}/color/camera_info", depth_info_topic=f"{prefix}/depth/camera_info")
        lines.append(f"카메라 토픽: {prefix}/color/image_raw 등")
    for name, kind in SCENE_OVERRIDES.items():
        text = LaunchConfiguration(name).perform(context).strip()
        if text:
            overrides[name] = as_type(name, text, kind)
    # numpy(OpenBLAS)·PyTorch(OpenMP) 스레드를 1개로 제한한다. 장애물 계산(프레임당 약 6ms)에서 여러 스레드가
    # 바쁘게 대기하며 CPU를 잡아먹었다(2026-10-22 WSL: 시스템 CPU 90%→51%, YOLO 14.5→14.6Hz·detections 9.9Hz 그대로).
    # YOLO 추론(OpenVINO)은 자체 스레드를 쓰므로 영향 없음. 되돌리려면 additional_env 줄을 지운다.
    node = Node(package="amr_vision", executable="vision_node", name="amr_vision", output="screen",
        additional_env={"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1"},
        parameters=[params_file,
            {"model_path": ParameterValue(LaunchConfiguration("model_path"), value_type=str),
             "coco_model_path": ParameterValue(LaunchConfiguration("coco_model_path"), value_type=str),
             "person_fusion": ParameterValue(LaunchConfiguration("person_fusion"), value_type=str),
             "device": ParameterValue(LaunchConfiguration("device"), value_type=str),
             "backend": ParameterValue(LaunchConfiguration("backend"), value_type=str),
             "ov_precision": ParameterValue(LaunchConfiguration("ov_precision"), value_type=str),
             "show_window": ParameterValue(LaunchConfiguration("show_window"), value_type=bool)},
            overrides])
    # Q/창닫기로 노드가 종료되면 이 launch가 시작한 카메라도 정상 종료한다.
    # 다른 터미널/서비스에서 실행된 카메라에는 영향을 주지 않는다.
    return [*(LogInfo(msg=line) for line in lines), node, RegisterEventHandler(OnProcessExit(target_action=node,
        on_exit=[OpaqueFunction(function=shutdown_if_running)]))]


def generate_launch_description():
    share = Path(get_package_share_directory("amr_vision"))
    return LaunchDescription([
        DeclareLaunchArgument("model_path", default_value=str(share / "models/epoch22_int8_openvino_model")),
        DeclareLaunchArgument("coco_model_path", default_value=str(share / "models/yolo11s_coco_int8_openvino_model")),
        DeclareLaunchArgument("person_fusion", default_value="wbf", description="wbf: 사람 두 모델 결합 / off: 기존 단독"),
        DeclareLaunchArgument("device", default_value="intel:cpu"),
        DeclareLaunchArgument("backend", default_value="openvino"),
        DeclareLaunchArgument("ov_precision", default_value="auto"),
        DeclareLaunchArgument("params_file", default_value="",
                              description="설정 파일. 비우면 컴퓨터 이름으로 리프트형·컨베이어형을 고름"),
        DeclareLaunchArgument("start_camera", default_value="false"),
        DeclareLaunchArgument("camera_rotation", default_value="180",
                              description="start_camera일 때 카메라 장착 방향: 180 = 뒤집어 닮(기본) / 0 = 바로 닮"),
        DeclareLaunchArgument("show_window", default_value="false"),
        DeclareLaunchArgument("camera_prefix", default_value="",
                              description="카메라 토픽 앞머리(예: /ai/camera). 비우면 vision.yaml 값(/camera/...)"),
        *[DeclareLaunchArgument(name, default_value="", description="비우면 vision.yaml 값")
          for name in SCENE_OVERRIDES],
        # IPC에서 이미 카메라 토픽을 발행하면 false 유지. true일 때만 공식 드라이버를
        # 함께 시작한다. 동일 장치를 두 노드가 동시에 열지 않도록 선택적으로 구성.
        # 카메라 설정은 camera.launch.py → amr_vision.camera_config(원본은 VLM CAMERA_ARGS).
        IncludeLaunchDescription(PythonLaunchDescriptionSource(PathJoinSubstitution([
            FindPackageShare("amr_vision"), "launch", "camera.launch.py"])),
            launch_arguments={"camera_rotation": LaunchConfiguration("camera_rotation")}.items(),
            condition=IfCondition(LaunchConfiguration("start_camera"))),
        OpaqueFunction(function=vision_node)])
