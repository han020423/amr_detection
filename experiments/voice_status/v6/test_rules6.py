"""v6 규칙 고침 단위 확인(작은 시험). LLM·GPU 안 씀. python test_rules6.py → 항목별 통과/실패.

1 경로·위치 없음: 거리 모름, route_status arrived·follow_path 성공으로 도착, 도착 확인 못 하면 대기 30초에 구간 끝
2 주행 단계 없음: 목적지 근처 멈춤 = 대기, 출발 전 경로 계산 = 대기, 리프트 내린 뒤 = 대기(원인 모를 정지 아님)
3 바퀴·주행 단계 둘 다 없음: 감속정지 True = 정지(정지 사건), False 1초 = 주행(출발 사건), 30초 뒤 모름
4 바뀔 때만 오는 route_status: stream은 3초 뒤 모름, latched는 마지막 값 유지·60초 뒤 모름, latched는 끊김으로 안 셈
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import engine6  # noqa: E402
import facts6  # noqa: E402
import inputs6  # noqa: E402

CFG = json.load(open(os.path.join(HERE, '..', 'v2', 'config.json'), encoding='utf-8'))
RS = '/real_amr/saved_map/route_status'
ENC = '/sensor_calibration/encoder_wheel_delta'
MK = '/real_amr/saved_map/route_markers'
POSE = '/real_amr/localization/pose'
DECEL = '/amr/safety/deceleration_stopped'
ESTOP = '/amr/safety/emergency_stopped'
FOLLOW = '/follow_path/_action/status'
LIFT = '/amr/lift_state'


class Sim:
    """10Hz로 토픽을 넣고 사실을 만든다. pub: 매 tick 보낼 {토픽: 값} 을 돌려주는 함수."""

    def __init__(self, lift=False):
        inputs6.MODE = 'latched'
        self.inp = inputs6.Inputs(CFG['stale_s'], lift)
        self.fb = facts6.FactBuilder(CFG, lift, [])
        self.legs = engine6.Legs6()
        self.t = 0.0
        self.f = None
        self.kinds = []
        self.legs_out = []

    def run(self, secs, pub):
        for _ in range(int(round(secs * 10))):
            self.t = round(self.t + 0.1, 1)
            for tp, v in pub(self.t).items():
                self.inp.update(tp, v, self.t)
            self.f = self.fb.build(self.inp, self.t)
            new = [e for e in self.fb.events if e['t'] == self.t]
            self.kinds += [e['kind'] for e in new]
            k = self.legs.update(self.f, new, self.t)
            if k:
                self.legs_out.append((k, self.legs.facts(self.f, self.t, k), self.legs.template(self.f, self.t, k, 'en')))
                self.legs.mark(self.t)
                if k == 'leg_done':
                    self.legs.end_leg(self.t)
        return self.f


def enc(rpm):
    return lambda t: {ENC: [t, rpm, rpm]}


def merge(*fs):
    return lambda t: {k: v for f in fs for k, v in f(t).items()}


RESULTS = []


def check(item, name, ok, detail=''):
    RESULTS.append((item, name, bool(ok), detail))


def t1_no_route():
    # 위치·마커 없음. route_status 있음. 주행 30초 → 도착(phase arrived)
    s = Sim()
    s.run(2, merge(enc(0), lambda t: {RS: {'phase': 'idle'}}))
    s.run(30, merge(enc(20), lambda t: {RS: {'phase': 'driving'}}))
    s.run(3, merge(enc(0), lambda t: {RS: {'phase': 'arrived'}}))
    check(1, 'route_status arrived로 도착 사건(경로 없음)', 'arrive' in s.kinds, s.kinds)
    lo = [x for x in s.legs_out if x[0] == 'leg_done']
    check(1, '구간 요약 나감(leg_done)', len(lo) == 1, [x[0] for x in s.legs_out])
    if lo:
        dl = [l for l in lo[0][1] if l.startswith('Distance driven')]
        check(1, "거리 = 'unknown'(0 m 아님)", dl and 'unknown' in dl[0], dl)
        check(1, "틀 문장에 '0 m' 없음", '0 m driven' not in lo[0][2], lo[0][2])
    # follow_path 성공(4)으로 도착
    s = Sim()
    s.run(2, merge(enc(0), lambda t: {FOLLOW: 2}))
    s.run(20, merge(enc(20), lambda t: {FOLLOW: 2}))
    s.run(3, merge(enc(0), lambda t: {FOLLOW: 4}))
    check(1, 'follow_path SUCCEEDED로 도착 사건(경로·주행 단계 없음)', s.kinds.count('arrive') == 1, s.kinds)
    # 도착 신호가 하나도 없으면 대기 30초에 구간 끝(도착 확인 안 됨)
    s = Sim()
    s.run(2, enc(0))
    s.run(20, enc(20))
    s.run(35, enc(0))
    le = [x for x in s.legs_out if x[0] == 'leg_end']
    check(1, "도착 신호 없음 → 대기 30초에 'leg_end'", len(le) == 1 and 'arrive' not in s.kinds, [x[0] for x in s.legs_out])
    if le:
        check(1, "leg_end 사실 글에 '도착 확인 안 됨'", 'arrival is not confirmed' in le[0][1][0], le[0][1][0])
        tl = [l for l in le[0][1] if l.startswith('Time since')]
        check(1, '구간 시간 = 대기 시작까지(약 20초)', tl and tl[0].endswith(('20 s', '21 s', '19 s')), tl)


MARK = [{'id': 0, 'type': 0, 'x': 10.0, 'y': 0.0, 'yaw': 0.0}]


def t2_no_phase():
    # 주행 단계 없음. 마커·위치·바퀴 있음
    s = Sim(lift=True)
    pose = {'x': 0.0}
    pub = lambda rpm, lift='down': (lambda t: {ENC: [t, rpm, rpm], MK: MARK, POSE: {'x': pose['x'], 'y': 0.0, 'yaw': 0.0}, LIFT: lift})
    f = s.run(3, pub(0))  # 경로 받고 출발 전(경로 계산)
    check(2, "출발 전 바퀴 0 = 'idle'(원인 모를 정지 아님)", f['drive'] == 'idle' and 'stop' not in s.kinds, (f['drive'], f['reason'], s.kinds))
    for _ in range(100):
        pose['x'] += 0.1
        s.run(0.1, pub(20))
    f = s.run(3, pub(0))  # 목적지(10,0)에서 멈춤
    check(2, '목적지 도착 사건', 'arrive' in s.kinds, s.kinds)
    check(2, "목적지에서 멈춤 = 'idle'", f['drive'] == 'idle' and f['reason'] is None, (f['drive'], f['reason']))
    f = s.run(4, pub(0, 'lowering'))
    check(2, "리프트 내리는 중 = 'lift'", f['drive'] == 'lift', f['drive'])
    f = s.run(3, pub(0, 'down'))
    check(2, "리프트 내린 뒤 = 'idle'", f['drive'] == 'idle', (f['drive'], f['reason']))
    check(2, "이 운행에 '원인 모를 정지' 사건 0", not [e for e in s.fb.events if e['kind'] == 'stop' and 'unknown' in e['detail']],
          [e['detail'] for e in s.fb.events if e['kind'] == 'stop'])
    # 주행 중 경로 위에서 바퀴 0 + 정지 신호 없음 → 여전히 '정지'(원인 모름)는 남아야 함(고침이 정지를 지우면 안 됨)
    s = Sim()
    pose = {'x': 0.0}
    s.run(1, pub(0))
    for _ in range(30):
        pose['x'] += 0.1
        s.run(0.1, pub(20))
    f = s.run(3, pub(0))
    check(2, "경로 중간에서 멈춤 = 여전히 'stopped'(대기로 숨기지 않음)", f['drive'] == 'stopped', (f['drive'], f['reason']))


def t3_flags_only():
    s = Sim()
    f = s.run(2, lambda t: {DECEL: False, ESTOP: False})
    check(3, "처음(신호 False만) = 'unknown'", f['drive'] == 'unknown', f['drive'])
    f = s.run(3, lambda t: {DECEL: True, ESTOP: False})
    check(3, "감속정지 True = 'stopped' + 정지 사건", f['drive'] == 'stopped' and 'stop' in s.kinds, (f['drive'], s.kinds))
    f = s.run(0.5, lambda t: {DECEL: False, ESTOP: False})
    check(3, "False 0.5초 = 아직 'stopped', 이유 유지", f['drive'] == 'stopped' and f['reason'] != 'unknown', (f['drive'], f['reason']))
    f = s.run(1.0, lambda t: {DECEL: False, ESTOP: False})
    check(3, "False 1초 넘음 = 'moving' + 출발 사건", f['drive'] == 'moving' and 'start' in s.kinds, (f['drive'], s.kinds))
    check(3, '정지 사건 이유가 원인 모름이 아님', all('unknown' not in e['detail'] for e in s.fb.events if e['kind'] == 'stop'),
          [e['detail'] for e in s.fb.events if e['kind'] == 'stop'])
    f = s.run(31, lambda t: {DECEL: False, ESTOP: False})
    check(3, "풀린 뒤 30초 지나면 'unknown'(계속 주행이라 단정 안 함)", f['drive'] == 'unknown', f['drive'])
    f = s.run(2, lambda t: {DECEL: False, ESTOP: True})
    check(3, "비상정지 True = 'stopped'(이유 estop)", f['drive'] == 'stopped' and f['reason'] == 'estop', (f['drive'], f['reason']))
    # 라이다가 신호보다 먼저 비어도 1초 대기 동안 물체 유지(안 그러면 '다른 물체로 정지'로 보여 정지 안내가 다시 나가고 출발 안내가 밀림)
    LF = '/amr/lidar_front_distance'
    s2 = Sim()
    s2.run(2, lambda t: {DECEL: True, LF: 0.9})
    before = s2.f['obstacle']
    f = s2.run(0.5, lambda t: {DECEL: False, LF: 5.0})
    check(3, '신호 꺼지고 1초 대기 동안 정지 물체 유지', before is not None and f['obstacle'] == before, (before, f['obstacle']))
    check(3, "추정 주행은 구간 요약을 시작하지 않음", s.legs.leg is None and not s.legs_out, s.legs_out)
    # 사실 글에 '추정' 표시
    import writer4 as W
    s = Sim()
    s.run(2, lambda t: {DECEL: True})
    f = s.run(1.5, lambda t: {DECEL: False})
    txt = W.render(f)
    check(3, "사실 글에 'driving (assumed: ...)' 표시", 'Drive state: driving (assumed' in txt, [l for l in txt.split('\n') if l.startswith('Drive')])


def t4_change_only():
    for mode in ('stream', 'latched'):
        inputs6.MODE = mode
        inp = inputs6.Inputs(CFG['stale_s'])
        inp.update(RS, {'phase': 'driving'}, 0.0)  # 바뀔 때 한 번만 옴
        v5, v30, v61 = inp.get('route_status', 5.0), inp.get('route_status', 30.0), inp.get('route_status', 61.0)
        miss = inp.missing(30.0)
        if mode == 'stream':
            check(4, 'stream: 3초 지나면 모름', v5 is None, v5)
            check(4, "stream: 끊김(이상)으로 셈", 'route_status' in miss, miss)
        else:
            check(4, 'latched: 5초·30초 뒤에도 마지막 값 유지', v5 == {'phase': 'driving'} and v30 == {'phase': 'driving'}, (v5, v30))
            check(4, 'latched: 60초 넘으면 모름', v61 is None, v61)
            check(4, "latched: 끊김(이상)으로 안 셈", 'route_status' not in miss and 'route_status' not in inp.missing(70.0), miss)
    inputs6.MODE = 'latched'
    check(4, '기본값 latched·60초', inputs6.MODE == 'latched' and inputs6.MAX_AGE_S == 60.0, (inputs6.MODE, inputs6.MAX_AGE_S))


def main():
    for fn in (t1_no_route, t2_no_phase, t3_flags_only, t4_change_only):
        try:
            fn()
        except Exception as e:  # 시험 함수 자체가 깨지면 실패로 기록
            check(fn.__name__, '예외', False, repr(e))
    for item, name, ok, detail in RESULTS:
        print(f"[{'통과' if ok else '실패'}] {item} {name}" + ('' if ok else f'  ← {detail}'))
    n_ok = sum(r[2] for r in RESULTS)
    print(f'{n_ok}/{len(RESULTS)} 통과')
    json.dump([{'item': str(i), 'name': n, 'ok': o, 'detail': str(d)} for i, n, o, d in RESULTS],
              open(os.path.join(HERE, '..', 'results', 'v6_unit.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return 0 if n_ok == len(RESULTS) else 1


if __name__ == '__main__':
    sys.exit(main())
