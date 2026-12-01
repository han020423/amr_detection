"""v6 비교: 같은 운행(R1·R2)을 두 결과에서 비교(사실 글·문장).
python compare6.py <결과a>:<단계> <결과b>:<단계>   예) compare6.py v5_q4b:A v6_final:A   (v4는 단계 없음: v4_q4b:-)

LLM 처리 시간이 실행마다 0.1~0.5초 달라 사실 글을 만드는 시각이 밀린다(→ "4 s ago"가 "5 s ago"). 그래서 세 가지로 본다.
 1 시각 빼고 글 그대로: 줄 모음이 같은가
 2 숫자까지 빼고: 숫자만 다른 줄을 같다고 보면 남는 차이(= 규칙이 바뀐 줄)
 3 같은 사실 글 → 같은 LLM 원문인가(LLM이 같은 입력에 같은 답을 내는지; 다르면 지시문·모델이 바뀐 것)
"""
import json
import os
import re
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
NUM = re.compile(r'\d+(\.\d+)?')


def load(spec):
    name, st = spec.split(':')
    rs = [json.loads(l) for l in open(os.path.join(HERE, '..', 'results', name, 'runs.jsonl'), encoding='utf-8')]
    return {r['id']: r for r in rs if r.get('stage', '-') == st and r['id'] in ('R1', 'R2')}


def parts(r):
    return {
        '사실 글(LLM 요청, 줄)': [ln for x in r['llm'] for ln in x['facts'].split('\n')],
        'LLM 원문': [x.get('raw') or '' for x in r['llm']],
        '관제 실시간 문장': [s['text'] for s in r['status']],
        '주변 안내 문장': [v['kind'] + ' | ' + v['text'] for v in r['voice']],
        '요약 사실 글(줄)': [ln for m in r['summaries'] for ln in m['facts']],
        '요약 문장': [m.get('out') or '' for m in r['summaries']],
        '사건': [e['kind'] + ' | ' + e['detail'] for e in r['events']],
    }


def diff(a, b):
    ca, cb = Counter(a), Counter(b)
    return sum((ca - cb).values()), sum((cb - ca).values()), list((ca - cb)), list((cb - ca))


def main():
    A, B = load(sys.argv[1]), load(sys.argv[2])
    rows = []
    for k in parts(next(iter(A.values()))):
        la = [x for rid in sorted(A) for x in parts(A[rid])[k]]
        lb = [x for rid in sorted(B) for x in parts(B[rid])[k]]
        oa, ob, _, _ = diff(la, lb)
        ma, mb, ea, eb = diff([NUM.sub('#', x) for x in la], [NUM.sub('#', x) for x in lb])
        rows.append((k, len(la), len(lb), oa, ob, ma, mb, ea[:4], eb[:4]))
    print('| 비교 | a 줄 | b 줄 | 글 그대로 다른 줄(a에만/b에만) | 숫자 빼고 다른 줄(a에만/b에만) |')
    print('|---|---|---|---|---|')
    for k, na, nb, oa, ob, ma, mb, ea, eb in rows:
        print(f'| {k} | {na} | {nb} | {oa} / {ob} | {ma} / {mb} |')
    for k, na, nb, oa, ob, ma, mb, ea, eb in rows:
        if ma or mb:
            print('\n#', k)
            for x in ea:
                print('  a:', x[:200])
            for x in eb:
                print('  b:', x[:200])
    # 3 같은 사실 글 → 같은 원문?
    fa = {x['facts']: x.get('raw') for r in A.values() for x in r['llm']}
    same = diffr = 0
    ex = []
    for r in B.values():
        for x in r['llm']:
            if x['facts'] in fa:
                if fa[x['facts']] == x.get('raw'):
                    same += 1
                else:
                    diffr += 1
                    ex.append((fa[x['facts']], x.get('raw')))
    print(f'\n같은 사실 글 {same + diffr}건 중 LLM 원문 같음 {same}, 다름 {diffr}')
    for a, b in ex[:3]:
        print('  a:', a[:200], '\n  b:', b[:200])


if __name__ == '__main__':
    main()
