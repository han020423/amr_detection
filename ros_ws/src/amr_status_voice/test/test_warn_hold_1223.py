"""12/23 경고류 깜빡임 거르기 시험(ROS 필요 없음, 사용자 "ㅇㅇ 1이랑 2 진행해"). IPC 12/22 뒤 라이다 창 오염 경고가 1초마다 켜졌다 꺼져
관제 상태가 계속 바뀌고 LLM 요청이 다 취소되던 것. 경고는 3초(anomaly.warn_on_s) 넘게 이어져야 있음, 5초(warn_off_s) 넘게 꺼져야 없음.
비상정지·모터 고장·장애물 정지·주변 안내는 바로.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_amr02_1216 as J  # noqa: E402
from amr_status_voice import core  # noqa: E402

DIAG = '/diagnostics'


def diag(level):
    return [{'name': 'sick_lidar_rear: State', 'level': level, 'message': 'Contamination warning' if level else 'OK'}]


def run(steps, dur, ov=None):
    cfg = core.load_config(None, {k: json.loads(v) for k, v in (x.split('=', 1) for x in J.OV + (ov or []))})
    e = core.LiveEngine(cfg, None, sync_llm=True, log=lambda *a: None, people_debounce=True, min_interval_s=5.0,
                        ai_rosout_separate=True, restart_after_stop=True, stop_signal_immediate=True)
    seen = []
    for i in range(int(dur * 10)):
        t = round(i / 10, 1)
        for tp, v in steps(t).items():
            e.feed(tp, v, t)
        e.tick(t)
        seen.append((t, any(a['kind'] == 'diag' for a in e.f['anomalies']), core.engine4.state_key(e.f)))
    return e, seen


def flicker(t, until=20):
    d = J.base(t)
    d[DIAG] = diag(1 if (t < until and int(t) % 2 == 0) else 0)  # 1초 켜짐·1초 꺼짐
    return d


def test_flicker_held_on_then_off():
    e, seen = run(flicker, 30)
    on = [t for t, a, _ in seen if a]
    assert on and 3.9 <= on[0] <= 4.1  # 켜짐이 3초 넘게 이어진 때(0~0.9·2~2.9·4초에 다시 켜짐) 있음
    assert all(a for t, a, _ in seen if 4.1 <= t < 20)  # 깜빡이는 동안 계속 있음
    assert not any(a for t, a, _ in seen if t >= 24.1)  # 마지막 켜짐(18초대) 뒤 5초 넘게 꺼져야 없음
    keys = [k for t, _, k in seen if 4.5 <= t < 19]
    assert len(set(keys)) == 1  # 깜빡이는 동안 관제 상태가 바뀌지 않음


def test_before_fix_flicker_changes_state():
    e, seen = run(flicker, 12, ov=['anomaly.warn_on_s=0', 'anomaly.warn_off_s=0'])  # 고치기 전과 같음
    keys = [k for t, _, k in seen if 1 <= t < 12]
    assert len(set(keys)) == 2 and sum(1 for a, b in zip(keys, keys[1:]) if a != b) >= 9


def test_short_blip_not_shown():
    e, seen = run(lambda t: dict(J.base(t), **{DIAG: diag(1 if 2 <= t < 3 else 0)}), 12)
    assert not any(a for _, a, _ in seen)  # 1초만 켜짐 → 상태에 안 나옴


def test_urgent_not_delayed():
    e, _ = run(lambda t: dict(J.forward_then_stop(t, lf=0.45), **{DIAG: diag(1 if int(t) % 2 == 0 else 0)}), 7)
    v = [x for x in e.voice_log if x['kind'] == 'obstacle_stop']
    assert v and v[0]['t'] <= 4.1  # 장애물 정지 안내는 거르기와 상관없이 바로
    m = {'status': 'DISARMED', 'fault': True, 'timeout_latched': False, 'applied': [0, 0], 'actual': [0, 0]}
    e, seen = run(lambda t: dict(J.base(t), **{DIAG: diag(1 if int(t) % 2 == 0 else 0), '/amr_motor_state': m if t >= 2 else dict(m, fault=False)}), 5)
    assert e.f['motor_fault'] and any(a['kind'] == 'motor_fault' for a in e.f['anomalies'])
    assert 'motor_fault' in [x['kind'] for x in e.voice_log] and [x for x in e.voice_log if x['kind'] == 'motor_fault'][0]['t'] <= 2.1  # 모터 고장은 바로
