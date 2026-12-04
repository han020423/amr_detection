"""v19 사실 글(LLM 없음, 지금 규칙 엔진 v8):
  R5·R6 × A~F → results/v19/new_unseen.jsonl  (최종 시험 (a), 이번에 처음 만듦)
  TUNE18 × B·D·F → results/v19/tune18_bdf.jsonl  (다듬기용 토픽 빠짐 추가; A·C·E는 results/v18/tune18.jsonl)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v8'))
sys.path.insert(0, os.path.join(HERE, '..', 'v18'))
sys.path.insert(0, HERE)
import run8  # noqa: E402
from scen18 import build_tune18  # noqa: E402
from scen19 import build_v19  # noqa: E402


class Fake:
    name = 'fake'

    def chat(self, system, user, max_tokens, shots=None):
        return '{"public": "", "control": ""}', {'prompt': 0, 'gen': 0}


cfg = json.load(open(os.path.join(HERE, '..', 'v2', 'config.json'), encoding='utf-8'))
out = os.path.join(HERE, '..', 'results', 'v19')
os.makedirs(out, exist_ok=True)
for name, jobs in (('new_unseen', [(s, st) for s in build_v19() for st in 'ABCDEF']), ('tune18_bdf', [(s, st) for s in build_tune18() for st in 'BDF'])):
    with open(os.path.join(out, f'{name}.jsonl'), 'w', encoding='utf-8') as fo:
        for sc, st in jobs:
            r = run8.run_one(sc, cfg, Fake(), st)
            fo.write(json.dumps(r, ensure_ascii=False) + '\n')
            print(name, sc.id, st, 'llm', len(r['llm']), 'sum', len(r['summaries']), flush=True)
