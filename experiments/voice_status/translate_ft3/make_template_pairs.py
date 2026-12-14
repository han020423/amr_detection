"""ft3 학습용 틀 문장 쌍 만들기(12/14). 노드 엔진의 영어 틀 ↔ 한국어 틀(amr_status_voice 0.28.0, ko.py 포함)을
여러 상황(주행 상태·장애물·사람·배터리·경로·리프트·고장·복구·요약 정지)으로 뽑는다. 손 번역이 아니라 노드가 실제로 내는 틀 쌍이다.
평가용(heldout.jsonl)과 숫자만 다른 모양은 뺀다. 출력: data/template_pairs.jsonl {text, ref, kind}
"""
import copy
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.abspath(os.path.join(HERE, '..', '..', '..', 'ros_ws', 'src', 'amr_status_voice'))
sys.path.insert(0, PKG)
sys.path.insert(0, os.path.join(PKG, 'test'))
import ko_cases  # noqa: E402
from amr_status_voice import core  # noqa: E402

T, SM = core.engine4.T, core.SM
WHATS = [None, 'person', 'kiosk', 'black chair', 'another AMR', 'forklift', 'cart', 'pallet jack', 'chair', 'box', 'desk', 'rack']
DRIVES = ['moving', 'stopped', 'rotating', 'planning', 'replanning', 'recovering', 'idle', 'arrived', 'canceled', 'failed', 'charging',
          'lift', 'unknown']
REASONS = ['obstacle_front', 'obstacle_rear', 'estop', 'motor_fault', 'loc_lost', 'safety_stop', 'path_brake', 'hold', 'stale_cmd', 'unknown']


def shape(s):
    return re.sub(r'\d+(\.\d+)?', 'N', s)


def rand_f(r):
    f = ko_cases.base()
    f['drive'] = r.choice(DRIVES)
    f['route'] = None if r.random() < .2 else dict(f['route'], remaining_m=r.choice([2, 5, 12, 18, 20, 30, 40, 60, 100, 140]),
                                                   n_wp=r.choice([0, 1, 3, 5]))
    if f['route']:
        f['route']['wp_left'] = r.randint(0, f['route']['n_wp'])
    f['battery'] = r.choice([None, {'level': '정상', 'pct': r.randint(40, 95), 'charging': False},
                             {'level': '부족', 'pct': r.randint(20, 39), 'charging': False},
                             {'level': '위험', 'pct': r.randint(5, 19), 'charging': False}])
    f['people'] = r.choice([None, {'count': 0, 'nearest_m': None}, {'count': r.randint(1, 3), 'nearest_m': r.choice([0.6, 0.9, 2.2, 3.1])}])
    f['motor_warn'] = r.choice([0, 0, 0, 3, 4])
    f['replans_10min'] = r.choice([0, 0, 3])
    if r.random() < .2:
        f['loc_lost'], f['loc'] = True, r.choice(['STALE_LOCALIZATION_TF', 'INVALID_LOCALIZATION_POSE'])
    if r.random() < .15:
        f['anomalies'] = [{'kind': 'sensor_lost', 'what': r.choice(['battery', 'lift', 'motor', 'pose'])}]
    if f['drive'] == 'stopped':
        f['reason'] = r.choice(REASONS)
        f['stopped_s'] = r.choice([0, 1, 3, 5, 12, 30])
        if f['reason'].startswith('obstacle'):
            f['obstacle'] = ko_cases.ob(r.choice(WHATS), 'rear' if f['reason'] == 'obstacle_rear' else 'front', r.choice([0.6, 0.7, 0.9]))
        if f['reason'] == 'motor_fault':
            f['motor_fault'] = r.choice(['overcurrent', 'overload', 'encoder timeout', 'communication timeout'])
        if f['reason'] == 'safety_stop':
            f['safety_zone'] = 'front_stop'
    if f['drive'] == 'recovering':
        f['recovery'] = r.choice([{'kind': 'backup', 'dist_m': r.choice([None, 0.2, 0.3])}, {'kind': 'spin', 'deg': r.choice([45, 90])},
                                  {'kind': 'wait', 'left_s': r.choice([3, 5])}])
    if f['drive'] == 'lift':
        f['lift'] = r.choice(['raising', 'lowering'])
    if f['drive'] == 'failed':
        f['path_fail'] = r.choice(['no valid path', 'no collision-free path to goal', 'path failed'])
    if f['drive'] == 'charging':
        f['battery'] = {'level': '부족', 'pct': r.randint(20, 60), 'charging': True}
    if f['drive'] == 'idle':
        f['asleep'] = r.random() < .5
    return f


def main():
    held = {shape(json.loads(l)['text']) for l in open(os.path.join(HERE, 'data', 'heldout.jsonl'), encoding='utf-8')}
    r = random.Random(1214)
    out, seen = [], set()

    def add(en, ko, kind):
        if en in seen or shape(en) in held:
            return
        seen.add(en)
        out.append(dict(text=en, ref=ko, kind=kind))

    for k, n, en, ko in ko_cases.cases():
        add(en, ko, k)
    for _ in range(3000):  # 관제: 겹치지 않는 것만 모여 120개 정도
        f = rand_f(r)
        try:
            add(T.control(f, 'en'), T.control(f, 'ko'), 'control')
        except (KeyError, TypeError):
            continue
        if sum(x['kind'] == 'control' for x in out) >= 150:
            break
    for what in WHATS:  # 주변: 장애물 이름 × 앞뒤
        for d in ('front', 'rear'):
            f = dict(ko_cases.base(), drive='stopped', reason='obstacle_' + d, obstacle=ko_cases.ob(what, d))
            add(T.public('obstacle_stop', f, 'en'), T.public('obstacle_stop', f, 'ko'), 'public')
    stops = ['obstacle ahead (person)', 'obstacle ahead', 'obstacle ahead (kiosk)', 'obstacle behind', 'emergency stop', 'motor fault',
             'obstacle ahead (black chair)', 'obstacle ahead (forklift)', 'cause unknown', 'safety zone stop', 'path brake']
    for i in range(40):  # 요약
        lg = SM.Legs()
        lg.leg = {'t0': 0.0, 'dist': r.choice([20, 40, 60, 100, 140]), 'stops': [{'detail': d} for d in r.sample(stops, r.randint(0, 3))],
                  'bat0': r.randint(15, 80)}
        f = ko_cases.base()
        f['battery'] = {'level': '정상', 'pct': max(5, lg.leg['bat0'] - r.randint(0, 3)), 'charging': False}
        kind = r.choice(['leg_done', 'progress'])
        now = r.choice([47, 95, 134, 166, 300])
        add(lg.template(f, now, kind, 'en'), lg.template(f, now, kind, 'ko'), 'summary')
    with open(os.path.join(HERE, 'data', 'template_pairs.jsonl'), 'w', encoding='utf-8', newline='\n') as fo:
        for x in out:
            fo.write(json.dumps(x, ensure_ascii=False) + '\n')
    from collections import Counter
    print(len(out), Counter(x['kind'] for x in out))


if __name__ == '__main__':
    main()
