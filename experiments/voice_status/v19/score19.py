"""v19 채점.
  python score19.py test     → (b) 평소 시험 표본: v19(첫 답, v19 검사)·v19r(재요청 포함)을 v15b 1.7B 판정과 비교. 같은 요청에서 v15b와 글이 같으면 그 판정,
                               다르면 review19.json(V19:control:{run}:{t}:{text}) → 단순 문장 자동 맞음 → 읽을 목록(need19_test.json).
  python score19.py readlist → (a) 새 표본 읽을 목록(read19.txt): 처음 보는 중요한 줄이 든 사실 글 전부 + 나머지 무작위 60(씨앗 19), 사실 글 같으면 한 번.
  python score19.py new      → (a) read19_judge.py 판정으로 판별 표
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
sys.path.insert(0, os.path.join(HERE, '..', 'v15'))
RES = os.path.join(HERE, '..', 'results', 'v19')
BAD = ('wrong', 'wrong_rule', 'fabricated')
SPECIAL = re.compile(r'Drive state: unknown|assumed|motor warnings|Blocked for|type kiosk|localization (lost|regained)|node|^Faults: (?!none)|^Route: none', re.M)
SPECIAL_STRICT = re.compile(r'Drive state: unknown|assumed|motor warnings|Blocked for|type kiosk|localization (lost|regained)|node|^Faults: (?!none)', re.M)


def load(p):
    return [json.loads(l) for l in open(p, encoding='utf-8')]


def rv19():
    p = os.path.join(HERE, 'review19.json')
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}


def test():
    import score15 as S15
    t15 = S15.table('v15b_17b_test')
    _, v8 = S15.S12.baseline()
    rv = rv19()
    rows = [r for r in load(os.path.join(RES, 'test_17b_v19r.jsonl')) if r['kind'] == 'status']
    need, out = [], {}
    for tag in ('v19', 'v19r'):
        c = collections.Counter()
        for r in rows:
            facts = v8[(r['run'], r['t_run'])]
            if tag == 'v19':
                text, shown = r.get('control'), bool(r.get('ok19'))
            else:
                text, shown = (r['out'], True) if r['out_src'] in ('llm', 'retry') else (r.get('control'), False)
            key = ('control', r['run'], r['t_run'])
            if key in t15 and t15[key][0] == text:
                j = t15[key][1]
                c['same_as_v15b'] += 1
            else:
                k = f"V19:control:{r['run']}:{r['t_run']}:{text}"
                j = (rv.get(k) or [None])[0]
                if j is None:
                    j = S15.auto(text, facts)
                if j is None:
                    need.append({'key': k, 'text': text, 'facts': facts, 'v15b': (t15.get(key) or ('', ''))[0]})
            c['n'] += 1
            c['shown'] += shown
            c['wrong_llm'] += j in BAD
            c['wrong_shown'] += shown and j in BAD
            c['fab_shown'] += shown and j == 'fabricated'
            c['unclear_shown'] += shown and j == 'unclear'
            c['pending'] += j is None
        ms = [r['ms_total'] for r in rows]
        c['ms'] = [round(st.median(ms)), sorted(ms)[int(len(ms) * .9)]] if tag == 'v19r' else [round(st.median([sum(k['ms'] or 0 for k in r['calls'] if k['call'] != 'retry') for r in rows]))]
        c['retried'] = sum('retry' in r for r in rows)
        c['words'] = round(sum(len((r.get('control') if tag == 'v19' else (r['out'] or '')).split()) for r in rows) / len(rows), 1)
        out[tag] = dict(c)
    seen, uniq = set(), []
    for n in need:
        if n['key'] not in seen:
            seen.add(n['key'])
            uniq.append(n)
    json.dump(uniq, open(os.path.join(RES, 'need19_test.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False), '읽을 것', len(uniq))
    return out


RUNS = {'L17': 'new_17b_v15b', 'L19': 'new_17b_v19r', 'L4': 'new_4b_v15b'}


def items():
    import bench19 as B
    st_, _ = B.samples('new')
    byf = collections.OrderedDict()
    for k, x in st_:
        byf.setdefault((x['facts'], x.get('purpose')), []).append((k, x['t_start']))
    keys = list(byf)
    special = [fk for fk in keys if SPECIAL_STRICT.search(fk[0])]
    rest = [fk for fk in keys if fk not in special]
    pick = special + random.Random(19).sample(rest, 60)
    return pick, byf


def texts(i_key, runs):
    """판별 문장과 나갔는지: L17(v15b, v15 검사), L19(첫 답, v19 검사), L19r(재요청 답, 있을 때), L4(v15b, v15 검사)"""
    r17, r19, r4 = runs['L17'].get(i_key), runs['L19'].get(i_key), runs['L4'].get(i_key)
    out = {'L17': (r17.get('control'), r17['out_src'] == 'llm'), 'L19': (r19.get('control'), bool(r19.get('ok19'))),
           'L4': (r4.get('control'), r4['out_src'] == 'llm') if r4 else (None, False)}
    if 'retry' in r19:
        out['L19r'] = (r19['retry'], bool(r19.get('retry_ok')))
    return out


def readlist():
    pick, byf = items()
    runs = {t: {(r['run'], r['t_run']): r for r in load(os.path.join(RES, f'{n}.jsonl')) if r['kind'] == 'status'} for t, n in RUNS.items()}
    with open(os.path.join(RES, 'read19.txt'), 'w', encoding='utf-8') as fo:
        for i, fk in enumerate(pick):
            k = byf[fk][0]
            fl = ' | '.join(l for l in fk[0].split('\n') if not l.startswith(('Location', 'Localization: TRACKING', 'Faults: none', 'Announcement for people nearby: none')))
            fo.write(f"[{i}] {k[0]} x{len(byf[fk])}\n  F: {fl}\n")
            for tag, (t, shown) in texts(k, runs).items():
                fo.write(f"  {tag}: {t}{'' if shown else '  [막힘]'}\n")
    print(len(pick), 'items')


if __name__ == '__main__':
    {'test': test, 'readlist': readlist}[sys.argv[1]]()
