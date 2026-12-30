"""AMR-02 IPC AI 묶음 실행: 다리 노드 → 객체탐지 → (가짜 ACS) → VLM → 상태 안내·음성 → (녹화), 안내 문장 보기.

  ros2 launch amr_ai_bringup amr02_ai.launch.py                       # 기본: 가짜 ACS, 화면 없음, 음성 켬, 녹화 안 함
  ros2 launch amr_ai_bringup amr02_ai.launch.py record:=true          # 녹화판(~/bags/amr02_ai_<월일_시분초>)
  ros2 launch amr_ai_bringup amr02_ai.launch.py show_window:=true     # 화면판(객체탐지 창·VLM 창)
  인자: acs:=mock|real|off  record:=false  vlm_record:=false(VLM record_enable)  tts:=true  show_window:=false
  카메라(12/29): camera:=control(기본, 제어 8091 → /camera/*) | driving(주행 카메라 토픽 → 다리 노드 → /ai/camera/*)
                domain:=61(기본, AMR-01은 31)  camera_rotate_deg:=0(AMR-01 주행 토픽은 180)  calibration_file:=(비우면 다리 노드 기본)
  ros2 launch amr_ai_bringup amr02_ai.launch.py camera:=driving domain:=31 camera_rotate_deg:=180   # AMR-01
  객체탐지 장치(12/30): vision_device:=intel:cpu(기본) | intel:gpu(내장 GPU, GPU 실행 환경 설치 필요 — docs/install.md)

- 묶음마다 지금 터미널 명령 그대로를 `source ai_env.bash <환경>; exec <명령>` 자식 프로세스로 켠다(있는 launch는 그대로 부름).
  그래서 VLM(자기 Fast DDS xml·젯슨 peer)과 상태 안내(제어 토픽도 받는 Fast DDS xml)의 통신 설정이 섞이지 않는다.
- 터미널에는 안내 문장, 묶음이 꺼진 알림, 로그 속 오류 줄만 나온다. 나머지 출력은 ~/ai_logs/<시각>/<묶음>.log.
- Ctrl+C 한 번이면 모두 끈다(안쪽 launch가 스스로 끌 시간을 묶음마다 20~40초 준다).
- 제어(라이다·CAN·바퀴·제어 프로그램)는 켜지도 끄지도 않는다.
"""
import logging
import os
import time
from pathlib import Path

import launch.logging
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, OpaqueFunction, RegisterEventHandler, TimerAction
from launch.event_handlers import OnProcessExit, OnShutdown
from launch.substitutions import LaunchConfiguration

from amr_ai_bringup.plan import Group, make_plan, shell_line

# 화면에는 경고·오류만(launch의 "process started" 같은 알림 숨김). 안내 문장은 보기 프로세스가 이 터미널에 바로 씀.
launch.logging.launch_config.level = logging.WARNING
# 묶음이 꺼지면 아래 exited()가 쉬운 알림(로그 끝 3줄)을 낸다. launch의 긴 "process has died … cmd 'bash -c …'" 줄은 화면에서만 뺌(launch 로그 파일엔 남음).
launch.logging.launch_config.get_screen_handler().addFilter(lambda r: not str(r.msg).startswith('process has died'))

ARGS = dict(camera=('control', 'control = 제어 8091(/camera/*) / driving = 주행 카메라 토픽 → 다리 노드 → /ai/camera/*'),
            domain=('61', 'ROS 도메인(AMR-01 31, AMR-02 61). 다리 노드·객체탐지·VLM·상태 안내·녹화가 같이 씀'),
            camera_rotate_deg=('0', 'camera:=driving일 때 다리 노드 회전(0/180). 카메라가 뒤집혀 달린 AMR-01은 180'),
            calibration_file=('', 'camera:=driving일 때 보정값 파일. 비우면 ~/.config/amr_camera_bridge/camera_calibration.json'),
            vision_device=('intel:cpu', '객체탐지 추론 장치: intel:cpu / intel:gpu(내장 GPU) / intel:gpu.N / intel:npu'),
            acs=('mock', '가짜 ACS(mock, 127.0.0.1:acs_mock_port) / 실제 ACS(real) / 안 보냄(off)'),
            record=('false', 'true면 녹화(ros2 bag, 상태 안내 통신 설정, 영상 빼고, 주행 상태 글 토픽 포함) + 실행 폴더에 '
                    '상태 안내 기록(status_voice_dump.jsonl)·TTS 기록(tts.jsonl)·CPU 기록(sysmon.jsonl)'),
            vlm_record=('false', 'VLM 사진·결과 저장(VLM record_enable)'),
            tts=('true', '음성(TTS) 노드'),
            show_window=('false', '객체탐지 창·VLM 창'),
            jetson=('192.168.0.26', '젯슨 주소(VLM peer, 상태 안내 jetson_peer)'),
            ipc_addr=('192.168.0.250', 'IPC 이더넷 주소(상태 안내 통신 설정)'),
            serial=('HA-AMR-002', 'ACS 기체 번호'),
            acs_mock_port=('18080', '가짜 ACS 포트'),
            acs_url=('', 'acs:=real일 때 주소. 비우면 개발 ACS'),
            acs_token_file=('', 'acs:=real일 때 키 파일 경로(값이 아니라 경로). 비우면 ~/.config/vlm/acs_token이 있으면 그것'),
            step_s=('4', '묶음을 켜는 간격(초)'),
            log_root=('~/ai_logs', '묶음 로그 폴더'),
            voice_ws=('~/ai_status_voice_ws', '상태 안내 ws'),
            vision_ws=('~/Desktop/amr/amr_vision_int8_wbf_rag_ws', '객체탐지 ws'),
            vlm_dir=('~/Desktop/amr/vlm', 'VLM 폴더'))


def tail(path, n=3):
    try:
        return [x.rstrip()[:200] for x in Path(path).read_text(encoding='utf-8', errors='replace').splitlines()[-n:]]
    except OSError:
        return []


def setup(context):
    a = {name: LaunchConfiguration(name).perform(context).strip() for name in ARGS}
    if a['acs'].lower() == 'real' and not a['acs_token_file']:
        token = Path('~/.config/vlm/acs_token').expanduser()
        a['acs_token_file'] = str(token) if token.is_file() else ''
    stamp = time.strftime('%Y%m%d_%H%M%S')
    run = Path(a['log_root']).expanduser() / stamp
    run.mkdir(parents=True, exist_ok=True)
    share = Path(get_package_share_directory('amr_ai_bringup'))
    groups = make_plan(a, stamp, run_dir=str(run), sysmon_script=str(share / 'scripts' / 'ai_sysmon.py'))
    env_script = str(share / 'scripts' / 'ai_env.bash')
    env = {'AI_VOICE_WS': str(Path(a['voice_ws']).expanduser()), 'AI_VISION_WS': str(Path(a['vision_ws']).expanduser()),
           'AI_VLM_DIR': str(Path(a['vlm_dir']).expanduser()), 'AI_ROS_DOMAIN_ID': a['domain'] or '61'}
    console = Group('console', '안내 문장 보기', 'voice_dds',
                    f'python3 -u {share / "scripts" / "ai_console.py"} --run-dir {run} --out /proc/{os.getpid()}/fd/1',
                    max(g.delay for g in groups) + 2.0, stop_wait=5.0)
    print(f'[{time.strftime("%H:%M:%S")}] AI 켜는 중: ' + ' → '.join(g.label for g in groups + [console])
          + f' (카메라={a["camera"]}, 도메인={a["domain"]}, acs={a["acs"]}, 녹화={a["record"]}, 화면={a["show_window"]}, 음성={a["tts"]})\n'
          f'          로그 {run}/<묶음>.log. 끄기: Ctrl+C 한 번', flush=True)
    (run / 'plan.txt').write_text('\n'.join(f'{g.delay:5.1f}s {g.name} [{g.env}] {g.cmd}' for g in groups + [console]) + '\n',
                                  encoding='utf-8')
    actions = []
    for g in groups + [console]:
        log = str(run / f'{g.name}.log')
        proc = ExecuteProcess(cmd=['bash', '-c', shell_line(g, env_script, log)], name=g.name, additional_env=env,
                              output='log', sigterm_timeout=str(g.stop_wait), sigkill_timeout='10')

        def exited(event, ctx, g=g, log=log):
            if ctx.is_shutdown:
                return None
            why = {97: '환경 불러오기 실패', 98: '준비 실패'}.get(event.returncode, f'코드 {event.returncode}')

            def tell(ctx2):
                lines = '\n'.join('          | ' + x for x in tail(log))
                print(f'[{time.strftime("%H:%M:%S")}] [꺼짐] {g.label}: 끝남({why}). 로그 {log}\n{lines}', flush=True)
            # Ctrl+C는 자식에게도 바로 가서 launch가 끄기 시작하기 전에 자식이 먼저 끝날 수 있다
            # → 2초 기다렸다 알림. 그사이 끄기가 시작되면 타이머가 취소돼 알리지 않음
            return [TimerAction(period=2.0, actions=[OpaqueFunction(function=tell)])]
        actions.append(RegisterEventHandler(OnProcessExit(target_action=proc, on_exit=exited)))
        actions.append(TimerAction(period=g.delay, actions=[proc]) if g.delay > 0 else proc)

    def stopping(event, ctx):
        print(f'[{time.strftime("%H:%M:%S")}] AI 끄는 중… 모두 꺼질 때까지 기다리세요(VLM 최대 약 40초).', flush=True)
        return None
    actions.append(RegisterEventHandler(OnShutdown(on_shutdown=stopping)))
    return actions


def generate_launch_description():
    return LaunchDescription([DeclareLaunchArgument(n, default_value=d, description=t) for n, (d, t) in ARGS.items()]
                             + [OpaqueFunction(function=setup)])
