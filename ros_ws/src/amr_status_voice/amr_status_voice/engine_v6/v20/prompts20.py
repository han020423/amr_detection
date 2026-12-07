"""v20: v19 표시가 안 먹힌 까닭(보이는 [skip] 줄을 말함, [say]가 많으면 세 문장 이상)을 고친 옵션들. 바탕은 v15b(나눠 부르기·캐시·문장만·주변 재사용).
 D 줄 빼기: 판단거리 없는 줄은 표시하지 않고 아예 넘기지 않는다(DROP 규칙). 무엇을 말할지는 남은 줄에서 LLM이 고른다.
 S 꼭 표시 제한: 남은 줄 중 가장 중요한 줄 3개까지만(주행 상태 포함, 우선순위 PRIO) 앞에 ★를 붙이고 규칙 8로 "★ 줄은 꼭 말함".
 E 예시 보강: v19 예시 4(경로 없음·배터리 모름·사람 비켜 재출발).
 C 검사 보강: v19 검사(경유지 줄 없는데 경유지 / 경로 없는데 거리 / 사람 있는데 "사람 없음") — bench20이 v15 검사에 더한다.
 R 재요청: 검사에 걸리면 이유 한 줄을 붙여 1회만 다시 묻고, 또 걸리면 틀 문장(v19와 같음).
방법 이름: 'b'(v15b 지시문) 또는 D·S·E를 붙인 'D','DS','DE','DSE'. C·R은 bench20 옵션.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v19'))
sys.path.insert(0, os.path.join(HERE, '..', 'v15'))
import prompts19 as P19  # noqa: E402
P15 = P19.P15
P12 = P15.P12

# ---------- D 줄 빼기 ----------
ROUTINE_EV = P19.ROUTINE_EV  # 요청·새 목적지·센서 깨어남/잠듦·출발·경유지 지남·도착·리프트 시작
DROP_RULES = [  # (줄, 빼는 경우) — 문서 표와 같음. 여기 없는 줄은 모두 넘긴다.
    ('People nearby', 'no one'),
    ('Battery', '정상(normal). 모름(unknown)은 남김 — 배터리는 중요한 모름'),
    ('Location', 'no place name'),
    ('Localization', 'TRACKING, 모름(unknown)'),
    ('Lift', '모름(unknown)'),
    ('Sensors', '항상(도착 뒤 잠듦은 평소 상태)'),
    ('Faults', 'none'),
    ('Event (평소 사건)', '항상'),
    ('Event (정지, 아직 안 풀림)', '항상(지금 상태 줄이 이미 말함)'),
    ('Event (정지가 풀려 재출발)', '30초가 넘었거나 지금 주행 중이 아니면'),
]


def keep_line(l, drive):
    k, v = (l.split(': ', 1) + [''])[:2] if ': ' in l else (l, '')
    m = re.match(r'Event (\d+) (s|min) ago', k)
    if m:
        sec = int(m.group(1)) * (60 if m.group(2) == 'min' else 1)
        if v.startswith(ROUTINE_EV):
            return False
        if v.startswith('stopped:'):
            return 'not cleared yet' not in v and 'started again' in v and sec <= 30 and drive.startswith('driving')
        return True
    if k == 'People nearby':
        return not v.startswith('no one')
    if k == 'Battery':
        return not re.search(r'\(normal\)', v)
    if k == 'Location':
        return v != 'no place name'
    if k == 'Localization':
        return v not in ('TRACKING', 'unknown')
    if k == 'Lift':
        return v != 'unknown'
    if k == 'Sensors':
        return False
    if k == 'Faults':
        return v != 'none'
    return True


def lines15(facts15_text):
    return [l for l in facts15_text.split('\n') if l.strip() and not l.startswith('[Facts]')]


def drop(lines):
    drive = next((l.split(': ', 1)[1] for l in lines if l.startswith('Drive state: ')), '')
    return [l for l in lines if keep_line(l, drive)]


# ---------- S 꼭 표시(★) 3줄까지 ----------
PRIO = [  # 낮은 수가 먼저. 주행 상태는 늘 ★.
    (0, r'^Drive state:'),
    (1, r'^Stop reason:'),
    (2, r'^Obstacle:'),
    (3, r'^Blocked for:'),
    (4, r'^Faults:'),
    (5, r'^Event .*(localization|node|motor|battery)'),
    (6, r'^Event .*started again'),
    (7, r'^Battery: .*\((low|critical)\)'),
    (8, r'^Localization:'),
    (9, r'^Lift: going'),
]
STAR_MAX = 3
TUNE_ROUND = 2  # 1 = 다듬기 1회째 문구(t20_*_1)
KNOWN = re.compile(r'^(Drive state|Stop reason|Obstacle|Blocked for|People nearby|Battery|Route|Waypoints|Location|Localization|Lift|Sensors|Faults|Event \d+ (s|min) ago):')


def prio(l):
    for p, rx in PRIO:
        if re.search(rx, l):
            return p
    return 4.5 if not KNOWN.match(l) else None  # 처음 보는 줄은 고장 바로 다음


def star(lines):
    ranked = sorted((p, i) for i, l in enumerate(lines) if (p := prio(l)) is not None)
    top = {i for _, i in ranked[:STAR_MAX]}
    return [('★ ' if i in top else '') + l for i, l in enumerate(lines)]


RULE8_S = ('8. The lines marked ★ are the most important: they must be in your sentences. '
           'Add other lines only if they still fit in two sentences.')


# ---------- 사실 글·지시문·예시 ----------
def facts20(facts, method):
    lines = lines15(P12.no_ann(P15.facts15(facts)))
    if 'D' in method:
        lines = drop(lines)
    if 'S' in method:
        lines = star(lines)
    return '\n'.join(lines)


# 다듬기 2(다듬기 표본만): 1회째 D 판들에서 ① 배터리 줄이 없으면 "The battery is not mentioned/not critical"이라고 말함,
# ② "Event 7 s ago: …" 라벨을 그대로 옮김, ③ 사람 비켜 재출발 때 배터리 low를 빠뜨림(예시 4를 따라 함), ④ "lifting"(v15b에도 있음).
TUNE2 = [
    ('or lists.', 'or "Event 5 s ago:" or lists.'),
    ('6. If Battery is low or critical, write', '6. If Battery is low or critical, always write'),
    ('Never use a different word.', 'Never use a different word. If there is no Battery line, do not mention the battery.'),
    ('Never change up and down.', 'Never change up and down, and never write "lifting".'),
]


def sys_c(method):
    s = P15._sys_c('v15b')
    if 'D' in method and TUNE_ROUND >= 2:
        for a, b in TUNE2:
            assert a in s, a
            s = s.replace(a, b)
    if 'S' in method:
        s = s.replace('\n8. Output only the control sentences, nothing else.', '\n' + RULE8_S + '\n9. Output only the control sentences, nothing else.')
    return s


def shots_c(method):
    base = [[u, a] for u, a in P15.shots_c('plain', 2)]  # v15b 예시 3개(사실 글 v15 표현)
    if 'E' in method:
        base.append(['[Facts]\n' + P15.facts15(P19.EX4_RAW), P19.EX4_ANSWER])
    out = []
    for u, a in base:
        lines = lines15(u.replace('[Facts]\n', ''))
        if 'D' in method:
            lines = drop(lines)
        if 'S' in method:
            lines = star(lines)
        out.append(['[Facts]\n' + '\n'.join(lines), a])
    return out


def build(method, facts, purpose):
    if method == 'b':
        return P15.build('v15b', facts, purpose)
    out = []
    for name, sys_, user, shots, mt in P15.build('v15b', facts, purpose):  # 주변 호출은 v15b 그대로
        if name == 'control':
            sys_, user, shots = sys_c(method), '[Facts]\n' + facts20(facts, method), shots_c(method)
        out.append((name, sys_, user, shots, mt))
    return out


def parse(method, outs):
    return P15.parse('v15b', outs)


extra19 = P19.extra19
retry_user = P19.retry_user
