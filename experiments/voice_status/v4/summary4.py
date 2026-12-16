"""v4 관제 구간·주기 요약. 구간 = 출발 → 도착. 구간이 끝날 때 + 이동 중 5분마다.

숫자(걸린 시간, 달린 거리, 정지 횟수·이유·풀린 시간, 배터리 변화, 경유지, 재계획)는 규칙이 계산해 넣고 LLM은 문장만 쓴다.
검사: 숫자는 사실 글에 있어야, 시간 표현은 사실 글에 있어야, 2문장 이내, 진행 중인데 "도착/완료"라 하거나 정지가 있는데 "정지 없음"이라 하면 탈락.
"""
import json
import math
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v2'))
import writer as W2  # noqa: E402

sys.path.insert(0, os.path.join(HERE, '..', 'v3'))
from analyze import TIME_RE, norm_time  # noqa: E402


def dur(s):
    s = int(round(s))
    return f'{s // 60} min {s % 60} s' if s >= 60 else f'{s} s'


def dur_ko(s):
    s = int(round(s))
    return f'{s // 60}분 {s % 60}초' if s >= 60 else f'{s}초'


class Legs:
    def __init__(self):
        self.leg = None
        self.last_summary_t = None
        self.done = []

    def update(self, f, events_now, now):
        """반환: 요약 종류('leg_done' | 'progress') 또는 None."""
        out = None
        for e in events_now:
            if e['kind'] == 'start' and self.leg is None:
                b = f['battery']
                self.leg = {'t0': now, 'bat0': b['pct'] if b else None, 'dist': 0.0, 'last_pose': f['pose'], 'stops': [],
                            'wp': 0, 'n_wp': (f['route'] or {}).get('n_wp', 0), 'replans': 0}
                self.last_summary_t = now
            elif self.leg is not None:
                if e['kind'] == 'stop':
                    self.leg['stops'].append({'t': now, 'detail': e['detail'], 'cleared_s': None})
                elif e['kind'] == 'start' and self.leg['stops'] and self.leg['stops'][-1]['cleared_s'] is None:
                    self.leg['stops'][-1]['cleared_s'] = int(round(now - self.leg['stops'][-1]['t']))
                elif e['kind'] == 'waypoint':
                    self.leg['wp'] += 1
                elif e['kind'] == 'replan':
                    self.leg['replans'] += 1
                elif e['kind'] == 'arrive':
                    out = 'leg_done'
        if self.leg is not None and f['pose'] and self.leg['last_pose']:
            p, q = f['pose'], self.leg['last_pose']
            self.leg['dist'] += math.hypot(p['x'] - q['x'], p['y'] - q['y'])
            self.leg['last_pose'] = p
        if out is None and self.leg is not None and f['drive'] == 'moving' and now - self.last_summary_t >= 300:
            out = 'progress'
        return out

    def facts(self, f, now, kind):
        g = self.leg
        b = f['battery']
        r = f['route']
        L = [f"Summary type: {'leg completed (the robot has arrived)' if kind == 'leg_done' else 'progress update (the leg is still going)'}",
             f"Time since this leg started: {dur(now - g['t0'])}",
             f"Distance driven in this leg: {int(round(g['dist']))} m"]
        if kind == 'progress' and r and r['remaining_m'] is not None:
            L.append(f"Remaining to the final goal: about {r['remaining_m']} m")
        if g['n_wp']:
            L.append(f"Waypoints passed in this leg: {g['wp']} of {g['n_wp']}")
        L.append(f"Stops in this leg: {len(g['stops'])}")
        for s in g['stops']:
            c = f"cleared after {s['cleared_s']} s" if s['cleared_s'] is not None else f"not cleared yet ({int(round(now - s['t']))} s so far)"
            L.append(f"- stop {int(round(now - s['t']))} s ago: {s['detail']}, {c}" if now - s['t'] < 120 else
                     f"- stop {int((now - s['t']) // 60)} min ago: {s['detail']}, {c}")
        if b and g['bat0'] is not None:
            L.append(f"Battery: {g['bat0']}% at leg start, {b['pct']}% now")
        L.append(f"Replans in this leg: {g['replans']}")
        an = [a['what'] for a in f['anomalies'] if a['kind'] != 'sensor_lost']
        L.append('Faults now: ' + ('; '.join(an) if an else 'none'))
        return L

    def template(self, f, now, kind, lang='en'):
        g = self.leg
        b = f['battery']
        from collections import Counter
        c = Counter(re.sub(r'.*\((.*)\).*', r'\1', s['detail']) if '(' in s['detail'] else s['detail'] for s in g['stops'])
        if lang == 'ko':
            KO = {'person': '사람', 'kiosk': '키오스크', 'cart': '카트', 'obstacle ahead': '장애물', 'black chair': '검은 의자', 'another AMR': '다른 AMR', 'forklift': '지게차'}
            st = (f"정지 {len(g['stops'])}번(" + ', '.join(f'{KO.get(k, k)} {v}번' for k, v in c.items()) + ')') if g['stops'] else '정지 없음'
            bt = f", 배터리 {g['bat0']}%→{b['pct']}%" if b and g['bat0'] is not None else ''
            head = '구간 완료' if kind == 'leg_done' else '구간 진행 중'
            return f"{head}: {dur_ko(now - g['t0'])} 동안 {int(round(g['dist']))}m 주행, {st}{bt}."
        st = (f"{len(g['stops'])} stop(s) (" + ', '.join(f'{k}: {v}' for k, v in c.items()) + ')') if g['stops'] else 'no stops'
        bt = f", battery {g['bat0']}% to {b['pct']}%" if b and g['bat0'] is not None else ''
        head = 'The leg was completed' if kind == 'leg_done' else 'The leg is in progress'
        return f"{head} after {dur(now - g['t0'])} and {int(round(g['dist']))} m driven, with {st}{bt}."

    def end_leg(self, now):
        self.done.append(self.leg)
        self.leg = None

    def mark(self, now):
        self.last_summary_t = now


SYS = """You write a short summary of a logistics AMR (autonomous mobile robot) trip for the control room. Use only [Facts].
Rules
1. One or two complete sentences with a subject and a verb.
2. Mention the time taken, the distance, the stops and their causes, and the battery change, using the numbers exactly as written in [Facts].
3. Do not add causes, predictions, delays or plans. Do not call a progress update completed or arrived.
4. For time, use only expressions written in [Facts]; never write clock times.
5. Output one JSON line only: {"summary": "..."}"""
EX_U = """[Facts]
Summary type: progress update (the leg is still going)
Time since this leg started: 5 min 0 s
Distance driven in this leg: 140 m
Remaining to the final goal: about 60 m
Stops in this leg: 1
- stop 2 min ago: obstacle ahead (cart), cleared after 20 s
Battery: 71% at leg start, 70% now
Replans in this leg: 0
Faults now: none"""
EX_A = '{"summary": "The robot has driven 140 m in 5 min 0 s and has about 60 m to go, with one stop for a cart that cleared after 20 s; the battery went from 71% to 70%."}'


def check(text, facts, kind, n_stops):
    why = []
    allowed = W2.allowed_numbers(facts)
    bad = sorted({x for x in W2.numbers_in(text) if x not in allowed})
    if bad:
        why.append('number')
    if len(W2.sentences(text)) > 2:
        why.append('length')
    if not text.strip():
        why.append('empty')
    t = text.lower()
    if kind == 'progress' and re.search(r'\b(arrived|completed|reached|finished)\b', t):
        why.append('state:says completed')
    if n_stops and re.search(r'\bno stops?\b|without (any )?stop', t):
        why.append('state:says no stops')
    if not n_stops and re.search(r'\b(one|two|three|\d+) stops?\b', t):
        why.append('state:says stops')
    for m in TIME_RE.finditer(text):
        if m.group(0).lower() == 'ago' or norm_time(m.group(0)) not in norm_time(facts):
            why.append('time')
            break
    if re.search(r'\b\d{1,2}:\d{2}\b', text):
        why.append('clock time')
    frag = [s for s in W2.sentences(text) if W2.fragment(s)]
    return {'ok': not why, 'why': why, 'bad_numbers': bad, 'fragments': frag}


def write(llm, lines, kind, n_stops):
    facts = '\n'.join(lines)
    t0 = time.perf_counter()
    raw, info = llm.chat(SYS, '[Facts]\n' + facts, 120, shots=[(EX_U, EX_A)])
    ms = round((time.perf_counter() - t0) * 1e3)
    s, e = raw.find('{'), raw.rfind('}')
    try:
        d = json.loads(raw[s:e + 1])
        text = d.get('summary', '').strip()
    except (ValueError, AttributeError):
        text = None
    ck = check(text or '', facts, kind, n_stops) if text is not None else {'ok': False, 'why': ['parse'], 'bad_numbers': [], 'fragments': []}
    return {'raw': raw, 'text': text, 'ms': ms, 'check': ck, 'tokens_in': info.get('prompt'), 'tokens_out': info.get('gen')}
