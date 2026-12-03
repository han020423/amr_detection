"""TUNE15 운행을 v8 엔진(규칙 부분)으로 돌려 LLM 요청 사실 글을 모은다. LLM은 안 씀(가짜: 문장 대신 빈 답).
    python mk_tune15.py  → results/v15_tune/runs.jsonl
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v8'))
import run8  # noqa: E402
from scen15 import build_tune15  # noqa: E402


class Fake:
    name = 'fake'

    def chat(self, system, user, max_tokens, shots=None):
        return '{"public": "", "control": ""}', {'prompt': 0, 'gen': 0}


cfg = json.load(open(os.path.join(HERE, '..', 'v2', 'config.json'), encoding='utf-8'))
out = os.path.join(HERE, '..', 'results', 'v15_tune')
os.makedirs(out, exist_ok=True)
with open(os.path.join(out, 'runs.jsonl'), 'w', encoding='utf-8') as fo:
    for sc in build_tune15():
        r = run8.run_one(sc, cfg, Fake(), 'A')
        fo.write(json.dumps(r, ensure_ascii=False) + '\n')
        print(sc.id, 'llm', len(r['llm']), 'summaries', len(r['summaries']), r['counts'])
