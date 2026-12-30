"""amr02_ai.launch.py 실행 계획 시험(ROS 없이)."""
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from amr_ai_bringup.plan import REAL_ACS_URL, make_plan, shell_line  # noqa: E402

BASE = dict(acs='mock', record='false', vlm_record='false', tts='true', show_window='false', jetson='192.168.0.26',
            ipc_addr='192.168.0.250', serial='HA-AMR-002', acs_mock_port='18080', acs_url='', acs_token_file='', step_s='4')


def plan(**kw):
    return {g.name: g for g in make_plan({**BASE, **kw}, stamp='20261224_120102')}


def test_default_order_and_commands():
    groups = make_plan(BASE, stamp='20261224_120102')
    assert [g.name for g in groups] == ['bridge', 'vision', 'acs', 'vlm', 'voice']
    assert [g.delay for g in groups] == [0, 4, 4, 8, 12]
    p = {g.name: g for g in groups}
    assert p['bridge'].cmd == 'ros2 launch amr_camera_bridge camera_bridge.launch.py nice:=10'
    assert p['vision'].cmd == 'nice -n 10 ros2 launch amr_vision vision.launch.py show_window:=false'
    assert p['acs'].cmd == 'python3 tools/acs_mock/server.py --port 18080 --out "$HOME/acs_mock_20261224"'
    assert p['vlm'].cmd == ('nice -n 10 ros2 launch vlm_bridge ipc.launch.py camera_source:=ros block_trigger:=stop '
                            'acs_serial_number:=HA-AMR-002 peer:=192.168.0.26 headless:=true record_enable:=false '
                            'acs_url:=http://127.0.0.1:18080/events')
    assert p['voice'].cmd == ('ros2 launch amr_status_voice ai_status_voice.launch.py ipc_addr:=192.168.0.250 '
                              'jetson_peer:=192.168.0.26 tts:=true')
    assert [p[n].env for n in ('bridge', 'vision', 'acs', 'vlm', 'voice')] == ['vision', 'vision', 'acs', 'vlm', 'voice']


def test_acs_off_and_real():
    off = plan(acs='off')
    assert 'acs' not in off and 'acs_url' not in off['vlm'].cmd
    real = plan(acs='real', acs_token_file='/home/x/.config/vlm/acs_token')
    assert 'acs' not in real and f'acs_url:={REAL_ACS_URL}' in real['vlm'].cmd
    assert 'acs_token_file:=/home/x/.config/vlm/acs_token' in real['vlm'].cmd
    assert 'acs_token_file' not in plan(acs='real')['vlm'].cmd
    with pytest.raises(ValueError):
        plan(acs='yes')


def test_switches():
    p = plan(show_window='true', tts='false', vlm_record='true', record='true')
    assert p['vision'].cmd.endswith('show_window:=true')
    assert 'headless:=false' in p['vlm'].cmd and 'record_enable:=true' in p['vlm'].cmd
    assert p['voice'].cmd.endswith('tts:=false')
    r = p['record']
    assert r.env == 'voice_dds' and r.delay == 16 and r.pre == 'mkdir -p "$HOME/bags"'
    assert r.cmd.startswith('ros2 bag record -s mcap -o "$HOME/bags/amr02_ai_1224_120102" --regex ')
    with pytest.raises(ValueError):
        plan(record='1')


def test_shell_line_runs(tmp_path):
    """bash로 실제로 돌려 본다: 로그로 감, 환경 실패는 97, 명령의 따옴표가 그대로 감."""
    env_ok = tmp_path / 'env_ok.bash'
    env_ok.write_text('[[ "$1" == vision ]] || return 1\nexport GROUP_SEEN=$1\n')
    g = make_plan(BASE, stamp='20261224_120102')[0]
    g.cmd = 'printf "%s|%s\n" "$GROUP_SEEN" \'a b\''
    log = tmp_path / 'bridge.log'
    rc = subprocess.run(['bash', '-c', shell_line(g, str(env_ok), str(log))]).returncode
    text = log.read_text()
    assert rc == 0 and 'vision|a b' in text and '다리 노드' in text
    g.env = 'voice'
    assert subprocess.run(['bash', '-c', shell_line(g, str(env_ok), str(log))]).returncode == 97


def test_camera_driving_and_domain():
    """camera:=driving domain:=31(AMR-01): 다리 노드는 주행 토픽, 객체탐지·VLM은 /ai/camera, 모두 도메인 31."""
    p = plan(camera='driving', domain='31', camera_rotate_deg='180', calibration_file='/home/x/amr01 cal.json')
    assert p['bridge'].cmd == ("ros2 launch amr_camera_bridge camera_bridge.launch.py nice:=10 source:=driving_topics "
                               "domain_id:=31 rotate_deg:=180 calibration_file:='/home/x/amr01 cal.json'")
    assert p['vision'].cmd == 'nice -n 10 ros2 launch amr_vision vision.launch.py show_window:=false camera_prefix:=/ai/camera'
    assert p['vlm'].cmd.endswith(' domain_id:=31 camera_prefix:=/ai/camera acs_url:=http://127.0.0.1:18080/events')
    assert p['voice'].cmd.endswith('tts:=true domain_id:=31')


def test_camera_control_default_unchanged_and_domain_only():
    assert plan(camera='control', domain='61')['bridge'].cmd == 'ros2 launch amr_camera_bridge camera_bridge.launch.py nice:=10'
    p = plan(domain='31')
    assert p['bridge'].cmd == 'ros2 launch amr_camera_bridge camera_bridge.launch.py nice:=10'
    assert 'camera_prefix' not in p['vlm'].cmd and 'domain_id:=31' in p['vlm'].cmd and p['voice'].cmd.endswith('domain_id:=31')
    d = plan(camera='driving')
    assert 'domain_id:=61 rotate_deg:=0' in d['bridge'].cmd and 'calibration_file' not in d['bridge'].cmd
    assert 'domain_id' not in d['vlm'].cmd and 'camera_prefix:=/ai/camera' in d['vlm'].cmd
    for bad in (dict(camera='usb'), dict(domain='300'), dict(domain='x'), dict(camera_rotate_deg='90')):
        with pytest.raises(ValueError):
            plan(**bad)


def test_vision_device():
    """vision_device: 기본(intel:cpu)이면 명령 그대로, intel:gpu면 객체탐지에만 device:=intel:gpu."""
    assert 'device:=' not in plan()['vision'].cmd and 'device:=' not in plan(vision_device='intel:cpu')['vision'].cmd
    p = plan(vision_device='Intel:GPU', camera='driving', domain='31')
    assert p['vision'].cmd == ('nice -n 10 ros2 launch amr_vision vision.launch.py show_window:=false device:=intel:gpu '
                               'camera_prefix:=/ai/camera')
    assert all('device:=' not in p[n].cmd for n in ('bridge', 'vlm', 'voice'))
    assert plan(vision_device='intel:gpu.0')['vision'].cmd.endswith('device:=intel:gpu.0')
    for bad in ('gpu', 'cuda:0', 'intel:gpu;rm', 'intel:tpu'):
        with pytest.raises(ValueError):
            plan(vision_device=bad)


def test_record_extras():
    """record:=true: 녹화에 주행 상태 글 토픽, 실행 폴더에 상태 안내·TTS·CPU 기록. 끄면 전과 같음."""
    import re
    rx = re.compile(make_plan.__globals__['RECORD_REGEX'])
    for t in ('/amr/voice/text', '/amr/vision/status', '/real_amr/saved_map/route_status',
              '/real_amr/saved_map/localization_status', '/frontier/path_stop_active', '/mapex/collision_monitor_state'):
        assert rx.search(t), t
    for t in ('/camera/color/image_raw/compressed', '/map', '/tf', '/real_amr/lidar/points'):
        assert not rx.search(t), t
    groups = make_plan({**BASE, 'record': 'true'}, stamp='20261224_120102', run_dir='/r/x', sysmon_script='/s/ai_sysmon.py')
    p = {g.name: g for g in groups}
    assert p['voice'].cmd.endswith('dump_path:=/r/x/status_voice_dump.jsonl tts_log_path:=/r/x/tts.jsonl')
    assert p['sysmon'].cmd == 'python3 -u /s/ai_sysmon.py --out /r/x/sysmon.jsonl' and p['sysmon'].delay == 0
    assert 'tts_log_path' not in plan(record='true', tts='false')['voice'].cmd
    off = {g.name: g for g in make_plan(BASE, stamp='20261224_120102', run_dir='/r/x', sysmon_script='/s/ai_sysmon.py')}
    assert 'sysmon' not in off and 'dump_path' not in off['voice'].cmd


@pytest.mark.skipif(not os.path.exists('/proc/stat'), reason='리눅스 /proc 필요')
def test_sysmon_once(tmp_path):
    import json
    script = os.path.join(os.path.dirname(__file__), '..', 'scripts', 'ai_sysmon.py')
    out = tmp_path / 'sysmon.jsonl'
    subprocess.run([sys.executable, script, '--out', str(out), '--period', '0.3', '--once'], check=True, timeout=20)
    row = json.loads(out.read_text().splitlines()[0])
    assert set(row) >= {'t', 'load', 'cpu', 'psi_cpu', 'mem', 'temp_max', 'top', 'kernel'}
    assert row['mem']['total_mb'] > 0 and 0 <= row['cpu']['idle'] <= 100


def test_env_domain(tmp_path):
    """ai_env.bash voice_dds가 AI_ROS_DOMAIN_ID를 쓰는지(ROS·xml은 가짜)."""
    env_script = os.path.join(os.path.dirname(__file__), '..', 'scripts', 'ai_env.bash')
    ros = tmp_path / 'opt_ros_setup.bash'
    ros.write_text('true\n')
    ws = tmp_path / 'voice_ws' / 'install'
    ws.mkdir(parents=True)
    (ws / 'setup.bash').write_text('true\n')
    xml = tmp_path / 'ros' / 'ai_status_voice' / 'fastdds_ai_status_voice.xml'
    xml.parent.mkdir(parents=True)
    xml.write_text('<x/>')
    text = open(env_script, encoding='utf-8').read().replace('/opt/ros/jazzy/setup.bash', str(ros))
    patched = tmp_path / 'ai_env.bash'
    patched.write_text(text)
    for value, expect in (('', '61'), ('31', '31')):
        env = dict(os.environ, AI_VOICE_WS=str(tmp_path / 'voice_ws'), ROS_HOME=str(tmp_path / 'ros'))
        env.pop('AI_ROS_DOMAIN_ID', None)
        if value:
            env['AI_ROS_DOMAIN_ID'] = value
        out = subprocess.run(['bash', '-c', f'source {patched} voice_dds && echo "D=$ROS_DOMAIN_ID"'], env=env,
                             capture_output=True, text=True).stdout
        assert f'D={expect}' in out
