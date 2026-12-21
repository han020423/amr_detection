"""12/18 상태 안내 수정 A~F 시험(가짜 입력, ROS 필요 없음). 녹화 재생 비교는 experiments/voice_status/RESULT_20261218_voice_af.md.
A 정지 신호 풀림 리셋(E↔D 바뀜, 풀린 뒤 새 키) · B 조그 제자리 회전 안내 · C 말할 차례에 아직 움직일 때만 · D map_에서 /diagnostics·transition_event 받음
E 자율주행 회전 안내는 한 번 주행에 첫 회전만 · F ACS 출발 수락은 관제에만
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_amr02_1216 as J  # noqa: E402
import test_map_profile as M  # noqa: E402
from amr_status_voice import core  # noqa: E402

JOG = J.OV + ['map_profile=true', 'voice.pivot_rotate=true', 'voice.speak_only_if_moving=true']  # AMR-02 설정과 같은 켬
ES, DS = J.ES, J.DS


def kinds(e):
    return [(v['kind'], v['t']) for v in e.voice_log]


def test_a_e_to_d_switch_after_release():
    """E로 멈춘 뒤 키 idle 10초 → 풀림. 뒤가 막힌 채 후진 키 → 신호가 false 없이 E→D: 뒤 장애물 정지(풀림 리셋)."""
    def s(t):
        if t < 1:
            d = J.base(t, lr=2.0)
        elif t < 3:
            d = J.base(t, 300, -300, lr=2.0 - (t - 1) * 0.6, cmd='right')  # 회전 중 뒤가 가까워짐
        else:
            d = J.base(t, 0, 0, lr=0.8, cmd='idle' if t < 40 else 'reverse')
        d.update({ES: 3 <= t < 40, DS: t >= 40})
        return d
    seen = []
    e = J.run(s, 44, ov=JOG, watch=lambda t, f: seen.append((round(t, 1), f['drive'], f['reason'])))
    J.no_estop(e)
    d = {t: (dr, rs) for t, dr, rs in seen}
    assert d[20.0][0] == 'idle'  # 풀림(키 idle 10초)
    assert d[40.5] == ('stopped', 'obstacle_rear')  # E→D 바로 바뀜 → 다시 장애물 정지(방향은 후진 키)
    assert [k for k, t in kinds(e) if k == 'obstacle_stop' and t >= 40]  # 정지 안내(앞 안내가 30초 넘게 전이라 같은 문장 규칙에 안 걸림)


def test_a_new_key_after_release():
    """풀린 뒤 새로 누른 키로 0.5초 넘게 못 움직이면 다시 장애물 정지, 0.3초 누름은 풀린 채."""
    def s(t):
        d = J.forward_then_stop(t, lf=1.2, e_from=3.0, zero_at=4.0)
        d['/amr/acs_drive_command'] = 'forward' if t < 5 or 20 <= t < 20.3 or t >= 25 else 'idle'
        return d
    seen = []
    e = J.run(s, 27, ov=JOG, watch=lambda t, f: seen.append((round(t, 1), f['drive'])))
    d = dict(seen)
    assert d[20.2] == 'idle' and d[24.9] == 'idle' and d[25.6] == 'stopped'


def test_b_pivot_key_rotate_diagonal_start():
    def s(cmd):
        def f(t):
            l, r = ((300, -300) if cmd == 'right' else (300, 150)) if t >= 2 else (0, 0)
            return J.base(t, l, r, lr=2.5, cmd=cmd if t >= 2 else 'idle')
        return f
    e = J.run(s('right'), 4, ov=JOG)
    assert [k for k, _ in kinds(e)] == ['rotate'] and e.voice_log[0]['text_ko_tmpl'] == '로봇이 제자리에서 도니 떨어져 주세요.'
    assert e.voice_log[0]['text'] == 'The robot is turning in place, please keep clear.'
    e = J.run(s('forward_right'), 4, ov=JOG)
    assert [k for k, _ in kinds(e)] == ['start']


def test_c_short_press_no_start():
    """0.3초 누른 뒤 키를 떼고 나서야 바퀴가 조금 돎(bag_1216_1529 15:33:10.72) → 출발 안내 없음. 오래 누르면 출발 안내."""
    def short(t):
        cmd = 'forward_left' if 2 <= t < 2.3 else 'idle'
        l = 17.0 if 2.4 <= t < 3.2 else 0.0
        return J.base(t, l * 0.2, l, lr=2.5, cmd=cmd)
    e = J.run(short, 5, ov=JOG)
    assert not [k for k, _ in kinds(e) if k == 'start'] and any(d['kind'] == 'start' and d['why'] == 'no_longer_valid' for d in e.dropped)
    e = J.run(lambda t: J.base(t, *((300, 300) if t >= 2 else (0, 0)), lr=2.5, cmd='forward' if t >= 2 else 'idle'), 4, ov=JOG)
    assert [k for k, _ in kinds(e)] == ['start']


def test_e_map_rotation_once_per_drive():
    req = {'op': 'start_driving', 'actionId': 'drive-01', 'requestId': 'r-01'}

    def s(t):
        d = M.driving(t, *((0.0, 0.0, 'IDLE') if t < 2 else (954.0, 956.0, 'RUNNING')))
        if t == 1.0:
            d['/real_amr/saved_map/acs_destination/request'] = req
        if t == 1.2:
            d['/real_amr/saved_map/acs_destination/result'] = {'requestId': 'r-01', 'actionId': 'drive-01', 'accepted': True,
                                                               'routeSessionId': 'route-s1' if t < 30 else 'route-s2'}
        if t == 30.0:
            d['/real_amr/saved_map/acs_destination/request'] = dict(req, actionId='drive-02', requestId='r-02')
        if t == 30.2:
            d['/real_amr/saved_map/acs_destination/result'] = {'requestId': 'r-02', 'actionId': 'drive-02', 'accepted': True,
                                                               'routeSessionId': 'route-s2'}
        rot = any(a <= t < a + 2 for a in (3, 10, 20, 33))  # 첫 주행 3번, 둘째 주행 1번 회전
        d['/mapex/rotation_path_guard'] = {'rotating': rot, 'source': 'ROTATION_SHIM'}
        return d
    e = M.run(s, 36, ov=M.MAP + ['voice.speak_only_if_moving=true'])
    assert [t for k, t in kinds(e) if k == 'rotate'] == [3.0, 33.0]


def test_f_acs_accept_only_control():
    req = {'op': 'start_driving', 'actionId': 'drive-01', 'requestId': 'r-01'}

    def s(t):
        d = M.driving(t, 0.0, 0.0, 'IDLE')
        if t == 1.0:
            d['/real_amr/saved_map/acs_destination/request'] = req
        if t == 1.2:
            d['/real_amr/saved_map/acs_destination/result'] = {'requestId': 'r-01', 'actionId': 'drive-01', 'accepted': True}
        return d
    seen = []
    e = M.run(s, 5, watch=lambda t, f: seen.append(core._control_map(f, 'ko')) if t == 1.5 else None)
    assert not e.voice_log and seen[0].endswith('ACS 출발 요청을 받았습니다.')


def test_d_map_profile_keeps_diagnostics_and_transitions():
    import yaml
    for name in ('status_voice_amr01.yaml', 'status_voice_amr02.yaml'):
        p = yaml.safe_load(open(os.path.join(HERE, '..', 'config', name), encoding='utf-8'))['amr_status_voice']['ros__parameters']
        dis = p['topics']['disable']
        assert 'map_profile=true' in p['engine_overrides']
        assert '/diagnostics' not in dis and not [x for x in dis if 'transition_event' in x], name
        assert '/real_amr/saved_map/stations/state' in dis  # 표에 없는 다른 토픽은 그대로 끔


# ---- 12/18 규칙 ②(사용자 "2로 ㄱㄱ"): 새 시도 뒤 또 막히면 같은 정지 문장도 다시(최소 5초), 새 시도 없으면 30초 규칙 ----
R2 = JOG + ['voice.retry_repeat_s=5.0']


def jog_retry(press_at, twitch_key=True):
    """전진하다 앞 1.2m에서 섬(정지 신호 없음 → 추정 규칙) → 키 뗌 → press_at에 다시 전진 키(또는 키 그대로) → 바퀴 잠깐 → 또 막혀 섬."""
    def s(t):
        if t < 1:
            return J.base(t, lf=1.2, lr=2.5)
        if t < 3:
            return J.base(t, 300, 300, lf=1.2, lr=2.5, cmd='forward')
        held = 'forward' if not twitch_key else ('forward' if press_at <= t < press_at + 1.5 else 'idle')
        moving = press_at <= t < press_at + 0.4
        return J.base(t, *((20, 20) if moving else (0, 0)), lf=1.2, lr=2.5, cmd='forward' if t < 4 else held)
    return s


def stops(e):
    return [round(v['t'], 1) for v in e.voice_log if v['kind'] == 'obstacle_stop']


def test_r2_new_key_blocked_again_repeats():
    e = J.run(jog_retry(12.0), 16, ov=R2)
    assert len(stops(e)) == 2, (stops(e), e.dropped)  # 첫 정지 + 새 키 뒤 다시 막힘(30초 안이지만 다시 말함)
    old = J.run(jog_retry(12.0), 16, ov=JOG)  # ② 없음: 30초 규칙에 걸림
    assert len(stops(old)) == 1 and any(d['why'] == 'same_text_in_interval' for d in old.dropped)


def test_r2_no_new_key_keeps_30s_rule():
    e = J.run(jog_retry(12.0, twitch_key=False), 16, ov=R2)  # 키를 계속 누른 채 바퀴만 잠깐 → 새 시도 아님
    assert len(stops(e)) == 1 and any(d['kind'] == 'obstacle_stop' and d['why'] == 'same_text_in_interval' for d in e.dropped)


def test_r2_new_key_within_5s_not_repeated():
    e = J.run(jog_retry(5.0), 10, ov=R2)  # 첫 정지 안내 뒤 5초 안에 다시 막힘
    first = stops(e)
    assert len(first) == 1 and any(d['kind'] == 'obstacle_stop' and d['why'] == 'same_text_in_interval' for d in e.dropped), (first, e.dropped)


# ---- 12/18 오후 수정 3건(bag_1218_1405) ----
R3 = R2 + ['voice.start_after_turn=true', 'voice.skip_if_stop_signal=true']


def test_1_rotate_behind_pending_stop_kept():
    """앞 정지 안내가 줄에 있을 때 들어온 회전 안내를 버리지 않고 뒤에 세움 → 말할 차례에 아직 회전 중이면 냄(14:08:12)."""
    e = J.engine(R3)
    for i in range(40):
        t = i / 10
        for tp, v in J.base(t, *((300, -300) if t >= 2 else (0, 0)), lr=2.5, cmd='right' if t >= 2 else 'idle').items():
            e.feed(tp, v, t)
        e.tick(t)
        if t == 1.5:  # 회전 시작 직전, LLM을 기다리는 정지 안내(우선 3)가 줄에 있음
            e.queue.append({'prio': 3, 'kind': 'obstacle_stop', 't': t, 'clock': '', 'wait_llm': True, 'text': None,
                            'text_tmpl': 'x', 'text_ko_tmpl': 'x', 'mode': 'template', 'asked': True})
        if t == 2.5:
            e.queue = [q for q in e.queue if q['kind'] != 'obstacle_stop']  # 정지 안내가 빠짐(말함·버림)
    assert ('rotate', 'lower_than_pending:obstacle_stop') not in [(d['kind'], d['why'].split(':')[0] + ':' + d['why'].split(':')[-1]) for d in e.dropped]
    assert [v['kind'] for v in e.voice_log] == ['rotate']


def test_2_start_after_short_gap_from_turn():
    """왼쪽 회전 → 0.5초 멈춤(바퀴 0 1초 확인 전) → 전진: 출발 안내(14:06:12.98)."""
    def s(t):
        if t < 2:
            return J.base(t, lr=2.5)
        if t < 4:
            return J.base(t, -300, 300, lr=2.5, cmd='left')
        if t < 4.5:
            return J.base(t, 0, 0, lr=2.5, cmd='idle')
        return J.base(t, 300, 300, lr=2.5, cmd='forward')
    e = J.run(s, 7, ov=R3)
    assert [k for k, _ in kinds(e)] == ['rotate', 'start'] and [t for k, t in kinds(e) if k == 'start'][0] >= 4.5
    old = J.run(s, 7, ov=JOG + ['voice.retry_repeat_s=5.0'])
    assert [k for k, _ in kinds(old)] == ['rotate']  # 전에는 출발 안내 없음


def test_3_no_start_when_stop_signal_already_on():
    """전진 키와 거의 같이 감속 정지 신호(앞 1.21m) → 출발 안내 없이 앞 장애물 정지 안내(14:08:19.54)."""
    def s(t):
        d = J.base(t, *((150, 150) if 2.0 <= t < 3.2 else (0, 0)), lf=1.21, lr=2.5, cmd='forward' if t >= 2 else 'idle')  # 바퀴가 돌기 시작한 판단에 이미 신호가 켜짐
        d.update({ES: False, DS: t >= 2.0})
        return d
    e = J.run(s, 6, ov=R3)
    J.no_estop(e)
    assert [k for k, _ in kinds(e)] == ['obstacle_stop'], kinds(e)
    old = J.run(s, 6, ov=R2)
    assert [k for k, _ in kinds(old)][0] == 'start', kinds(old)  # 전에는 감속 정지 신호가 켜진 채 움직일 때 출발 안내가 먼저 나감


def test_3_backup_into_blocked_rear_skipped_forward_kept():
    """뒤가 막힌 채 후진(신호 방향 reverse) → 후진 안내 생략. 다른 방향(전진)은 그대로."""
    def s(t):
        d = J.base(t, *((-30, -30) if 2 <= t < 2.6 else (0, 0)), lf=2.5, lr=0.84, cmd='reverse' if t >= 2 else 'idle')
        d.update({ES: False, DS: t >= 2.0})
        return d
    e = J.run(s, 5, ov=R3)
    assert 'backup' not in [k for k, _ in kinds(e)] and 'obstacle_stop' in [k for k, _ in kinds(e)]
