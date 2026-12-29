"""12/22 모터 고장·이상 동작 LLM 2단계 시험: 가짜 고장 상황 21개에서 확정 관제 문장과 LLM 문장을 나란히.
  python eval_motor_llm.py <amr_status_voice 패키지 폴더> <LLM 모델 폴더> <출력 json> [--guess both|on|off]
AMR-01 설정(map_ 프로필), route_status 주행 + /amr_motor_state + /amr/battery. 결과: 상황마다 확정 문장(영·한), LLM 원문, 지킴 검사 결과·이유, 걸린 시간.
"""
import json
import os
import sys

PKG, MODEL, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
GUESS = sys.argv[sys.argv.index('--guess') + 1] if '--guess' in sys.argv else 'both'
sys.path.insert(0, PKG)
sys.path.insert(0, os.path.join(PKG, 'test'))
import test_map_fix_1221 as X  # noqa: E402
from amr_status_voice import core, llm_backends  # noqa: E402

RS, MOTOR, BAT = X.RS, X.MOTOR, '/amr/battery'


def motor(ap, ac, **kw):
    d = {'status': 'ARMED', 'armed': True, 'fault': False, 'timeout_latched': False, 'applied': list(ap), 'actual': list(ac),
         'encoder_enabled': True, 'ack_warning_count': 0, 'encoder_warning_count': 0, 'last_ack_warning': None, 'last_encoder_warning': None}
    d.update(kw)
    return d


OK = motor([-300, 300], [-296, 297])


def scen(problem, at=8.0, rotate=False, battery=70, wp=3, after='RUNNING'):
    """0~2초 대기(EDITING) → 2초 출발(RUNNING) → (rotate면 4~6초 ROTATING) → at초부터 problem 모터 상태."""
    def s(t):
        if t < 2:
            d = X.st('EDITING', False, '출발 대기', 0, waypoints=wp)
            d[MOTOR] = motor([0, 0], [0, 0])
        elif rotate and 4 <= t < 6:
            d = X.st('ROTATING', True, '정지 확인 완료 · 제자리 방향 정렬 중', 200, waypoints=wp)
            d[MOTOR] = motor([200, 200], [198, 199])
        else:
            d = X.st(after if t >= at else 'RUNNING', after != 'ARRIVED' or t < at, '다음 정지 지점으로 주행 중', 300, waypoints=wp)
            d[MOTOR] = problem if t >= at else OK
        d[BAT] = {'percent': battery, 'charging': False}
        return d
    return s


def fault(**kw):
    return motor([0, 0], [0, 0], fault=True, status='DISARMED', **kw)


CASES = [
    ('한쪽(왼) 주행 중', scen(motor([-300, 300], [0, 291]))),
    ('한쪽(오) 회전 뒤', scen(motor([-300, 300], [-288, 2]), rotate=True)),
    ('두 바퀴 출발 직후', scen(motor([-300, 300], [0, 0]), at=2.5)),
    ('두 바퀴 배터리 18%', scen(motor([-300, 300], [1, 0]), battery=18)),
    ('명령 없이 돎 도착 뒤', scen(motor([0, 0], [-150, 160]), after='ARRIVED')),
    ('명령 없이 돎 주행 중', scen(motor([0, 0], [-220, 210]))),
    ('한쪽(왼) 경유지 1', scen(motor([-300, 300], [-3, 280]), wp=1, battery=45)),
    ('두 바퀴 회전 뒤', scen(motor([-300, 300], [0, 0]), rotate=True)),
    ('고장 Node1 Heartbeat', scen(fault(first_error='Node 1 Heartbeat stale'))),
    ('고장 Node2 TPDO1 + 경고', scen(fault(first_error='Node 2 TPDO1 stale', last_ack_warning='Node 2 ack timeout', ack_warning_count=3))),
    ('고장 Node2 EMCY', scen(fault(first_error='Node 2 EMCY 0x2310'))),
    ('고장 Node1 vendor', scen(fault(first_error='Node 1 TPDO1 vendor fault'))),
    ('고장 NMT', scen(fault(first_error='drive not NMT Operational'))),
    ('고장 STOP 확인', scen(fault(first_error='STOP verification timeout'))),
    ('고장 RPDO zero', scen(fault(first_error='RPDO zero stop: actual RPM verification timeout'))),
    ('고장 serial backlog', scen(fault(first_error='serial RX backlog'))),
    ('고장 외부 CAN', scen(fault(first_error='unexpected external CAN command or command echo'))),
    ('고장 Node2 코드', scen(fault(first_error='Node 2 error code 0x7500'))),
    ('고장 Node1 Enable', scen(fault(first_error='Node 1 fault during Enable'), at=2.5)),
    ('고장 글 없음 + 엔코더 경고', scen(fault(last_encoder_warning='Node 1 encoder stale', encoder_warning_count=2))),
    ('고장 코드 목록', scen(fault(motor_error_codes={'2': 0x2310}))),
]


def run(model, s, guess, dur=16):
    ov = X.AMR01 + [f'motor_check.llm_guess={"true" if guess else "false"}']
    cfg = core.load_config(None, {k: json.loads(v) for k, v in (x.split('=', 1) for x in ov)})
    e = core.LiveEngine(cfg, model, lift_present=False, sync_llm=True, log=lambda *a: None, people_debounce=True, min_interval_s=5.0,
                        ai_rosout_separate=True, restart_after_stop=True, stop_signal_immediate=True)
    for i in range(int(dur * 10)):
        t = round(i / 10, 1)
        for tp, v in s(t).items():
            e.feed(tp, v, t)
        e.tick(t)
    return e


def main():
    core.engine4.T.control = core._control_map
    model = llm_backends.make('hf_inproc', MODEL)
    res = []
    for g in {'both': (True, False), 'on': (True,), 'off': (False,)}[GUESS]:
        for name, s in CASES:
            e = run(model, s, g)
            r = (e.motor_llm_log or [None])[0]
            vo = [(v['kind'], v['text'], v['text_ko_tmpl']) for v in e.voice_log if v['kind'] in ('motor_fault', 'motor_abnormal')]
            fixed_ko = next((s_['tmpl_ko'] for s_ in e.status_log if r and s_['text'] == r['fixed']), None)
            res.append({'case': name, 'guess': g, 'voice': vo, 'fixed': r and r['fixed'], 'fixed_ko': fixed_ko, 'facts': r and r['facts'],
                        'llm': r and r['raw'], 'ok': r and r['ok'], 'why': r and r['why'], 'llm_ms': r and r['llm_ms'],
                        'since_event_s': r and r['since_event_s'], 'shown': e.status_log[-1]['text'], 'shown_mode': e.status_log[-1]['mode']})
            print(name, g, r and r['ok'], r and r['why'], r and r['llm_ms'], '|', r and r['raw'], flush=True)
    json.dump(res, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
