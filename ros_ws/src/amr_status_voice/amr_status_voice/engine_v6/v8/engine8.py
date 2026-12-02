"""v8: 문장 품질 고침(2026-12-02). v6 엔진 + 사실 글 표현 3가지 + 지시문(주변 숫자 없는 예시, 배터리 단계). 검사·틀 문장은 그대로.

| # | 문제(v4·v6) | 고친 곳 |
|---|---|---|
| 2 | 주변 안내에 숫자("a person is 0.9 m ahead") | 지시문: 주변 안내 숫자 없는 예시(규칙 4 + 예시 2) |
| 3 | 경유지 뒤집힘("0 of 5 waypoints left" → "0 of 5 completed") | 사실 글: 남은 0이면 "all 5 waypoints passed", 남아 있으면 "2 of 5 waypoints left (3 passed)" |
| 4 | 배터리 low/critical인데 단계를 안 말함 | 사실 글 "Battery: critical, 19%"(단계 먼저) + 지시문 규칙 8과 예시 |
| 5 | 출발 전 "waiting for a drive request"(요청은 이미 받음) | 사실 글: 요청을 받고 아직 안 움직였으면 "Drive state: waiting to start (drive request accepted)" |
"""
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v6'))
import engine6  # noqa: E402  (v6 엔진; writer4.render를 render6으로 바꿔 둠)
import engine4  # noqa: E402
import writer4 as W  # noqa: E402

W2, T = W.W2, W.T
LEVEL_EN = {'정상': 'normal', '부족': 'low', '위험': 'critical'}

# ---------------- 사실 글 ----------------
_render6 = W.render
WAIT_KINDS = ('request_ok', 'start', 'arrive', 'canceled', 'request_rejected')


def waiting_to_start(f, all_events):
    """주행 요청을 받았고(request_ok) 그 뒤로 아직 출발·도착·취소가 없음."""
    if f['drive'] != 'idle':
        return False
    last = next((e for e in reversed(all_events or f['events']) if e['kind'] in WAIT_KINDS), None)
    return last is not None and last['kind'] == 'request_ok'


def render8(f, purpose=None, notice=None, all_events=None):
    lines = _render6(f, purpose, notice, all_events).split('\n')
    out = []
    for line in lines:
        if line == 'Drive state: idle' and waiting_to_start(f, all_events):
            line = 'Drive state: waiting to start (drive request accepted, not moving yet)'  # 5
        elif line.startswith('Battery: ') and f['battery']:
            b = f['battery']
            line = f"Battery: {LEVEL_EN[b['level']]}, {b['pct']}%" + (', charging' if b['charging'] else '')  # 4
        elif line.startswith('Route: ') and f['route'] and f['route']['n_wp']:
            r = f['route']
            old = f"{r['wp_left']} of {r['n_wp']} waypoints left"
            new = f"all {r['n_wp']} waypoints passed" if r['wp_left'] == 0 else \
                f"{r['wp_left']} of {r['n_wp']} waypoints left ({r['n_wp'] - r['wp_left']} passed)"  # 3
            line = line.replace(old, new)
        out.append(line)
    return '\n'.join(out)


W.render = render8  # _fresh(숫자 확인)도 같은 사실 글을 쓰게

# ---------------- 지시문 ----------------
# v4 지시문(writer4.SYS)에서 규칙 4에 한 문장을 더하고 규칙 8을 붙였다. 나머지는 그대로.
RULE4_OLD = 'If the robot stopped for a person or obstacle, ask them to step aside or clear the path.'
RULE4_NEW = ('If the robot stopped for a person or obstacle, ask them to step aside or clear the path. '
             'Never say a distance or any number to people nearby, for example "The robot has stopped because a person is in front, please step aside."')
assert W.SYS.count(RULE4_OLD) == 1
SYS8 = W.SYS.replace(RULE4_OLD, RULE4_NEW) + \
    '\n8. If Battery is low or critical, the control sentences must say the word "low" or "critical" with the percent, for example "The battery is critical at 19%."'

EXAMPLE_USER = W2.EXAMPLE_USER.replace('Time: 09:12:03\n', '').replace('Battery: 64% (normal)', 'Battery: normal, 64%')
EXAMPLE_ANSWER = W2.EXAMPLE_ANSWER
EXAMPLE2_USER = """[Facts]
Drive state: stopped for 1 s
Stop reason: obstacle ahead
Obstacle: ahead 0.9 m (lidar), type person (YOLO)
People nearby: 1, nearest 0.9 m
Battery: low, 35%
Route: final goal (no place name), all 3 waypoints passed, about 20 m left (follow_path feedback)
Location: no place name
Localization: TRACKING
Faults: none
Event 1 s ago: stopped: obstacle ahead (person), not cleared yet (1 s so far)
Announcement for people nearby: stopped by a person or obstacle"""
EXAMPLE2_ANSWER = ('{"public": "The robot has stopped because a person is in front, please step aside.", '
                   '"control": "The robot has stopped because a person is 0.9 m ahead, with all 3 waypoints passed and about 20 m left to the final goal. The battery is low at 35%."}')
SHOTS8 = [(EXAMPLE_USER, EXAMPLE_ANSWER), (EXAMPLE2_USER, EXAMPLE2_ANSWER)]


class Writer8(W.Writer):
    """writer4.Writer.write와 같고 지시문·예시만 v8."""

    def write(self, f, purpose, notice):
        facts = render8(f, purpose, notice, self.all_events)
        t0 = time.perf_counter()
        raw, info = self.llm.chat(SYS8, '[Facts]\n' + facts, self.max_tokens, shots=SHOTS8)
        ms = round((time.perf_counter() - t0) * 1e3)
        d = W2.parse(raw)
        tp = T.public(purpose, f, 'en') if purpose else None
        tc = T.control(f, 'en')
        rec = {'kind': 'status', 'purpose': purpose, 'notice': notice, 'facts': facts, 'raw': raw, 'llm_ms': ms,
               'tokens_in': info.get('prompt'), 'tokens_out': info.get('gen'), 'parsed': d is not None,
               'public_tmpl': tp, 'control_tmpl': tc, 'public_tmpl_ko': T.public(purpose, f, 'ko') if purpose else None,
               'control_tmpl_ko': T.control(f, 'ko')}
        if d is None:
            rec.update(public=tp, control=tc, public_mode='template', control_mode='template', public_llm=None, control_llm=None)
            return rec
        pub, ctl = d['public'].strip(), d['control'].strip()
        rec['public_llm'], rec['control_llm'] = pub, ctl
        cp = W.check(pub, f, facts, 'public', purpose, []) if purpose else None
        cc = W.check(ctl, f, facts, 'control', purpose, [])
        rec['check_public'], rec['check_control'] = cp, cc
        rec['public'], rec['public_mode'] = ((pub, 'llm') if cp and cp['ok'] else (tp, 'template')) if purpose else (None, None)
        rec['control'], rec['control_mode'] = (ctl, 'llm') if cc['ok'] else (tc, 'template')
        return rec


class Engine(engine6.Engine):
    def __init__(self, cfg, model=None, lift_present=False):
        super().__init__(cfg, model, lift_present)
        self.writer = Writer8(model) if model is not None else None
