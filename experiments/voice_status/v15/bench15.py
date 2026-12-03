"""v15 측정: v12 bench_fast에 v15 지시문·검사(check9 + 리프트·배터리 단계)를 끼워 돌린다.
    python bench15.py --method v15|v15_plain|v15_noex|v15_short --sample tune|test --name <이름> [--no-summary]
tune = TUNE8(A·C) + TUNE15(A, 리프트·배터리 부족·사람 0명). test는 v11~v14와 같다.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v12'))
import prompts15 as P  # noqa: E402
import bench_fast as BF  # noqa: E402
from scen15 import build_tune15  # noqa: E402

BF.P = P

_W = BF.W


class W15:
    """v9 검사 + v15 보강(리프트 위/아래·움직임, 배터리 단계 단어)."""

    def __getattr__(self, k):
        return getattr(_W, k)

    def check(self, text, f, facts, who, purpose, table):
        r = _W.check(text, f, facts, who, purpose, table)
        bad = P.extra15(text, f)
        if bad:
            r = dict(r, ok=False, why=list(r['why']) + ['v15:' + b for b in bad])
        return r


BF.W = W15()

_tune8 = BF.tune_samples
_build_tune8 = BF.R.run8.build_tune8
BF.R.run8.build_tune8 = lambda: list(_build_tune8()) + build_tune15()


def tune_samples():
    st, su = _tune8()
    for l in open(os.path.join(HERE, '..', 'results', 'v15_tune', 'runs.jsonl'), encoding='utf-8'):
        r = json.loads(l)
        st += [(r['id'] + ':' + r['stage'], x) for x in r['llm']]
        su += [(r['id'] + ':' + r['stage'], m) for m in r['summaries']]
    return st, su


BF.tune_samples = tune_samples

if __name__ == '__main__':
    BF.main()
