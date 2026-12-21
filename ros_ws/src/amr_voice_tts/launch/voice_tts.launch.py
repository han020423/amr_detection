"""상태 안내 음성(TTS) 노드 실행. 기본은 꺼짐 — 켜려면 enable:=true.

  ros2 launch amr_voice_tts voice_tts.launch.py enable:=true
     [model_dir:=~/amr_voice_tts/models/melo_kr_ov] [melo_src:=<MeloTTS 소스>] [tts_pylib:=<글 처리 패키지 폴더들, : 로 구분>]
     [play_mode:=pw-play|file|none] [output_dir:=/tmp/amr_voice_tts_out] [log_path:=]
상태 안내 노드 launch에서도 tts:=true로 함께 켤 수 있다(amr_status_voice status_voice.launch.py).
DDS(도메인·RMW·Fast DDS 설정)는 이 launch를 부르는 터미널 환경을 그대로 쓴다(상태 안내 노드와 같게).
"""
import os

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, LogInfo, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from ament_index_python.packages import get_package_share_directory


def _node(context):
    a = lambda n: LaunchConfiguration(n).perform(context).strip()  # noqa: E731
    if a('enable').lower() != 'true':
        return [LogInfo(msg='[amr_voice_tts] 꺼짐(enable:=true로 켬)')]
    share = get_package_share_directory('amr_voice_tts')
    env = {}
    extra = [os.path.expanduser(p) for p in a('tts_pylib').split(':') if p.strip()]
    if extra:
        env['PYTHONPATH'] = os.pathsep.join(extra + [os.environ.get('PYTHONPATH', '')])
    params = {'model_dir': os.path.expanduser(a('model_dir')), 'melo_src': os.path.expanduser(a('melo_src')),
              'play_mode': a('play_mode'), 'output_dir': a('output_dir'), 'log_path': a('log_path'),
              'prewarm_file': os.path.join(share, 'config', 'prewarm_ko.txt') if a('prewarm').lower() == 'true' else ''}
    return [Node(package='amr_voice_tts', executable='voice_tts_node', name='amr_voice_tts', output='screen',
                 parameters=[os.path.join(share, 'config', 'voice_tts.yaml'), params], additional_env=env)]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('enable', default_value='false'),
        DeclareLaunchArgument('model_dir', default_value='~/amr_voice_tts/models/melo_kr_ov'),
        DeclareLaunchArgument('melo_src', default_value='~/amr_voice_tts/melo_src'),
        DeclareLaunchArgument('tts_pylib', default_value=''),
        DeclareLaunchArgument('play_mode', default_value='pw-play'),
        DeclareLaunchArgument('output_dir', default_value='/tmp/amr_voice_tts_out'),
        DeclareLaunchArgument('log_path', default_value=''),
        DeclareLaunchArgument('prewarm', default_value='true'),
        OpaqueFunction(function=_node),
    ])
