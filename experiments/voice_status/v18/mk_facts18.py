"""v18 사실 글 만들기(LLM 없음, 지금 규칙 엔진 v8): 
  v5 운행 R1·R2(v4 운행과 같음) × 토픽 빠짐 단계 A~F → results/v18/v5cur.jsonl  (시험용 '처음 보는 상황')
  TUNE18 × A·C·E → results/v18/tune18.jsonl  (다듬기용)
v5 당시 사실 글은 v6 규칙 고침 전이라 지금 엔진·검사와 맞지 않아, 같은 운행·같은 단계를 지금 엔진으로 다시 만들었다.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v8'))
sys.path.insert(0, HERE)
import run8  # noqa: E402
from scen18 import build_tune18  # noqa: E402


class Fake:
    name = 'fake'

    def chat(self, system, user, max_tokens, shots=None):
        return '{"public": "", "control": ""}', {'prompt': 0, 'gen': 0}


cfg = json.load(open(os.path.join(HERE, '..', 'v2', 'config.json'), encoding='utf-8'))
out = os.path.join(HERE, '..', 'results', 'v18')
os.makedirs(out, exist_ok=True)
pool = {s.id: s for s in run8.build()}
for name, jobs in (('v5cur', [(pool[r], st) for r in ('R1', 'R2') for st in 'ABCDEF']), ('tune18', [(s, st) for s in build_tune18() for st in 'ACE'])):
    with open(os.path.join(out, f'{name}.jsonl'), 'w', encoding='utf-8') as fo:
        for sc, st in jobs:
            r = run8.run_one(sc, cfg, Fake(), st)
            fo.write(json.dumps(r, ensure_ascii=False) + '\n')
            print(name, sc.id, st, 'llm', len(r['llm']), 'sum', len(r['summaries']), flush=True)
