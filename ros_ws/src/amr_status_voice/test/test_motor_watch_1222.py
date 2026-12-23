"""12/22 모터 고장·이상 동작 감지·안내 시험(ROS 필요 없음, 사용자 "모터 상태등을 파악해서 고장이나 이상 동작을 감지해서 멘트하는거도 추가").
1 고장(fault 참) 글 → 종류·쪽, "True" 안 나옴 / 2 두 바퀴 다 안 돎 / 3 한쪽만 안 돎 / 4 명령 없이 돎 / 건너뛰는 때 / LLM 2단계 지킴.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_map_fix_1221 as X  # noqa: E402
from amr_status_voice import core  # noqa: E402
from amr_status_voice import motor_watch as MW  # noqa: E402

MOTOR = X.MOTOR


def setup_function(_):
    # 시험 모음에서 앞 시험(test_convert_roundtrip)이 experiments/v5/run5.py를 불러 engine4.T.control을 옛 판으로 바꿔 놓음 → 노드와 같게 되돌림
    core.engine4.T.control = core._control_map


def motor(ap, ac, **kw):
    d = {'status': 'ARMED', 'armed': True, 'fault': False, 'timeout_latched': False, 'applied': list(ap), 'actual': list(ac),
         'encoder_enabled': True, 'ack_warning_count': 0, 'encoder_warning_count': 0, 'last_ack_warning': None, 'last_encoder_warning': None}
    d.update(kw)
    return d


def run(mot, dur=8, phase='RUNNING', model=None, ov=None):
    """AMR-01 설정, route_status RUNNING, mot(t) → 모터 상태(10Hz)."""
    cfg = core.load_config(None, {k: json.loads(v) for k, v in (x.split('=', 1) for x in (ov or []) + X.AMR01)})
    e = core.LiveEngine(cfg, model, lift_present=False, sync_llm=True, log=lambda *a: None, people_debounce=True, min_interval_s=5.0,
                        ai_rosout_separate=True, restart_after_stop=True, stop_signal_immediate=True)
    for i in range(int(dur * 10)):
        t = round(i / 10, 1)
        d = X.st(phase, True, '다음 정지 지점으로 주행 중', 300)
        d[MOTOR] = mot(t)
        for tp, v in d.items():
            e.feed(tp, v, t)
        e.tick(t)
    return e


def kinds(e):
    return [v['kind'] for v in e.voice_log]


def ok_drive(t):
    return motor([-300, 300], [-295, 296])


def no_true(e):
    blob = json.dumps([s['text'] for s in e.status_log] + [s['tmpl_ko'] for s in e.status_log] + [v['text'] for v in e.voice_log]
                      + [v['text_ko_tmpl'] for v in e.voice_log], ensure_ascii=False)
    assert 'True' not in blob and 'true' not in blob, blob


# ---- 2~4 이상 동작 ----
def test_one_side_left_not_turning():
    e = run(lambda t: ok_drive(t) if t < 3 else motor([-300, 300], [0, 290]))
    mi = e.f['motor_issue']
    assert mi and mi['kind'] == 'one_side' and mi['side'] == 'left' and 3.9 <= mi['t'] <= 4.1, mi
    assert kinds(e).count('motor_abnormal') == 1
    v = [x for x in e.voice_log if x['kind'] == 'motor_abnormal'][0]
    # 12/23 "② 원인만": 주변도 관제 확정 원인 문장 그대로
    assert v['priority'] == 1 and v['text'] == 'Only the left wheel is not turning. Check the left motor connection.'
    assert v['text_ko_tmpl'] == '왼쪽 바퀴만 돌지 않습니다. 왼쪽 모터 연결을 확인하세요.'
    assert core.T.control(e.f, 'ko') == '왼쪽 바퀴만 돌지 않습니다. 왼쪽 모터 연결을 확인하세요.'
    assert e.status_log[-1]['tmpl_ko'] == '왼쪽 바퀴만 돌지 않습니다. 왼쪽 모터 연결을 확인하세요.'
    no_true(e)


def test_both_wheels_not_turning():
    e = run(lambda t: ok_drive(t) if t < 3 else motor([-300, 300], [0, 0]))
    assert e.f['motor_issue']['kind'] == 'no_turn' and kinds(e).count('motor_abnormal') == 1
    assert core.T.control(e.f, 'ko') == '주행 명령이 있는데 바퀴가 돌지 않습니다. 모터 전원과 구동기를 확인하세요.'


def test_turning_without_command():
    e = run(lambda t: ok_drive(t) if t < 3 else motor([0, 0], [-200, 210]))
    mi = e.f['motor_issue']
    assert mi['kind'] == 'spin' and 4.9 <= mi['t'] <= 5.1 and kinds(e).count('motor_abnormal') == 1, mi
    assert core.T.control(e.f, 'ko') == '명령이 없는데 바퀴가 돌고 있습니다. 비상정지를 누르고 구동기를 확인하세요.'


def test_issue_held_then_cleared_no_reannounce():
    def m(t):
        if 3 <= t < 6 or 9 <= t < 12:
            return motor([-300, 300], [0, 290])
        return ok_drive(t)
    e = run(m, 15)
    assert kinds(e).count('motor_abnormal') == 1  # 6초에 풀리고 9초에 다시 잡혀도 60초 안이라 다시 안내 안 함
    assert e.f['motor_issue'] is None
    assert [s['tmpl_ko'] for s in e.status_log].count('왼쪽 바퀴만 돌지 않습니다. 왼쪽 모터 연결을 확인하세요.') == 2


# ---- 건너뛰는 때(감지기 단위) ----
def feed(w, seq, f=None, keys=None):
    out = None
    for i, (ap, ac) in enumerate(seq):
        m = motor(ap, ac)
        for k in (keys or {}):
            if keys[k] is None:
                m.pop(k, None)
            else:
                m[k] = keys[k]
        out = w.update(f or {'reason': None}, m, i / 10, i / 10)
    return out


def test_no_false_alarm_accel_decel_pivot():
    w = MW.MotorWatch({})
    accel = [([-300, 300], [-min(300, i * 100), min(300, i * 100)]) for i in range(20)]  # 0.1초마다 100rpm씩(0.1초 동안 <10)
    decel = [([0, 0], [-max(0, 300 - i * 40), max(0, 300 - i * 40)]) for i in range(20)]  # 0.8초에 걸쳐 줄어듦
    pivot = [([300, 300], [290, 290])] * 30  # 제자리 회전(같은 부호)
    small = [([-46, 414], [0, 400])] * 30  # 한쪽 목표가 작음(속도 입력 끊김 직전) → 판단에서 뺌
    for seq in (accel, decel, pivot, small):
        assert feed(MW.MotorWatch({}), seq) is None
    assert w.update({'reason': None}, None, None, 1.0) is None


def test_skip_conditions():
    stuck = [([-300, 300], [0, 290])] * 30
    assert feed(MW.MotorWatch({}), stuck) is not None
    assert feed(MW.MotorWatch({}), stuck, f={'reason': 'obstacle_front'}) is None  # 장애물 정지 중
    assert feed(MW.MotorWatch({}), stuck, f={'reason': 'estop'}) is None
    assert feed(MW.MotorWatch({}), stuck, f={'reason': 'fault_rpm', 'fault': {'cause': 'rpm'}}) is None  # 명령 끊김 고장 정지
    assert feed(MW.MotorWatch({}), stuck, keys={'timeout_latched': True}) is None
    assert feed(MW.MotorWatch({}), stuck, keys={'status': 'WATCHDOG_TIMEOUT'}) is None
    assert feed(MW.MotorWatch({}), stuck, keys={'fault': True}) is None
    assert feed(MW.MotorWatch({}), stuck, keys={'encoder_enabled': False}) is None
    assert feed(MW.MotorWatch({}), stuck, keys={'actual': None}) is None
    assert feed(MW.MotorWatch({}), stuck, keys={'encoder_enabled': None}) is None  # AMR-02(키 없음): actual이 한 번도 안 바뀜
    w = MW.MotorWatch({})
    seq = [([-300, 300], [-199, 200]), ([-300, 300], [-200, 200])] + [([-300, 300], [0, 290])] * 30
    assert feed(w, seq, keys={'encoder_enabled': None}) is not None  # actual이 바뀐 적 있으면 판단
    w = MW.MotorWatch({})
    assert w.update({'reason': None}, motor([-300, 300], [0, 290]), 0.0, 5.0) is None  # 모터 신호가 오래됨(5초 전)


# ---- 1 고장 글 ----
FAULTS = [
    ({'first_error': 'Node 1 Heartbeat stale'}, '왼쪽 모터 응답이 끊겨 멈췄습니다. 왼쪽 모터 통신선과 전원을 확인하세요.'),
    ({'fault_reason': 'Node 2 TPDO1 stale'}, '오른쪽 모터 응답이 끊겨 멈췄습니다. 오른쪽 모터 통신선과 전원을 확인하세요.'),
    ({'last_error': 'Node 2 EMCY 0x2310'}, '오른쪽 모터 구동기가 비상 신호(EMCY)를 보내 멈췄습니다. 오른쪽 모터 구동기를 확인하세요.'),
    ({'first_error': 'Node 1 TPDO1 vendor fault'}, '왼쪽 모터 구동기가 고장을 알려 멈췄습니다. 왼쪽 모터 구동기를 확인하세요.'),
    ({'first_error': 'drive not NMT Operational'}, '모터 구동기가 동작 상태가 아니어서 멈췄습니다. 모터 구동기 전원과 통신을 확인하세요.'),
    ({'first_error': 'STOP verification timeout'}, '정지 확인이 제때 끝나지 않아 멈췄습니다. 바퀴와 모터 구동기를 확인하세요.'),
    ({'first_error': 'RPDO zero stop: actual RPM verification timeout'}, '정지 명령 뒤 바퀴 속도 확인이 끝나지 않아 멈췄습니다. 엔코더와 모터 구동기를 확인하세요.'),
    ({'first_error': 'serial RX backlog'}, '모터 통신 데이터가 밀려 멈췄습니다. 모터 통신선과 바퀴 프로그램을 확인하세요.'),
    ({'first_error': 'serial framing backlog'}, '모터 통신 데이터가 밀려 멈췄습니다. 모터 통신선과 바퀴 프로그램을 확인하세요.'),
    ({'first_error': 'unexpected external CAN command or command echo'}, '다른 곳에서 모터 명령이 들어와 멈췄습니다. 모터에 명령을 보내는 다른 프로그램이 있는지 확인하세요.'),
    ({'first_error': 'Node 2 error code 0x7500'}, '오른쪽 모터 구동기 오류(코드 0x7500)로 멈췄습니다. 모터 구동기 설명서에서 코드를 확인하세요.'),
    ({'first_error': 'Node 1 fault during Enable'}, '왼쪽 모터를 켜는 중 고장이 나 멈췄습니다. 왼쪽 모터 구동기를 확인하세요.'),
    ({'motor_error_codes': {'1': 0x3210}}, '왼쪽 모터 구동기 오류(코드 0x3210)로 멈췄습니다. 모터 구동기 설명서에서 코드를 확인하세요.'),
    ({'first_error': 'brake resistor hot'}, '모터 오류(brake resistor hot)로 멈췄습니다. 모터 구동기를 확인하세요.'),
    ({}, '모터 오류가 생겨 멈췄습니다. 원인은 받지 못했습니다.'),
    ({'first_error': 'Node 1 Heartbeat stale', 'last_ack_warning': 'Node 1 ack timeout', 'ack_warning_count': 3},
     '왼쪽 모터 응답이 끊겨 멈췄습니다. 왼쪽 모터 통신선과 전원을 확인하세요. 앞서 왼쪽 모터 응답 경고가 있었습니다.'),
]


def test_fault_texts_table():
    for kw, ko in FAULTS:
        m = motor([0, 0], [0, 0], fault=True, **kw)
        i = MW.fault_info(m)
        assert MW.fault_sentence(i, 'ko', core._ko.FAULT_KO) == ko, (kw, MW.fault_sentence(i, 'ko'))
        en = MW.fault_sentence(i, 'en')
        assert 'True' not in en and '{' not in en, en


def test_fault_true_in_engine_no_true_text():
    e = run(lambda t: ok_drive(t) if t < 3 else motor([0, 0], [0, 0], fault=True, status='DISARMED'))
    assert e.f['motor_fault'] == 'fault' and 'motor_fault' in kinds(e) and 'motor_abnormal' not in kinds(e)
    assert e.status_log[-1]['tmpl_ko'] == '모터 오류가 생겨 멈췄습니다. 원인은 받지 못했습니다.'
    no_true(e)
    e = run(lambda t: ok_drive(t) if t < 3 else motor([0, 0], [0, 0], fault=True, first_error='Node 1 Heartbeat stale'))
    assert e.status_log[-1]['tmpl_ko'] == '왼쪽 모터 응답이 끊겨 멈췄습니다. 왼쪽 모터 통신선과 전원을 확인하세요.'
    assert e.f['motor_fault'] == 'Node 1 Heartbeat stale'
    no_true(e)


# ---- LLM 2단계 ----
class Fake:
    def __init__(self, motor_text):
        self.motor_text, self.calls = motor_text, []

    def chat(self, system, user, max_tokens=160, shots=()):
        self.calls.append(user)
        if 'Confirmed problem' in user:
            return self.motor_text, {}
        return 'x', {}


def test_llm_rewrite_accepted_and_kept():
    good = ('The robot was driving when only the left wheel stopped turning while the right wheel kept following its command. '
            'It appears that the left motor connection is loose. Check the left motor connection and the left motor cable.')
    e = run(lambda t: ok_drive(t) if t < 3 else motor([-300, 300], [0, 290]), 12, model=Fake(good), ov=['motor_check.llm_guess=true'])
    r = e.motor_llm_log[0]
    assert r['ok'], r['why']
    assert 'only the left wheel is not turning' in r['facts'] and 'Things the operator can check: left motor connection' in r['facts']
    assert e.status_log[-1]['text'] == good and e.status_log[-1]['mode'] == 'llm'
    assert e.status_log[-1]['tmpl_ko'] == '왼쪽 바퀴만 돌지 않습니다. 왼쪽 모터 연결을 확인하세요.'  # 번역이 안 되면 확정 한국어
    first = [s for s in e.status_log if s['tmpl_ko'].startswith('왼쪽 바퀴만')][0]
    assert first['mode'] == 'template' and abs(first['t'] - 4.0) < 0.15  # 0초: 확정 문장 바로


def test_llm_guard_rejects():
    bad = {
        'side': 'Only the right wheel is not turning. It appears that the right motor connection is loose. Check the right motor cable.',
        'number': 'Only the left wheel is not turning at 120 rpm. It appears that the left motor connection is loose. Check the left motor cable.',
        'part': 'Only the left wheel is not turning. It appears that the left gearbox is broken. Check the left gearbox.',
        'guess': 'Only the left wheel is not turning. The left motor connection is probably loose. Check the left motor cable.',
        'fact as guess': 'The robot was driving. It appears that only the left wheel is not turning. Check the left motor cable.',
    }
    for k, txt in bad.items():
        e = run(lambda t: ok_drive(t) if t < 3 else motor([-300, 300], [0, 290]), 12, model=Fake(txt), ov=['motor_check.llm_guess=true'])
        r = e.motor_llm_log[0]
        assert not r['ok'] and e.status_log[-1]['tmpl_ko'].startswith('왼쪽 바퀴만') and e.status_log[-1]['mode'] == 'template', (k, r['why'])
    e = run(lambda t: ok_drive(t) if t < 3 else motor([-300, 300], [0, 290]), 12, model=Fake(bad['side']), ov=['motor_check.llm_timeout_s=1.0'])
    assert 'late' in e.motor_llm_log[0]['why']


def test_llm_guess_off_default():
    txt = 'Only the left wheel is not turning while the robot was driving. Check the left motor connection.'
    e = run(lambda t: ok_drive(t) if t < 3 else motor([-300, 300], [0, 290]), 12, model=Fake(txt))  # 기본: 추정 끔
    assert MW.DEF['llm_guess'] is False
    r = e.motor_llm_log[0]
    assert r['ok'] and 'do not guess' in core.MW.llm_prompt(r['facts'], r['fixed'], False)[0]
    e = run(lambda t: ok_drive(t) if t < 3 else motor([-300, 300], [0, 290]), 12,
            model=Fake(txt + ' It appears that the cable is loose.'), ov=['motor_check.llm_guess=false'])
    assert not e.motor_llm_log[0]['ok']


def test_spin_keeps_emergency_stop():
    ev = {'type': 'issue', 'issue': {'kind': 'spin', 'side': None, 'applied': [0, 0], 'actual': [-200, 210]}}
    facts = MW.llm_facts({}, ev, {'drive': 'moving'})
    assert not MW.check_llm('The wheels are turning without a drive command while the robot was driving. Check the motor driver.', ev, facts, False)[0]
    assert MW.check_llm('The wheels are turning without a drive command while the robot was driving. Press the emergency stop and check the motor driver.',
                        ev, facts, False)[0]


def test_llm_ko_fixed_by_default_translate_when_set():
    """모터 사건 LLM 관제 문장: 기본은 한국어 확정 문장(ko_fixed), llm_ko_translate=true면 예전처럼 번역 대상(ko_fixed 거짓)."""
    txt = 'The robot was driving and only the left wheel is not turning. Check the left motor connection.'
    e = run(lambda t: ok_drive(t) if t < 3 else motor([-300, 300], [0, 290]), 12, model=Fake(txt))
    s = e.status_log[-1]
    assert s['text'] == txt and s['mode'] == 'llm' and s['ko_fixed'] is True
    assert s['tmpl_ko'] == '왼쪽 바퀴만 돌지 않습니다. 왼쪽 모터 연결을 확인하세요.'
    e = run(lambda t: ok_drive(t) if t < 3 else motor([-300, 300], [0, 290]), 12, model=Fake(txt), ov=['motor_check.llm_ko_translate=true'])
    assert e.status_log[-1]['text'] == txt and e.status_log[-1]['ko_fixed'] is False


def test_node_and_replay_use_fixed_korean():
    """노드·재생 도구는 ko_fixed면 번역하지 않고 tmpl_ko(확정 한국어)를 쓴다(코드 확인)."""
    src = open(os.path.join(HERE, '..', 'amr_status_voice', 'node.py'), encoding='utf-8').read()
    assert src.count("'template' if s.get('ko_fixed') else s['mode']") == 2
    src = open(os.path.join(HERE, '..', 'tools', 'replay_bag.py'), encoding='utf-8').read()
    assert "'template' if s.get('ko_fixed') else s['mode']" in src


def test_ko_check_motor_rules():
    """12/22 ft4: 모터 문장 번역 검사 — 반대 뜻(명령 있음↔없음)·돌지 않음 빠짐·쪽 바뀜(right→올바른)은 걸리고, 바른 번역과 "경유지 N개 남음"은 통과."""
    from amr_status_voice.ko_check import check
    assert check('Wheels are not turning although drive command is active.', '주행 명령이 아직 켜지지 않았습니다.')
    assert check('The wheels are turning without a drive command. Press the emergency stop.', '주행 명령이 있는데 바퀴가 돌고 있습니다. 비상정지를 누르세요.')
    assert check('Only the right wheel is not turning. Check the right motor connection.', '올바른 바퀴만 돌지 않습니다. 올바른 모터 연결을 확인하세요.')
    assert check('The robot was driving with 2 waypoints left. Only the right wheel is not turning. Check the right motor connection.',
                 '로봇이 경유지 2개를 남기고 주행 중이었습니다. 오른쪽 바퀴만 돌지 않습니다. 오른쪽 모터 연결을 확인하세요.') == []
    assert check('The wheels are not turning although there is a drive command. Check the motor power and the motor driver.',
                 '주행 명령이 있는데 바퀴가 돌지 않습니다. 모터 전원과 구동기를 확인하세요.') == []
    assert check('The left motor driver reported error code 0x8611. Look up the code in the motor driver manual.',
                 '왼쪽 모터 구동기가 오류 코드 0x8611을 알렸습니다. 모터 구동기 설명서에서 코드를 확인하세요.') == []
    assert check('The robot is driving to the final goal.', '로봇이 최종 목적지로 주행 중입니다.') == []  # 모터 문장이 아니면 그대로
    # 확정 사실이 번역에서 빠짐(ft4 평가에서 나온 꼴): 응답 끊김, 바퀴가 돎
    assert check('The robot was driving, 5 seconds after starting. The left motor stopped responding. Check the left motor cable and power.',
                 '로봇이 주행 중 출발 5초 뒤였습니다. 왼쪽 모터 통신선과 전원을 확인하세요.')
    assert check('The wheels are turning without a drive command while the robot was driving. Press the emergency stop.',
                 '로봇이 주행 명령이 없는데 주행 중입니다. 비상정지를 누르세요.')
