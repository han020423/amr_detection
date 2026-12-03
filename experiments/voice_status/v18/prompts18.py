"""v18c: v15b에서 관제 규칙 4만 바꿔, 드문 경우에만 세 문장까지 허용. 검사 길이 기준도 같은 조건에서만 3문장 통과.
드문 경우(rare): 사실 글에 고장(Faults가 none 아님), 위치 잃음/되찾음, 노드 꺼짐/켜짐, 모터 경고, 30초 넘게 막힘이 있거나,
최근 30초 안 사건(주행 요청·목적지·센서·출발 같은 평소 사건 빼고)이 2개 이상일 때.
문구는 다듬기 표본(TUNE18 A·C·E, TUNE8·TUNE15)에서만 다듬었다.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v15'))
import prompts15 as P15  # noqa: E402

RULE4_OLD = [l for l in P15._sys_c('v15b').split('\n') if l.startswith('4. ')][0]
RULE4_C1 = ('4. Usually at most two sentences for the control room: the current state, the cause, and the most important numbers. '
            'Use a third sentence only if [Facts] lists a fault, a localization or node event, motor warnings, a block over 30 s, '
            'or two or more other events in the last 30 s. Mention past events only if they explain the current state; do not list their times.')
# 다듬기 2(TUNE18만 보고): 1회째는 드문 경우에 네 문장이 나오고(배터리 정상·리프트까지 넣음), 평소 상황에도 세 번째 문장이 붙어 탈락이 늘었다.
RULE4_C2 = ('4. At most two sentences for the control room: the current state, the cause, and the most important numbers. '
           'Only if [Facts] lists a fault, a localization or node event, motor warnings, a block over 30 s, or two or more other events '
           'in the last 30 s, add one third sentence about that event; never write four sentences. Do not mention a normal battery. '
           'Mention past events only if they explain the current state; do not list their times.')
# 2회째도 드문 경우 나감 17/37로 같고 평소 나감 38→37, 1.7B가 "네 문장 금지·배터리 정상 빼기"를 따르지 않음 → 1회째 문구로 확정
RULE4_C = RULE4_C1
ROUTINE = ('drive request accepted', 'new destination received', 'sensors awake', 'started moving', 'passed waypoint', 'sensors asleep',
           'arrived at final goal', 'lift raising', 'lift lowering')
RARE_RE = re.compile(r'localization (lost|regained)|node (went inactive|active again|down)|motor warnings|Blocked for', re.I)


def rare(facts):
    if RARE_RE.search(facts):
        return True
    if re.search(r'^Faults: (?!none)', facts, re.M):
        return True
    ev = []
    for m in re.finditer(r'^Event (\d+) (s|min) ago: (.*)$', facts, re.M):
        sec = int(m.group(1)) * (60 if m.group(2) == 'min' else 1)
        if sec <= 30 and not m.group(3).startswith(ROUTINE):
            ev.append(m.group(3))
    return len(ev) >= 2


def build(method, facts, purpose):
    if method != 'v18c':
        return P15.build(method, facts, purpose)
    calls = P15.build('v15b', facts, purpose)
    out = []
    for name, sys_, user, shots, mt in calls:
        if name == 'control':
            sys_ = sys_.replace(RULE4_OLD, RULE4_C)
        out.append((name, sys_, user, shots, mt))
    return out


def parse(method, outs):
    return P15.parse('v15b' if method == 'v18c' else method, outs)
