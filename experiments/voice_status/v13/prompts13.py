"""v13 나눠 부르기 주변 호출 다듬기. 관제 호출은 v12 split 그대로(SYS_C, SHOTS_C), 주변 호출만 바꾼다.

v12 문제: 출발 "…there are no people nearby to step aside"(19), 도착 "…no people nearby"(3), "no action required"(11) — 사실 글의 People nearby: no 를 그대로 씀.
바꾼 것: 주변 사실 글에서 People nearby 줄 뺌(사람 정지는 Stop reason·Obstacle로 앎), 지시문에 스피커 말투·상황별 말할 거리·넣지 말 것. 예시는 v12와 같은 1개.

자연스러움 판정 기준(돌리기 전 고정, 총괄 지시): 그 자리에 서 있는 사람이 스피커로 들었을 때 바로 이해되고 어색하지 않으면 ok.
사람 없음·관제 정보·숫자·불필요한 군말("no action required" 류)이 들어가면 unclear, 사실과 다르면 wrong.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v12'))
import prompts12 as P12  # noqa: E402

SYS_P13 = """You write the one sentence that a logistics AMR (autonomous mobile robot) says through its speaker to people standing next to it. Use only what is in [Facts].
Rules
1. Exactly one short, complete sentence (join parts with a comma): what the robot is doing now, then a polite request only if one is needed.
2. What to say for each announcement:
   - robot starts moving: the robot is starting to move, please stay clear of its path.
   - robot arrived: the robot has arrived at its destination.
   - stopped by a person or obstacle: the robot has stopped because of the person or obstacle in front, please step aside or clear the path.
   - lift operation: the lift is going up or down, please stay clear.
   - fault, error or emergency stop: the robot has a problem, please keep away.
3. No numbers, distances, battery, waypoints or other control-room information.
4. Never say whether people are nearby or not, and do not add filler such as "no action required".
5. Do not add causes, predictions or plans that are not in [Facts].
6. Output one JSON line only: {"public": "..."}"""

P13_KEEP = tuple(k for k in P12.P_KEEP if k != 'People nearby')


def public_facts13(facts):
    return '\n'.join(l for l in P12.public_facts(facts).split('\n') if l.startswith(P13_KEEP))


SHOTS_P13 = [[public_facts13(P12.SHOTS8[1][0]), json.dumps({'public': json.loads(P12.SHOTS8[1][1])['public']})]]


def build(method, facts, purpose):
    if method != 'split13':
        return P12.build(method, facts, purpose)
    calls = [('control', P12.SYS_C, '[Facts]\n' + P12.no_ann(facts), P12.SHOTS_C, 120)]
    if purpose:
        calls.insert(0, ('public', SYS_P13, '[Facts]\n' + public_facts13(facts), SHOTS_P13, 60))
    return calls


def parse(method, outs):
    return P12.parse('split' if method == 'split13' else method, outs)
