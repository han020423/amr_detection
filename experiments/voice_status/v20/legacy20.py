"""기존 표본(ot 평소 200, o5 R5·R6)의 앞 판정을 (사실 글, 문장) id로 모은다 → results/v20/legacy_j.json.
ot: v15 판정표(v15b 1.7B·4B, review15 → v14·v13 → 자동) + review19(V19 키). o5: read19_judge(직접 읽은 140개, L17·L19·L19r·L4).
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v15'))
sys.path.insert(0, os.path.join(HERE, '..', 'v19'))
import judge20 as J  # noqa: E402
import score15 as S15  # noqa: E402
import score19 as S19  # noqa: E402
from read19_judge import J as J19  # noqa: E402

MAP = {'ok': 'o', 'auto_ok': 'o', 'unclear': 'u', 'wrong': 'w', 'wrong_rule': 'w', 'fabricated': 'f'}


def main():
    out = {}
    _, v8 = S15.S12.baseline()
    for name in ('v15b_17b_test', 'v15b_4b_test'):
        for (who, run, t), (text, j) in S15.table(name).items():
            if who == 'control' and j in MAP:
                out[J.jid(v8[(run, t)], text)] = MAP[j]
    for k, v in json.load(open(os.path.join(HERE, '..', 'v19', 'review19.json'), encoding='utf-8')).items():
        _, who, run, t, text = k.split(':', 4)
        if who == 'control' and v[0] in MAP:
            out[J.jid(v8[(run, float(t))], text)] = MAP[v[0]]
    pick, byf = S19.items()
    runs = {t: {(r['run'], r['t_run']): r for r in S19.load(os.path.join(S19.RES, f'{n}.jsonl')) if r['kind'] == 'status'} for t, n in S19.RUNS.items()}
    for i, fk in enumerate(pick):
        T = S19.texts(byf[fk][0], runs)
        for ci, tag in enumerate(('L17', 'L19', 'L19r', 'L4')):
            if tag in T and T[tag][0] and J19[i][ci] != '-':
                out[J.jid(fk[0], T[tag][0])] = J19[i][ci]
    json.dump(out, open(os.path.join(J.B.RES, 'legacy_j.json'), 'w', encoding='utf-8'))
    print('앞 판정', len(out))


if __name__ == '__main__':
    main()
