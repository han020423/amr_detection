"""v21 사실 글(LLM 없음, 지금 규칙 엔진 v8). 운행마다 vis 꼬리표를 같이 적는다.
  T21A·T21B × A → results/v21/tune.jsonl, F21A·F21B·F21C × A·E → results/v21/final.jsonl (E는 요약 배터리 고치기 확인용)
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v8'))
sys.path.insert(0, HERE)
import run8  # noqa: E402
from scen21 import build_tune21, build_final21  # noqa: E402


class Fake:
    name = 'fake'

    def chat(self, system, user, max_tokens, shots=None):
        return '{"public": "", "control": ""}', {'prompt': 0, 'gen': 0}


cfg = json.load(open(os.path.join(HERE, '..', 'v2', 'config.json'), encoding='utf-8'))
out = os.path.join(HERE, '..', 'results', 'v21')
os.makedirs(out, exist_ok=True)
for name, jobs in (('tune', [(s, 'A') for s in build_tune21()]), ('final', [(s, st) for s in build_final21() for st in 'AE'])):
    with open(os.path.join(out, f'{name}.jsonl'), 'w', encoding='utf-8') as fo:
        for sc, st in jobs:
            r = run8.run_one(sc, cfg, Fake(), st)
            r['vis'] = sc.vis
            fo.write(json.dumps(r, ensure_ascii=False, default=str) + '\n')
            stops = [e for e in r['events'] if e['kind'] == 'stop']
            print(name, sc.id, st, 'llm', len(r['llm']), 'sum', len(r['summaries']), 'stops', len(stops), 'vis', len(sc.vis), [e['detail'][:22] for e in stops], flush=True)
