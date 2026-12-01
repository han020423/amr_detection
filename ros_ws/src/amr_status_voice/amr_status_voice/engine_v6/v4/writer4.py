"""v4 실시간 문장(관제·주변): v2 Writer를 바탕으로 고친 것.

v2·v3에서 틀린 원인 대책
1. 사건 시각은 'N s ago' / 'N min ago'로만 쓰고(시계 시각 줄 삭제), 문장 속 시간 표현은 사실 글에 있어야 통과.
2. 상태 검사 보강: 사실에 fault/error가 있으면 관제 문장에도 그 뜻이 있어야 하고, 리프트가 오류·정지인데 "작동 중"이라 쓰면 탈락.
3. 정지 사건은 "cleared after N s, robot started again"까지 적는다.
주변 안내는 출발·도착·리프트·사람/장애물 정지가 LLM(검사 탈락이면 틀 문장).
"""
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v2'))
import templates as T  # noqa: E402
import writer as W2  # noqa: E402

sys.path.insert(0, os.path.join(HERE, '..', 'v3'))
from analyze import TIME_RE, norm_time  # noqa: E402


def ago(dt):
    dt = max(0, int(round(dt)))
    return f'{dt} s ago' if dt < 120 else f'{dt // 60} min ago'


def event_lines(all_events, now, window=600, keep=6):
    """사건 줄. 정지는 풀린 시각까지."""
    ev = [e for e in all_events if now - e['t'] <= window]
    out = []
    for i, e in enumerate(ev):
        d = e['detail']
        if e['kind'] == 'stop':
            nxt = next((x for x in ev[i + 1:] if x['kind'] in ('start', 'recovery_start', 'replan', 'path_fail', 'canceled')), None)
            if nxt is not None:
                d = f"stopped: {d}, cleared after {int(round(nxt['t'] - e['t']))} s" + (', robot started again' if nxt['kind'] == 'start' else f", then {nxt['detail']}")
            else:
                d = f"stopped: {d}, not cleared yet ({int(round(now - e['t']))} s so far)"
        elif e['kind'] == 'start':
            continue  # 정지 줄에 합침(정지 뒤가 아닌 출발은 아래에서 따로)
        out.append((e['t'], f"Event {ago(now - e['t'])}: {d}"))
    for e in ev:
        if e['kind'] == 'start':
            prev = [x for x in ev if x['t'] < e['t']]
            if not prev or prev[-1]['kind'] != 'stop':
                out.append((e['t'], f"Event {ago(now - e['t'])}: started moving"))
    out.sort()
    return [s for _, s in out[-keep:]]


def render(f, purpose=None, notice=None, all_events=None):
    base = W2.render(f, purpose, notice).split('\n')
    out = []
    skip = False
    for line in base:
        if line.startswith('Time:'):
            continue
        if line.startswith('Recent events'):
            skip = True
            continue
        if skip and line.startswith('- '):
            continue
        skip = False
        if line.startswith('Stops at this same spot:'):
            line = re.sub(r' \(\d\d:\d\d(, \d\d:\d\d)*\)', '', line)
        if line.startswith('Announcement for people nearby'):
            out += event_lines(all_events if all_events is not None else f['events'], f['t'], window=STATUS_EVENT_WINDOW_S)
        out.append(line)
    return '\n'.join(out)


STATUS_EVENT_WINDOW_S = 30  # 다듬기 1회: 상태 문장에는 최근 30초 사건만(지난 정지를 되풀이하며 시각을 잘못 붙임)

FAULT_WORD = re.compile(r'\b(fault|error|failure|failed|problem|issue|malfunction|warning|overcurrent|overload)\b', re.I)


def extra_errors(text, f, facts, who, purpose):
    bad = []
    t = text.lower()
    faults = [a for a in f['anomalies'] if (a['kind'] == 'diag' and 'error' in a['what']) or a['kind'] == 'motor_fault']
    lift_err = f['lift_present'] and f['lift'] == 'error'
    if who == 'control' and (faults or lift_err or f['motor_fault']) and not FAULT_WORD.search(text):
        bad.append('fault in facts but not in sentence')
    if who == 'public' and purpose == 'lift' and lift_err and not FAULT_WORD.search(text):
        bad.append('lift error but sentence has no problem word')
    if re.search(r'lift', t) and re.search(r'(operat|happening|taking place|in progress|working|moving|going (up|down)|raising|lowering)', t) \
            and f['lift'] not in ('raising', 'lowering'):
        bad.append(f"says lift operating (lift {f['lift']})")
    for m in TIME_RE.finditer(text):
        if m.group(0).lower() == 'ago' or norm_time(m.group(0)) not in norm_time(facts):
            bad.append(f'time "{m.group(0)}" not in facts')
            break
    if re.search(r'\b\d{1,2}:\d{2}\b', text):
        bad.append('clock time')
    return bad


def check(text, f, facts, who, purpose, table):
    c = W2.check(text, f, facts, who, purpose, table)
    # 다듬기 1회: "was stopped … and has resumed driving"처럼 지난 정지 + 지금 주행은 맞는 말(v2 규칙 오판 풀기)
    if f['drive'] == 'moving' and re.search(r'resum|started again|now (driving|moving)|is (now )?driving|has started', text, re.I):
        c['state'] = [x for x in c['state'] if not x.startswith('says stopped')]
        if not c['state'] and 'state' in c['why']:
            c['why'].remove('state')
        c['ok'] = not c['why']
    ex = extra_errors(text, f, facts, who, purpose)
    if ex:
        c['state'] = c['state'] + ex
        if 'state' not in c['why']:
            c['why'].append('state')
        c['ok'] = False
    return c


SYS = W2.SYS.replace(
    '4. public: exactly one sentence (join parts with a comma, never two sentences) spoken to people next to the robot. Tell them what to do, politely. No numbers.',
    '4. public: exactly one sentence (join parts with a comma, never two sentences) spoken to people next to the robot. Say what the robot is doing and what they should do, politely. No numbers. If the robot stopped for a person or obstacle, ask them to step aside or clear the path. If something has a fault or error, say there is a problem.') + \
    '\n7. For time, use only the "ago" expressions written in [Facts]; never write clock times. If [Facts] lists a fault or error, the control sentence must mention it.'


class Writer:
    def __init__(self, llm, max_tokens=160):
        self.llm, self.max_tokens = llm, max_tokens
        self.all_events = []

    def write(self, f, purpose, notice):
        facts = render(f, purpose, notice, self.all_events)
        t0 = time.perf_counter()
        raw, info = self.llm.chat(SYS, '[Facts]\n' + facts, self.max_tokens, shots=[(W2.EXAMPLE_USER, W2.EXAMPLE_ANSWER)])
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
        cp = check(pub, f, facts, 'public', purpose, []) if purpose else None
        cc = check(ctl, f, facts, 'control', purpose, [])
        rec['check_public'], rec['check_control'] = cp, cc
        rec['public'], rec['public_mode'] = ((pub, 'llm') if cp and cp['ok'] else (tp, 'template')) if purpose else (None, None)
        rec['control'], rec['control_mode'] = (ctl, 'llm') if cc['ok'] else (tc, 'template')
        return rec
