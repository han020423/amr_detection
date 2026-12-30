"""AI 상태 안내 노드(amr_status_voice) 실행 — HA-AMR-002 IPC용.

  ros2 launch amr_status_voice ai_status_voice.launch.py ipc_addr:=<IPC 이더넷 주소> jetson_peer:=<젯슨 주소>

이 노드에만 쓰는 통신 설정(제어 프로세스·VLM 설정은 건드리지 않음) — Fast DDS "G안"(12/15 IPC 실측):
  - RMW: Fast DDS(젯슨 LLM 노드와 같음 → 액션 요청이 됨), ROS_DOMAIN_ID 61(제어와 같음).
  - 같은 IPC의 Cyclone 제어 참가자(lo만 씀)와도 토픽이 통한다: 자기 주소로 127.0.0.1과 IPC 이더넷 주소를 **둘 다 알리고**,
    처음 찾을 곳으로 127.0.0.1의 참가자 인덱스 0~95 포트(제어 Cyclone MaxAutoParticipantIndex 95)와 젯슨을 적는다. SHM은 쓰지 않는다(Cyclone이 못 씀).
  - 12/15 실측(시험 전용 토픽, 150초): Cyclone 발행 → 이 설정 구독 10Hz 빠짐 0, 지연 1~2ms, 첫 수신 1.1초, 젯슨 LLM 3건 모두 0.7초.
  - 주소는 저장소에 적지 않고 launch 인자나 환경 변수(AI_SV_IPC_ADDR, AI_SV_JETSON_PEER)로 준다. 둘 다 비우면 127.0.0.1만(젯슨 LLM 없음 → 틀 문장).
  - 설정 파일은 켤 때 만든다: $ROS_HOME/ai_status_voice/fastdds_ai_status_voice.xml (ROS_HOME 기본 ~/.ros).
번역: translate_model(번역 모델 폴더), translate_pylib(ctranslate2·sentencepiece가 있는 폴더, VLM 쪽 것)을 이 노드 PYTHONPATH에만 더한다.
음성(12/15): tts:=true면 amr_voice_tts 노드도 같은 통신 설정으로 켠다(기본 꺼짐). 모델·MeloTTS 소스·글 처리 패키지는 ~/ai_status_voice/tts 아래.
"""
import os

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, GroupAction, IncludeLaunchDescription, LogInfo, OpaqueFunction, SetEnvironmentVariable
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from ament_index_python.packages import get_package_share_directory

NS = 'http://www.eprosima.com/XMLSchemas/fastRTPS_Profiles'
MAX_INDEX = 95  # 제어 Cyclone MaxAutoParticipantIndex와 같게


def fastdds_xml(ipc_addr, jetson_peer, domain_id=61):
    addrs = ['127.0.0.1'] + ([ipc_addr] if ipc_addr else [])
    white = ''.join(f'<address>{a}</address>' for a in addrs)
    loc = ''.join(f'<locator><udpv4><address>{a}</address></udpv4></locator>' for a in addrs)
    base = 7400 + 250 * int(domain_id) + 10  # 메타 유니캐스트 포트(참가자 인덱스 i → base + 2i)
    peers = ''.join(f'<locator><udpv4><address>127.0.0.1</address><port>{base + 2 * i}</port></udpv4></locator>' for i in range(MAX_INDEX + 1))
    if jetson_peer:
        peers += f'<locator><udpv4><address>{jetson_peer}</address></udpv4></locator>'
    return (f'<?xml version="1.0" encoding="utf-8"?>\n<!-- ai_status_voice.launch.py가 만든 파일(고치지 말 것) -->\n<profiles xmlns="{NS}">\n'
            f'  <transport_descriptors><transport_descriptor><transport_id>ai_sv_udp</transport_id><type>UDPv4</type>'
            f'<interfaceWhiteList>{white}</interfaceWhiteList></transport_descriptor></transport_descriptors>\n'
            f'  <participant profile_name="ai_status_voice" is_default_profile="true"><rtps>\n'
            f'    <defaultUnicastLocatorList>{loc}</defaultUnicastLocatorList>\n'
            f'    <builtin><metatrafficUnicastLocatorList>{loc}</metatrafficUnicastLocatorList><initialPeersList>{peers}</initialPeersList></builtin>\n'
            f'    <userTransports><transport_id>ai_sv_udp</transport_id></userTransports><useBuiltinTransports>false</useBuiltinTransports>\n'
            f'  </rtps></participant>\n</profiles>\n')


def _node(context):
    a = lambda n: LaunchConfiguration(n).perform(context).strip()  # noqa: E731
    ipc_addr, jetson, domain = a('ipc_addr'), a('jetson_peer'), a('domain_id')
    model, pylib = os.path.expanduser(a('translate_model')), os.path.expanduser(a('translate_pylib'))
    over = {'lift_present': a('lift_present').lower() == 'true'}
    if a('dump_path'):  # 12/30: 끝날 때 엔진 기록(상태·안내·LLM·경고·사건)을 jsonl 한 줄로. 묶음 실행 record:=true가 줌
        over['dump_path'] = os.path.expanduser(a('dump_path'))
    logs = []
    if model and os.path.isfile(os.path.join(model, 'model.bin')):
        over['ko.translate_model'] = model
    else:
        over['ko.translate_model'] = ''
        logs.append(LogInfo(msg=f'[ai_status_voice] 번역 모델 없음({model}) → 한국어는 틀 문장'))
    if not (ipc_addr and jetson):
        logs.append(LogInfo(msg='[ai_status_voice] ipc_addr·jetson_peer 없음 → 127.0.0.1만(젯슨 LLM 없이 틀 문장)'))
        ipc_addr, jetson = '', ''
    d = os.path.join(os.environ.get('ROS_HOME', os.path.expanduser('~/.ros')), 'ai_status_voice')
    os.makedirs(d, exist_ok=True)
    xml = os.path.join(d, 'fastdds_ai_status_voice.xml')
    with open(xml, 'w', encoding='utf-8') as f:
        f.write(fastdds_xml(ipc_addr, jetson, domain))
    env = {'RMW_IMPLEMENTATION': 'rmw_fastrtps_cpp', 'ROS_DOMAIN_ID': domain,
           'ROS_AUTOMATIC_DISCOVERY_RANGE': 'SYSTEM_DEFAULT', 'ROS_STATIC_PEERS': '',  # 위 XML을 그대로 쓰게
           'FASTRTPS_DEFAULT_PROFILES_FILE': xml, 'FASTDDS_DEFAULT_PROFILES_FILE': xml}
    if os.path.isdir(pylib):
        env['PYTHONPATH'] = pylib + os.pathsep + os.environ.get('PYTHONPATH', '')
    logs.append(LogInfo(msg=f'[ai_status_voice] Fast DDS 설정 {xml} (주소 127.0.0.1{"·" + ipc_addr if ipc_addr else ""}, 젯슨 {jetson or "없음"})'))
    nodes = [Node(package='amr_status_voice', executable='status_voice_node', name='amr_status_voice', output='screen',
                  parameters=[a('config'), over], additional_env=env)]
    if a('tts').lower() == 'true':  # 12/15: 음성 노드(amr_voice_tts)도 같은 통신 설정으로(번역 PYTHONPATH는 빼고)
        try:
            tts_launch = os.path.join(get_package_share_directory('amr_voice_tts'), 'launch', 'voice_tts.launch.py')
        except Exception:
            return logs + nodes + [LogInfo(msg='[ai_status_voice] tts:=true지만 amr_voice_tts 패키지가 없음 → 음성 없이')]
        dds = [SetEnvironmentVariable(k, v) for k, v in env.items() if k != 'PYTHONPATH']
        args = {'enable': 'true', 'model_dir': a('tts_model_dir'), 'melo_src': a('tts_melo_src'), 'tts_pylib': a('tts_pylib'),
                'play_mode': a('tts_play_mode'), 'log_path': a('tts_log_path')}
        nodes.append(GroupAction(dds + [IncludeLaunchDescription(PythonLaunchDescriptionSource(tts_launch), launch_arguments=args.items())]))
    return logs + nodes


def generate_launch_description():
    share = get_package_share_directory('amr_status_voice')
    return LaunchDescription([
        DeclareLaunchArgument('config', default_value=os.path.join(share, 'config', 'status_voice_amr02.yaml')),
        DeclareLaunchArgument('lift_present', default_value='false'),
        DeclareLaunchArgument('domain_id', default_value='61'),
        DeclareLaunchArgument('ipc_addr', default_value=os.environ.get('AI_SV_IPC_ADDR', '')),
        DeclareLaunchArgument('jetson_peer', default_value=os.environ.get('AI_SV_JETSON_PEER', '')),
        DeclareLaunchArgument('translate_model', default_value='~/ai_status_voice/models/quickmt_en_ko_voice_ft3_20261214'),
        DeclareLaunchArgument('translate_pylib', default_value='~/hana-vlm-integration/2_vlm_IPC/.pylib/translate'),
        DeclareLaunchArgument('tts', default_value='false'),  # true면 음성(TTS) 노드도 켬
        DeclareLaunchArgument('tts_model_dir', default_value='~/ai_status_voice/tts/melo_kr_ov'),
        DeclareLaunchArgument('tts_melo_src', default_value='~/ai_status_voice/tts/melo_src'),
        DeclareLaunchArgument('tts_pylib', default_value='~/ai_status_voice/tts/pylib'),
        DeclareLaunchArgument('tts_play_mode', default_value='pw-play'),
        DeclareLaunchArgument('tts_log_path', default_value=''),
        DeclareLaunchArgument('dump_path', default_value=''),  # 비우면 기록 안 함(설정 파일 값)
        OpaqueFunction(function=_node),
    ])
