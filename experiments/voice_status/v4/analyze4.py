"""v4 관제 분석 칸(v3 복사본을 고침: 배터리 결론 숫자, 정지 풀림 기록). v3 원래 설명:
v3 관제 분석 칸: situation / diagnosis(+근거 줄 번호·확신) / action.

사실 글은 줄 번호를 붙인다(L1, L2 …). 사건 시각은 'N s ago' / 'N min ago'로만 쓴다(v2의 '10 minutes ago' 지어냄 대책).
규칙이 계산해 넣는 재료: 최근 60분 사건, 같은 자리(1.5m) 정지 통계·이유 분포, 배터리 소모율과 그 속도로 남은 거리를 갈 때 도착 예상 잔량,
모터 경고 추세, 신호 뜻 설명(끝 참고란).
검사: situation은 v2 검사(숫자·장소·상태·길이). diagnosis는 근거 번호가 있고 실제 줄이며, 추정 속 숫자가 그 줄들에 있고, 시간 표현이 사실 글에 있어야 한다.
탈락하면 diagnosis="cause unclear", action="none"으로 바꾸고 기록한다.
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
sys.path.insert(0, HERE)
import writer4 as W4  # noqa: E402
from facts import LEVEL_EN, REASON_EN  # noqa: E402

NOTES = [
    'Note: "matcher REJECTED" means the scan did not match the map; if it keeps being rejected, the position gets stale and the robot stays stopped.',
    'Note: "path brake" means the path ahead was judged blocked; a replan then looks for another path.',
    'Note: "stale velocity command" means no fresh speed command reached the motors.',
    'Note: after arrival the sensors sleep and the robot waits until a new drive request comes.',
    'Note: if a navigation node (controller, planner, collision monitor) is down, the robot may be unable to drive.',
    'Note: motor warnings are acknowledgement or encoder warnings from the motor driver; a fault stops the robot.',
]


def ago(dt):
    dt = max(0, int(round(dt)))
    return f'{dt} s ago' if dt < 120 else f'{dt // 60} min ago'


class History:
    """60분 기록: 배터리·모터 경고·matcher·휴면·주행 요청."""

    def __init__(self):
        self.bat, self.warn, self.matcher, self.speed = [], [], [], []
        self.asleep_since = None
        self.request_t = None
        self.moved_since_request = False

    def update(self, f, inp, now):
        b = f['battery']
        if b and not b['charging']:
            pct = (inp.get('battery', now) or {}).get('percent')
            if pct is not None:
                self.bat.append((now, pct))
        elif b and b['charging']:
            self.bat = []
        self.warn.append((now, f['motor_warn']))
        m = inp.get('matcher', now)
        if m and (not self.matcher or self.matcher[-1][1] != m):
            self.matcher.append((now, m))
        vs = inp.get('velocity_status', now)
        if vs:
            self.speed.append((now, abs(vs['velocity'][0])))
        self.asleep_since = (self.asleep_since or now) if f['asleep'] else None
        if f['events'] and f['events'][-1]['t'] == now and f['events'][-1]['kind'] == 'request_ok':
            self.request_t, self.moved_since_request = now, False
        if f['drive'] == 'moving':
            self.moved_since_request = True
        cut = now - 3600
        for L in (self.bat, self.warn, self.speed):
            while L and L[0][0] < cut:
                L.pop(0)

    def drain(self, now, window=600):
        pts = [(t, p) for t, p in self.bat if now - t <= window]
        if len(pts) < 2 or pts[-1][0] - pts[0][0] < 120:
            return None
        return (pts[0][1] - pts[-1][1]) / ((pts[-1][0] - pts[0][0]) / 60.0)

    def mean_speed(self, now, window=120):
        v = [s for t, s in self.speed if now - t <= window and s > 0.05]
        return sum(v) / len(v) if v else None

    def warn_at(self, now, back):
        old = [w for t, w in self.warn if t <= now - back]
        return old[-1] if old else (self.warn[0][1] if self.warn else 0)


def facts_lines(f, all_events, hist, inp, now, trigger, vlm=True):
    L = []
    d = f['drive']
    L.append(f"Drive state: {W2.DRIVE_EN[d]}" + (f" for {f['stopped_s']} s" if d == 'stopped' and f['stopped_s'] else ''))
    if d == 'stopped':
        L.append(f"Stop reason: {REASON_EN[f['reason']]}" + (f" (zone {f['safety_zone']})" if f['safety_zone'] else ''))
    if f['recovery']:
        r = f['recovery']
        L.append('Recovery: ' + {'backup': 'backing up', 'spin': 'rotating in place', 'wait': 'waiting'}[r['kind']])
    ob = f['obstacle']
    if ob:
        what = f"type {ob['what']} ({ob['what_src']})" if ob['what'] else 'type unknown'
        L.append(f"Obstacle: {'ahead' if ob['dir'] == 'front' else 'behind'} {ob['dist_m']} m, {what}")
    p = f['people']
    L.append('People nearby: unknown' if p is None else f"People nearby: {p['count']}" + (f", nearest {p['nearest_m']} m" if p['count'] and p['nearest_m'] is not None else ''))
    b = f['battery']
    r = f['route']
    if b:
        L.append(f"Battery: {b['pct']}% ({LEVEL_EN[b['level']]})" + (', charging' if b['charging'] else ''))
        dr = hist.drain(now)
        if dr is not None:
            L.append(f"Battery drain: {dr:.1f}% per minute over the last 10 min")
            sp = hist.mean_speed(now)
            if r and r['remaining_m'] and sp:
                eta = r['remaining_m'] / sp / 60.0
                pred = b['pct'] - dr * eta
                pa = max(0, int(round(pred)))
                L.append(f"Battery projected at arrival (computed by rule): about {pa}%, which is {'above' if pa >= 20 else 'below'} the critical level")
                L.append(f"Time to the final goal at current speed: about {max(1, int(round(eta)))} min")
                L.append("Battery critical level: below 20%")
    else:
        L.append('Battery: unknown')
    if r:
        s = [f"final goal (no place name)"]
        if r['n_wp']:
            s.append(f"{r['wp_left']} of {r['n_wp']} waypoints left")
        if r['remaining_m'] is not None:
            s.append(f"about {r['remaining_m']} m left")
        L.append('Route: ' + ', '.join(s))
    else:
        L.append('Route: none')
    m = inp.get('matcher', now)
    L.append(f"Localization: {f['loc'] or 'unknown'}" + (f"; matcher {m}" if m else ''))
    rej = [t for t, v in hist.matcher if 'REJECT' in v and now - t <= 600]
    if rej:
        L.append(f"Matcher rejected {len(rej)} time(s) in the last 10 min, first {ago(now - rej[0])}")
    if f['lift_present']:
        L.append(f"Lift: {({'down': 'lowered (resting down)', 'up': 'raised (resting up)'}).get(f['lift'], f['lift'] or 'unknown')}")
    if f['asleep']:
        L.append(f"Sensors: asleep after arrival since {ago(now - hist.asleep_since)}")
    if hist.request_t is not None and not hist.moved_since_request and d != 'moving':
        L.append(f"Drive request accepted {ago(now - hist.request_t)}, robot has not moved since")
    mw = f['motor_warn']
    if mw or f['motor_fault']:
        L.append(f"Motor warnings: {mw} now, {hist.warn_at(now, 300)} 5 min ago, {hist.warn_at(now, 1800)} 30 min ago"
                 + (f"; motor fault: {f['motor_fault']}" if f['motor_fault'] else ''))
    rp = [e for e in all_events if e['kind'] == 'replan' and now - e['t'] <= 600]
    if rp or f['retry_count']:
        L.append(f"Replans in the last 10 min: {len(rp)}" + (f", retry count {f['retry_count']}" if f['retry_count'] else ''))
    if f['path_fail']:
        L.append(f"Path failure: {f['path_fail']}")
    # 같은 자리 정지 통계(60분)
    stops = [e for e in all_events if e['kind'] == 'stop' and now - e['t'] <= 3600 and e['pose']]
    if stops and f['pose']:
        here = (f['pose']['x'], f['pose']['y'])
        same = [e for e in stops if math.hypot(e['pose']['x'] - here[0], e['pose']['y'] - here[1]) <= 1.5]
        if len(same) >= 2:
            from collections import Counter
            c = Counter(e['detail'] for e in same)
            L.append(f"Stops within 1.5 m of here in the last 60 min: {len(same)} (" + ', '.join(f'{k}: {v}' for k, v in c.most_common()) + ')')
    recs = [e for e in all_events if e['kind'] == 'recovery_start' and now - e['t'] <= 600]
    if recs:
        L.append(f"Recoveries in the last 10 min: {len(recs)} (" + ', '.join(e['detail'].replace(' to recover', '') for e in recs) + ')')
    an = [a for a in f['anomalies'] if a['kind'] not in ('motor_warn', 'motor_fault', 'loc_lost')]
    L.append('Faults: ' + ('; '.join((W2.T.SIG_EN.get(a['what'], a['what']) + ' signal lost') if a['kind'] == 'sensor_lost' else a['what'] for a in an) or 'none'))
    if vlm and f['vlm_text'] and d == 'stopped':
        L.append(f"VLM photo description: {f['vlm_text']}")
    L += W4.event_lines(all_events, now, window=3600, keep=8)
    L.append(f"Analysis trigger: {TRIGGER_EN.get(trigger, trigger)}")
    return L


TRIGGER_EN = {'repeat_stop': 'stopped again at the same spot', 'path_fail': 'path failed', 'replan_repeat': 'replanned 3 or more times in 10 min',
              'loc_lost': 'localization lost', 'loc_regained': 'localization regained', 'blocked_long': 'blocked for over 30 s',
              'battery': 'battery level changed', 'motor_warn': 'motor warnings increased', 'motor_fault': 'motor fault',
              'recovery_repeat': 'recovery repeated', 'idle_long': 'idle and asleep for a long time', 'node_down': 'node went down',
              'no_motion': 'drive request accepted but robot not moving', 'stale_repeat': 'stopped again by stale velocity command',
              'unknown_stop': 'stopped with unknown cause for over 10 s', 'sensor_fault': 'sensor signal problem'}


def numbered(lines):
    return '\n'.join(f'L{i + 1}: {s}' for i, s in enumerate(lines))


SYS = """You help the control room of a logistics AMR (autonomous mobile robot). Use only the numbered [Facts].
Output one JSON line only:
{"situation": "...", "diagnosis": "...", "evidence": [line numbers], "confidence": "high|medium|low", "action": "..."}
Rules
1. situation: one or two complete sentences stating the current state and stop cause as written in [Facts]. No guesses here.
2. diagnosis: one sentence giving the most likely underlying cause, combining several facts if they fit together. Use hedging words such as "likely" or "appears". List in evidence the 2 to 4 [Facts] line numbers you relied on. Every number in the diagnosis must appear in those lines. The cause must be visible in the cited lines: do not bring in localization, sensor, software or other problems unless a cited line shows them. Prefer saying what the facts mean for the operation (for example whether the battery will last to the goal, or whether the same obstacle keeps coming back) over guessing hidden root causes. If the facts do not support any cause, write "cause unclear" and evidence []. If the facts show no problem, say that no problem is evident and set action to "none". If an earlier problem has already passed and the robot is now operating normally, also say that no problem is evident.
3. confidence: how strongly the cited lines support the diagnosis.
4. action: one short suggestion for the control room operator, for example rerouting, asking staff to clear an aisle, charging first, checking on site, relocalizing, restarting a node, or contacting maintenance. Write "none" if nothing is needed.
5. For time, use only the "ago" expressions written in [Facts]. Never write clock times or new durations."""

EX_USER = """[Facts]
L1: Drive state: stopped for 40 s
L2: Stop reason: obstacle ahead
L3: Obstacle: ahead 0.8 m, type cart (YOLO)
L4: People nearby: 0
L5: Battery: 70% (normal)
L6: Route: final goal (no place name), about 25 m left
L7: Localization: TRACKING
L8: Faults: none
L9: Event 45 s ago: obstacle ahead (cart)
L10: Analysis trigger: blocked for over 30 s"""
EX_ANSWER = ('{"situation": "The robot has been stopped for 40 s by a cart 0.8 m ahead.", '
             '"diagnosis": "A cart appears to have been left in the path, since it has blocked the robot for 40 s.", '
             '"evidence": [1, 3, 9], "confidence": "medium", "action": "Ask staff to move the cart out of the aisle."}')

TIME_RE = re.compile(r'\b\d+\s*(?:s|sec|secs|second|seconds|min|mins|minute|minutes|h|hour|hours)\s+ago\b|\bago\b', re.I)
HEDGE = re.compile(r'\b(likely|appears?|probably|possibly|may|might|seems?|suggests?|could|unclear|no problem|not evident|evident)\b', re.I)


def norm_time(t):
    """'10 minutes ago' = '10 min ago', '5 seconds ago' = '5 s ago'."""
    t = t.lower()
    t = re.sub(r'(\d+)\s*(minutes|minute|mins|min)\b', r'\1 min', t)
    return re.sub(r'(\d+)\s*(seconds|second|secs|sec|s)\b', r'\1 s', t)


def check_analysis(d, lines, f):
    """반환 (결과 dict, 검사 기록)."""
    facts_text = numbered(lines)
    rec = {}
    sit = (d.get('situation') or '').strip()
    cs = W2.check(sit, f, facts_text, 'control', None, [])
    rec['situation'] = cs
    diag = (d.get('diagnosis') or '').strip()
    ev = d.get('evidence') if isinstance(d.get('evidence'), list) else []
    ev_ok = [i for i in ev if isinstance(i, int) and 1 <= i <= len(lines)]
    why = []
    unclear = bool(re.search(r'cause unclear|no problem|not evident', diag, re.I))
    if not unclear:
        if not ev:
            why.append('no_evidence')
        if len(ev_ok) != len(ev):
            why.append('bad_line_number')
        cited = ' '.join(lines[i - 1] for i in ev_ok)
        allowed = W2.allowed_numbers(cited)
        bad = sorted({x for x in W2.numbers_in(diag) if x not in allowed})
        if bad:
            why.append('number_not_in_cited')
            rec['bad_numbers'] = bad
    norm_facts = norm_time(facts_text)
    for field, txt in (('diagnosis', diag), ('action', d.get('action') or ''), ('situation', sit)):
        for m in TIME_RE.finditer(txt):
            if m.group(0).lower() == 'ago' or norm_time(m.group(0)) not in norm_facts:
                why.append(f'time_in_{field}')
                break
    act = (d.get('action') or '').strip()
    bad_act = sorted({x for x in W2.numbers_in(act) if x not in W2.allowed_numbers(facts_text)})
    if bad_act:
        why.append('number_in_action')
    rec['diag_why'] = why
    rec['hedged'] = bool(HEDGE.search(diag))
    out = {'situation': sit if cs['ok'] else None, 'situation_ok': cs['ok'],
           'diagnosis': diag if not why else 'cause unclear', 'evidence': ev_ok if not why else [],
           'confidence': d.get('confidence') if not why else 'low', 'action': act if not why else 'none',
           'diag_replaced': bool(why)}
    return out, rec


def parse(raw):
    s, e = raw.find('{'), raw.rfind('}')
    if s < 0 or e < s:
        return None
    try:
        d = json.loads(raw[s:e + 1])
    except ValueError:
        return None
    return d if isinstance(d, dict) and 'diagnosis' in d else None


def run_llm(llm, lines):
    user = ('[Facts]\n' + numbered(lines) + '\n\n[Reference notes: general meaning of signals, not facts about this robot; never cite them]\n'
            + '\n'.join(NOTES))
    t0 = time.perf_counter()
    raw, info = llm.chat(SYS, user, 220, shots=[(EX_USER, EX_ANSWER)])
    return raw, info, round((time.perf_counter() - t0) * 1e3)
