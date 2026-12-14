"""ft3 2차 데이터(12/14): 1차 평가에서 틀린 모양(사람 거리 'X m away'·'nearby, X m away'·'arrived … with a person'·긴 신호 목록)을
실험 기록에서 더 고른다. 평가용(12/09)과 같은 모양·1차 학습 문장은 뺀다.
- data/batch_13.jsonl: 학습용 60문장(정답은 ko_13.json에 직접 씀)
- data/fresh_test.jsonl: 같은 종류 새 문장 40개(학습에 안 씀, 고친 효과를 따로 확인 — 평가용을 보고 고른 것이 아님을 보이기 위해)
"""
import json
import random
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
D = HERE / 'data'
shape = lambda s: re.sub(r'\d+(\.\d+)?', 'N', s)  # noqa: E731
PAT = [r'person [\d.]+ m away', r'nearby, [\d.]+ m away', r'nearest [\d.]+ m away', r'arrived[^.]*with (a person|\d+ people)',
       r'less than 1 m', r'signal lost, .*signal lost, .*signal lost']

pool = [json.loads(l) for l in open(D / 'en_pool.jsonl', encoding='utf-8')]
held = {shape(json.loads(l)['text']) for l in open(D / 'heldout.jsonl', encoding='utf-8')}
used = {shape(json.loads(l)['text']) for b in D.glob('batch_*.jsonl') for l in open(b, encoding='utf-8')}
cand, seen = [], set()
for r in pool:
    s = r['text']
    sh = shape(s)
    if r['held'] or sh in held or sh in used or sh in seen or '#' in s or len(s) > 280 or 'please' in s.lower():
        continue
    if any(re.search(p, s) for p in PAT):
        seen.add(sh)
        cand.append(s)
rnd = random.Random(1215)
rnd.shuffle(cand)
print('후보', len(cand))
train, test = cand[:60], cand[60:100]
with open(D / 'batch_13.jsonl', 'w', encoding='utf-8', newline='\n') as f:
    for i, s in enumerate(train):
        f.write(json.dumps(dict(id=1133 + i, text=s, kind='control', src='extra_1214'), ensure_ascii=False) + '\n')
with open(D / 'fresh_test.jsonl', 'w', encoding='utf-8', newline='\n') as f:
    for i, s in enumerate(test):
        f.write(json.dumps(dict(id=i + 1, text=s, kind='control'), ensure_ascii=False) + '\n')
for i, s in enumerate(train):
    print(1133 + i, s)
