"""AMR-02 다리 노드 실행. 제어 카메라 프로그램이 카메라를 쥐고 있을 때 /camera/* 토픽을 대신 낸다.

  ros2 launch amr_camera_bridge camera_bridge.launch.py                       # 8091 /pair (제어 수정 후, 컬러+깊이)
  ros2 launch amr_camera_bridge camera_bridge.launch.py source:=mjpeg         # 8090 MJPEG (제어 수정 전, 컬러만 → VLM만)
  ... source:=mjpeg camera_info_file:=~/amr02_info.json                       # 8090이어도 camera_info를 냄(/info와 같은 JSON)
  ... url:=http://127.0.0.1:8091  rotate_deg:=180  nice:=10

제어 토픽도 받는 통신 설정(Fast DDS 프로필)은 다음 단계. 지금은 fastdds_profile:=<xml>(또는 환경변수 AMR_FASTDDS_PROFILE)을 주면
이 노드에만 RMW_IMPLEMENTATION=rmw_fastrtps_cpp와 FASTDDS_DEFAULT_PROFILES_FILE을 넣는다. 비우면 터미널 환경 그대로.
"""
from pathlib import Path

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, GroupAction, OpaqueFunction, SetEnvironmentVariable
from launch.substitutions import EnvironmentVariable, LaunchConfiguration
from launch_ros.actions import Node

ARGS = dict(source=("pair", "pair = 8091 컬러+깊이 / mjpeg = 8090 컬러만"),
            url=("", "비우면 source에 따라 http://127.0.0.1:8091 또는 http://127.0.0.1:8090/stream.mjpg"),
            camera_info_file=("", "mjpeg일 때 camera_info로 낼 JSON(/info와 같은 형식). 비우면 camera_info 없음"),
            rotate_deg=("0", "다리 노드가 더 돌릴 각도(0/180). 제어 프로그램이 뒤집힌 영상을 그대로 낼 때만 180"),
            frame_id=("camera_color_optical_frame", "네 토픽 공통 frame_id(드라이버와 같음)"),
            qos=("default", "default = 드라이버와 같은 RELIABLE / sensor_data = BEST_EFFORT"),
            nice=("", "숫자를 주면 nice -n <값>으로 실행(제어보다 낮은 우선순위)"))


def _node(context):
    value = lambda name: LaunchConfiguration(name).perform(context).strip()
    params = dict(source=value("source"), url=value("url"), camera_info_file=value("camera_info_file"),
                  rotate_deg=int(value("rotate_deg")), frame_id=value("frame_id"), qos=value("qos"))
    if params["camera_info_file"]:
        params["camera_info_file"] = str(Path(params["camera_info_file"]).expanduser())
    nice = value("nice")
    prefix = f"nice -n {int(nice)}" if nice else None
    actions = []
    profile = value("fastdds_profile")
    if profile:
        path = Path(profile).expanduser()
        if not path.is_file():
            raise RuntimeError(f"fastdds_profile 파일이 없습니다: {path}")
        actions = [SetEnvironmentVariable("RMW_IMPLEMENTATION", "rmw_fastrtps_cpp"),
                   SetEnvironmentVariable("FASTDDS_DEFAULT_PROFILES_FILE", str(path)),
                   SetEnvironmentVariable("FASTRTPS_DEFAULT_PROFILES_FILE", str(path))]
    node = Node(package="amr_camera_bridge", executable="camera_bridge", name="camera_bridge", output="screen",
                parameters=[params], prefix=prefix)
    return [GroupAction(actions + [node], scoped=True)]


def generate_launch_description():
    return LaunchDescription(
        [DeclareLaunchArgument(name, default_value=default, description=text) for name, (default, text) in ARGS.items()] +
        [DeclareLaunchArgument("fastdds_profile", default_value=EnvironmentVariable("AMR_FASTDDS_PROFILE", default_value=""),
                               description="제어 토픽도 받는 Fast DDS 프로필 xml(다음 단계). 비우면 터미널 환경 그대로"),
         OpaqueFunction(function=_node)])
