"""v20 빠른 보기(자동 표시만, 직접 읽기 전). python ana20.py <표본> <파일>...  (파일은 results/v20 또는 results/v19 경로 이름)
표본: tune|nn|nm|ot|o5. 토픽 빠짐(단계 B~F) / 다 있음으로 나눠서:
 첫 답 C 검사 통과, 나간 LLM(첫 답·재요청), 세 문장 이상, 숫자 탈락, v19 보강 탈락(경유지·거리·사람 없음), 리프트·배터리 탈락,
 배터리 단계 빠뜨림, 경유지 뒤집힘, 뺀 줄을 말함(tracking·no place name·faults none·battery normal·sensors asleep),
 모르는 걸 아는 척(위치 모름인데 위치 말함, 리프트 모름인데 리프트 말함), "Cause unknown" 덧붙임, 평균 낱말, 시간.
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
import bench20 as B  # noqa: E402
M = S14.M
RES = os.path.join(HERE, '..', 'results')


def load(name):
    p = name if os.path.exists(name) else os.path.join(RES, 'v20', f'{name}.jsonl')
    return [json.loads(l) for l in open(p, encoding='utf-8')]


def group(run):
    return 'missing' if re.search(r':[B-F]$', run) else 'full'


def nsent(t):
    return len([x for x in re.split(r'(?<=[.!?])\s+', t.strip()) if x])


def okc(r):
    return r.get('okC', r.get('ok19'))


def flags(t, fx):
    c = collections.Counter()
    c['sent3+'] = nsent(t) >= 3
    c['bat_miss'] = bool(M.bat_level(fx)) and not M.LOWWORD.search(t)
    c['wp_flip'] = M.wp_flip(t, fx)
    c['say_tracking'] = bool(re.search(r'\btrack', t, re.I)) and 'Localization: TRACKING' in fx
    c['say_noplace'] = 'place name' in t
    c['say_nofault'] = bool(re.search(r'no (faults?|errors?)|faults? (are |is )?none', t, re.I))
    c['say_batnormal'] = bool(re.search(r'battery[^.]*normal|normal[^.]*battery', t, re.I))
    c['say_sensors'] = bool(re.search(r'sensor', t, re.I)) and 'Sensors: asleep' in fx
    c['pretend_loc'] = 'Localization: unknown' in fx and bool(re.search(r'locali|track', t, re.I)) and not re.search(r'unknown', t, re.I)
    c['pretend_lift'] = 'Lift: unknown' in fx and bool(re.search(r'\blift', t, re.I)) and not re.search(r'unknown', t, re.I)
    c['say_unknown'] = bool(re.search(r'\bunknown\b', t, re.I)) and 'Drive state: unknown' not in fx
    c['cause_unknown'] = 'Cause unknown' in t
    return c


def why_key(w):
    w = w.split(' (')[0]
    if w.startswith('v19:'):
        return w[4:]
    if w.startswith('v15:'):
        return 'v15:' + w[4:].split(' ')[0]
    return w.split(':')[0][:20]


def quick(sample, name):
    F = {(k, x['t_start']): x['facts'] for k, x in B.samples(sample)[0]}
    rows = [r for r in load(name) if r['kind'] == 'status']
    u = [r for r in rows if not r['dup']]
    ms = [r['ms_total'] for r in u]
    first_ms = [sum(k['ms'] or 0 for k in r['calls'] if k['call'] != 'retry') for r in u]
    out = {'n': len(rows), 'ms_med_90': [round(st.median(ms)), sorted(ms)[int(len(ms) * .9)]], 'first_ms_90': sorted(first_ms)[int(len(first_ms) * .9)]}
    for g in ('full', 'missing'):
        rs = [r for r in rows if group(r['run']) == g]
        if not rs:
            continue
        c = collections.Counter()
        for r in rs:
            fx = F[(r['run'], r['t_run'])]
            t = r.get('control') or ''
            c['n'] += 1
            c['firstC'] += bool(okc(r))
            c['first15'] += bool(r.get('ok15'))
            src = r.get('out_srcC') or ('llm' if okc(r) else ('retry' if r.get('retry_ok') else 'tmpl'))
            c['out_llm'] += src in ('llm', 'retry')
            c['retried'] += 'retry' in r
            for w in set(why_key(w) for w in (r.get('whyC') or r.get('why19') or [])):
                c['x:' + w] += 1
            for k, v in flags(t, fx).items():
                c[k] += int(v)
            c['words'] += len(t.split())
        c['words'] = round(c['words'] / c['n'], 1)
        out[g] = dict(sorted(c.items()))
    print(os.path.basename(name), json.dumps(out, ensure_ascii=False))
    return out


if __name__ == '__main__':
    for a in sys.argv[2:]:
        quick(sys.argv[1], a)
