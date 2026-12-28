"""12/28 12/24 AMR 테스트에서 찾은 상태 안내 고칠 것 4가지 시험(ROS 필요 없음, 사용자 "2번 진행해").
① LLM에 넘기는 물체 이름에 "(registered object)" 없음, 한국어 마지막 단계에서 "(등록된 물체)" 뺌.
② 물체 이름이 사실 글 문장꼴에서 첫 낱말만 남던 것("a black" → "검은 것"), 이름을 빼먹은 LLM 문장은 검사 탈락.
③ 같은 정지 안에서 관제 원인은 새 원인이 2초 넘게 이어질 때만 바꿈, 정지 중 짧은 움직임 떨림은 정지로(관제만, 주변·정지 판단은 그대로).
④ 정지 신호가 켜진 채 후진 키 → 뒤(뒤가 가까울 때), 바퀴 rpm 2~3 한순간은 움직임 아님(AMR-02 drive.rpm_moving=3.5).
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ko_cases  # noqa: E402
import test_amr02_1216 as J  # noqa: E402
from amr_status_voice import core, ko as KO  # noqa: E402
from amr_status_voice.ko_check import check as ko_check  # noqa: E402

HOLD = ['status.cause_hold_s=2.0', 'status.move_hold_s=1.0', 'drive.rpm_moving=3.5']


def setup_function(_):
    core.engine4.T.control = core._control_map


def run(steps, dur, ov=None):
    cfg = core.load_config(None, {k: json.loads(v) for k, v in (x.split('=', 1) for x in J.OV + (ov or []))})
    e = core.LiveEngine(cfg, None, sync_llm=True, log=lambda *a: None, people_debounce=True, min_interval_s=5.0,
                        ai_rosout_separate=True, restart_after_stop=True, stop_signal_immediate=True)
    for i in range(int(dur * 10)):
        t = round(i / 10, 1)
        for tp, v in steps(t).items():
            e.feed(tp, v, t)
        e.tick(t)
    return e


def f_stop(what, src='registered object', d='front', m=1.5):
    f = ko_cases.base()
    f.update(drive='stopped', stopped_s=2, reason='obstacle_' + d, obstacle=dict(ko_cases.ob(what, d, m), what_src=src))
    return f


# ---- ① ----
def test_registered_mark_not_in_llm_facts():
    f = f_stop('AMR')
    facts = core.engine8.render8(f, 'obstacle_stop', None, [])
    assert 'registered' not in facts and 'type AMR' in facts
    assert 'because an AMR is 1.5 m ahead' in core.P23.P22.facts22(facts)
    ok, why = core.C23.check_public('The robot has stopped because an AMR (registered object) is in front, please step aside.', f, facts, 'obstacle_stop')
    assert not ok and 'registered' in why
    assert KO.fix_ko('앞에 AMR(등록된 물체)이 있어 멈췄습니다. 비켜 주세요.') == '앞에 AMR이 있어 멈췄습니다. 비켜 주세요.'


# ---- ② ----
def test_object_name_kept_in_fact_sentences():
    P22 = core.P23.P22
    assert P22._obj('ahead 1.5 m (lidar), type black chair (registered object)') == 'a black chair'
    assert P22._obj('ahead 1.5 m (lidar), type black chair') == 'a black chair'
    assert P22._obj('ahead 0.9 m (lidar), type person (YOLO)') == 'a person'
    assert P22._obj('ahead 0.9 m (lidar), type unknown (no AI result)') == 'an obstacle'
    f = f_stop('black chair', m=1.4)
    assert 'a black chair is 1.4 m ahead' in P22.facts22(core.engine8.render8(f, None, None, []))


def test_llm_sentence_without_object_name_rejected():
    f = f_stop('black chair', m=1.4)
    facts = core.engine8.render8(f, None, None, [])
    ok, why = core.C23.check_control('The robot has stopped because a black object is 1.4 m ahead.', f, facts, None)
    assert not ok and 'object_name' in why
    ok, why = core.C23.check_control('The robot has just stopped because a black chair is 1.4 m ahead.', f, facts, None)
    assert 'object_name' not in why
    ok, why = core.C23.check_public('The robot has stopped for something in front, please clear the path.', f, facts, 'obstacle_stop')
    assert 'object_name' in why
    # 한국어(번역 검사): 영어에 black chair가 있으면 "검은 의자"가 있어야 함
    assert [p for p in ko_check('The robot stopped because a black chair is 1.4 m ahead.', '로봇이 앞 1.4m에 검은 것이 있어 멈췄습니다.') if '검은 의자' in p]
    assert [p for p in ko_check('The robot stopped because a chair is 1.4 m ahead.', '로봇이 앞 1.4m에 물건이 있어 멈췄습니다.') if '의자' in p]


# ---- ③ ----
def _seq(e, items):
    out = []
    for t, kv in items:
        f = ko_cases.base()
        f.update(dict({"stopped_s": None}, **kv))
        e._ctl_hold(f, t)
        out.append((t, core._ctl_view(f)))
    return out


def ob(what, d='front', m=0.3):
    return ko_cases.ob(what, d, m)


def test_cause_held_within_stop():
    e = run(lambda t: J.base(t), 0.1, ov=HOLD)
    st = lambda **kv: dict(drive='stopped', **kv)  # noqa: E731
    seq = [(0.0, st(reason='obstacle_front', obstacle=ob(None), stopped_s=0)),
           (0.2, st(reason='obstacle_front', obstacle=ob('person'), stopped_s=0)),
           (0.4, st(reason='obstacle_front', obstacle=ob(None), stopped_s=0)),
           (0.6, st(reason='obstacle_front', obstacle=ob('person', m=0.6), stopped_s=0)),
           (0.8, st(reason='obstacle_rear', obstacle=ob(None, 'rear', 0.9), stopped_s=0))]  # 12/24 12:16:28 1초에 다섯 번
    seq += [(1.0 + i * 0.2, st(reason='obstacle_front', obstacle=ob('person', m=0.6), stopped_s=1)) for i in range(12)]
    got = _seq(e, seq)
    shown = [(t, v['reason'], v['obstacle']['what']) for t, v in got]
    assert all(w is None and r == 'obstacle_front' for t, r, w in shown if t < 2.9)  # 처음 원인 그대로
    assert [w for t, r, w in shown if t >= 3.0] and all(w == 'person' for t, r, w in shown if t >= 3.0)  # 2초 넘게 이어진 새 원인으로
    assert [v['stopped_s'] for t, v in got][-1] == 3  # 정지 초는 처음 정지부터 이어짐


def test_short_move_flicker_kept_stopped_and_urgent_immediate():
    e = run(lambda t: J.base(t), 0.1, ov=HOLD)
    st = dict(drive='stopped', reason='obstacle_rear', obstacle=ob(None, 'rear', 1.8))
    mv = dict(drive='moving', reason=None, obstacle=None)
    seq = [(0.0, dict(st, stopped_s=0)), (0.5, mv), (0.9, dict(st, stopped_s=0)), (1.3, mv), (1.6, dict(st, stopped_s=0)),
           (2.0, mv), (2.5, mv), (3.1, mv)]  # 12/24 12:15:19~23 주행 ↔ 방금 멈춤 떨림
    got = _seq(e, seq)
    assert [v['drive'] for t, v in got] == ['stopped'] * 7 + ['moving']  # 1초 넘게 움직여야 주행
    got = _seq(e, [(5.0, dict(st, stopped_s=0)), (5.2, dict(drive='stopped', reason='estop', obstacle=None, stopped_s=0))])
    assert got[-1][1]['reason'] == 'estop'  # 급한 이유는 바로


def test_voice_not_delayed_by_hold():
    def steps(t):
        return J.forward_then_stop(t, lf=0.45)
    a, b = run(steps, 8), run(steps, 8, ov=HOLD)
    va = [(v['t'], v['kind'], v['text']) for v in a.voice_log]
    vb = [(v['t'], v['kind'], v['text']) for v in b.voice_log]
    assert va == vb and [x for x in vb if x[1] == 'obstacle_stop']


def test_status_changes_fewer_with_flicker():
    """정지 신호가 켜진 채 앞 장애물 정지 중에 감지 물체가 사람 ↔ 없음으로 바뀜: 관제 줄이 덜 바뀜."""
    def steps(t):
        d = J.forward_then_stop(t, lf=0.45)
        if t >= 5:
            d['/amr/vision/detections'] = [{'cls': 'person', 'name': None, 'dist_m': 0.5, 'x_m': 0.0, 'id': 't1'}] if int(t * 5) % 2 else []
        return d
    a, b = run(steps, 12), run(steps, 12, ov=HOLD)
    na = len([s for s in a.status_log if s['t'] >= 5])
    nb = len([s for s in b.status_log if s['t'] >= 5])
    assert nb < na, (na, nb)


# ---- ④ ----
def _reverse_blocked(t):
    """12/24 12:14:42: 앞 1.37m·뒤 0.60m, 감속 정지 신호가 계속 켜짐, 전진하다 막힌 뒤 후진 키, 제어가 막아 바퀴는 rpm 2·-3 한순간 뒤 0."""
    if t < 2:
        d = J.base(t, 300, 300, lf=1.37, lr=0.6, cmd='forward')
    elif t < 6:
        d = J.base(t, 0, 0, lf=1.37, lr=0.6, cmd='idle')
    else:
        wob = 6.0 <= t < 6.2
        d = J.base(t, 2 if wob else 0, -3 if wob else 0, lf=1.37, lr=0.6, cmd='reverse')
    d.update({J.ES: False, J.DS: t >= 1.5})
    return d


def test_reverse_key_with_signal_on_is_rear():
    e = run(_reverse_blocked, 16, ov=HOLD)
    after = [s for s in e.status_log if s['t'] >= 6]
    assert e.f['reason'] == 'obstacle_rear' and e.f['obstacle']['dir'] == 'rear'
    assert not [s for s in after if '앞' in s['tmpl_ko']], [s['tmpl_ko'] for s in after]
    vs = [v for v in e.voice_log if v['kind'] == 'obstacle_stop' and v['t'] >= 6]
    assert vs and all(v['text_ko_tmpl'].startswith('뒤에') for v in vs) and vs[0]['t'] <= 6.2  # ⑥ 누른 키 쪽으로 바뀌면 바로(말하던 앞쪽 문장은 끊음)
    assert [c for c in e.voice_cancels if 5.9 <= c['t'] <= 6.2]
    rear = [s for s in e.status_log if '뒤' in s['tmpl_ko']]
    assert rear and rear[0]['t'] <= 6.2  # 관제도 2초 붙잡기 없이 바로
    assert not [v for v in e.voice_log if v['kind'] in ('start', 'backup', 'rotate') and v['t'] >= 6]  # 떨림은 움직임 아님


def test_reverse_key_far_rear_keeps_front():
    """앞에 막혀 물러나려 후진 키를 눌렀는데 뒤가 멀면(신호가 아직 켜져 있어도) 앞 그대로."""
    def steps(t):
        d = _reverse_blocked(t)
        d['/amr/lidar_rear_distance'] = 2.5
        return d
    e = run(steps, 10, ov=HOLD)
    assert e.f['reason'] == 'obstacle_front'


# ---- ⑤ 주행 명령 없이 서 있으면 장애물 정지 안내 없음 ----
CMD = HOLD + ['voice.need_cmd_s=10.0']


def _parked(t):
    """12/24 12:14:08: AI를 켠 뒤 키를 한 번도 안 누름(조작 명령 토픽 없음), 바퀴 0, 정지 신호(뒤 0.6m)만 켜짐."""
    d = J.base(t, lf=1.37, lr=0.6)
    d.pop('/amr/acs_drive_command')
    d.update({J.ES: False, J.DS: True})
    return d


def test_no_drive_command_no_obstacle_voice():
    e = run(_parked, 30, ov=CMD)
    assert not [v for v in e.voice_log if v['kind'] == 'obstacle_stop']
    assert all('장애물' not in s['tmpl_ko'] for s in e.status_log) and e.status_log[-1]['tmpl_ko'] == '로봇이 대기 중입니다.'
    e = run(_parked, 30, ov=HOLD)  # 끄면(예전) 안내가 나감
    assert [v for v in e.voice_log if v['kind'] == 'obstacle_stop']


def test_drive_command_then_obstacle_voice_and_stops_after_idle():
    def steps(t):
        d = J.forward_then_stop(t, lf=0.45)
        if t >= 6:
            d['/amr/acs_drive_command'] = 'idle'  # 막힌 뒤 키를 놓음
        return d
    e = run(steps, 30, ov=CMD)
    vs = [v for v in e.voice_log if v['kind'] == 'obstacle_stop']
    assert vs and vs[0]['t'] <= 4.1  # 명령이 있으면 그대로 바로
    assert not [v for v in vs if v['t'] > 17.5]  # 키를 놓고(마지막 움직임 3.9초) 10초 넘으면 반복 멈춤
    assert e.status_log[-1]['tmpl_ko'] == '로봇이 대기 중입니다.'


def test_no_command_motor_spin_and_fault_still_announced():
    """모터 이상 동작("명령이 없는데 바퀴가 돌고 있습니다")·모터 고장은 명령 조건과 상관없이 그대로(test_motor_watch_1222와 같은 입력)."""
    import test_motor_watch_1222 as MT
    e = MT.run(lambda t: MT.ok_drive(t) if t < 3 else MT.motor([0, 0], [-200, 210]), ov=['voice.need_cmd_s=10.0'])
    assert MT.kinds(e).count('motor_abnormal') == 1
    e = MT.run(lambda t: MT.ok_drive(t) if t < 3 else MT.motor([0, 0], [0, 0], fault=True, status='DISARMED'), ov=['voice.need_cmd_s=10.0'])
    assert MT.kinds(e).count('motor_fault') == 1
