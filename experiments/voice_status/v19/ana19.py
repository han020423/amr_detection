"""v19 빠른 보기. python ana19.py <이름>...
요청(사실 글이 같은 것은 한 번)마다: 첫 답이 v19 검사를 통과했나, 나간 문장 출처(LLM 첫 답/재요청/틀 문장), 재요청 비율·추가 시간,
자동 표시(v19 검사 이유별, 숫자, 리프트, 배터리 빠뜨림, 경유지 뒤집힘, [skip] 줄을 말함: 배터리·위치 모름 등, "Cause unknown"),
토픽 빠짐(단계 B~F) / 다 있음(A·TUNE8·TUNE15)으로 나눠서.
"""
import collections
import json
import os
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v14'))
import score14 as S14  # noqa: E402
M = S14.M
RES = os.path.join(HERE, '..', 'results', 'v19')


def load(name):
    return [json.loads(l) for l in open(os.path.join(RES, f'{name}.jsonl'), encoding='utf-8')]


def facts_all():
    import bench19 as B
    F = {}
    for s in ('tune', 'new', 'test'):
        for k, x in B.samples(s)[0]:
            F[(k, x['t_start'])] = x['facts']
    return F


_F = None


def group(run):
    return 'missing' if re.search(r':[B-F]$', run) else 'full'


def quick(name):
    global _F
    if _F is None:
        _F = facts_all()
    rows = [r for r in load(name) if r['kind'] == 'status']
    u = [r for r in rows if not r['dup']]
    ms = [r['ms_total'] for r in u]
    first_ms = [sum(k['ms'] or 0 for k in r['calls'] if k['call'] != 'retry') for r in u]
    out = {'n': len(rows), 'uniq': len(u), 'ms_med_90': [round(st.median(ms)), sorted(ms)[int(len(ms) * .9)]],
           'first_ms_med': round(st.median(first_ms))}
    for g in ('full', 'missing'):
        rs = [r for r in rows if group(r['run']) == g]
        if not rs:
            continue
        c = collections.Counter()
        for r in rs:
            fx = _F[(r['run'], r['t_run'])]
            t = r.get('control') or ''
            c['n'] += 1
            c['first_ok19'] += bool(r.get('ok19'))
            c['src_' + r['out_src']] += 1
            c['retried'] += 'retry' in r
            for w in r.get('why19', []):
                c['why:' + w.split(' (')[0].split(':')[0 if not w.startswith('v1') else 1][:24]] += 1
            c['wp_flip'] += M.wp_flip(t, fx)
            c['bat_miss'] += bool(M.bat_level(fx)) and not M.LOWWORD.search(t)
            c['say_unknown'] += bool(re.search(r'\bunknown\b', t, re.I)) and 'Drive state: unknown' not in fx
            c['cause_unknown'] += 'Cause unknown' in t
            c['sent3+'] += len(re.split(r'(?<=[.!?])\s+', t.strip())) >= 3
        out[g] = dict(c)
    retry_ms = [k['ms'] for r in u for k in r['calls'] if k['call'] == 'retry']
    if retry_ms:
        out['retry_ms_med'] = round(st.median(retry_ms))
        out['retry_ok'] = f"{sum(1 for r in u if r.get('retry_ok'))}/{len(retry_ms)}"
    print(name, json.dumps(out, ensure_ascii=False))
    return out


if __name__ == '__main__':
    for a in sys.argv[1:]:
        quick(a)
