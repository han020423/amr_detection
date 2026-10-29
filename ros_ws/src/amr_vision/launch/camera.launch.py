"""Gemini 335L 카메라 노드만 실행한다. 모든 PC에서 같은 명령: ros2 launch amr_vision camera.launch.py

VLM(vlm_bridge)이 설치된 PC(IPC·테스트 PC·개발 PC WSL)에서는 VLM 카메라 launch를 그대로 실행한다
(VLM CAMERA_ARGS + VLM 통신 설정 — `ros2 launch vlm_bridge camera.launch.py`와 같음).
VLM이 없는 PC(노트북)에서는 amr_vision.camera_config의 복사본 값으로 드라이버를 직접 실행한다.
카메라는 한 프로그램만 열 수 있으므로 PC마다 이 명령 하나만 실행한다.
"""
from pathlib import Path

from launch import LaunchDescription
from launch.actions import IncludeLaunchDescription, LogInfo
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import PathJoinSubstitution
from launch_ros.substitutions import FindPackageShare

from amr_vision.camera_config import camera_args, vlm_launch_path


def generate_launch_description():
    vlm = vlm_launch_path()
    camera = Path(vlm).with_name("camera.launch.py") if vlm is not None else None
    if camera is not None and camera.exists():
        return LaunchDescription([
            LogInfo(msg=f"카메라: VLM 카메라 launch 사용 ({camera})"),
            IncludeLaunchDescription(PythonLaunchDescriptionSource(str(camera)))])
    args, source = camera_args()
    return LaunchDescription([
        LogInfo(msg=f"카메라: 드라이버 직접 실행, 설정 출처 {source}"),
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(PathJoinSubstitution([
                FindPackageShare("orbbec_camera"), "launch", "gemini_330_series.launch.py"])),
            launch_arguments=args.items())])
