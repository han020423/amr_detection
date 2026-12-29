"""12/23 고장일 때 주변 안내 = 관제 확정 원인 문장(사용자 "② 원인만", ROS 필요 없음).
모터 고장·모터 이상 동작 3가지·주행 중 고장 정지 3가지. 우선 1·한 번, 끊어 말하기 다시 안 걸기, 임시 문장은 주변에 안 냄.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_fault_1221 as FT  # noqa: E402
import test_motor_watch_1222 as MT  # noqa: E402
from amr_status_voice import core  # noqa: E402
from amr_status_voice import ko as KO  # noqa: E402

PREWARM = os.path.join(HERE, '..', '..', 'amr_voice_tts', 'config', 'prewarm_ko.txt')


def setup_function(_):
    core.engine4.T.control = core._control_map  # test_motor_watch_1222와 같은 이유(앞 시험이 옛 판으로 바꿔 놓을 수 있음)


def voices(e, kind):
    return [v for v in e.voice_log if v['kind'] == kind]


def same_as_control(e, v):
    """주변 문장(영·한) = 그때 관제 확정 문장(영·한)."""
    st = [s for s in e.status_log if s['t'] <= v['t'] and s['mode'] == 'template'][-1]
    assert v['text'] == st['text'] and v['text_ko_tmpl'] == st['tmpl_ko'], (v, st)


def test_motor_fault_no_text_amr02():
    """AMR-02: fault 참인데 고장 글 없음 → 원인 모름 확정 문장(경고 "떨어져 주세요" 없음)."""
    e = MT.run(lambda t: MT.ok_drive(t) if t < 3 else MT.motor([0, 0], [0, 0], fault=True, status='DISARMED'))
    vs = voices(e, 'motor_fault')
    assert len(vs) == 1 and vs[0]['priority'] == 1
    assert vs[0]['text'] == 'The robot stopped because of a motor fault. The cause was not received.'
    assert vs[0]['text_ko_tmpl'] == '모터 오류가 생겨 멈췄습니다. 원인은 받지 못했습니다.'
    same_as_control(e, vs[0])


def test_motor_fault_with_text_side():
    e = MT.run(lambda t: MT.ok_drive(t) if t < 3 else MT.motor([0, 0], [0, 0], fault=True, first_error='Node 1 Heartbeat stale'))
    v = voices(e, 'motor_fault')
    assert len(v) == 1 and v[0]['text_ko_tmpl'] == '왼쪽 모터 응답이 끊겨 멈췄습니다. 왼쪽 모터 통신선과 전원을 확인하세요.'
    same_as_control(e, v[0])


def test_motor_issues_public_is_cause():
    cases = [  # (모터 상태, 한국어)
        (lambda t: MT.ok_drive(t) if t < 3 else MT.motor([-300, 300], [0, 0]), '주행 명령이 있는데 바퀴가 돌지 않습니다. 모터 전원과 구동기를 확인하세요.'),
        (lambda t: MT.ok_drive(t) if t < 3 else MT.motor([-300, 300], [-290, 0]), '오른쪽 바퀴만 돌지 않습니다. 오른쪽 모터 연결을 확인하세요.'),
        (lambda t: MT.motor([0, 0], [0, 0]) if t < 3 else MT.motor([0, 0], [-80, 80]), '명령이 없는데 바퀴가 돌고 있습니다. 비상정지를 누르고 구동기를 확인하세요.'),
    ]
    for mot, want in cases:
        e = MT.run(mot)
        v = voices(e, 'motor_abnormal')
        assert len(v) == 1 and v[0]['priority'] == 1 and v[0]['text_ko_tmpl'] == want, [x['text_ko_tmpl'] for x in v]
        same_as_control(e, v[0])


def _fault_rpm(t):
    d = FT.drive(t)
    if t >= 3:
        d[FT.MOTOR_KEY].update(status='WATCHDOG_TIMEOUT', timeout_latched=True, applied=[0, 0], actual=[0, 0])
    return d


def test_fault_stop_waits_for_cause_no_temp_text():
    """고장 정지: 원인이 정해진 뒤(0.5초) 한 번, 임시 문장("로봇이 문제가 생겨 멈췄습니다.")은 주변에 안 나감."""
    e = FT.run_offgrid(_fault_rpm, 10)
    v = voices(e, 'fault_stop')
    assert len(v) == 1 and v[0]['priority'] == 1
    assert v[0]['t'] >= e.f['fault']['t'] + 0.5 - 1e-6, (v[0]['t'], e.f['fault'])
    assert v[0]['text'] == 'The robot stopped because the wheel speed commands were lost (RPM input timeout). Restart the drive program.'
    assert v[0]['text_ko_tmpl'] == '바퀴 속도 명령이 끊겨 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요.'
    texts = [x['text'] for x in e.voice_log] + [x['text_ko_tmpl'] for x in e.voice_log]
    assert core.FAULT_CTRL[None][0] not in texts and core.FAULT_CTRL[None][1] not in texts
    assert not [x for x in e.dropped if x['kind'] == 'fault_stop']


def test_fault_stop_causes_table():
    f = dict(MT.X.st('RUNNING'), drive='stopped')
    for cause, ko in [('rpm', '바퀴 속도 명령이 끊겨 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요.'),
                      ('velocity', '속도 명령이 끊겨 로봇이 멈췄습니다.'),
                      ('exit', '주행 프로그램이 꺼져 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요.')]:
        g = dict(f, fault={'t': 0.0, 'cause': cause})
        assert core.T.public('fault_stop', g, 'ko') == ko
        assert core.T.public('fault_stop', g, 'en') == core.FAULT_CTRL[cause][0]


def test_no_split_on_fault_voices():
    """끊어 말하기(voice.ko_split)를 켜도 고장 주변 문장은 그대로(노드도 NO_SPLIT_KINDS면 다시 안 걸음)."""
    old = KO.PUBLIC_SPLIT
    KO.PUBLIC_SPLIT = True
    try:
        g = {'fault': {'t': 0.0, 'cause': 'rpm'}, 'motor_issue': {'kind': 'no_turn', 'side': None}, 'motor_fault': 'fault'}
        assert core.T.public('fault_stop', g, 'ko') == core.FAULT_CTRL['rpm'][1]
        assert core.T.public('motor_abnormal', g, 'ko').startswith('주행 명령이 있는데')
        assert core.T.public('motor_fault', g, 'ko') == '모터 오류가 생겨 멈췄습니다. 원인은 받지 못했습니다.'
        assert {'motor_fault', 'motor_abnormal', 'fault_stop'} <= set(core.NO_SPLIT_KINDS)
    finally:
        KO.PUBLIC_SPLIT = old


def test_prewarm_has_fault_sentences():
    lines = set(open(PREWARM, encoding='utf-8').read().splitlines())
    want = ['모터 오류가 생겨 멈췄습니다. 원인은 받지 못했습니다.',
            '주행 명령이 있는데 바퀴가 돌지 않습니다. 모터 전원과 구동기를 확인하세요.',
            '왼쪽 바퀴만 돌지 않습니다. 왼쪽 모터 연결을 확인하세요.', '오른쪽 바퀴만 돌지 않습니다. 오른쪽 모터 연결을 확인하세요.',
            '명령이 없는데 바퀴가 돌고 있습니다. 비상정지를 누르고 구동기를 확인하세요.'] + [core.FAULT_CTRL[c][1] for c in ('rpm', 'velocity', 'exit')]
    assert not [w for w in want if w not in lines]
    for old in ('모터 오류가 생겼으니 로봇에서 떨어져 주세요.', '문제가 생겨 멈췄습니다. 가까이 오지 마세요.', '로봇이 정상으로 움직이지 않습니다. 로봇에서 떨어져 주세요.'):
        assert old not in lines  # 더는 말하지 않는 문장
    assert not [x for x in lines if '0x' in x or '코드' in x]
