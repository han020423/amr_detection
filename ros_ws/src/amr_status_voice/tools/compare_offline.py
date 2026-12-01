"""노드 기록(replay_check --dump)과 오프라인 v6 결과(run6.py runs.jsonl)를 같은 운행·단계끼리 비교한다. ROS 필요 없음.
    python tools/compare_offline.py <노드 runs.jsonl> <오프라인 runs.jsonl> [--stages A,B] [--runs R1,R2]

비교: 사건, 관제 상태 문장, 주변 안내, 요약(사실 글·문장), LLM 요청 사실 글, 같은 사실 글의 LLM 원문.
'시각까지 같음' = (시각, 글)이 모두 같음. LLM을 실제 시간으로 돌린 경우엔 시각이 밀리므로 '글만 같음'도 본다.
"""
import argparse
import json
from collections import Counter


def load(p):
    out = {}
    for line in open(p, encoding='utf-8'):
        r = json.loads(line)
        out[(r.get('stage', '-'), r['id'])] = r
    return out


def parts(r):
    return {
        '사건': [(e['t'], e['kind'], e['detail']) for e in r['events']],
        '관제 상태 문장': [(s['t'], s['text'], s['mode']) for s in r['status']],
        '주변 안내': [(v['t'], v['kind'], v['text'], v['mode']) for v in r['voice']],
        '요약 사실 글': [(m['t'], tuple(m['facts'])) for m in r['summaries']],
        '요약 문장': [(m['t'], m.get('out')) for m in r['summaries']],
        'LLM 요청 사실 글': [(x.get('t_start'), x.get('facts')) for x in r['llm']],
    }


def cmp(a, b):
    ca, cb = Counter(a), Counter(b)
    ta, tb = Counter(x[1:] for x in a), Counter(x[1:] for x in b)
    return {'n': (len(a), len(b)), 'same_with_time': len(a) == len(b) and not (ca - cb) and not (cb - ca),
            'diff_with_time': (sum((ca - cb).values()), sum((cb - ca).values())),
            'diff_text_only': (sum((ta - tb).values()), sum((tb - ta).values())),
            'ex': [x for x in (ca - cb)][:2] + [x for x in (cb - ca)][:2]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('node')
    ap.add_argument('offline')
    ap.add_argument('--stages', default=None)
    ap.add_argument('--runs', default=None)
    a = ap.parse_args()
    N, O = load(a.node), load(a.offline)
    keys = sorted(k for k in N if k in O and (not a.stages or k[0] in a.stages.split(',')) and (not a.runs or k[1] in a.runs.split(',')))
    allsame = True
    for k in keys:
        pn, po = parts(N[k]), parts(O[k])
        print(f'## {k[1]} {k[0]}  (노드 받은 메시지 {N[k].get("recv")}, 넘김 {N[k].get("skipped")}, 타입 없음 {N[k].get("missing_types")})')
        for name in pn:
            c = cmp(pn[name], po[name])
            allsame &= c['same_with_time']
            print(f"  {name}: 노드 {c['n'][0]} / 오프라인 {c['n'][1]} | 시각까지 같음 {'예' if c['same_with_time'] else '아니오'}"
                  f" | 다른 줄(시각 포함) {c['diff_with_time']} | 다른 줄(글만) {c['diff_text_only']}")
            if not c['same_with_time']:
                for x in c['ex']:
                    print('     ', str(x)[:220])
        fo = {x.get('facts'): x.get('raw') for x in O[k]['llm']}
        same = [x for x in N[k]['llm'] if x.get('facts') in fo]
        if same:
            eq = sum(1 for x in same if x.get('raw') == fo[x['facts']])
            print(f'  같은 사실 글의 LLM 원문: {len(same)}건 중 같음 {eq}')
    print('전부 시각까지 같음' if allsame and keys else '차이 있음(위 참고)')


if __name__ == '__main__':
    main()
