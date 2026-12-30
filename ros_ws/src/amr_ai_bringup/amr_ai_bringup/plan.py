"""AMR-02 AI 묶음 실행 계획: 어떤 묶음을 어떤 환경·명령·순서로 켤지(launch 파일과 시험이 같이 씀).

각 묶음은 지금 쓰는 터미널 명령 그대로다. 묶음마다 `bash -c 'source ai_env.bash <환경>; exec <명령>'`인 자식 프로세스로 켜서
통신 설정(Fast DDS xml·rmw·주소)과 불러온 워크스페이스가 서로 섞이지 않게 한다. 있는 launch는 고치지 않고 그대로 부른다.
"""
import re
import shlex
import time
from dataclasses import dataclass

REAL_ACS_URL = 'http://192.168.0.177/api/acs/v1/vlm/events'
RECORD_REGEX = ('^/(amr|vlm_live|amr_motor_state|amr_motion_authorized|wheel_rpm|rpm_topic_timeout|sensor_calibration|diagnostics'
                # 12/30: 주행(hana-amr-lift) 상태 글 토픽. 주행 녹화는 다음 주행 때 지워져서 AI 녹화만으로 안내를 맞춰 보게
                '|real_amr/saved_map/(route_status|velocity_status|localization_status|geometry_hold|selected_route)'
                '|real_amr/localization/(status|matcher_status|pose)|lidar_icp/status'
                '|mapex/(collision_monitor_state|safety_router/status)|frontier/path_stop_(active|target|decelerate))')
RECORD_EXCLUDE = 'image|object_labels|points'
DEFAULT_DOMAIN = '61'
DEFAULT_VISION_DEVICE = 'intel:cpu'
AI_CAMERA_PREFIX = '/ai/camera'   # camera:=driving일 때 다리 노드가 내는 토픽 앞머리(객체탐지·VLM camera_prefix)


@dataclass
class Group:
    name: str        # 로그 파일 이름(<name>.log)
    label: str       # 화면에 쓰는 이름
    env: str         # ai_env.bash 묶음 이름
    cmd: str         # 실행 명령(셸 문자열)
    delay: float     # 켜는 시각(초, launch 시작 기준)
    stop_wait: float = 20.0  # Ctrl+C 뒤 SIGTERM까지 기다리는 시간(안쪽 launch가 스스로 끄는 시간)
    pre: str = ''    # 명령 전에 할 셸 줄(환경을 부른 뒤)


def flag(text, name):
    value = str(text).strip().lower()
    if value not in ('true', 'false'):
        raise ValueError(f'{name}:=true 또는 false')
    return value == 'true'


def make_plan(args, stamp=None, run_dir=None, sysmon_script=None):
    """args: launch 인자 dict(문자열). 반환: Group 목록(켜는 순서).
    run_dir·sysmon_script(launch가 줌): record:=true일 때 상태 안내 기록·TTS 기록·CPU 기록을 그 실행 폴더에 남긴다."""
    stamp = stamp or time.strftime('%Y%m%d_%H%M%S')
    acs = args['acs'].strip().lower()
    if acs not in ('mock', 'real', 'off'):
        raise ValueError('acs:=mock / real / off')
    show = flag(args['show_window'], 'show_window')
    tts = flag(args['tts'], 'tts')
    record = flag(args['record'], 'record')
    vlm_record = flag(args['vlm_record'], 'vlm_record')
    step = float(args['step_s'])
    jetson, ipc, serial = args['jetson'], args['ipc_addr'], args['serial']
    q = shlex.quote
    camera = str(args.get('camera', 'control')).strip().lower()
    if camera not in ('control', 'driving'):
        raise ValueError('camera:=control / driving')
    domain = str(args.get('domain', DEFAULT_DOMAIN)).strip() or DEFAULT_DOMAIN
    if not domain.isdigit() or not 0 <= int(domain) <= 232:
        raise ValueError('domain:=0~232 (AMR-01 31, AMR-02 61)')
    rotate = str(args.get('camera_rotate_deg', '0')).strip() or '0'
    if rotate not in ('0', '180'):
        raise ValueError('camera_rotate_deg:=0 / 180')
    # 객체탐지 추론 장치(12/30): intel:cpu(기본) / intel:gpu(내장 GPU, GPU 실행 환경 필요) / intel:gpu.N / intel:npu
    vision_device = str(args.get('vision_device', DEFAULT_VISION_DEVICE)).strip().lower() or DEFAULT_VISION_DEVICE
    if not re.fullmatch(r'intel:(cpu|gpu(\.\d+)?|npu)', vision_device):
        raise ValueError('vision_device:=intel:cpu / intel:gpu / intel:gpu.N / intel:npu')
    # 도메인이 기본(61)이 아닐 때만 각 launch에 넘긴다(기본 명령은 전과 같게). 장치도 기본(intel:cpu)이 아닐 때만.
    dom = f' domain_id:={domain}' if domain != DEFAULT_DOMAIN else ''

    bridge = 'ros2 launch amr_camera_bridge camera_bridge.launch.py nice:=10'
    vision = f'nice -n 10 ros2 launch amr_vision vision.launch.py show_window:={str(show).lower()}'
    if vision_device != DEFAULT_VISION_DEVICE:
        vision += f' device:={vision_device}'
    if camera == 'driving':   # 주행 카메라 토픽 → 다리 노드가 /ai/camera/*로 → 객체탐지·VLM이 그것을 받음
        bridge += f' source:=driving_topics domain_id:={domain} rotate_deg:={rotate}'
        if args.get('calibration_file'):
            bridge += f' calibration_file:={q(args["calibration_file"])}'
        vision += f' camera_prefix:={AI_CAMERA_PREFIX}'
    groups = [Group('bridge', '다리 노드', 'vision', bridge, 0.0), Group('vision', '객체탐지', 'vision', vision, step)]
    vlm = (f'nice -n 10 ros2 launch vlm_bridge ipc.launch.py camera_source:=ros block_trigger:=stop '
           f'acs_serial_number:={q(serial)} peer:={q(jetson)} headless:={str(not show).lower()} '
           f'record_enable:={str(vlm_record).lower()}' + dom
           + (f' camera_prefix:={AI_CAMERA_PREFIX}' if camera == 'driving' else ''))
    if acs == 'mock':
        port = int(args['acs_mock_port'])
        groups.append(Group('acs', '가짜 ACS', 'acs',
                            f'python3 tools/acs_mock/server.py --port {port} --out "$HOME/acs_mock_{stamp[:8]}"', step))
        vlm += f' acs_url:=http://127.0.0.1:{port}/events'
    elif acs == 'real':
        vlm += f' acs_url:={q(args["acs_url"] or REAL_ACS_URL)}'
        if args['acs_token_file']:
            vlm += f' acs_token_file:={q(args["acs_token_file"])}'
    groups.append(Group('vlm', 'VLM', 'vlm', vlm, 2 * step, stop_wait=40.0))
    voice = (f'ros2 launch amr_status_voice ai_status_voice.launch.py ipc_addr:={q(ipc)} jetson_peer:={q(jetson)} '
             f'tts:={str(tts).lower()}' + dom)
    if record and run_dir:  # 12/30: 상태 안내가 끝날 때 엔진 기록(상태·안내·LLM·경고·사건), TTS가 안내마다 한 줄(받음→소리 시작·버림)
        voice += f' dump_path:={q(f"{run_dir}/status_voice_dump.jsonl")}' + (f' tts_log_path:={q(f"{run_dir}/tts.jsonl")}' if tts else '')
    groups.append(Group('voice', '상태 안내', 'voice', voice, 3 * step, stop_wait=30.0))
    if record:
        bag = f'"$HOME/bags/amr02_ai_{stamp[4:8]}_{stamp[9:15]}"'
        groups.append(Group('record', '녹화', 'voice_dds',
                            f'ros2 bag record -s mcap -o {bag} --regex {q(RECORD_REGEX)} --exclude-regex {q(RECORD_EXCLUDE)}',
                            4 * step, pre='mkdir -p "$HOME/bags"'))
        if run_dir and sysmon_script:  # 12/30: 2초마다 CPU(전체·프로세스별 순간값)·대기 압력·메모리·온도·새 커널 메시지
            groups.append(Group('sysmon', 'CPU 기록', 'voice',
                                f'python3 -u {q(sysmon_script)} --out {q(f"{run_dir}/sysmon.jsonl")}', 0.0, stop_wait=5.0))
    return groups


def shell_line(group, env_script, log_path):
    """자식 프로세스 명령. 출력은 로그 파일로, 환경 실패는 코드 97."""
    q = shlex.quote
    pre = f'{group.pre} || exit 98; ' if group.pre else ''
    return (f'exec >>{q(log_path)} 2>&1; printf "== %s %s: %s\n" "$(date "+%F %T")" {q(group.label)} {q(group.cmd)}; '
            f'source {q(env_script)} {group.env} || exit 97; {pre}exec {group.cmd}')
