"""v19: 1.7B 토픽 빠진 상황 품질 올리기. v15b(나눠 부르기·캐시·문장만·v15 검사·주변 재사용) 위에:
 1 표시: 사실 글 줄마다 규칙이 [say]/[optional]/[skip]을 붙인다(줄은 빼지 않음, 고르기는 LLM). 표시 규칙은 MARK_RULES 표.
 2 예시: 경로 없음·배터리 모름·위치 모름 + 사람 비켜 재출발 예시(EX4) 하나 더.
 3 검사: 경유지 줄 없는데 경유지 말함 / 경로 없는데 목적지까지 거리 말함 / 앞에 사람이 있는데 "0 people·no one" → 탈락.
 4 재요청(v19r): 검사에 걸리면 이유 한 줄을 붙여 1회만 다시 묻고, 또 걸리면 틀 문장.
방법 이름: v19m(1만), v19e(2만), v19(1+2, 검사 3은 bench가 적용), v19r(v19 + 4).
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v15'))
import prompts15 as P15  # noqa: E402
P12 = P15.P12

# ---------- 1 표시 ----------
ROUTINE_EV = ('drive request accepted', 'new destination received', 'sensors awake', 'sensors asleep', 'started moving',
              'passed waypoint', 'arrived', 'lift started going')
MARK_RULES = [  # (줄, 조건, 표시) — 문서 표와 같음
    ('Drive state', '항상(모름 포함)', 'say'),
    ('Stop reason / Obstacle / Blocked for', '항상', 'say'),
    ('People nearby', '1명 이상 optional, no one·unknown skip', 'optional/skip'),
    ('Battery', 'low·critical say, normal·unknown skip', 'say/skip'),
    ('Route', 'none skip, 있으면 optional', 'optional/skip'),
    ('Waypoints', '항상', 'optional'),
    ('Location', 'no place name skip, 이름 있으면 optional', 'optional/skip'),
    ('Localization', 'TRACKING·unknown skip, 그 밖(잃음 등) say', 'say/skip'),
    ('Lift', 'going up/down say, 쉬는 중 optional, unknown skip', 'say/optional/skip'),
    ('Sensors', '항상', 'optional'),
    ('Faults', 'none skip, 있으면 say', 'say/skip'),
    ('Event (평소 사건: 요청·목적지·센서·출발·경유지·도착·리프트 시작)', '항상', 'skip'),
    ('Event (정지가 풀려 재출발)', '30초 안이고 지금 주행 중이면 say, 아니면 skip', 'say/skip'),
    ('Event (정지, 아직 안 풀림)', '항상(지금 상태 줄이 이미 말함)', 'skip'),
    ('Event (위치·노드·모터·배터리 등 그 밖)', '30초 안 say, 그 전 optional', 'say/optional'),
    ('처음 보는 줄(Recovery·Replans·Path failure·Stops at this same spot 등)', '항상', 'say'),
]


def mark_line(l, drive):
    k, v = (l.split(': ', 1) + [''])[:2] if ': ' in l else (l, '')
    m = re.match(r'Event (\d+) (s|min) ago', k)
    if m:
        sec = int(m.group(1)) * (60 if m.group(2) == 'min' else 1)
        if v.startswith(ROUTINE_EV):
            return 'skip'
        if v.startswith('stopped:'):
            if 'not cleared yet' in v:
                return 'skip'
            return 'say' if ('started again' in v and sec <= 30 and drive.startswith('driving')) else 'skip'
        return 'say' if sec <= 30 else 'optional'
    if k in ('Drive state', 'Stop reason', 'Obstacle', 'Blocked for'):
        return 'say'
    if k == 'People nearby':
        return 'skip' if v.startswith(('no one', 'unknown')) else 'optional'
    if k == 'Battery':
        return 'say' if re.search(r'\((low|critical)\)', v) else 'skip'
    if k == 'Route':
        return 'skip' if v == 'none' else 'optional'
    if k in ('Waypoints', 'Sensors'):
        return 'optional'
    if k == 'Location':
        return 'skip' if v == 'no place name' else 'optional'
    if k == 'Localization':
        return 'skip' if v in ('TRACKING', 'unknown') else 'say'
    if k == 'Lift':
        return 'say' if v.startswith('going') else ('skip' if v == 'unknown' else 'optional')
    if k == 'Faults':
        return 'skip' if v == 'none' else 'say'
    return 'say'  # 처음 보는 줄


def mark(facts15_text):
    lines = [l for l in facts15_text.split('\n') if l.strip() and not l.startswith('[Facts]')]
    drive = next((l.split(': ', 1)[1] for l in lines if l.startswith('Drive state: ')), '')
    return '\n'.join(f'[{mark_line(l, drive)}] {l}' for l in lines)


def facts19(facts):
    return mark(P12.no_ann(P15.facts15(facts)))


# ---------- 지시문 ----------
RULE8_1 = ('8. Each line of [Facts] starts with a mark: [say] lines must be in your sentences, [optional] lines may be added only if there is room, '
           'and [skip] lines must never be mentioned (do not say they are unknown or none).')
# 다듬기 2(다듬기 표본만): 1회째 표시를 체크리스트처럼 다 넣어 세 문장 이상이 늘었다(길이 탈락 다 있음 19→39, 토픽 빠짐 35→66).
RULE8_2 = ('8. Each line of [Facts] starts with a mark. Put every [say] line into your two sentences; add an [optional] line only if it still fits '
         'in those two sentences; never mention [skip] lines (do not say they are unknown or none).')
# 2회째도 다듬기 표본 첫 답 통과 98/133으로 같고 재요청 살림 39/65 → 1회째 문구로 확정
RULE8 = RULE8_1


def sys_c(method):
    s = P15._sys_c('v15b')
    if method in ('v19m', 'v19', 'v19r'):
        s = s.replace('\n8. Output only the control sentences, nothing else.', '\n' + RULE8 + '\n9. Output only the control sentences, nothing else.')
    return s


# ---------- 2 예시 ----------
EX4_RAW = """Drive state: driving
People nearby: 0
Battery: unknown
Route: none
Location: no place name
Localization: unknown
Faults: none
Event 6 s ago: stopped: obstacle ahead (person), cleared after 6 s, robot started again"""
EX4_ANSWER = 'The robot is driving again after stopping for 6 s because of a person ahead.'


def shots_c(method):
    base = P15.shots_c('plain', 2)  # v15b 예시 3개(사실 글 v15 표현)
    shots = [[u, a] for u, a in base]
    if method in ('v19e', 'v19', 'v19r'):
        shots.append(['[Facts]\n' + P15.facts15(EX4_RAW), EX4_ANSWER])
    if method in ('v19m', 'v19', 'v19r'):
        shots = [['[Facts]\n' + mark(u.replace('[Facts]\n', '')), a] for u, a in shots]
    return shots


def build(method, facts, purpose):
    if method not in ('v19m', 'v19e', 'v19', 'v19r'):
        return P15.build(method, facts, purpose)
    calls = P15.build('v15b', facts, purpose)  # 주변 호출은 v15b 그대로
    out = []
    for name, sys_, user, shots, mt in calls:
        if name == 'control':
            sys_ = sys_c(method)
            user = '[Facts]\n' + (facts19(facts) if method != 'v19e' else P12.no_ann(P15.facts15(facts)))
            shots = shots_c(method)
        out.append((name, sys_, user, shots, mt))
    return out


def parse(method, outs):
    return P15.parse('v15b', outs)


# ---------- 3 검사 보강 ----------
NOPEOPLE = re.compile(r'\b(0|no|zero) (people|persons?|one)\b|\bnobody\b', re.I)
DIST = re.compile(r'\d+(\.\d+)? ?(m|meters?)\b[^.]*\b(left|to go|to the final goal|from the final goal|away)|\bto the final goal\b[^.]*\d+(\.\d+)? ?m\b', re.I)


def extra19(text, facts):
    f15 = P15.facts15(facts)
    bad = []
    if 'Waypoints:' not in f15 and re.search(r'waypoint', text, re.I):
        bad.append('v19:waypoints (no Waypoints line)')
    if re.search(r'^Route: none$', f15, re.M) and DIST.search(text):
        bad.append('v19:distance (Route none)')
    person = re.search(r'^Obstacle: .*type person', f15, re.M) or re.search(r'^People nearby: [1-9]', f15, re.M)
    if person and NOPEOPLE.search(text):
        bad.append('v19:says no people (person present)')
    return bad


# ---------- 4 재요청 ----------
FIX = [('length', 'Too long: use at most two sentences.'),
       ('number', 'A number is not in [Facts]: copy numbers exactly and add no other numbers.'),
       ('state', 'The robot state is wrong: describe the drive state exactly as in [Facts].'),
       ('place', 'Do not add a place name.'),
       ('empty', 'Write the control sentences.'),
       ('fragment', 'Write complete sentences.'),
       ('v15:mentions a lift', 'This robot has no lift: do not mention a lift.'),
       ('v15:lift', 'Say the lift exactly as written in [Facts].'),
       ('v15:battery', 'Use the battery word in brackets exactly.'),
       ('v19:waypoints', 'Do not mention waypoints: there is no Waypoints line.'),
       ('v19:distance', 'Do not mention a distance to the goal: Route is none.'),
       ('v19:says no people', 'A person is ahead or nearby: do not say there is no one.')]


def fix_text(why):
    out = []
    for w in why:
        for key, msg in FIX:
            if w.startswith(key) and msg not in out:
                out.append(msg)
                break
    return ' '.join(out) or 'Rewrite the control sentences following the rules.'


def retry_user(user, prev, why):
    return user + '\n\n[Previous answer]\n' + prev + '\n[Problem]\n' + fix_text(why) + '\nWrite the control sentences again.'
