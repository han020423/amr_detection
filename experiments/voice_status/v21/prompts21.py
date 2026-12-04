"""v21 L판: v20 DSE+C(줄 빼기·★3줄·예시 4·v19 검사) + 새 줄(aug21) + 새 규칙 9~11 + 예시 5·6(다듬기 표본 사실 글) + 검사(물체·위치 시각).
R1+판(rule21.py)과 같은 보강 사실 글을 읽는다.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v20'))
import prompts20 as P20  # noqa: E402
P15, P12 = P20.P15, P20.P12

# ---------- ★ 우선순위: 새 줄 끼워 넣기 ----------
P20.PRIO[:] = [
    (0, r'^Drive state:'), (0.5, r'^Camera description'), (1, r'^Stop reason:'), (2, r'^Obstacle:'), (2.5, r'^Stops at this same spot'),
    (3, r'^Blocked for:'), (4, r'^Faults:'), (4.7, r'^Recent events'), (5, r'^Event .*(localization|node|motor|battery)'),
    (6, r'^Event .*started again'), (7, r'^Battery: .*\((low|critical)\)'), (7.5, r'^Battery trend'), (8, r'^Localization:'),
    (8.5, r'^Stopped time'), (9, r'^Lift: going'), (9.5, r'^Seen now'),
]
P20.KNOWN = re.compile(r'^(Drive state|Stop reason|Obstacle|Blocked for|People nearby|Battery|Route|Waypoints|Location|Localization|Lift|Sensors|Faults|'
                       r'Event \d+ (s|min) ago|Seen now \(YOLO\)|Camera description \(VLM, \d+ s ago\)|Stops at this same spot|Stopped time in the last 10 min|'
                       r'Battery trend|Recent events \(last 60 s\)):')
METHOD = 'DSE'

RULES21 = [
    '9. If there is a "Camera description (VLM)" line, say what blocks the robot as "the camera shows …" in short words of your own. '
    'Do not make it sound more certain and do not add objects, people or causes that are not in [Facts].',
    '10. If there is a "Stops at this same spot", "Stopped time" or "Battery trend" line, say it briefly, '
    'for example "This is the second stop at this spot in 10 min."',
    '11. If there is a "Recent events" line, tell those events in their order in one short clause, with their "ago" times. '
    'Never mention localization or past stops that are not in [Facts].',
]
# 다듬기 2(다듬기 표본만): 1회째에 예시 6을 베껴 위치 잃음을 지어냄(2건, 검사가 막음), 원인 모를 장애물을 "person"이라고 함, VLM 줄이 ★인데도 안 말함(1건).
# → 규칙 11 뒷문장 추가, ★ 순서에서 카메라 설명을 정지 원인보다 앞으로, 물체 검사에서 "no person"·"People nearby: 0" 같은 없다는 말은 사실로 치지 않음.


def sys_c():
    s = P20.sys_c(METHOD)
    old = '\n9. Output only the control sentences, nothing else.'
    assert old in s
    return s.replace(old, '\n' + '\n'.join(RULES21) + '\n12. Output only the control sentences, nothing else.')


# 다듬기 표본(T21B 331초, T21A 514초) 사실 글로 만든 예시. VLM 글은 다듬기 쪽 실제 4B 설명.
EX5_RAW = """Drive state: stopped for 13 s
Stop reason: obstacle ahead
Obstacle: ahead 0.7 m (lidar), type kiosk (registered object)
People nearby: 0
Battery: low, 20%
Route: final goal (no place name), all 1 waypoints passed, about 30 m left (follow_path feedback)
Location: no place name
Localization: TRACKING
Lift: raised (resting up)
Stops at this same spot: 2 in the last 10 min
Faults: none
Seen now (YOLO): kiosk (registered object)
Camera description (VLM, 10 s ago): Kiosk and table with plants nearby. Kiosk left in place blocking path.
Stopped time in the last 10 min: 58 s over 3 stops
Event 15 s ago: passed waypoint 1 of 1
Event 13 s ago: stopped: obstacle ahead (kiosk), not cleared yet (13 s so far)"""
EX5_ANSWER = ('The robot has been stopped for 13 s by a kiosk 0.7 m ahead, its second stop at this spot in 10 min, and the battery is low at 20%. '
              'The camera shows a kiosk left in the path with a table and plants nearby.')
EX6_RAW = """Drive state: stopped
Stop reason: obstacle ahead
Obstacle: ahead 0.9 m (lidar), type person (YOLO)
People nearby: 1, nearest 0.9 m
Battery: low, 32%
Route: final goal (no place name), all 1 waypoints passed, about 10 m left (follow_path feedback)
Location: no place name
Localization: TRACKING
Faults: none
Seen now (YOLO): 1 person (nearest 0.9 m)
Recent events (last 60 s): localization lost 40 s ago → localization regained 28 s ago → stopped for a person 0 s ago"""
EX6_ANSWER = ('The robot has stopped because a person is 0.9 m ahead, after losing localization 40 s ago and regaining it 28 s ago. '
              'The battery is low at 32%.')


# 다듬기 3: "a unknown object" 말투가 나와 장애물 종류 모름(", type unknown")은 넘기지 않음(L만). 예시 6을 베끼는 일이 남아 예시 순서를 6 → 5로 바꿈.
def lines_of(raw):
    lines = P20.lines15(P12.no_ann(P15.facts15(raw)))
    lines = [l.replace(', type unknown', '') if l.startswith('Obstacle:') else l for l in lines]
    return P20.star(P20.drop(lines))


def shots_c():
    base = P20.shots_c(METHOD)
    for raw, ans in ((EX6_RAW, EX6_ANSWER), (EX5_RAW, EX5_ANSWER)):
        base.append(['[Facts]\n' + '\n'.join(lines_of(raw)), ans])
    return base


def facts21(facts_aug):
    return '\n'.join(lines_of(facts_aug))


def build(facts_aug, purpose):
    out = []
    for name, sys_, user, shots, mt in P15.build('v15b', facts_aug, purpose):  # 주변 호출은 v15b 그대로(새 줄은 public_facts에서 빠짐)
        if name == 'control':
            sys_, user, shots = sys_c(), '[Facts]\n' + facts21(facts_aug), shots_c()
        out.append((name, sys_, user, shots, 140))
    return out


# ---------- 검사 보강 ----------
OBJ = {'person': r'\b(person|people|man|woman|someone)\b', 'chair': r'\bchairs?\b', 'kiosk': r'\bkiosks?\b', 'cart': r'\bcarts?\b',
       'pallet jack': r'\bpallet ?jacks?\b', 'forklift': r'\bforklifts?\b', 'box': r'\bbox(es)?\b', 'table': r'\btables?\b', 'plant': r'\bplants?\b|\bpots?\b',
       'cable': r'\bcables?\b|\bwires?\b', 'desk': r'\bdesks?\b', 'equipment': r'\bequipment\b|\bmachine\b|\bmetal\b', 'wall': r'\bwalls?\b',
       'shelf': r'\bshel(f|ves)\b', 'monitor': r'\bmonitors?\b', 'book': r'\bbooks?\b', 'robot ': r'\banother robot\b'}
OBJ_FACT = {'person': r'person|people|man\b', 'plant': r'plant|pots?\b', 'cable': r'cable|wire', 'equipment': r'equipment|machine|metal',
            'shelf': r'shel(f|ves)', 'robot ': r'robot'}


def extra21(text, facts_aug):
    bad = []
    neg = r'no person or known object|people nearby: 0\b|no people( or equipment)?( moving)?|no one|not blocking'
    t = re.sub(neg, '', text.lower())
    f = re.sub(neg, '', '\n'.join(l for l in facts_aug.lower().split('\n') if not l.startswith('announcement')))
    for k, rx in OBJ.items():
        if re.search(rx, t) and not re.search(OBJ_FACT.get(k, re.escape(k)), f):
            bad.append(f'v21:object not in facts ({k.strip()})')
    ev = {}
    for m in re.finditer(r'localization (lost|regained)[^\n]*?(\d+) s ago', f):
        ev.setdefault(m.group(1), set()).add(m.group(2))
    for m in re.finditer(r'event (\d+) s ago: localization (lost|regained)', f):
        ev.setdefault(m.group(2), set()).add(m.group(1))
    for m in re.finditer(r'(\d+) s ago: localization (lost|regained)', f):
        ev.setdefault(m.group(2), set()).add(m.group(1))
    for m in re.finditer(r'localization (lost|regained) (\d+) s ago', f):
        ev.setdefault(m.group(1), set()).add(m.group(2))
    for m in re.finditer(r'(\d+) s ago', t):
        before = t[max(0, m.start() - 45):m.start()]
        kw = [(before.rfind(w), k) for w, k in (('regain', 'regained'), ('lost', 'lost'), ('losing', 'lost'), ('lose', 'lost'))]
        pos, k = max(kw)
        cut = max(before.rfind(w) for w in ('stop', 'start', 'person', 'drive', 'arriv', 'warning', 'node', 'camera'))
        if pos >= 0 and pos > cut and m.group(1) not in ev.get(k, set()):
            bad.append(f'v21:localization time ({k} {m.group(1)} s ago)')
    return bad


FIX21 = [('v21:object', 'Name only objects and people that are in [Facts].'),
         ('v21:localization time', 'Copy the localization lost and regained times exactly from [Facts].')]
