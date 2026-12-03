"""v12 속도 시험용 지시문 변형. 기준은 v8(engine8.SYS8, SHOTS8). 방법마다 바꾼 줄만 다르다(결과 문서에 줄 그대로 기록).

base      : v8 그대로(관제+주변 한 번)
cache     : base와 같은 글. 서버에서 앞부분 KV 재사용(--context-cache)
short_in  : 예시 2개 → 예시 2 하나, 사실 글·예시에서 늘 같은 값인 줄 빼기(Location: no place name / Localization: TRACKING / Faults: none)
short_in2 : 다듬기 1회 — 예시 2개 유지, 사실 글·예시에서 늘 같은 값인 줄만 빼기
short_out : 출력 JSON 키를 짧게({"p": ..., "c": ...})
split     : 관제만 부르는 지시문(규칙 4 뺌, 출력 {"control"}) + 주변 안내가 필요할 때만 짧은 주변 전용 호출(사실 글 일부, 숫자 뺌)
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v9'))
import check9  # noqa: E402,F401  (v8 엔진 + v9 검사)
import engine8 as E8  # noqa: E402

SYS8, SHOTS8 = E8.SYS8, [list(s) for s in E8.SHOTS8]
W2 = E8.W2
ANN = 'Announcement for people nearby:'
RULE4 = [l for l in SYS8.split('\n') if l.startswith('4. public:')][0]
RULE6 = '6. Output one JSON line only: {"public": "...", "control": "..."}'
assert RULE6 in SYS8

# ---- short_in ----
TRIM = ('Location: no place name', 'Localization: TRACKING', 'Faults: none')


def trim_facts(facts):
    return '\n'.join(l for l in facts.split('\n') if l.strip() not in TRIM)


SHOTS_IN = [[trim_facts(SHOTS8[1][0]), SHOTS8[1][1]]]
# 다듬기 1회(TUNE8에서 예시 하나만 두면 출발 안내 주변 문장이 빈칸 10/12): 예시 2개는 그대로, 늘 같은 값인 줄만 뺌
SHOTS_IN2 = [[trim_facts(u), a] for u, a in SHOTS8]

# ---- short_out ----
SYS_OUT = SYS8.replace(RULE6, '6. Output one JSON line only: {"p": "<public>", "c": "<control>"}')


def to_pc(ans):
    d = json.loads(ans)
    return json.dumps({'p': d['public'], 'c': d['control']})


SHOTS_OUT = [[u, to_pc(a)] for u, a in SHOTS8]

# ---- split: 관제 ----
SYS_C = SYS8.replace('You write short status messages for a logistics AMR', 'You write short status messages for the control room of a logistics AMR') \
    .replace(RULE4 + '\n', '').replace(RULE6, '6. Output one JSON line only: {"control": "..."}')


def no_ann(facts):
    return '\n'.join(l for l in facts.split('\n') if not l.startswith(ANN))


SHOTS_C = [[no_ann(u), json.dumps({'control': json.loads(a)['control']})] for u, a in SHOTS8]

# ---- split: 주변 ----
SYS_P = """You write one sentence spoken to people next to a logistics AMR (autonomous mobile robot). Use only what is in [Facts].
Rules
1. Exactly one complete sentence (join parts with a comma). Say what the robot is doing and what they should do, politely.
2. No numbers. Never say a distance or any number, for example "The robot has stopped because a person is in front, please step aside."
3. If the robot stopped for a person or obstacle, ask them to step aside or clear the path. If something has a fault or error, say there is a problem.
4. Do not add causes, predictions or plans that are not in [Facts].
5. Output one JSON line only: {"public": "..."}"""
P_KEEP = ('Drive state', 'Stop reason', 'Obstacle', 'People nearby', 'Recovery', 'Lift', 'Faults', ANN)


def public_facts(facts):
    out = []
    for l in facts.split('\n'):
        if not l.startswith(P_KEEP):
            continue
        if l.startswith('Obstacle:'):
            l = re.sub(r' \d+(\.\d+)? m \([^)]*\)', '', l)  # 거리 뺌
        elif l.startswith('People nearby:'):
            l = 'People nearby: ' + ('no' if re.match(r'People nearby: 0\b', l) else 'unknown' if 'unknown' in l else 'yes')
        elif l.startswith('Drive state:'):
            l = re.sub(r' for \d+ s', '', l)
        out.append(l)
    return '\n'.join(out)


SHOTS_P = [[public_facts(SHOTS8[1][0]), json.dumps({'public': json.loads(SHOTS8[1][1])['public']})]]


def build(method, facts, purpose):
    """반환: [(호출 이름, system, user, shots, max_tokens)]"""
    if method in ('base', 'cache'):
        return [('both', SYS8, '[Facts]\n' + facts, SHOTS8, 160)]
    if method == 'short_in':
        return [('both', SYS8, '[Facts]\n' + trim_facts(facts), SHOTS_IN, 160)]
    if method == 'short_in2':
        return [('both', SYS8, '[Facts]\n' + trim_facts(facts), SHOTS_IN2, 160)]
    if method == 'short_out':
        return [('both', SYS_OUT, '[Facts]\n' + facts, SHOTS_OUT, 160)]
    if method == 'split':
        calls = [('control', SYS_C, '[Facts]\n' + no_ann(facts), SHOTS_C, 120)]
        if purpose:
            calls.insert(0, ('public', SYS_P, '[Facts]\n' + public_facts(facts), SHOTS_P, 60))
        return calls
    raise ValueError(method)


def parse(method, outs):
    """outs: {호출 이름: 글} → (public, control) 또는 None(형식 실패)."""
    def js(t):
        s, e = (t or '').find('{'), (t or '').rfind('}')
        try:
            return json.loads(t[s:e + 1])
        except (ValueError, TypeError):
            return None
    if method == 'short_out':
        d = js(outs['both'])
        return (d.get('p', ''), d.get('c', '')) if isinstance(d, dict) and isinstance(d.get('c'), str) and isinstance(d.get('p', ''), str) else None
    if method == 'split':
        c = js(outs['control'])
        if not (isinstance(c, dict) and isinstance(c.get('control'), str)):
            return None
        p = ''
        if 'public' in outs:
            pd = js(outs['public'])
            if not (isinstance(pd, dict) and isinstance(pd.get('public'), str)):
                return None
            p = pd['public']
        return p, c['control']
    d = W2.parse(outs['both'] or '')
    return (d['public'], d['control']) if d else None
