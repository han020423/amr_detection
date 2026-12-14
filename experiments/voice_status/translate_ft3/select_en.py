"""ft3 학습 문장 고르기(12/14). en_pool.jsonl → data/batch_XX.jsonl(100문장씩, 사람이 한국어 정답을 씀) + data/heldout.jsonl.

- 평가용(12/09 0.27.0 테스트에서 나온 문장)은 학습에서 뺀다. 숫자만 다른 같은 모양 문장도 학습에서 뺀다.
- 숫자만 다른 문장은 한 모양으로 묶고, 새 낱말 묶음(두 낱말)이 많은 문장부터 고른다(골고루).
- 56개 예시(engine_v6/v22/examples22.json answer)는 모두 넣는다.
- 틀 문장(영어 틀 ↔ 한국어 틀)은 make_template_pairs.py가 따로 만든다(손 번역 아님).
"""
import json
import os
import random
import re

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
EX = os.path.join(REPO, 'ros_ws/src/amr_status_voice/amr_status_voice/engine_v6/v22/examples22.json')
QUOTA = {'public': 96, 'control': 640, 'unknown': 160, 'summary': 190}


def shape(s):
    return re.sub(r'\d+(\.\d+)?', 'N', s)


def bigrams(s):
    w = re.findall(r"[a-z]+|N", shape(s).lower())
    return set(zip(w, w[1:]))


def bad(s):
    # 둘 이상 종류를 붙인 묶음표 문장·자리표(#)·너무 긴 문장은 뺀다
    return '#' in s or len(s) > 300 or (re.search(r'please', s, re.I) and s.count('. ') >= 1 and not s.lower().startswith('the robot has stopped'))


def main():
    rows = [json.loads(l) for l in open(os.path.join(HERE, 'data', 'en_pool.jsonl'), encoding='utf-8')]
    held = [r for r in rows if r['held'] and '#' not in r['text']]
    held_shapes = {shape(r['text']) for r in held}
    pool = [r for r in rows if not r['held'] and not bad(r['text']) and shape(r['text']) not in held_shapes]
    picked, seen_shapes, seen_bg = [], set(), set()
    ex = json.load(open(EX, encoding='utf-8'))
    for e in ex:
        s = e['answer'].strip()
        if shape(s) in held_shapes or shape(s) in seen_shapes:
            continue
        picked.append(dict(text=s, kind='example', src='examples22#%d' % e['id']))
        seen_shapes.add(shape(s))
        seen_bg |= bigrams(s)
    rnd = random.Random(14)
    for kind, q in QUOTA.items():
        cand = {}
        for r in pool:
            if r['kind'] == kind and shape(r['text']) not in seen_shapes:
                cand.setdefault(shape(r['text']), r)  # 모양마다 가장 많이 나온 문장(en_pool은 많이 나온 순)
        cand = list(cand.values())
        rnd.shuffle(cand)
        n = 0
        while n < q and cand:
            best = max(cand, key=lambda r: (len(bigrams(r['text']) - seen_bg), r['n']))
            cand.remove(best)
            picked.append(dict(text=best['text'], kind='control' if kind == 'unknown' else kind, src=best['src']))
            seen_shapes.add(shape(best['text']))
            seen_bg |= bigrams(best['text'])
            n += 1
    for i, r in enumerate(picked):
        r['id'] = i + 1
    out = os.path.join(HERE, 'data')
    for b in range(0, len(picked), 100):
        with open(os.path.join(out, 'batch_%02d.jsonl' % (b // 100 + 1)), 'w', encoding='utf-8', newline='\n') as f:
            for r in picked[b:b + 100]:
                f.write(json.dumps(r, ensure_ascii=False) + '\n')
    hs = {}
    for r in held:
        hs.setdefault(shape(r['text']), r)
    with open(os.path.join(out, 'heldout.jsonl'), 'w', encoding='utf-8', newline='\n') as f:
        for i, r in enumerate(hs.values()):
            f.write(json.dumps(dict(id=i + 1, text=r['text'], kind=r['kind'], src=r['src']), ensure_ascii=False) + '\n')
    from collections import Counter
    print(len(picked), Counter(r['kind'] for r in picked), 'heldout shapes', len(hs), 'bigrams', len(seen_bg))


if __name__ == '__main__':
    main()
