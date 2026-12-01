"""v2 LLM 문장(영어만, 번역 없음): 사실 → 영어 글 → LLM → 검사(숫자·장소·상태 이름·길이) → 틀리면 그 문장만 영어 틀 문장으로.

끊긴 문장(주어·동사 없는 "Battery: 80%." 같은 조각)은 검사에 넣지 않고 기록만 한다.
"""
import json
import re
import time

import templates as T
from facts import LEVEL_EN, REASON_EN

DRIVE_EN = {'moving': 'driving', 'rotating': 'rotating in place', 'planning': 'planning a path', 'replanning': 'replanning the path',
            'stopped': 'stopped', 'idle': 'idle', 'arrived': 'arrived', 'canceled': 'drive canceled', 'failed': 'drive failed (no path)',
            'recovering': 'recovering', 'charging': 'charging', 'lift': 'lift operating', 'unknown': 'unknown'}
PURPOSE_EN = {None: 'none (control screen update only)', 'estop': 'emergency stop', 'motor_fault': 'motor fault',
              'backup': 'robot starts backing up to recover', 'obstacle_stop': 'stopped by a person or obstacle',
              'start': 'robot starts moving', 'arrive': 'robot arrived', 'lift': 'lift operation'}
NOTICE_EN = {'path_fail': 'path failed', 'loc_lost': 'localization lost', 'loc_regained': 'localization regained',
             'sleep': 'sensors asleep after arrival', 'wake': 'sensors woke up', 'node_down': 'node went down', 'node_up': 'node came back',
             'request_rejected': 'drive request rejected', 'goal_changed': 'final goal changed', 'canceled': 'drive canceled',
             'waypoint': 'waypoint passed', 'recovery_end': 'recovery finished', 'replan_repeat': 'replanned 3 or more times in 10 minutes',
             'blocked_long': 'blocked for over 30 s'}


def render(f, purpose=None, notice=None):
    """LLM에 넣는 영어 사실 글."""
    L = [f"Time: {f['clock']}"]
    d = f['drive']
    L.append(f"Drive state: {DRIVE_EN[d]}" + (f" for {f['stopped_s']} s" if d == 'stopped' and f['stopped_s'] else ''))
    if d == 'stopped':
        L.append(f"Stop reason: {REASON_EN[f['reason']]}" + (f" (zone {f['safety_zone']})" if f['safety_zone'] else ''))
    if f['recovery']:
        r = f['recovery']
        L.append('Recovery: ' + {'backup': f"backing up{', moved ' + str(r['dist_m']) + ' m so far' if r.get('dist_m') is not None else ''}",
                                 'spin': f"rotating in place, turned {r.get('deg')}° so far",
                                 'wait': f"waiting, {r.get('left_s')} s left"}[r['kind']])
    ob = f['obstacle']
    if ob:
        what = f"type {ob['what']} ({ob['what_src']})" if ob['what'] else 'type unknown' + (' (no camera at the rear)' if ob['dir'] == 'rear' else f" ({ob['what_src']})" if ob['what_src'] else '')
        L.append(f"Obstacle: {'ahead' if ob['dir'] == 'front' else 'behind'} {ob['dist_m']} m ({ob['src']}), {what}")
    if d == 'stopped' and (f['stopped_s'] or 0) >= 30 and f['reason'] in ('obstacle_front', 'obstacle_rear', 'safety_stop', 'path_brake'):
        L.append(f"Blocked for: {f['stopped_s']} s (over 30 s)")
    p = f['people']
    L.append('People nearby: unknown (no AI result)' if p is None else f"People nearby: {p['count']}" +
             (f", nearest {p['nearest_m']} m" if p['count'] and p['nearest_m'] is not None else (', distance unknown' if p['count'] else '')))
    b = f['battery']
    L.append('Battery: unknown' if b is None else f"Battery: {b['pct']}% ({LEVEL_EN[b['level']]})" + (', charging' if b['charging'] else ''))
    r = f['route']
    if r:
        s = [f"final goal {r['final_name'] or '(no place name)'}"]
        if r['n_wp']:
            s.append(f"{r['wp_left']} of {r['n_wp']} waypoints left")
        if r['remaining_m'] is not None:
            s.append(f"about {r['remaining_m']} m left ({r['remaining_src']})")
        L.append('Route: ' + ', '.join(s))
    else:
        L.append('Route: none')
    L.append(f"Location: {f['location']}" if f['location'] else 'Location: no place name')
    L.append(f"Localization: {f['loc'] or 'unknown'}")
    if f['lift_present']:
        L.append(f"Lift: {({'down': 'lowered (resting down)', 'up': 'raised (resting up)'}).get(f['lift'], f['lift'] or 'unknown')}")
    if f['asleep']:
        L.append('Sensors: asleep after arrival (no sensing until next command)')
    if f['replans_10min'] or f['retry_count']:
        L.append(f"Replans in last 10 min: {f['replans_10min']}" + (f", retry count {f['retry_count']}" if f['retry_count'] else ''))
    if f['path_fail']:
        L.append(f"Path failure: {f['path_fail']}")
    rp = f['stop_repeat']
    if rp and rp['count'] >= 2:
        L.append(f"Stops at this same spot: {rp['count']} in the last 10 min ({', '.join(rp['clocks'])})")
    L.append('Faults: ' + ('; '.join((T.SIG_EN.get(a['what'], a['what']) + ' signal lost') if a['kind'] == 'sensor_lost' else a['what'] for a in f['anomalies']) or 'none'))
    if f['vlm_text'] and d == 'stopped':
        L.append(f"VLM photo description (reference): {f['vlm_text']}")
    ev = f['events'][-6:]
    if ev:
        L.append('Recent events (10 min):')
        for e in ev:
            L.append(f"- {e['clock']} {e['detail']}")
    L.append(f"Announcement for people nearby: {PURPOSE_EN.get(purpose, purpose)}")
    if notice:
        L.append(f"Control notice: {NOTICE_EN.get(notice, notice)}")
    return '\n'.join(L)


SYS = """You write short status messages for a logistics AMR (autonomous mobile robot). Use only what is in [Facts].
Rules
1. Write complete sentences with a subject and a verb, like "The robot has stopped because a person is 0.9 m ahead." Never write labels like "Battery: 80%." or lists.
2. Never add a number, place, cause, prediction, delay or plan that is not in [Facts]. Copy numbers exactly. Do not link two facts with "because" or "so" unless [Facts] links them.
3. If the stop reason is "cause unknown", write "cause unknown". Do not guess.
4. public: exactly one sentence (join parts with a comma, never two sentences) spoken to people next to the robot. Tell them what to do, politely. No numbers. If "Announcement for people nearby" is none, public must be "".
5. control: at most two sentences for the control room: the current state, the cause, and the most important numbers. Mention past events only if they explain the current state; do not list them or their times.
6. Output one JSON line only: {"public": "...", "control": "..."}"""

EXAMPLE_USER = """[Facts]
Time: 09:12:03
Drive state: rotating in place
People nearby: 0
Battery: 64% (normal)
Route: final goal (no place name), about 12 m left (path)
Location: no place name
Localization: TRACKING
Faults: none
Announcement for people nearby: none"""
EXAMPLE_ANSWER = '{"public": "", "control": "The robot is rotating in place with about 12 m left to the final goal."}'


# ---------------- 검사 ----------------
NUM_RE = re.compile(r'\d+(?:\.\d+)?')
WORD_NUM = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10,
            'once': 1, 'twice': 2, 'thrice': 3}
WORD_RE = re.compile(r'\b(one|two|three|four|five|six|seven|eight|nine|ten|once|twice|thrice)\b', re.I)
OBJ = ['kiosk', 'chair', 'forklift', 'cart', 'pallet jack', 'AMR']


def numbers_in(text):
    t = re.sub(r'\b\d{2}:\d{2}(:\d{2})?\b', lambda m: ' '.join(m.group(0).split(':')), text)
    out = [float(x) for x in NUM_RE.findall(t)]
    out += [float(WORD_NUM[m.group(1).lower()]) for m in WORD_RE.finditer(t) if not re.match(r'one (of|by)\b', t[m.start():m.start() + 8], re.I)]
    return out


def allowed_numbers(facts):
    nums = set(numbers_in(facts))
    return nums | {round(x * 100, 1) for x in nums if x < 10 and x != int(x)} | {0.0, 1.0}


def sentences(text):
    return [s for s in re.split(r'(?<=[.!?])\s+', text.strip()) if s.strip()]


VERB = re.compile(r"\b(is|are|was|were|has|have|had|will|can|could|may|must|should|need|needs|does|did|went|got|came|seems|appears|"
                  r"remains|stays|left|reports|shows|waits|moves|drives|stops|turns|reaches|blocks|\w+ed)\b", re.I)
BARE = re.compile(r"^\s*(stopped|moving|driving|arrived|waiting|rotating|backing|replanning|planning|charging|idle|heading|blocked|"
                  r"currently|now|no |cause|reason|battery|remaining|distance|about \d)", re.I)
IMPER = re.compile(r"^\s*(please|keep|stand|step|stay|watch|move|clear|wait|do not|don't|be careful|mind|make way|let)\b", re.I)


def fragment(sentence):
    """끊긴 문장: "Battery: 80%." 같은 이름표, 주어 없이 시작("Stopped for 5 s."), 동사가 없음."""
    s = sentence.strip()
    if re.match(r'^\s*[A-Z][\w /-]{0,30}:\s', s):
        return True
    if IMPER.search(s) or re.search(r',\s*please\b', s, re.I):
        return False
    return bool(BARE.search(s)) or not VERB.search(s)


def state_errors(text, f, facts, purpose):
    """사실과 어긋나는 상태·이유 말(영어)."""
    t = text.lower()
    d = f['drive']
    bad = []
    has = lambda p: re.search(p, t)
    ev = ' '.join(e['kind'] + ' ' + e['detail'] for e in f['events']).lower()
    if has(r'\b(is|are|keeps?|still) (driving|moving|heading|travel+ing|on (its|the) way)\b|\bdriving to\b|\bheading to\b') \
            and d not in ('moving', 'rotating') and not (d == 'recovering' and has(r'backward|backing|reverse')):
        bad.append(f'says moving (drive {d})')
    if has(r'\b(has|have|is|was) (been )?(stopped|halted)\b|\bis standing still\b|\bnot moving\b') and d in ('moving', 'rotating', 'planning', 'replanning'):
        bad.append(f'says stopped (drive {d})')
    if has(r'\bidle\b') and d not in ('idle', 'arrived', 'charging'):
        bad.append(f'says idle (drive {d})')
    if has(r'\bis charging\b|\bcharging (now|at)\b') and d != 'charging':
        bad.append(f'says charging (drive {d})')
    if has(r'\b(rotating|turning|spinning)\b') and d not in ('rotating',) and not (f['recovery'] and f['recovery']['kind'] == 'spin'):
        bad.append(f'says rotating (drive {d})')
    if has(r'\b(replann|recalculat|re-plan)') and not f['replans_10min'] and d != 'replanning':
        bad.append('says replanning')
    if has(r'\b(arrived|has reached|reached)\b') and d != 'arrived' and 'arrive' not in ev and purpose != 'arrive':
        bad.append('says arrived')
    if has(r'\b(backing up|backward|reversing|in reverse)\b') and not (f['recovery'] and f['recovery']['kind'] == 'backup') and not (f['obstacle'] and f['obstacle']['dir'] == 'rear'):
        bad.append('says backing up')
    if has(r'emergency') and f['reason'] != 'estop' and 'emergency' not in ev:
        bad.append('says emergency stop')
    if has(r'motor (fault|error|failure|problem)|\bfault\b') and not f['motor_fault'] and 'fault' not in facts.lower():
        bad.append('says motor fault')
    if has(r'(lost|losing) (its )?(localization|position|location)|localization (is |was )?lost') and not f['loc_lost'] and 'loc_lost' not in ev:
        bad.append('says localization lost')
    if has(r'cause (is )?unknown|unknown cause|reason (is )?unknown') and f['reason'] not in (None, 'unknown') and d != 'unknown':
        bad.append(f"says cause unknown (reason {f['reason']})")
    for o in OBJ:
        if o.lower() in t and o.lower() not in facts.lower():
            bad.append(f'mentions {o}')
    if has(r'\b(person|people|someone|pedestrian)\b') and not has(r'\bno (one|people|person)\b') and (f['people'] is None or f['people']['count'] == 0) \
            and not (f['obstacle'] and f['obstacle']['what'] == 'person') and purpose is None:
        bad.append('mentions a person (none in facts)')
    if [w for w in re.findall(r'\b(delay|delayed|late|behind schedule)\b', t) if w not in facts.lower()]:
        bad.append('says delayed (no schedule data)')
    b = f['battery']
    if has(r'battery (is )?(low|critical|running low)|low battery') and (b is None or b['level'] == '정상'):
        bad.append('says battery low')
    if has(r'battery (is )?(normal|fine|ok|good)') and b and b['level'] != '정상':
        bad.append('says battery normal')
    if f['lift_present'] or 'lift' in t:
        if has(r'(raising|lifting|going up)') and f['lift'] != 'raising':
            bad.append(f"says lift raising (lift {f['lift']})")
        if has(r'(lowering|going down)') and f['lift'] != 'lowering':
            bad.append(f"says lift lowering (lift {f['lift']})")
    if has(r'\b(asleep|sleep|dormant)\b') and not f['asleep'] and 'sleep' not in ev:
        bad.append('says asleep')
    return bad


def place_errors(text, places_ok, table, facts=''):
    found = {n for n in table if n.lower() in text.lower()}
    found |= {m.group(0).strip() for m in re.finditer(r'\b(?i:station|dock|zone|aisle|conveyor|gate|warehouse|charger|charging station)(\s[A-Z0-9]+)?\b', text)}
    ok = (' '.join(places_ok) + ' ' + facts).lower()
    return sorted(p for p in found if p.lower() not in ok and not re.match(r'(safety )?zone$', p, re.I))


def check(text, f, facts, who, purpose, table):
    why = []
    allowed = allowed_numbers(facts)
    bad_n = sorted({x for x in numbers_in(text) if x not in allowed})
    places_ok = {f['location'] or '', (f['route'] or {}).get('final_name') or '', f['safety_zone'] or ''} | ({'zone ' + f['safety_zone']} if f['safety_zone'] else set())
    bad_p = place_errors(text, places_ok, table, facts)
    st = state_errors(text, f, facts, purpose)
    ss = sentences(text)
    if bad_n:
        why.append('number')
    if bad_p:
        why.append('place')
    if st:
        why.append('state')
    if not text.strip():
        why.append('empty')
    if (who == 'public' and len(ss) > 1) or (who == 'control' and len(ss) > 2):
        why.append('length')
    frag = [s for s in ss if fragment(s)]
    return {'ok': not why, 'why': why, 'bad_numbers': bad_n, 'bad_places': bad_p, 'state': st, 'n_sent': len(ss), 'fragments': frag}


def parse(raw):
    s, e = raw.find('{'), raw.rfind('}')
    if s < 0 or e < s:
        return None
    try:
        d = json.loads(raw[s:e + 1])
    except ValueError:
        return None
    return d if isinstance(d.get('public'), str) and isinstance(d.get('control'), str) else None


class Writer:
    def __init__(self, llm, table=(), max_tokens=160):
        self.llm, self.table, self.max_tokens = llm, list(table), max_tokens

    def write(self, f, purpose, notice, voice_kind_shadow=None):
        facts = render(f, purpose, notice)
        user = '[Facts]\n' + facts
        t0 = time.perf_counter()
        raw, info = self.llm.chat(SYS, user, self.max_tokens, shots=[(EXAMPLE_USER, EXAMPLE_ANSWER)])
        ms = (time.perf_counter() - t0) * 1e3
        d = parse(raw)
        tp = T.public(purpose, f, 'en') if purpose else None
        tc = T.control(f, 'en')
        rec = {'purpose': purpose, 'notice': notice, 'facts': facts, 'raw': raw, 'llm_ms': round(ms), 'tokens_in': info.get('prompt'),
               'tokens_out': info.get('gen'), 'parsed': d is not None, 'public_tmpl': tp, 'control_tmpl': tc,
               'public_tmpl_ko': T.public(purpose, f, 'ko') if purpose else None, 'control_tmpl_ko': T.control(f, 'ko')}
        if d is None:
            rec.update(public=tp, control=tc, public_mode='template', control_mode='template', why='parse', public_llm=None, control_llm=None)
            return rec
        pub, ctl = d['public'].strip(), d['control'].strip()
        rec['public_llm'], rec['control_llm'] = pub, ctl
        cp = check(pub, f, facts, 'public', purpose, self.table) if purpose else None
        cc = check(ctl, f, facts, 'control', purpose, self.table)
        rec['check_public'], rec['check_control'] = cp, cc
        rec['public'], rec['public_mode'] = ((pub, 'llm') if cp and cp['ok'] else (tp, 'template')) if purpose else (None, None)
        rec['control'], rec['control_mode'] = (ctl, 'llm') if cc['ok'] else (tc, 'template')
        return rec
