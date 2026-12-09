"""12/09 정지 신호 바로 쓰기(drive.stop_signal_immediate) 오프라인 확인. ROS 필요 없음.
  python stop_signal_offline.py
가짜 AMR 시나리오(리허설 scen_rehearsal REH 30분 + v5 평소 운행들, 단계 A)를 노드 엔진(LiveEngine, LLM 없이 틀 문장)에
켬·끔 두 번 넣고 비교한다.
- 사람·장애물 정지 안내(obstacle_stop) 시각이 얼마나 당겨지는지(같은 정지끼리 짝)
- 잘못 켜짐: 그 tick에 비상정지·감속정지 신호가 둘 다 False/없음인데 켬 판만 'stopped'인 tick 수(0이어야 함)
- 정지 상태로 바뀐 시각(drive→stopped) 당겨짐
시나리오의 감속정지 신호는 v2/scenarios.py 규칙(바퀴 0 + 주행 단계 + 장애물 가까움일 때 True, 실제 제어 답과 같은 뜻).
"""
import json
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.join(HERE, '..', '..', '..', 'ros_ws', 'src', 'amr_status_voice')
sys.path.insert(0, PKG)
from amr_status_voice import core  # noqa: E402  (엔진 복사본 먼저 불러 모듈 이름을 잡음)

sys.path.insert(0, os.path.join(HERE, '..', 'v5'))
sys.path.insert(0, os.path.join(HERE, '..', 'v4'))
sys.path.insert(0, HERE)
from run5 import build, keep, rename  # noqa: E402
import scen_rehearsal  # noqa: E402


def run(sc, on):
    cfg = core.load_config()
    e = core.LiveEngine(cfg, None, lift_present=sc.lift, sync_llm=True, log=lambda *a: None, stop_signal_immediate=on)
    hz = cfg['tick_hz']
    ticks = []
    for i in range(int(sc.dur * hz) + 1):
        t = i / hz
        for topic, msg in sc.messages(t, i):
            for tp, m in rename(topic, msg, 'A'):
                if keep(tp, 'A'):
                    e.feed(tp, m, t)
        e.tick(t)
        sig = bool(e.inp.get('estop_stopped', t)) or bool(e.inp.get('decel_stopped', t))
        ticks.append((round(t, 1), e.f['drive'], sig, e.f['reason']))
    return e, ticks


def main():
    scs = [s for s in scen_rehearsal.build() if s.id == 'REH'] + build()
    rows, total_false, gains, sgains = [], 0, [], []
    for sc in scs:
        e0, t0 = run(sc, False)
        e1, t1 = run(sc, True)
        false = sum(1 for a, b in zip(t0, t1) if b[1] == 'stopped' and a[1] != 'stopped' and not b[2])
        total_false += false
        v0 = [v['t'] for v in e0.voice_log if v['kind'] == 'obstacle_stop']
        v1 = [v['t'] for v in e1.voice_log if v['kind'] == 'obstacle_stop']
        pair = [(a, min(v1, key=lambda b: abs(b - a))) for a in v0 if v1]
        g = [round(a - b, 1) for a, b in pair if abs(a - b) <= 5]
        gains += g

        def stops(ts):
            return [t for (t, d, _, _), (_, pd, _, _) in zip(ts[1:], ts) if d == 'stopped' and pd != 'stopped']
        s0, s1 = stops(t0), stops(t1)
        sg = [round(a - min(s1, key=lambda b: abs(b - a)), 1) for a in s0 if s1 and abs(a - min(s1, key=lambda b: abs(b - a))) <= 5]
        sgains += sg
        reasons_diff = sum(1 for a, b in zip(t0, t1) if a[1] == b[1] == 'stopped' and a[3] != b[3])
        rows.append({'scenario': sc.id, 'dur_s': sc.dur, 'obstacle_voice_off_on': (len(v0), len(v1)), 'voice_earlier_s': g,
                     'stop_earlier_s_med': st.median(sg) if sg else None, 'false_stop_ticks': false, 'reason_differs_ticks': reasons_diff,
                     'signal_used': e1.stop_signal_used})
    for r in rows:
        print(json.dumps(r, ensure_ascii=False))
    print(json.dumps({'scenarios': len(rows), 'obstacle_voice_pairs': len(gains), 'voice_earlier_med_s': st.median(gains) if gains else None,
                      'voice_earlier_min_max': (min(gains), max(gains)) if gains else None,
                      'stop_earlier_med_s': st.median(sgains) if sgains else None, 'false_stop_ticks_total': total_false}, ensure_ascii=False))


if __name__ == '__main__':
    main()
