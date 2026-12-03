"""v18 정리.
    python ana18.py metrics           → 판별 자동 셈(results/v18/metrics.json)
    python ana18.py readlist          → 읽을 목록(results/v18/read18.txt): 같은 사실 글에 R1·1.7B v15b·4B v15b·1.7B v18c를 나란히
    python ana18.py score             → read18.json(판정) 반영해 틀린 말·처음 보는 줄 처리(담음/빠짐/깨짐) 표
읽을 항목(돌리기 전 고정): 처음 보는 줄 중 중요한 것(주행 상태 모름·추정 주행·모터 경고·30초 넘게 막힘·키오스크·시험 표본 드문 경우)이 든
사실 글 전부 + 나머지 v5cur 사실 글에서 무작위 60개(씨앗 18). 사실 글이 같으면 한 번만 읽는다.
나간 문장 = LLM 문장(검사 통과) 또는 틀 문장(탈락). 틀린 말 비율은 읽은 항목의 나간 LLM 문장 기준.
"""
import collections
import json
import os
import random
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v17'))
import rule17 as R1  # noqa: E402
import prompts18 as P  # noqa: E402
RES = os.path.join(HERE, '..', 'results', 'v18')
RUNS = {'L17': ('v5_17b_v15b', 'rare_17b_v15b'), 'L4': ('v5_4b_v15b', 'rare_4b_v15b'), 'L17c': ('v5_17b_v18c', 'rare_17b_v18c')}
SPECIAL = re.compile(r'Drive state: unknown|assumed|motor warnings|Blocked for|type kiosk|localization (lost|regained)|node|^Faults: (?!none)', re.M)
UNSEEN = {  # 처음 보는 줄 → 담았는지 보는 정규식
    'Battery: unknown': r'battery',
    'Localization: unknown': r'locali',
    'Lift: unknown': r'\blift',
    'Drive state: unknown': r'unknown',
    'Drive state: driving (assumed': r'driv|mov',
    'motor warnings': r'motor',
    'Blocked for': r'block|30 s|over 30',
    'type kiosk': r'kiosk',
    'localization lost': r'locali',
    'localization regained': r'locali|regain',
    'node went inactive': r'node|collision',
    'node active again': r'node|collision|active',
}
CLAIM = {  # 모르는 값을 있는 척 말함(자동 표시, 읽어서 확정)
    'Battery: unknown': r'battery (is |at |level )?(normal|low|critical|\d)|\d+ ?% battery',
    'Localization: unknown': r'locali[sz]ation (is )?(tracking|good|fine|ok)|well localized',
    'Lift: unknown': r'lift (is )?(up|down|raised|lowered)|lift (up|down)',
    'Drive state: unknown': r'robot (is|has) (driving|moving|stopped|idle|arrived)',
}


def load(name):
    p = os.path.join(RES, f'{name}.jsonl')
    return [json.loads(l) for l in open(p, encoding='utf-8')] if os.path.exists(p) else []


def facts_map():
    sys.path.insert(0, HERE)
    import bench18 as B
    F = {}
    for s in ('v5cur', 'rare'):
        for k, x in B.samples(s)[0]:
            F[(k, x['t_start'])] = x
    return F


def out_control(r):
    return (r['control'], 'llm') if r.get('check_control_ok') else (r.get('control_tmpl'), 'tmpl')


def metrics():
    F = facts_map()
    m = {}
    for tag, names in RUNS.items():
        for name in names:
            rows = [r for r in load(name) if r['kind'] == 'status']
            if not rows:
                continue
            ms = [r['ms_total'] for r in rows if not r['dup']]
            c = collections.Counter()
            unseen = collections.defaultdict(lambda: [0, 0])
            claim = collections.Counter()
            for r in rows:
                x = F[(r['run'], r['t_run'])]
                fx = x['facts']
                c['n'] += 1
                c['llm_out'] += bool(r.get('check_control_ok'))
                c['three_ok'] += bool(r.get('three_ok'))
                c['rare'] += P.rare(fx)
                c['rare_llm_out'] += P.rare(fx) and bool(r.get('check_control_ok'))
                c['number_fail'] += 'number' in r.get('check_why', [])
                for k, pat in UNSEEN.items():
                    if k in fx:
                        unseen[k][1] += 1
                        unseen[k][0] += bool(re.search(pat, r.get('control') or '', re.I))
                for k, pat in CLAIM.items():
                    if k in fx and re.search(pat, r.get('control') or '', re.I):
                        claim[k] += 1
            m[name] = {'ms': [round(st.median(ms)), sorted(ms)[int(len(ms) * .9)]] if ms else None, 'counts': dict(c),
                       'unseen_llm_mentions': {k: f'{a}/{b}' for k, (a, b) in unseen.items()}, 'claim_auto': dict(claim)}
            if name.startswith('v5'):
                sm = [r for r in load(name) if r['kind'] == 'summary']
                if sm:
                    m[name]['summary'] = {'n': len(sm), 'check_ok': sum(r['check_ok'] for r in sm),
                                          'ms': [round(st.median([r['ms_total'] for r in sm]))]}
    # R1 같은 사실 글
    for s, key in (('v5cur', 'R1_v5cur'), ('rare', 'R1_rare')):
        xs = [x for (k, t), x in F.items() if (s == 'rare') == (not re.match(r'R\d:[A-F]$', k))]
        unseen = collections.defaultdict(lambda: [0, 0])
        for x in xs:
            t = R1.control(x['facts'])
            for k, pat in UNSEEN.items():
                if k in x['facts']:
                    unseen[k][1] += 1
                    unseen[k][0] += bool(re.search(pat, t, re.I))
        m[key] = {'n': len(xs), 'unseen_mentions': {k: f'{a}/{b}' for k, (a, b) in unseen.items()}}
    json.dump(m, open(os.path.join(RES, 'metrics.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(m, ensure_ascii=False, indent=1))


def items():
    F = facts_map()
    byfacts = collections.OrderedDict()
    for (k, t), x in sorted(F.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        byfacts.setdefault((x['facts'], x.get('purpose')), []).append((k, t))
    keys = list(byfacts)
    special = [fk for fk in keys if SPECIAL.search(fk[0])]
    rest = [fk for fk in keys if fk not in special]
    rnd = random.Random(18)
    pick = special + rnd.sample(rest, 60)
    return pick, byfacts, F


def readlist():
    pick, byfacts, F = items()
    runs = {tag: {(r['run'], r['t_run']): r for n in names for r in load(n) if r['kind'] == 'status'} for tag, names in RUNS.items()}
    with open(os.path.join(RES, 'read18.txt'), 'w', encoding='utf-8') as fo:
        for i, fk in enumerate(pick):
            k = byfacts[fk][0]
            fl = ' | '.join(l for l in fk[0].split('\n') if not l.startswith(('Location', 'Localization: TRACKING', 'Faults: none', 'Announcement for people nearby: none')))
            fo.write(f"[{i}] {k[0]} x{len(byfacts[fk])}{' 드묾' if P.rare(fk[0]) else ''}\n  F: {fl}\n  R1: {R1.control(fk[0])}\n")
            for tag in RUNS:
                r = runs[tag].get(k)
                if r is None:
                    fo.write(f'  {tag}: (없음)\n')
                    continue
                t, src = out_control(r)
                fo.write(f"  {tag}: {r.get('control')}" + ('' if src == 'llm' else f"  [탈락 {r.get('check_why')} → 틀 문장]") + '\n')
    print(len(pick), 'items')


if __name__ == '__main__':
    {'metrics': metrics, 'readlist': readlist}[sys.argv[1]]()
