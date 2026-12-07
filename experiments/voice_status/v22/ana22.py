"""v22 빠른 보기(자동 표시). python ana22.py <표본 tune|nn|nm> <파일>...
첫 답 C 검사 통과, 세 문장 이상, 숫자 탈락, 상태·리프트 탈락, 배터리 단계 빠뜨림, 꼬리표 말투, 입력 문장 그대로 베낌, ★ 정보 담은 비율, 위치 시각 섞기(자동), 평균 낱말, 시간.
"""
import collections
import json
import os
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v21'))
sys.path.insert(0, os.path.join(HERE, '..', 'v14'))
import bench22 as B  # noqa: E402
import prompts22 as P  # noqa: E402
import score14 as S14  # noqa: E402
from prompts21 import extra21  # noqa: E402
M = S14.M

LABEL = re.compile(r'type (person|kiosk|unknown)|\(YOLO\)|\(lidar\)|registered object|motor warnings \d|warnings \d+ (are|is|occurred|were)|'
                   r'Event \d+ s ago:|STALE_LOCALIZATION_TF|[Rr]oute is (none|final goal)|no place name|\d+ in total|Drive state:', re.I)
STAR_KEY = [(r'^Drive state: stopped', r'stop'), (r'^Drive state: driving \(assumed', r'assum|probabl|driv'), (r'^Drive state: driving', r'driv|moving'),
            (r'^Drive state: idle', r'idle'), (r'^Drive state: arrived', r'arriv'), (r'^Drive state: planning', r'plan'), (r'^Drive state: lift', r'lift'),
            (r'^Drive state: unknown', r'unknown'), (r'^Drive state: waiting', r'wait|not started|accepted'), (r'^Stop reason: cause unknown', r'unknown'),
            (r'^Stop reason: locali', r'locali'), (r'^Stop reason', r'stop|obstacle|person|kiosk'), (r'^Obstacle: .*type person', r'person'),
            (r'^Obstacle: .*type kiosk', r'kiosk'), (r'^Obstacle', r'obstacle|object'), (r'^Blocked for', r'\d+ s'), (r'^Faults: .*motor', r'motor'),
            (r'^Faults: .*node', r'node|collision'), (r'^Faults: locali', r'locali'), (r'^Event .*locali', r'locali'), (r'^Event .*node', r'node|collision'),
            (r'^Event .*started again', r'again|restart|resum'), (r'^Event .*motor', r'motor'), (r'^Event .*battery', r'batter'),
            (r'^Battery: .*\(low\)', r'\blow\b'), (r'^Battery: .*\(critical\)', r'critical'), (r'^Localization', r'locali'), (r'^Lift: going', r'lift')]


def load(name):
    p = name if os.path.exists(name) else os.path.join(B.RES, name + '.jsonl')
    return [json.loads(l) for l in open(p, encoding='utf-8')]


def sents(t):
    return [x.strip().lower().rstrip('.') for x in re.split(r'(?<=[.!?])\s+', (t or '').strip()) if x.strip()]


def star_cover(facts, text):
    lines = P.P20.star(P.P20.drop(P.P20.lines15(P.P12.no_ann(P.P15.facts15(facts)))))
    n = hit = 0
    for l in lines:
        if not l.startswith(P.STAR):
            continue
        l = l[len(P.STAR):]
        key = next((k for rx, k in STAR_KEY if re.search(rx, l)), None)
        if key is None:
            continue
        n += 1
        hit += bool(re.search(key, text or '', re.I))
    return n, hit


def group(run):
    return 'missing' if re.search(r':[B-F]$', run) else 'full'


def quick(sample, name, show=0):
    F = {(k, x['t_start']): x['facts'] for k, x in B.samples(sample)[0]}
    rows = [r for r in load(name) if r['kind'] == 'status']
    u = [r for r in rows if not r['dup']]
    ms_ctl = [k['ms'] for r in u for k in r['calls'] if k['call'] == 'control']
    ms_tot = [r['ms_total'] for r in u]
    out = {'ms_ctl': [round(st.median(ms_ctl)), sorted(ms_ctl)[int(len(ms_ctl) * .9)]], 'ms_tot': [round(st.median(ms_tot)), sorted(ms_tot)[int(len(ms_tot) * .9)]],
           'tin': round(st.median([k['tin'] or 0 for r in u for k in r['calls'] if k['call'] == 'control']))}
    for g in ('full', 'missing'):
        rs = [r for r in rows if group(r['run']) == g]
        if not rs:
            continue
        c = collections.Counter()
        for r in rs:
            fx = F[(r['run'], r['t_run'])]
            t = r.get('control') or ''
            ok = r.get('okC', r.get('ok19'))
            why = r.get('whyC') or r.get('why19') or []
            c['n'] += 1
            c['firstC'] += bool(ok)
            c['sent3+'] += any(w.startswith('length') for w in why)
            c['number'] += any(w.startswith('number') for w in why)
            c['state_lift'] += any(w.startswith(('state', 'v15:lift')) for w in why)
            c['bat_miss'] += bool(M.bat_level(fx)) and not M.LOWWORD.search(t)
            c['label'] += bool(LABEL.search(t))
            c['loc_mix'] += any('localization time' in w for w in extra21(t, fx))
            inp = set(sents(P.facts22(fx).replace(P.STAR, '')))
            ss = sents(t)
            c['sent_total'] += len(ss)
            c['sent_copied'] += sum(s in inp for s in ss)
            c['all_copied'] += bool(ss) and all(s in inp for s in ss)
            n, h = star_cover(fx, t)
            c['star_n'] += n
            c['star_hit'] += h
            c['words'] += len(t.split())
        c['words'] = round(c['words'] / c['n'], 1)
        out[g] = dict(sorted(c.items()))
    print(os.path.basename(name), json.dumps(out, ensure_ascii=False))
    return out


if __name__ == '__main__':
    for a in sys.argv[2:]:
        quick(sys.argv[1], a)
