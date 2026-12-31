"""12/21 자율주행 bag 두 개 뒤 고침 시험(제어 표 route_status 값 그대로, ROS 필요 없음). 녹화 재생 비교는 RESULT_20261221_map_fix.md.
① 단계 표·출발 ② STOPPING 1초 미룸·안전 제동 ③ 주행 끝난 뒤 구동기 감시 시간 초과 ④ 모터 actual로 바퀴 ⑤ 사실 글 ⑥ 새 주행 사건 끊기
⑦ 취소 중복 ⑧ 취소 안내 ⑨ ROTATING 회전 안내 ⑩ 경로 제동 장애물 안내 ⑪ 장애물 반복 안내 15초·3번
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_amr02_1216 as J  # noqa: E402
from amr_status_voice import core  # noqa: E402

AMR01 = ['map_profile=true', 'voice.speak_only_if_moving=true', 'voice.retry_repeat_s=5.0', 'voice.ko_split=true',
         'drive.motor_actual_fallback=true', 'voice.interval_s.3=15', 'voice.obstacle_repeat_gap_s=2.0', 'voice.obstacle_cause_gone_s=3.0']
RS, MOTOR = '/real_amr/saved_map/route_status', '/amr_motor_state'


def run(steps, dur, ov=AMR01, watch=None):
    cfg = core.load_config(None, {k: json.loads(v) for k, v in (x.split('=', 1) for x in ov)})
    e = core.LiveEngine(cfg, None, lift_present=False, sync_llm=True, log=lambda *a: None, people_debounce=True, min_interval_s=5.0,
                        ai_rosout_separate=True, restart_after_stop=True, stop_signal_immediate=True)
    for i in range(int(dur * 10)):
        t = round(i / 10, 1)
        for tp, v in steps(t).items():
            e.feed(tp, v, t)
        e.tick(t)
        if watch:
            watch(t, e.f)
    return e


def st(phase, busy=True, message='', rpm=0.0, power='awake', status='ARMED', latched=False, waypoints=3):
    """route_status(250ms) + amr_motor_state(100ms, actual은 구동기 raw 부호: 왼쪽 반대). 엔코더 토픽 없음."""
    return {RS: {'phase': phase, 'busy': busy, 'message': message, 'retry_count': 0, 'power_state': power, 'waypoints': waypoints},
            MOTOR: {'status': status, 'armed': True, 'fault': False, 'timeout_latched': latched, 'actual': [-rpm, rpm], 'applied': [-rpm, rpm]}}


def drive_seq(t, t0=2.0):
    """EDITING → WAKING → PLANNING → STOPPING(0.1초) → VALIDATING → RUNNING → STOPPING → ROTATING → STOPPING → VALIDATING → RUNNING → ARRIVED."""
    if t < t0:
        return st('EDITING', False, '출발 대기 · 경유지 3개 · 시작 버튼을 눌러야 출발합니다')
    x = t - t0
    seq = [(0.5, 'WAKING', 0), (1.0, 'PLANNING', 0), (1.1, 'STOPPING', 0), (1.3, 'VALIDATING', 0), (6.0, 'RUNNING', 300),
           (6.3, 'STOPPING', 0), (9.0, 'ROTATING', 200), (9.3, 'STOPPING', 0), (9.5, 'VALIDATING', 0), (14.0, 'RUNNING', 300),
           (14.4, 'STOPPING', 0)]
    for end, ph, rpm in seq:
        if x < end:
            msg = '다음 정지 지점까지 2.40 m' if ph == 'RUNNING' else ('정지 확인 완료 · 제자리 방향 정렬 중' if ph == 'ROTATING' else '실제 정지 확인 중')
            return st(ph, True, msg, rpm)
    return st('ARRIVED', False, '최종 목적지 도착', 0, power='asleep')


def kinds(e):
    return [v['kind'] for v in e.voice_log]


def test_1_2_phases_start_once_no_transition_stops():
    seen = []
    e = run(drive_seq, 20, watch=lambda t, f: seen.append(f['drive']))
    assert 'unknown' not in seen[25:]  # WAKING·VALIDATING·EDITING을 앎
    assert kinds(e).count('start') == 1 and kinds(e).index('start') < kinds(e).index('rotate') < kinds(e).index('arrive')
    assert not [x for x in e.fb.events if x['kind'] == 'stop']  # 구간 전환 STOPPING은 정지 사건 아님
    assert core.engine4.T.public('start', e.f, 'ko') == '출발합니다. 주의해 주세요.'


def test_1_unknown_new_phase_does_not_break_start():
    def s(t):
        d = drive_seq(t)
        if d[RS]['phase'] == 'VALIDATING':
            d[RS]['phase'] = 'SOMETHING_NEW'  # 표에 없는 새 단계(busy)
        return d
    e = run(s, 10)
    assert kinds(e).count('start') == 1


def test_2_brake_quick_resume_no_voice_long_brake_voice():
    def s(t, brake_len=0.2, front=False, resume=None):
        if t < 2 or (resume is not None and t >= 2 + resume):
            return st('RUNNING', True, '다음 정지 지점까지 2.0 m', 300)
        if t < 2 + brake_len:
            d = st('STOPPING', True, 'SLAM 경로 안전 제동 · 정지 확인 중', 0)
        else:
            d = st('REPLANNING', True, '자동 재계획 대기 · SLAM 경로 안전 제동 · 정지·위치·모터 상태 확인 중', 0)
        d['/frontier/path_stop_active'] = True
        d['/frontier/front_stop_active'] = front and t >= 2.4
        return d
    e = run(lambda t: s(t, resume=0.7), 6)  # 제동 뒤 1초 안에 다시 달림 → 안내 없음
    assert 'obstacle_stop' not in kinds(e) and [x for x in e.fb.events if x['kind'] == 'stop' and x['detail'] == 'path brake']
    # 12/30 바뀜: 제동 0.2초 뒤 재계획 대기로 바뀌어도 바퀴가 1초 넘게 서 있으면 안내(15:47 테스트 15:53 사람 앞 정지, 예전에는 안내 없음)
    e = run(lambda t: s(t), 6)
    v = [x for x in e.voice_log if x['kind'] == 'obstacle_stop']
    assert len(v) == 1 and 2.9 <= v[0]['t'] <= 3.2, [(x['t'], x['kind']) for x in e.voice_log]
    e = run(lambda t: s(t, brake_len=2.0), 6)  # 1초 넘게 서 있음
    assert kinds(e).count('obstacle_stop') == 1 and e.voice_log[-1]['text_ko_tmpl'] == '앞에 장애물이 있어 멈췄습니다. 길을 비워 주세요.'
    e = run(lambda t: s(t, front=True), 6)  # 재계획 중 근접 보호 침범
    assert kinds(e).count('obstacle_stop') == 1


def test_3_watchdog_after_arrival_not_fault_but_while_driving_fault():
    def after(t):
        return st('ARRIVED', False, '최종 목적지 도착', 0, power='asleep', status='WATCHDOG_TIMEOUT' if t >= 3 else 'ARMED', latched=t >= 3)
    e = run(after, 6)
    assert 'motor_fault' not in kinds(e) and e.f['motor_fault'] is None

    def driving(t):
        return st('RUNNING', True, '다음 정지 지점까지 2.0 m', 300, status='WATCHDOG_TIMEOUT' if t >= 3 else 'ARMED', latched=t >= 3)
    e = run(driving, 6)
    assert 'motor_fault' not in kinds(e) and 'fault_stop' in kinds(e)  # 12/21 고장 bag: 주행 중 감시 시간 초과 = RPM 입력 끊김 고장 정지
    assert e.f['reason'] == 'fault_rpm'


def test_4_motor_actual_as_wheels():
    e = run(lambda t: st('RUNNING', True, '', 300), 2)
    enc = e.inp.get('encoder', 1.9)
    assert enc[1:] == [300.0, 300.0] and e.f['drive'] == 'moving'  # 왼쪽 raw -300 → 전진 기준 +300
    old = run(lambda t: st('RUNNING', True, '', 300), 2, ov=['map_profile=true'])
    assert old.inp.get('encoder', 1.9) is None


def test_5_facts_text():
    e = run(lambda t: st('RUNNING', True, '다음 정지 지점까지 2.40 m', 300), 3)
    facts = core.engine8.render8(e.f, None, None, e.fb.events)
    assert 'Battery: unknown' not in facts and 'Route: none' not in facts and 'Localization: unknown' not in facts
    assert 'Route: following the planned route, 3 waypoints, next stop point about 2 m ahead' in facts


def cancel_then_new(t):
    if t < 2:
        return st('RUNNING', True, '', 300)
    if t < 2.1:
        return st('CANCELING', True, '주행 취소 처리 중 · 정지를 확인하세요', 0)
    if t < 5:
        return st('CANCELED', False, '주행 취소 완료', 0, power='asleep')
    if t < 6:
        return st('EDITING', False, '출발 대기 · 경유지 1개 · 시작 버튼을 눌러야 출발합니다', 0)
    if t < 7:
        return st('WAKING', True, '출발 준비 중', 0)
    return st('RUNNING', True, '다음 정지 지점으로 주행 중', 300)


def test_6_7_8_cancel_voice_once_no_dup_no_carry():
    seen = {}
    e = run(cancel_then_new, 12, watch=lambda t, f: seen.update({t: core._control_map(f, 'ko')}))
    assert kinds(e).count('cancel') == 1
    v = [x for x in e.voice_log if x['kind'] == 'cancel'][0]
    assert v['text'] == 'The robot is stopping its drive.' and core._ko.public_ko(v['text_ko_tmpl']) == '주행을 멈춥니다.'
    assert seen[3.0] == '주행이 취소되어 로봇이 멈췄습니다.'  # ⑦ 참고에 취소를 또 말하지 않음
    assert '취소' not in seen[10.0] and not [x for x in e.f['events'] if x['kind'] == 'canceled']  # ⑥ 새 주행에 안 따라붙음
    facts = core.engine8.render8(dict(e.f, drive='canceled'), None, None, [])
    assert 'Drive state: stopped because the drive was canceled' in facts


def test_9_rotating_phase_rotate_once_per_drive():
    def s(t):
        if t < 2:
            return st('RUNNING', True, '', 300)
        if t < 4 or 6 <= t < 8:
            return st('ROTATING', True, '정지 확인 완료 · 제자리 방향 정렬 중', 200)
        return st('RUNNING', True, '', 300)
    e = run(s, 10)
    assert kinds(e).count('rotate') == 1 and e.voice_log[[k for k in kinds(e)].index('rotate')]['text'] == 'The robot is turning in place, please keep clear.'


def test_11_obstacle_repeat_until_released():
    """조그: 앞이 막힌 채 계속 서 있음 → 정지가 풀릴 때까지 같은 글을 계속 반복(12/22, 12/21 15초·3번 규칙 대신).
    키를 다시 눌러도 바퀴가 안 돌면 같은 정지 → 같은 글 그대로."""
    ov = J.OV + ['voice.interval_s.3=15', 'voice.obstacle_repeat_gap_s=2.0', 'voice.retry_repeat_s=5.0']

    def s(t, repress=None):
        d = J.forward_then_stop(t, lf=1.2, e_from=3.0, zero_at=4.0)
        if repress and repress <= t < repress + 2:
            d['/amr/acs_drive_command'] = 'idle' if t < repress + 0.5 else 'forward'
        return d
    for rp in (None, 50):
        e = J.run(lambda t: s(t, repress=rp), 70, ov=ov)
        v = [x for x in e.voice_log if x['kind'] == 'obstacle_stop']
        assert len(v) >= 8 and v[-1]['t'] >= 60 and len({x['text'] for x in v}) == 1 and len({x['hold'] for x in v}) == 1, [x['t'] for x in v]
        assert not [d for d in e.dropped if d['kind'] == 'obstacle_stop']


def test_11_jog_idle_release_stops_repeat():
    """조그에서 키를 놓고 10초(idle_release_s) 지나면 대기로 바뀌어 반복 안내도 멈춤."""
    ov = J.OV + ['voice.interval_s.3=15', 'voice.obstacle_repeat_gap_s=2.0']

    def s(t):
        d = J.forward_then_stop(t, lf=1.2, e_from=3.0, zero_at=4.0)
        if t >= 5:
            d['/amr/acs_drive_command'] = 'idle'
        return d
    e = J.run(s, 60, ov=ov)
    ts = [round(v['t']) for v in e.voice_log if v['kind'] == 'obstacle_stop']
    assert ts and max(ts) < 16 and e.f['drive'] == 'idle' and e._hold is None, ts  # 대기로 풀리면 반복 멈춤
