"""① 예시 모음(examples22.json): 다듬기 표본 A판 2회째 결과에서 상황 특징 조합마다 하나씩 뽑은 후보(pool_cands.json, 101개) 중 56개.
답: 1.7B 답이 맞고 자연스러우면 그대로(KEEP), 아니면 Claude가 고쳐 씀. 모두 v15·C 검사 통과를 확인한다.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench22 as B  # noqa: E402
import prompts22 as P  # noqa: E402

KEEP = None
ANS = {
    0: 'The robot is idle with no route. The battery is low at 23%.', 1: KEEP, 3: KEEP, 4: KEEP,
    5: 'The robot is driving again after a 7 s stop for a person ahead, with 1 waypoint left and about 30 m to the final goal. The battery is low at 21%.',
    6: 'The robot is driving with all 3 waypoints passed and about 20 m to the final goal, after a 7 s stop for a person 26 s ago. The battery is low at 21%.',
    8: KEEP, 9: KEEP,
    10: 'The robot has accepted a drive request and has not started moving yet, with 3 waypoints left and about 100 m to the final goal. The battery is low at 22%.',
    11: KEEP, 12: 'The robot is not driving while the lift is going up. The battery is low at 37%.', 17: KEEP,
    18: 'The robot is driving again after a 4 s stop for a person ahead, with the lift up and about 12 m to the final goal. The battery is low at 35%.',
    20: 'The robot is at the final goal and not driving while the lift is going up. The battery is low at 35%.', 21: KEEP,
    23: 'The robot has stopped because a person is 0.6 m ahead, with 2 people nearby and about 12 m to the final goal. The battery is low at 35%.',
    25: KEEP, 29: 'The robot is driving with the lift up, 1 waypoint left and about 30 m to the final goal. Localization was lost 0 s ago.',
    30: 'The robot is driving with the lift up, 1 waypoint left and about 30 m to the final goal. Localization was lost 9 s ago and regained 0 s ago.',
    31: KEEP, 32: 'The robot is driving with a kiosk 0.7 m ahead and about 18 m to the final goal. Localization was lost 29 s ago and regained 20 s ago.',
    33: KEEP, 35: 'The robot has been stopped for 30 s because a kiosk is 0.7 m ahead, with about 18 m to the final goal. The lift is up and resting.',
    37: KEEP, 38: KEEP, 39: 'The robot is idle at the final goal with the lift up and resting. The collision_monitor node went inactive 0 s ago and is down.',
    41: 'The robot has stopped because a person is 0.6 m ahead, with 2 people nearby and about 30 m to the final goal. The lift is up and resting.',
    42: 'The robot is driving again after a 5 s stop for a person ahead, with the lift up and about 30 m to the final goal.',
    43: 'The robot is driving with the lift up and about 2 m to the final goal. There are 3 motor warnings, the last reported 0 s ago.',
    44: 'The robot has arrived at the final goal with the lift up and resting. There are 3 motor warnings, the last reported 5 s ago.',
    45: 'The robot is at the final goal and not driving while the lift is going down. There are 3 motor warnings, the last reported 7 s ago.',
    46: 'The robot is idle at the final goal with the lift down and resting. There are 3 motor warnings, the last reported 20 s ago.',
    47: 'The robot has accepted a drive request and has not started moving yet, with 1 waypoint left and about 40 m to the final goal. The lift is up and resting.',
    48: 'The robot is idle with no route, and the battery level is unknown.', 49: KEEP,
    50: 'The robot is driving with a kiosk 0.7 m ahead and no route. The battery level is unknown.',
    52: 'The robot has been stopped for 30 s because a kiosk is 0.7 m ahead. There is no route, and the battery level is unknown.',
    54: 'The robot has stopped because a person is 0.6 m ahead, with 2 people nearby. The battery level is unknown.', 55: KEEP,
    56: 'The robot is driving with no route. There are 3 motor warnings, the last reported 0 s ago.',
    57: 'The robot is idle with no route. There are 3 motor warnings, the last reported 5 s ago.',
    60: 'The robot is driving with no route and the lift up. Localization was lost 0 s ago.', 61: KEEP,
    63: 'The robot has stopped because a kiosk is 0.7 m ahead, with no route and the lift up. Localization was lost 30 s ago and regained 21 s ago.',
    64: 'The robot has been stopped for 30 s because a kiosk is 0.7 m ahead, with no route and the lift up and resting.',
    66: 'The robot is idle with no route and the lift up. The collision_monitor node went inactive 0 s ago and is down.',
    68: 'The robot has stopped because a person is 0.6 m ahead, with 2 people nearby and the lift up. There is no route.',
    72: 'The robot is not driving while the lift is going down, with no route. There are 3 motor warnings, the last reported 7 s ago.',
    75: 'The robot is not driving while the lift is going up, with no route. The battery level is unknown.',
    82: 'The robot has stopped because a kiosk is 0.7 m ahead, with about 18 m to the final goal. Localization was lost 30 s ago and regained 21 s ago.',
    91: 'The robot is driving again after a 5 s stop for a person ahead, with the lift up and about 30 m to the final goal.',
    96: "The robot's drive state is unknown, with no route and an unknown battery level.",
    97: 'The robot is probably driving, but this is assumed because there is no wheel speed or route status data. There is no route.',
    98: KEEP, 99: 'The robot is probably driving again after a 7 s stop for a person ahead, but this is assumed without wheel speed or route status data.',
    100: "The robot's drive state is unknown, with no route. The motor warnings rose to 1 15 s ago.",
}


def main():
    cands = json.load(open(os.path.join(B.RES, 'pool_cands.json'), encoding='utf-8'))
    st, _ = B.samples('tune')
    snaps = B.BF.snapshots('test', st)
    out, bad = [], []
    for i, a in ANS.items():
        c = cands[i]
        ans = c['llm'] if a is KEEP else a
        f = snaps[c['run']][round(c['t'], 2)]
        ok15, okC, why = B.checks(ans, f, c['facts'], 'control', None)
        if not okC:
            bad.append((i, why, ans))
        out.append({'id': i, 'run': c['run'], 't': c['t'], 'feat': c['feat'], 'facts': c['facts'], 'answer': ans, 'src': 'llm' if a is KEEP else 'claude'})
    json.dump(out, open(P.EXP, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print(len(out), '1.7B 그대로', sum(o['src'] == 'llm' for o in out), '검사 탈락', bad)


if __name__ == '__main__':
    main()
