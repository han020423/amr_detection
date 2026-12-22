"""12/16 AMR-02 ACS 조그 녹화 뒤 고침 시험(가짜 입력, ROS 필요 없음). 녹화 전체 비교는 tools/replay_bag.py.
- 서 있는데 뒤로 사람이 지나가면 정지 안내 없음(①)
- 전진하다 앞 1.4m에서 서면 앞 장애물 정지(②), 앞 거리는 라이다·카메라 중 가까운 값(④)
- 조작 명령 후진이면 출발 대신 후진 안내(⑤)
- depth_valid=false는 이상 아님(⑧)
12/16 오후 제어 정지 토픽(/amr/safety/deceleration_stopped·emergency_stopped): 즉시 정지도 장애물 정지, '비상정지 중' 안내는 절대 안 나감
"""
import json
import os

from amr_status_voice import core

HERE = os.path.dirname(os.path.abspath(__file__))
OV = ['obstacle.near_m=1.5', 'obstacle.motion_gate=true', 'obstacle.motion_recent_s=3.0', 'obstacle.pivot_m=1.0',
      'obstacle.depth_with_lidar=true', 'obstacle.dist_hold_m=0.3', 'anomaly.depth_invalid=false', 'voice.reverse_backup=true',
      'status.same_state_hold_s=5.0', 'safety.emergency_is_obstacle=true', 'safety.stop_signal_first=true',
      'safety.idle_release_s=10.0']


def engine(ov=None):
    cfg = core.load_config(None, {k: json.loads(v) for k, v in (x.split('=', 1) for x in (OV if ov is None else ov))})
    return core.LiveEngine(cfg, None, sync_llm=True, log=lambda *a: None, people_debounce=True, min_interval_s=5.0,
                           ai_rosout_separate=True, restart_after_stop=True, stop_signal_immediate=True)


def run(steps, dur, ov=None, watch=None):
    """steps(t) → {토픽: 값}. 0.1초마다 넣고 판단. watch(t, f)로 매 판단 사실을 본다."""
    e = engine(ov)
    for i in range(int(dur * 10)):
        t = i / 10
        for tp, v in steps(t).items():
            e.feed(tp, v, t)
        e.tick(t)
        if watch:
            watch(t, e.f)
    return e


def base(t, l=0.0, r=0.0, lf=2.5, lr=1.48, cmd='idle', df=float('nan'), dv=False):
    return {'/sensor_calibration/encoder_wheel_delta': [t, l, r], '/amr/lidar_front_distance': lf, '/amr/lidar_rear_distance': lr,
            '/amr/acs_drive_command': cmd, '/amr/depth_front_distance': df, '/amr/depth_valid': dv, '/amr/depth_obstacle': False}


def test_idle_person_behind_no_stop():
    e = run(lambda t: base(t, lr=0.6 if 3 <= t < 6 else 1.48), 10)
    assert not [v for v in e.voice_log if v['kind'] == 'obstacle_stop']
    assert all(s['snap']['drive'] != 'stopped' for s in [e.status]) and 'depth_invalid' not in json.dumps(e.status_log)


def test_forward_front_stop_and_nearest():
    def s(t):
        if t < 2:
            return base(t)
        if t < 5:
            return base(t, 300, 300, lf=2.5 - (t - 2) * 0.35, cmd='forward', df=1.3, dv=True)
        return base(t, 0, 0, lf=1.4, cmd='forward', df=1.3, dv=True)
    e = run(s, 9)
    kinds = [v['kind'] for v in e.voice_log]
    assert kinds[:2] == ['start', 'obstacle_stop'], kinds
    assert e.f['obstacle']['dir'] == 'front' and e.f['obstacle']['dist_m'] == 1.3  # 카메라가 더 가까움


def test_reverse_backup_not_start():
    def s(t):
        if t < 2:
            return base(t, lr=2.5)
        return base(t, -300, -300, lr=2.5, cmd='reverse')
    e = run(s, 5)
    kinds = [v['kind'] for v in e.voice_log]
    assert kinds == ['backup'], kinds
    assert e.voice_log[0]['text_ko_tmpl'] == '로봇이 뒤로 움직이니 비켜 서 주세요.'


ES, DS = '/amr/safety/emergency_stopped', '/amr/safety/deceleration_stopped'


def no_estop(e):
    assert not [v for v in e.voice_log if v['kind'] == 'estop' or '비상정지' in v['text_ko_tmpl']], e.voice_log
    assert not [s for s in e.status_log if '비상정지' in s['tmpl_ko'] or 'emergency' in s['text']]


def forward_then_stop(t, lf=2.5, df=float('nan'), dv=False, e_from=3.0, zero_at=4.0):
    """전진 300rpm → e_from부터 즉시 정지 신호 → zero_at부터 바퀴 0. 신호는 처음부터 10Hz(평소 false)."""
    if t < 1:
        d = base(t, lf=lf, df=df, dv=dv)
    elif t < zero_at:
        d = base(t, 300, 300, lf=lf, cmd='forward', df=df, dv=dv)
    else:
        d = base(t, 0, 0, lf=lf, cmd='forward', df=df, dv=dv)
    d.update({ES: t >= e_from, DS: False})
    return d


def test_signal_lidar_05_stop_is_obstacle_not_estop():
    e = run(lambda t: forward_then_stop(t, lf=0.45), 7)
    no_estop(e)
    assert [v['kind'] for v in e.voice_log] == ['start', 'obstacle_stop']
    assert e.f['reason'] == 'obstacle_front' and e.f['obstacle']['dist_m'] == 0.5 and e.f['stop_cause'] == 'E'


def test_signal_depth_stop_front_camera_distance():
    e = run(lambda t: dict(forward_then_stop(t, lf=3.0, df=0.8, dv=True), **{'/amr/depth_obstacle': t >= 3}), 7)
    no_estop(e)
    assert e.f['reason'] == 'obstacle_front' and e.f['obstacle']['dist_m'] == 0.8 and e.f['obstacle']['src'] == 'depth'


def test_signal_true_while_wheels_turn_then_immediate():
    seen = []
    e = run(lambda t: forward_then_stop(t, lf=1.2, e_from=2.0, zero_at=4.0), 7, watch=lambda t, f: seen.append((round(t, 1), f['drive'])))
    no_estop(e)
    d = dict(seen)
    assert d[3.5] == 'moving'  # 신호 true지만 바퀴가 돌면 주행
    assert d[4.0] == 'stopped'  # 바퀴 0이 되는 그 판단에서 바로 정지(1초 확인 없음, stop_signal_immediate)
    stop = [v for v in e.voice_log if v['kind'] == 'obstacle_stop']
    assert stop and stop[0]['t'] == 4.0


def test_signal_lost_falls_back_to_estimate():
    def s(t):
        d = forward_then_stop(t, lf=1.2, e_from=99, zero_at=6.0)  # 신호는 false로 오다가 2초에 끊김(제어 노드 꺼짐)
        if t >= 2:
            d.pop(ES), d.pop(DS)
        return d
    e = run(s, 10)
    no_estop(e)
    assert e.f['stop_cause'] is None and e.f['reason'] == 'obstacle_front'  # 추정 규칙(전진 중 앞 1.2m, 바퀴 0 1초)
    assert ('sensor_lost', 'estop_stopped') in {(a['kind'], a['what']) for a in e.f['anomalies']}


def test_signal_false_operator_stop_not_obstacle():
    e = run(lambda t: dict(forward_then_stop(t, lf=1.2, e_from=99, zero_at=4.0)), 7)  # 신호 false: 사람이 키를 놓아 섬
    assert e.f['drive'] == 'idle' and not [v for v in e.voice_log if v['kind'] == 'obstacle_stop']


def test_other_devices_unchanged_estop():
    e = run(lambda t: forward_then_stop(t, lf=2.5), 7, ov=[])  # AMR-02 설정 없음: emergency_stopped는 예전처럼 비상정지
    assert e.f['reason'] == 'estop' and 'estop' in [v['kind'] for v in e.voice_log]


def test_signal_blocked_key_press_while_standing():
    """서 있는데 앞이 막힌 채 전진 키 → E(움직인 적 없음). 키 방향(앞)으로 장애물 정지, 비상정지 아님."""
    def s(t):
        d = base(t, lf=0.45, lr=2.0, cmd='forward' if 2 <= t < 4 else 'idle', df=0.5, dv=True)
        d.update({ES: t >= 2, DS: False})
        return d
    e = run(s, 6)
    no_estop(e)
    assert [v['kind'] for v in e.voice_log] == ['obstacle_stop'] and e.voice_log[0]['text_ko_tmpl'].startswith('앞에')
    assert e.f['reason'] == 'obstacle_front'


def test_signal_latched_released_after_idle_key():
    """멈춘 뒤 다시 안 움직이면 신호가 true로 남아도 조작 키 idle 10초 뒤 대기(관제가 'N분째 정지'를 계속 말하지 않음)."""
    def s(t):
        d = forward_then_stop(t, lf=1.2, e_from=3.0, zero_at=4.0)
        if t >= 5:
            d['/amr/acs_drive_command'] = 'idle'
        return d
    seen = []
    e = run(s, 40, watch=lambda t, f: seen.append((round(t, 1), f['drive'], f['reason'])))
    no_estop(e)
    d = {t: (dr, rs) for t, dr, rs in seen}
    assert d[10.0] == ('stopped', 'obstacle_front') and d[16.0][0] == 'idle' and d[39.9][0] == 'idle'
    assert not [s for s in e.status_log if s['t'] > 15.5 and '멈춰' in s['tmpl_ko']]


def test_signal_released_then_short_key_no_false_stop_then_blocked_again():
    """풀린 뒤 키를 잠깐 눌러 움직이기 시작하는 순간 '방금 멈췄습니다'가 나가지 않음. 키를 1초 넘게 눌러도 못 움직이면 다시 장애물 정지."""
    def s(t):
        d = forward_then_stop(t, lf=1.2, e_from=3.0, zero_at=4.0)
        d['/amr/acs_drive_command'] = 'forward' if t < 5 or 20 <= t < 20.3 or t >= 25 else 'idle'
        return d
    seen = []
    e = run(s, 30, watch=lambda t, f: seen.append((round(t, 1), f['drive'])))
    no_estop(e)
    d = dict(seen)
    assert d[16.0] == 'idle' and d[20.2] == 'idle' and d[22.0] == 'idle'  # 짧게 누름: 풀린 채
    assert d[24.9] == 'idle' and d[26.5] == 'stopped' and e.f['reason'] == 'obstacle_front'  # 1초 넘게 눌러도 못 움직임
