"""v18 측정: 처음 보는 상황(v5 단계 A~F를 지금 엔진으로 다시 만든 사실 글 + 시험 표본의 드문 경우)과 세 문장 판.
    python bench18.py --method v15b|v18c --sample v5cur|rare|tune18|tune|test --name <이름> [--no-summary]
같은 사실 글·안내 종류는 한 번만 보낸다(서버가 temperature 0이라 같은 입력이면 같은 글). 기록: results/v18/<이름>.jsonl
검사: v15 검사(v9 + 리프트·배터리) — v18c는 드문 경우에만 세 문장 통과(길이 이유 하나뿐일 때).
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v15'))
import prompts18 as P  # noqa: E402
import bench15 as B15  # noqa: E402
from scen18 import build_tune18  # noqa: E402

BF = B15.BF
SM = BF.SM
if not getattr(BF.R.run8, '_with_tune18', False):
    _b = BF.R.run8.build_tune8
    BF.R.run8.build_tune8 = lambda: list(_b()) + build_tune18()
    BF.R.run8._with_tune18 = True
RES = os.path.join(HERE, '..', 'results', 'v18')
RARE_TEST = re.compile(r'localization (lost|regained)|node|^Faults: (?!none)|motor', re.M)


def runs_samples(name):
    st, su = [], []
    for l in open(os.path.join(RES, f'{name}.jsonl'), encoding='utf-8'):
        r = json.loads(l)
        st += [(r['id'] + ':' + r['stage'], x) for x in r['llm']]
        su += [(r['id'] + ':' + r['stage'], m) for m in r['summaries']]
    return st, su


def samples(kind):
    if kind in ('v5cur', 'tune18'):
        return runs_samples(kind)
    if kind == 'rare':
        st, _ = BF.B.samples(140, 60, 99)
        return [(k, x) for k, x in st if RARE_TEST.search(x['facts'])], []
    if kind == 'tune':
        a, b = B15.tune_samples()
        c, d = runs_samples('tune18')
        return a + c, b + d
    return BF.B.samples(140, 60, 99)


def check(text, f, facts, who, purpose, method):
    r = BF.W.check(text, f, facts, who, purpose, [])
    if method == 'v18c' and who == 'control' and not r['ok'] and r['why'] == ['length'] and r.get('n_sent') == 3 and P.rare(facts):
        r = dict(r, ok=True, why=[], three_ok=True)
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--server', default='192.168.0.26:39511')
    ap.add_argument('--method', required=True)
    ap.add_argument('--sample', required=True)
    ap.add_argument('--name', required=True)
    ap.add_argument('--no-summary', action='store_true')
    a = ap.parse_args()
    status, sums = samples(a.sample)
    snaps = BF.snapshots('test', status)
    c = BF.B.Client(a.server)
    print('서버:', c.hello, '방법:', a.method, '표본:', a.sample, len(status), len(sums), flush=True)
    os.makedirs(RES, exist_ok=True)
    fo = open(os.path.join(RES, f'{a.name}.jsonl'), 'w', encoding='utf-8', newline='\n')
    cache = {}
    for key, x in status:
        purpose = x.get('purpose')
        ck = (x['facts'], purpose)
        if ck in cache:
            outs, calls = cache[ck]
            dup = True
        else:
            outs, calls = {}, []
            for name, sys_, user, shots, mt in P.build(a.method, x['facts'], purpose):
                r = c.ask(sys_, user, mt, shots)
                outs[name] = r.get('text')
                calls.append({'call': name, 'ms': r.get('ms'), 'tin': (r.get('info') or {}).get('prompt'), 'tout': (r.get('info') or {}).get('gen'), 'error': r.get('error')})
            cache[ck] = (outs, calls)
            dup = False
        pc = P.parse(a.method, outs)
        rec = {'kind': 'status', 'run': key, 't_run': x['t_start'], 'purpose': purpose, 'calls': calls, 'outs': outs, 'dup': dup,
               'ms_total': sum(k['ms'] or 0 for k in calls), 'parsed': pc is not None, 'control_tmpl': x.get('control_tmpl'), 'public_tmpl': x.get('public_tmpl')}
        if pc is not None:
            pub, ctl = pc[0].strip(), pc[1].strip()
            f = snaps[key][round(x['t_start'], 2)]
            cc = check(ctl, f, x['facts'], 'control', purpose, a.method)
            cp = check(pub, f, x['facts'], 'public', purpose, a.method) if purpose else None
            rec.update(public=pub, control=ctl, check_control_ok=cc['ok'], check_public_ok=(cp['ok'] if cp else None),
                       check_why=cc['why'] + (cp['why'] if cp else []), three_ok=bool(cc.get('three_ok')), n_sent=cc.get('n_sent'))
        fo.write(json.dumps(rec, ensure_ascii=False) + '\n')
        fo.flush()
    if not a.no_summary:
        for key, m in sums:
            facts = '\n'.join(m['facts'])
            r = c.ask(SM.SYS, '[Facts]\n' + facts, 120, [[SM.EX_U, SM.EX_A]])
            txt = None
            try:
                s, e = r['text'].find('{'), r['text'].rfind('}')
                txt = json.loads(r['text'][s:e + 1]).get('summary')
            except (ValueError, AttributeError, TypeError):
                pass
            fo.write(json.dumps({'kind': 'summary', 'run': key, 't_run': m['t'], 'ms_total': r.get('ms'), 'summary': txt, 'tmpl': m.get('tmpl_en'),
                                 'check_ok': SM.check(txt, facts, m['kind'], m['n_stops'])['ok'] if txt else False}, ensure_ascii=False) + '\n')
            fo.flush()
    fo.close()
    print(a.name, '끝', flush=True)


if __name__ == '__main__':
    main()
