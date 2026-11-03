"""Gemini 335L 카메라 노드만 실행한다. 모든 PC에서 같은 명령: ros2 launch amr_vision camera.launch.py

camera_rotation:=180(기본, 카메라를 뒤집어 단 AMR) / 0(바로 단 AMR). 드라이버가 컬러·깊이·camera_info를 같이 돌리므로
amr(vision.yaml image_rotation_deg 0)과 VLM은 어느 쪽이든 정방향 영상을 받는다.

VLM(vlm_bridge)이 설치된 PC(IPC·테스트 PC·개발 PC WSL)에서는 VLM 카메라 launch를 그대로 실행한다
(VLM CAMERA_ARGS + VLM 통신 설정 — `ros2 launch vlm_bridge camera.launch.py`와 같음). camera_rotation도 넘긴다.
VLM이 없는 PC(노트북 등)에서는 amr_vision.camera_config의 복사본 값으로 드라이버를 직접 실행한다.
카메라는 한 프로그램만 열 수 있으므로 PC마다 이 명령 하나만 실행한다.
"""
from pathlib import Path

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, LogInfo, OpaqueFunction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.substitutions import FindPackageShare

from amr_vision.camera_config import ROTATIONS, camera_args, vlm_launch_path


def start(context):
    rotation = LaunchConfiguration("camera_rotation").perform(context).strip()
    if rotation not in ROTATIONS:
        raise ValueError(f"camera_rotation은 {' / '.join(ROTATIONS)} 중 하나여야 합니다: {rotation!r}")
    vlm = vlm_launch_path()
    camera = Path(vlm).with_name("camera.launch.py") if vlm is not None else None
    if camera is not None and camera.exists():
        vlm_args, _ = camera_args()
        if "camera_rotation" in Path(vlm).read_text(encoding="utf-8"):
            forward = {"camera_rotation": rotation}
        elif vlm_args.get("color_rotation") == rotation:
            forward = {}
        else:
            raise RuntimeError(
                f"camera_rotation:={rotation}인데 설치된 VLM 카메라 launch({vlm})는 회전 옵션이 없고 "
                f"{vlm_args.get('color_rotation')}°로 고정입니다. VLM을 회전 옵션이 있는 버전으로 받거나, "
                "VLM 환경을 source하지 않은 터미널에서 실행하세요(드라이버 직접 실행).")
        return [LogInfo(msg=f"카메라: VLM 카메라 launch 사용 ({camera}), 회전 {rotation}°"),
                IncludeLaunchDescription(PythonLaunchDescriptionSource(str(camera)), launch_arguments=forward.items())]
    args, source = camera_args(rotation)
    return [LogInfo(msg=f"카메라: 드라이버 직접 실행, 회전 {rotation}°, 설정 출처 {source}"),
            IncludeLaunchDescription(
                PythonLaunchDescriptionSource(PathJoinSubstitution([
                    FindPackageShare("orbbec_camera"), "launch", "gemini_330_series.launch.py"])),
                launch_arguments=args.items())]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument("camera_rotation", default_value="180",
                              description="카메라 장착 방향: 180 = 뒤집어 닮(기본) / 0 = 바로 닮"),
        OpaqueFunction(function=start)])
