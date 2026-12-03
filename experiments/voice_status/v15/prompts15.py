"""v15: 1.7B가 그대로 옮길 수 있게 사실 글 표현·관제 지시문·예시·검사를 다듬는다. 구성은 v13(캐시 + 나눠 부르기 + 주변 SYS_P13).

사실 글(정보는 같고 표현만): facts15()
  Lift: lowered (resting down) → Lift: down, not moving / raised (resting up) → Lift: up, not moving / raising → Lift: going up / lowering → Lift: going down
  Event …: lift raising/lowering → lift started going up/down
  Battery: low, 37% → Battery: 37% (low)   (normal·critical 같음, ", charging" 유지)
  Route: …, 4 of 5 waypoints left (1 passed), … → Route: … (경유지 뺌) + Waypoints: 4 left, 1 passed (5 in total) / all passed면 Waypoints: all 5 passed, none left
  People nearby: 0 → People nearby: no one, Drive state: lift operating → lift in operation (not driving)
관제 지시문 SYS_C15: 규칙 번호 1~7로 정리, 배터리 규칙은 "괄호 안 단어 그대로", 리프트·경유지 규칙 한 줄씩.
관제 예시: v8 예시 2개(사실 글 v15 표현) + 리프트 올린 채 주행·배터리 critical·경유지 예시 1개.
출력: method 'json'은 {"control": "..."}(v13과 같은 껍데기), 'plain'은 문장만.
검사 check15: v9 검사 + 리프트 위/아래·움직임 단어, 배터리 단계 단어가 사실과 다르면 탈락.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v13'))
import prompts13 as P13  # noqa: E402
P12 = P13.P12
SYS8 = P12.SYS8

# ---------------- 사실 글 ----------------
LIFT_MAP = {'lowered (resting down)': 'down, resting', 'raised (resting up)': 'up, resting',  # 다듬기 3: 'not moving'은 로봇 정지로 읽힘
            'raising': 'going up', 'lowering': 'going down'}
WP_RE = re.compile(r', (?:(\d+) of (\d+) waypoints left \((\d+) passed\)|all (\d+) waypoints passed)')


def facts15(facts):
    out = []
    for l in facts.split('\n'):
        extra = None
        if l.startswith('Lift: '):
            v = l[len('Lift: '):]
            l = 'Lift: ' + LIFT_MAP.get(v, v)
        elif l.startswith('Event ') and l.endswith(('lift raising', 'lift lowering')):
            l = l.replace('lift raising', 'lift started going up').replace('lift lowering', 'lift started going down')
        elif l.startswith('Battery: '):
            m = re.match(r'Battery: (normal|low|critical), (\d+)%(.*)$', l)
            if m:
                l = f'Battery: {m.group(2)}% ({m.group(1)}){m.group(3)}'
        elif l.startswith('Route: '):
            m = WP_RE.search(l)
            if m:
                l = l[:m.start()] + l[m.end():]
                extra = f'Waypoints: {m.group(1)} left, {m.group(3)} passed ({m.group(2)} in total)' if m.group(1) else \
                    f'Waypoints: all {m.group(4)} passed'  # 다듬기 2: ", none left"는 People nearby: none과 헷갈려 뺌
        elif re.match(r'People nearby: 0$', l):
            l = 'People nearby: no one'  # 다듬기 2: none → no one
        elif l == 'Drive state: lift operating':
            l = 'Drive state: lift in operation (not driving)'  # 다듬기 2: "The robot is lifting … going down" 막기
        out.append(l)
        if extra:
            out.append(extra)
    return '\n'.join(out)


# ---------------- 관제 지시문 ----------------
RULES_C15 = """Rules
1. Write complete sentences with a subject and a verb, like "The robot has stopped because a person is 0.9 m ahead." Never write labels like "Battery: 80%." or lists.
2. Never add a number, place, cause, prediction, delay or plan that is not in [Facts]. Copy numbers exactly. Do not link two facts with "because" or "so" unless [Facts] links them.
3. If the stop reason is "cause unknown", write "cause unknown". Do not guess.
4. At most two sentences for the control room, never a third: the current state, the cause, and the most important numbers. Mention past events only if they explain the current state; do not list them or their times.
5. For time, use only the "ago" expressions written in [Facts]; never write clock times. If [Facts] lists a fault or error, the control sentence must mention it.
6. If Battery is low or critical, write the word in brackets exactly with the percent, for example "The battery is critical at 19%." Never use a different word.
7. Lift: only if [Facts] has a Lift line, say it inside the first sentence exactly as written, for example "The robot is driving with the lift up and about 30 m left to the final goal." Never change up and down. Waypoints: copy the numbers as written; if there is no Waypoints line, do not mention waypoints."""
OUT_JSON = '8. Output one JSON line only: {"control": "..."}'
OUT_PLAIN = '8. Output only the control sentences, nothing else.'
HEAD_C = 'You write short status messages for the control room of a logistics AMR (autonomous mobile robot). Use only what is in [Facts].'


def sys_c(out):
    return HEAD_C + '\n' + RULES_C15 + '\n' + (OUT_PLAIN if out == 'plain' else OUT_JSON)


EX3_USER = """[Facts]
Drive state: driving
People nearby: no one
Battery: 18% (critical)
Route: final goal (no place name), about 70 m left (follow_path feedback)
Waypoints: 2 left, 3 passed (5 in total)
Location: no place name
Localization: TRACKING
Lift: up, resting
Faults: none
Event 40 s ago: lift started going up
Event 12 s ago: passed waypoint 3 of 5"""
EX3_CONTROL = 'The robot is driving with the lift up, 2 waypoints left and about 70 m to the final goal. The battery is critical at 18%.'


# 다듬기 5: 리프트 예시(EX3)는 리프트 없는 로봇에도 "with the lift up"을 베끼게 했고(TUNE8 69~113/124), 예시를 빼면 경유지 뒤집힘이
# 0 → 27로 늘었다. 그래서 같은 예시에서 리프트 줄만 뺀 EX3B(경유지 남음 + 배터리 critical)를 쓰고, 리프트는 규칙 7로만 다룬다.
EX3B_USER = '\n'.join(l for l in EX3_USER.split('\n') if not l.startswith(('Lift:', 'Event 40 s ago')))
EX3B_CONTROL = 'The robot is driving with 2 waypoints left and about 70 m to the final goal. The battery is critical at 18%.'


def shots_c(out, n_extra=1):
    shots = []
    for u, a in P12.SHOTS8:  # u는 '[Facts]\n…'
        shots.append((P12.no_ann(facts15(u)), json.loads(a)['control']))
    if n_extra == 1:
        shots.append((EX3_USER, EX3_CONTROL))
    elif n_extra == 2:
        shots.append((EX3B_USER, EX3B_CONTROL))
    return [[u, c if out == 'plain' else json.dumps({'control': c})] for u, c in shots]


# ---------------- 주변 지시문(v13 그대로, 출력 형식만 선택) ----------------
P_OUT_JSON = '6. Output one JSON line only: {"public": "..."}'
P_OUT_PLAIN = '6. Output only the sentence, nothing else.'
assert P_OUT_JSON in P13.SYS_P13


def sys_p(out):
    return P13.SYS_P13 if out != 'plain' else P13.SYS_P13.replace(P_OUT_JSON, P_OUT_PLAIN)


def shots_p(out):
    u = P13.public_facts13(facts15(P12.SHOTS8[1][0].replace('[Facts]\n', '')))
    a = json.loads(P12.SHOTS8[1][1])['public']
    return [[u, a if out == 'plain' else json.dumps({'public': a})]]


def public_facts15(facts):
    return P13.public_facts13(facts15(facts))


# ---------------- 부르기 ----------------
METHODS = {
    # 이름: (출력 형식, 추가 예시(0 없음, 1 리프트 예시 EX3, 2 리프트 없는 예시 EX3B), 짧게(7번 선택 판))
    'v15': ('json', 1, False),
    'v15_plain': ('plain', 1, False),
    'v15_noex': ('json', 0, False),
    'v15_plain_noex': ('plain', 0, False),  # 다듬기 결과 채택 판(3회째). 4회째 "join extra facts with commas"는 탈락 9→13이라 되돌림
    'v15_short': ('plain', 0, True),  # 7번 선택 판(첫 시험 때): v15_plain_noex + 규칙 4 짧게
    'v15b': ('plain', 2, False),  # 다듬기 5 최종 채택 판: 문장만 + 리프트 없는 예시 3(EX3B)
    'v15b_short': ('plain', 2, True),  # 7번 선택 판: v15b + 규칙 4 짧게
}
RULE4_SHORT = ('4. At most two sentences: the first says the current state and its cause with the most important numbers. '
               'Write a second sentence only if Battery is low or critical or [Facts] lists a fault. Do not mention past events or their times.')


def _sys_c(method):
    out, _, short = METHODS[method]
    s = sys_c(out)
    if short:
        old = [l for l in s.split('\n') if l.startswith('4. ')][0]
        s = s.replace(old, RULE4_SHORT)
    return s


def build(method, facts, purpose):
    if method not in METHODS:
        return P13.build(method, facts, purpose)
    out, nex, _ = METHODS[method]
    calls = [('control', _sys_c(method), '[Facts]\n' + P12.no_ann(facts15(facts)), shots_c(out, nex), 120)]
    if purpose:
        calls.insert(0, ('public', sys_p(out), '[Facts]\n' + public_facts15(facts), shots_p(out), 60))
    return calls


def _plain(t):
    t = (t or '').strip()
    if not t or t.startswith('{'):
        return None
    t = t.split('\n')[0].strip().strip('"').strip()
    return t or None


def parse(method, outs):
    if method not in METHODS:
        return P13.parse(method, outs)
    if METHODS[method][0] == 'json':
        return P12.parse('split', outs)
    c = _plain(outs['control'])
    if c is None:
        return None
    p = ''
    if 'public' in outs:
        p = _plain(outs['public'])
        if p is None:
            return None
    return p, c


# ---------------- 검사 보강 ----------------
UPW = re.compile(r'\b(up|raised|lifted)\b')
DOWNW = re.compile(r'\b(down|lowered)\b')
MOVEW = re.compile(r'\b(raising|lowering|lifting|going up|going down|about to)\b')
LEVELW = re.compile(r'\b(normal|low|critical)\b')
LEVEL_EN = {'정상': 'normal', '부족': 'low', '위험': 'critical'}


def extra15(text, f):
    """리프트·배터리 단계 단어가 사실(f)과 다르면 이유 목록."""
    bad = []
    t = text.lower()
    lift = f.get('lift')
    if not f.get('lift_present') and re.search(r'\blift', t):
        bad.append('mentions a lift (robot has no lift)')  # 다듬기 2에서 찾음: 예시를 베껴 리프트 없는 로봇에 "with the lift up"
    for cl in re.split(r'[.;,]|\band\b|\bwith\b', t):
        if 'lift' not in cl:
            continue
        if lift in ('up', 'down'):
            if (lift == 'up' and DOWNW.search(cl)) or (lift == 'down' and UPW.search(cl)):
                bad.append(f'lift {lift} but says {cl.strip()!r}')
        elif lift == 'raising' and (DOWNW.search(cl) or re.search(r'lowering|going down', cl)):
            bad.append('lift raising but says down')
        elif lift == 'lowering' and (UPW.search(cl) or re.search(r'raising|lifting|going up', cl)):
            bad.append('lift lowering but says up')
    if lift in ('up', 'down'):
        for sn in re.split(r'[.;]', t):
            if 'lift' in sn and MOVEW.search(sn):
                bad.append(f'lift resting but says moving {sn.strip()!r}')
    if lift == 'lowering' and re.search(r'\b(lifting|raising)\b', t):
        bad.append('lift lowering but says lifting')
    b = f.get('battery')
    if b:
        lv = LEVEL_EN.get(b['level'])
        for s in re.split(r'[.;]', t):
            if 'battery' in s:
                ws = set(LEVELW.findall(s)) - {lv}
                if ws:
                    bad.append(f'battery {lv} but says {sorted(ws)}')
    return bad
