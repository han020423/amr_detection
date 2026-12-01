"""v6 비교: 같은 운행을 두 결과에서 줄 단위로 비교(사실 글·문장).
python compare6.py <결과a>:<단계> <결과b>:<단계>   예) compare6.py v5_q4b:A v6_q4b:A
비교 대상: LLM 요청의 사실 글(줄), LLM 원문, 관제 실시간 문장, 주변 안내 문장, 요약 사실 글·문장, 사건.
"""
import json
import os
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))


def load(spec):
    name, st = spec.split(':')
    rs = [json.loads(l) for l in open(os.path.join(HERE, '..', 'results', name, 'runs.jsonl'), encoding='utf-8')]
    return {r['id']: r for r in rs if r['stage'] == st}


def parts(r):
    return {
        '사실 글(LLM 요청, 줄)': [(round(x['t_start'], 1), ln) for x in r['llm'] for ln in x['facts'].split('\n')],
        'LLM 원문': [(round(x['t_start'], 1), x.get('raw')) for x in r['llm']],
        '관제 실시간 문장': [(s['t'], s['text']) for s in r['status']],
        '주변 안내 문장': [(v['t'], v['kind'], v['text']) for v in r['voice']],
        '요약 사실 글(줄)': [(m['t'], ln) for m in r['summaries'] for ln in m['facts']],
        '요약 문장': [(m['t'], m.get('out')) for m in r['summaries']],
        '사건': [(e['t'], e['kind'], e['detail']) for e in r['events']],
    }


def main():
    a, b = load(sys.argv[1]), load(sys.argv[2])
    out = {}
    for rid in sorted(a):
        if rid not in b:
            continue
        pa, pb = parts(a[rid]), parts(b[rid])
        for k in pa:
            ca, cb = Counter(pa[k]), Counter(pb[k])
            oa, ob = ca - cb, cb - ca
            o = out.setdefault(k, {'a': 0, 'b': 0, 'only_a': 0, 'only_b': 0, 'ex': []})
            o['a'] += len(pa[k])
            o['b'] += len(pb[k])
            o['only_a'] += sum(oa.values())
            o['only_b'] += sum(ob.values())
            o['ex'] += [(rid, 'a', x) for x in list(oa)[:3]] + [(rid, 'b', x) for x in list(ob)[:3]]
    for k, o in out.items():
        print(f"{k}: {o['a']} vs {o['b']} 줄, a에만 {o['only_a']}, b에만 {o['only_b']}")
        for e in o['ex'][:6]:
            print('   ', e)
    return out


if __name__ == '__main__':
    main()
