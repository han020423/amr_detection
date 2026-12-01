"""AMR 상태 안내 노드 실행.
  ros2 launch amr_status_voice status_voice.launch.py                          # 틀 문장만(LLM 없음)
  ros2 launch amr_status_voice status_voice.launch.py config:=<yaml 경로>       # 예: config/status_voice_devpc_llm.yaml
설정은 yaml에서 바꾼다(LLM 백엔드·토픽 이름·QoS·기준값).
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    default = os.path.join(get_package_share_directory('amr_status_voice'), 'config', 'status_voice.yaml')
    return LaunchDescription([
        DeclareLaunchArgument('config', default_value=default),
        Node(package='amr_status_voice', executable='status_voice_node', name='amr_status_voice', output='screen',
             parameters=[LaunchConfiguration('config')]),
    ])
