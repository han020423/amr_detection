"""12/21 제어팀 고장 상황 bag(RPM 입력 끊김·속도 입력 끊김·주행 프로그램 종료) 뒤 고침 시험(ROS 필요 없음).
재생 비교는 experiments/voice_status/RESULT_20261221_fault_fix.md.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_map_fix_1221 as X  # noqa: E402
from amr_status_voice import core  # noqa: E402

VEL = '/real_amr/saved_map/velocity_status'
ROUTER = '/mapex/safety_router/status'


def drive(t, **kw):
    d = X.st('RUNNING', True, '다음 정지 지점으로 주행 중', 300)
    d[VEL] = {'holding': False, 'stopped': False, 'velocity': [0.5, 0.0]}
    d[MOTOR_KEY].update(kw)
    return d


MOTOR_KEY = X.MOTOR


def kinds(e):
    return [v['kind'] for v in e.voice_log]


def test_rpm_loss_short_signal_caught():
    """구동기 감시 시간 초과가 0.1초만(메시지 하나) 켜져도 고장 정지. 뒤이은 두 번째 시간 초과로 '모터 오류'를 또 말하지 않음."""
    def s(t):
        d = drive(t)
        if abs(t - 3.05) < 0.01:  # 판단 시각 사이(3.05)에 한 번만
            d[MOTOR_KEY].update(status='WATCHDOG_TIMEOUT', timeout_latched=True, applied=[0, 0])
        if t >= 3.1:
            d[MOTOR_KEY].update(actual=[0, 0], applied=[0, 0])
        if t >= 8:
            d[MOTOR_KEY].update(status='WATCHDOG_TIMEOUT', timeout_latched=True)
        return d
    e = run_offgrid(s, 10)
    assert kinds(e).count('fault_stop') == 1 and 'motor_fault' not in kinds(e)
    v = [x for x in e.voice_log if x['kind'] == 'fault_stop'][0]
    # 12/23 "② 원인만": 원인이 정해진 뒤(0.5초) 관제 확정 원인 문장 그대로, 임시 문장("문제가 생겨 멈췄습니다")은 주변에 안 냄
    assert v['priority'] == 1 and v['text'] == core.FAULT_CTRL['rpm'][0]
    assert v['text_ko_tmpl'] == '바퀴 속도 명령이 끊겨 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요.'
    assert 'fault_stop' in core.NO_SPLIT_KINDS
    assert e.f['reason'] == 'fault_rpm'
    assert core._control_map(e.f, 'ko') == '바퀴 속도 명령이 끊겨 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요.'


def run_offgrid(steps, dur):
    """메시지는 0.05초 단위, 판단은 0.1초 단위(짧은 신호가 판단 사이에 들어가게)."""
    import json
    cfg = core.load_config(None, {k: json.loads(v) for k, v in (x.split('=', 1) for x in X.AMR01)})
    e = core.LiveEngine(cfg, None, sync_llm=True, log=lambda *a: None, people_debounce=True, min_interval_s=5.0,
                        ai_rosout_separate=True, restart_after_stop=True, stop_signal_immediate=True)
    for i in range(int(dur * 20)):
        t = round(i / 20, 2)
        for tp, v in steps(t).items():
            e.feed(tp, v, t)
        if i % 2 == 0:
            e.tick(t)
    return e


def test_velocity_loss():
    def s(t):
        d = drive(t)
        if t >= 3:
            d.pop(VEL)  # 속도 게이트 출력 끊김
            d[ROUTER] = {'mode': 'stale_zero', 'monitor_stopped': False}
            d[MOTOR_KEY].update(actual=[0, 0], applied=[0, 0])
        if t >= 3.3:
            d[X.RS] = {'phase': 'REPLANNING', 'busy': True, 'message': '자동 재계획 대기 · Nav2 drive 종료 (6, 104)', 'waypoints': 1}
        return d
    e = X.run(s, 8)
    assert kinds(e).count('fault_stop') == 1 and e.f['reason'] == 'fault_velocity'
    assert core._control_map(e.f, 'ko') == '속도 명령이 끊겨 로봇이 멈췄습니다.'
    assert core._control_map(e.f, 'en') == 'The robot stopped because its velocity commands stopped arriving (stale command).'


def test_program_exit_not_rpm_and_no_fake_start():
    """route_status·velocity_status가 함께 끊긴 뒤 0.3초에 감시 시간 초과(바퀴는 아직 돎) → 주행 프로그램 종료. 남은 5rpm으로 가짜 출발 없음."""
    def s(t):
        if t < 3:
            return drive(t)
        d = {X.MOTOR: dict(X.st('RUNNING')[X.MOTOR])}
        rpm = max(5.0, 300 - (t - 3) * 300)
        d[X.MOTOR].update(actual=[-rpm, rpm], applied=[0, 0])
        if t >= 3.3:
            d[X.MOTOR].update(status='WATCHDOG_TIMEOUT', timeout_latched=True)
        return d
    e = X.run(s, 12)
    assert kinds(e).count('fault_stop') == 1 and e.f['reason'] == 'fault_exit'
    assert core._control_map(e.f, 'ko') == '주행 프로그램이 꺼져 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요.'
    assert 'start' not in kinds(e) and 'motor_fault' not in kinds(e) and e.f['drive'] == 'stopped'  # 가짜 출발 없음


def test_after_arrival_timeout_rule_only_finished_phases():
    """busy가 false여도 단계가 REPLANNING이면 '주행 끝남'이 아님 → 시간 초과를 감추지 않음(모터 오류로 알림)."""
    def s(t):
        d = X.st('REPLANNING', t < 2, '정지 시험 후 재출발이 제한됩니다 · 주행 프로그램을 다시 실행하세요', 0)
        if t >= 3:
            d[X.MOTOR].update(status='WATCHDOG_TIMEOUT', timeout_latched=True)
        return d
    e = X.run(s, 6)
    assert e.f['motor_fault'] == 'communication timeout'


def test_drive_aborted_message_is_failure_not_replanning():
    e = X.run(lambda t: X.st('REPLANNING', True, '자동 재계획 대기 · Nav2 drive 종료 (6, 105) · 정지·위치·모터 상태 확인 중', 0), 3)
    assert e.f['drive'] == 'failed' and e.f['drive_aborted']
    assert core._control_map(e.f, 'ko') == '주행이 중단되어 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요.'


def test_llm_fact_label_rejected():
    e = X.run(lambda t: X.st('RUNNING', True, '', 300), 2)
    facts = core.engine8.render8(e.f, None, None, [])
    ok, why = core.C23.check_control('The robot has stopped with cause unknown. Route: following the planned route.', e.f, facts, None)
    assert not ok and 'label' in why
    ok, why = core.C23.check_control('The robot is driving and following the planned route.', e.f, facts, None)
    assert 'label' not in why


def test_slow_wheels_while_running_not_unknown_stop():
    """route_status RUNNING 중 바퀴가 3~8rpm으로 몇 초 서 있어도(자율주행 bag 10:33:21) 10rpm 기준을 쓰지 않음 → '원인 모를 정지' 없음."""
    e = X.run(lambda t: X.st('RUNNING', True, '다음 정지 지점으로 주행 중', 300 if t < 2 else 5), 8)
    assert e.f['drive'] == 'moving' and e.f.get('reason') is None
