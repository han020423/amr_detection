"""v20 사실 글(LLM 없음, 지금 규칙 엔진 v8):
  R7·R8·R9·R12 × A → results/v20/new_normal.jsonl   (최종 평소 운행 표본, 이번에 처음 만듦)
  R10·R11 × A~F → results/v20/new_missing.jsonl (최종 토픽 빠짐 표본, 이번에 처음 만듦)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v8'))
sys.path.insert(0, HERE)
import run8  # noqa: E402
from scen20 import build_normal20, build_missing20  # noqa: E402


class Fake:
    name = 'fake'

    def chat(self, system, user, max_tokens, shots=None):
        return '{"public": "", "control": ""}', {'prompt': 0, 'gen': 0}


cfg = json.load(open(os.path.join(HERE, '..', 'v2', 'config.json'), encoding='utf-8'))
out = os.path.join(HERE, '..', 'results', 'v20')
os.makedirs(out, exist_ok=True)
for name, jobs in (('new_normal', [(s, 'A') for s in build_normal20()]), ('new_missing', [(s, st) for s in build_missing20() for st in 'ABCDEF'])):
    with open(os.path.join(out, f'{name}.jsonl'), 'w', encoding='utf-8') as fo:
        for sc, st in jobs:
            r = run8.run_one(sc, cfg, Fake(), st)
            fo.write(json.dumps(r, ensure_ascii=False) + '\n')
            print(name, sc.id, st, 'llm', len(r['llm']), 'pub', sum(1 for x in r['llm'] if x.get('purpose')), 'sum', len(r['summaries']), flush=True)
