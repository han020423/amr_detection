"""AMR 상태 안내 노드 실행.
  ros2 launch amr_status_voice status_voice.launch.py                          # 틀 문장만(LLM 없음)
  ros2 launch amr_status_voice status_voice.launch.py config:=<yaml 경로>       # 예: config/status_voice_amr.yaml
  ... config:=<yaml> llm_server:=192.168.0.26:39511 lift_present:=true        # 12/09: 젯슨 주소·리프트형을 yaml 대신 여기서(IPC env.sh가 씀)
설정은 yaml에서 바꾼다(LLM 백엔드·토픽 이름·QoS·기준값). llm_server·lift_present는 비우면 yaml 값 그대로.
"""
import os

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, LogInfo, OpaqueFunction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def _node(context):
    params = [LaunchConfiguration('config').perform(context)]
    over = {}
    srv = LaunchConfiguration('llm_server').perform(context).strip()
    lift = LaunchConfiguration('lift_present').perform(context).strip().lower()
    if srv:
        over['llm.server'] = srv
    if lift in ('true', 'false'):
        over['lift_present'] = lift == 'true'
    if over:
        params.append(over)
    nodes = [Node(package='amr_status_voice', executable='status_voice_node', name='amr_status_voice', output='screen', parameters=params)]
    if LaunchConfiguration('tts').perform(context).strip().lower() == 'true':  # 12/15: 음성(TTS) 노드 같이 켜기(기본 꺼짐)
        try:
            tts_launch = os.path.join(get_package_share_directory('amr_voice_tts'), 'launch', 'voice_tts.launch.py')
        except Exception:  # 패키지 없음
            return nodes + [LogInfo(msg='[status_voice] tts:=true지만 amr_voice_tts 패키지가 없음 → 음성 없이')]
        args = {'enable': 'true'}
        for k in ('tts_model_dir', 'tts_melo_src', 'tts_pylib', 'tts_play_mode', 'tts_log_path'):
            v = LaunchConfiguration(k).perform(context).strip()
            if v:
                args[k.replace('tts_', '', 1) if k != 'tts_pylib' else k] = v
        nodes.append(IncludeLaunchDescription(PythonLaunchDescriptionSource(tts_launch), launch_arguments=args.items()))
    return nodes


def generate_launch_description():
    default = os.path.join(get_package_share_directory('amr_status_voice'), 'config', 'status_voice.yaml')
    return LaunchDescription([
        DeclareLaunchArgument('config', default_value=default),
        DeclareLaunchArgument('llm_server', default_value=''),
        DeclareLaunchArgument('lift_present', default_value=''),
        DeclareLaunchArgument('tts', default_value='false'),  # true면 amr_voice_tts(음성) 노드도 켬
        DeclareLaunchArgument('tts_model_dir', default_value=''),
        DeclareLaunchArgument('tts_melo_src', default_value=''),
        DeclareLaunchArgument('tts_pylib', default_value=''),
        DeclareLaunchArgument('tts_play_mode', default_value=''),
        DeclareLaunchArgument('tts_log_path', default_value=''),
        OpaqueFunction(function=_node),
    ])
