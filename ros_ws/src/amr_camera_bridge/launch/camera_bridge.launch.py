"""다리 노드 실행. 카메라를 다른 프로그램이 쥐고 있을 때 객체탐지·VLM이 받을 영상 토픽을 낸다.

  ros2 launch amr_camera_bridge camera_bridge.launch.py                       # 제어 8091 /pair (컬러+깊이) → /camera/*
  ros2 launch amr_camera_bridge camera_bridge.launch.py source:=mjpeg         # 제어 8090 MJPEG (컬러만 → VLM만)
  ... source:=mjpeg camera_info_file:=~/amr02_info.json                       # 8090이어도 camera_info를 냄(/info와 같은 JSON)
  ros2 launch amr_camera_bridge camera_bridge.launch.py source:=driving_topics domain_id:=31 rotate_deg:=180
                                                                              # 주행 카메라 토픽 → /ai/camera/* (AMR-01)
  ... url:=http://127.0.0.1:8091  rotate_deg:=180  nice:=10

source:=driving_topics
- 컬러 보정값: /camera/color/camera_info가 오면 그것, 아니면 calibration_file(비우면 ~/.config/amr_camera_bridge/camera_calibration.json).
  보정값 파일은 tools/save_amr02_calibration.py(8091 /info) 또는 tools/read_orbbec_calibration.py(카메라 SDK)로 만든다.
- 통신: fastdds_profile을 비우면 이 노드에만 쓰는 Fast DDS 설정을 켤 때 만든다(받는 버퍼 4MB, lo 참가자 포트, 공유 메모리).
  ${ROS_HOME:-~/.ros}/amr_camera_bridge/fastdds_camera_bridge_d<도메인>.xml. 도메인은 domain_id(비우면 ROS_DOMAIN_ID, 없으면 61).
source:=pair/mjpeg는 전과 같다(fastdds_profile:=<xml> 또는 환경변수 AMR_FASTDDS_PROFILE을 주면 이 노드에만 넣음, 비우면 터미널 환경 그대로).
"""
import os
from pathlib import Path

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, GroupAction, LogInfo, OpaqueFunction, SetEnvironmentVariable
from launch.substitutions import EnvironmentVariable, LaunchConfiguration
from launch_ros.actions import Node

from amr_camera_bridge.dds import write_bridge_xml

DEFAULT_CALIBRATION = "~/.config/amr_camera_bridge/camera_calibration.json"
ARGS = dict(source=("pair", "pair = 제어 8091 컬러+깊이 / mjpeg = 제어 8090 컬러만 / driving_topics = 주행 카메라 토픽"),
            url=("", "비우면 source에 따라 http://127.0.0.1:8091 또는 http://127.0.0.1:8090/stream.mjpg"),
            camera_info_file=("", "mjpeg일 때 camera_info로 낼 JSON(/info와 같은 형식). 비우면 camera_info 없음"),
            rotate_deg=("0", "다리 노드가 돌릴 각도(0/180). 카메라가 뒤집혀 달린 AMR-01 주행 토픽은 180"),
            frame_id=("camera_color_optical_frame", "네 토픽 공통 frame_id(드라이버와 같음)"),
            qos=("default", "default = 드라이버와 같은 RELIABLE / sensor_data = BEST_EFFORT"),
            nice=("", "숫자를 주면 nice -n <값>으로 실행(제어보다 낮은 우선순위)"),
            calibration_file=("", f"driving_topics: 로봇별 보정값 파일. 비우면 {DEFAULT_CALIBRATION}"),
            use_numba=("true", "driving_topics: numba가 있으면 씀(없거나 못 불러오면 numpy)"),
            domain_id=("", "driving_topics: ROS 도메인(AMR-01 31, AMR-02 61). 비우면 ROS_DOMAIN_ID, 없으면 61"))


def _node(context):
    value = lambda name: LaunchConfiguration(name).perform(context).strip()
    source = value("source")
    params = dict(source=source, url=value("url"), camera_info_file=value("camera_info_file"),
                  rotate_deg=int(value("rotate_deg")), frame_id=value("frame_id"), qos=value("qos"))
    if params["camera_info_file"]:
        params["camera_info_file"] = str(Path(params["camera_info_file"]).expanduser())
    nice = value("nice")
    prefix = f"nice -n {int(nice)}" if nice else None
    actions, logs = [], []
    profile = value("fastdds_profile")
    if source == "driving_topics":
        params.update(calibration_file=str(Path(value("calibration_file") or DEFAULT_CALIBRATION).expanduser()),
                      use_numba=value("use_numba").lower() == "true")
        domain = value("domain_id") or os.environ.get("ROS_DOMAIN_ID", "") or "61"
        if not profile:
            xml = write_bridge_xml(Path(os.environ.get("ROS_HOME", "~/.ros")).expanduser()/"amr_camera_bridge", domain)
            profile = str(xml)
            # 위 XML을 그대로 쓰게(VLM 환경의 LOCALHOST 범위·젯슨 peer는 이 노드에서만 끔)
            actions += [SetEnvironmentVariable("ROS_AUTOMATIC_DISCOVERY_RANGE", "SYSTEM_DEFAULT"),
                        SetEnvironmentVariable("ROS_STATIC_PEERS", "")]
        actions.append(SetEnvironmentVariable("ROS_DOMAIN_ID", str(int(domain))))
        logs.append(LogInfo(msg=f"[camera_bridge] 주행 카메라 토픽, 도메인 {int(domain)}, Fast DDS 설정 {profile}, "
                                f"보정값 파일 {params['calibration_file']}"))
    if profile:
        path = Path(profile).expanduser()
        if not path.is_file():
            raise RuntimeError(f"fastdds_profile 파일이 없습니다: {path}")
        actions += [SetEnvironmentVariable("RMW_IMPLEMENTATION", "rmw_fastrtps_cpp"),
                    SetEnvironmentVariable("FASTDDS_DEFAULT_PROFILES_FILE", str(path)),
                    SetEnvironmentVariable("FASTRTPS_DEFAULT_PROFILES_FILE", str(path))]
    node = Node(package="amr_camera_bridge", executable="camera_bridge", name="camera_bridge", output="screen",
                parameters=[params], prefix=prefix)
    return logs + [GroupAction(actions + [node], scoped=True)]


def generate_launch_description():
    return LaunchDescription(
        [DeclareLaunchArgument(name, default_value=default, description=text) for name, (default, text) in ARGS.items()] +
        [DeclareLaunchArgument("fastdds_profile", default_value=EnvironmentVariable("AMR_FASTDDS_PROFILE", default_value=""),
                               description="Fast DDS 프로필 xml. driving_topics에서 비우면 다리 노드용을 만듦"),
         OpaqueFunction(function=_node)])
