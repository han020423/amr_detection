"""대표 예시 뽑기: python rep20.py <표본> <run> <t> ... → 상황(한국어)·판마다 문장·나갔는지·판정·근거"""
import json
import os
import sys
import judge20 as J
import score20 as S
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'v18'))
import appendix18 as AP  # noqa: E402

FILES = {'nn': [('1.7B v15b', 'nn_17b_b', 'b15'), ('1.7B DE+C', 'nn_17b_DE', 'C'), ('1.7B DSE+C', 'nn_17b_DSER', 'C'), ('1.7B DSE+C+R', 'nn_17b_DSER', 'R'), ('4B v15b', 'nn_4b_b', 'b15')],
         'nm': [('1.7B v15b', 'nm_17b_b', 'b15'), ('1.7B DE+C', 'nm_17b_DE', 'C'), ('1.7B DSE+C', 'nm_17b_DSER', 'C'), ('1.7B DSE+C+R', 'nm_17b_DSER', 'R'), ('4B v15b', 'nm_4b_b', 'b15')]}
R = J.rv()


def show(sample, run, t):
    F = {(k, x['t_start']): x['facts'] for k, x in J.B.samples(sample)[0]}
    fx = F[(run, t)]
    out = {'sample': sample, 'run': run, 't': t, 'ko': AP.ko_facts(fx), 'rows': []}
    for lab, name, mode in FILES[sample]:
        r = next(r for r in S.load(name) if r['kind'] == 'status' and r['run'] == run and r['t_run'] == t)
        first, ok, sent, src = S.sent_text(r, mode)
        if mode == 'R':
            if 'retry' not in r:
                continue
            t2 = r['retry']
            out['rows'].append((lab + '(재요청 답)', t2, bool(r.get('retry_ok')), R.get(J.jid(fx, t2), ['?', ''])))
            continue
        out['rows'].append((lab, first, ok, R.get(J.jid(fx, first), [J.judge(fx, first, R) or '?', ''])))
    return out


if __name__ == '__main__':
    a = sys.argv[1:]
    for i in range(0, len(a), 3):
        print(json.dumps(show(a[i], a[i + 1], float(a[i + 2])), ensure_ascii=False))
