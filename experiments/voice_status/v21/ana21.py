"""v21 빠른 보기: 검사를 지금 코드로 다시 적용해 셈. python ana21.py <표본> <파일>... [--show]"""
import collections
import json
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench21 as B  # noqa: E402

RES = B.RES


def recheck(sample, name):
    status, _ = B.samples(sample)
    snaps = B.BF.snapshots('test', status)
    rows = [json.loads(l) for l in open(os.path.join(RES, name + '.jsonl'), encoding='utf-8')]
    for r in rows:
        if r['kind'] == 'status' and r.get('parsed'):
            f = snaps[r['run']][round(r['t_run'], 2)]
            ok15, okC, why = B.checks(r['control'], f, r['facts_aug'], r['purpose'])
            r.update(ok15=ok15, okC=okC, whyC=why)
    return rows


def quick(sample, name, show=False):
    rows = recheck(sample, name)
    s = [r for r in rows if r['kind'] == 'status']
    u = [r for r in s if not r['dup']]
    c = collections.Counter(w.split(' (')[0] for r in u for w in r.get('whyC', []))
    ms = [r['ms_total'] for r in u]
    out = {'n': len(s), 'okC': sum(bool(r.get('okC')) for r in s), 'new_n': sum(bool(r['new']) for r in s),
           'new_ok': sum(bool(r.get('okC')) for r in s if r['new']), 'ms': [round(st.median(ms)), sorted(ms)[int(len(ms) * .9)]], 'why': dict(c)}
    kinds = collections.Counter()
    for r in s:
        for k in r['new']:
            kinds[k + ':n'] += 1
            kinds[k + ':ok'] += bool(r.get('okC'))
    out['kinds'] = dict(sorted(kinds.items()))
    print(name, json.dumps(out, ensure_ascii=False))
    if show:
        for r in u:
            if r['new']:
                print(r['run'], r['t_run'], r['new'], 'OK' if r.get('okC') else 'X ' + str(r.get('whyC')), '|', r.get('control'))
        for r in rows:
            if r['kind'] == 'summary':
                print('SUM', r['run'], r['t_run'], r['new'], r['check_ok'], r['ms_total'], '|', r['summary'])
    return rows


if __name__ == '__main__':
    a = [x for x in sys.argv[2:] if not x.startswith('--')]
    for n in a:
        quick(sys.argv[1], n, '--show' in sys.argv)
