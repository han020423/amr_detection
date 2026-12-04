"""v21 측정. python bench21.py --sample tune|final --name <이름> [--no-summary] [--only-new]
관제: L판(prompts21, 1.7B 또는 4B — 서버에 띄운 모델). 검사 = v15 검사 + v19 보강(C) + v21 보강(물체·위치 시각), 숫자 검사는 보강 사실 글 기준.
요약: SYS21(요약 지시문 + 배터리 줄 없으면 배터리 말하지 않기 + 카메라·반복 정지 줄 말하기), 보강 요약 사실 글.
같은 (보강 사실 글, 안내 종류)는 한 번만 보낸다. final은 A 단계 관제 + A·E 단계 요약.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v20'))
import prompts21 as P  # noqa: E402
import aug21 as A  # noqa: E402
import bench20 as B20  # noqa: E402
from scen21 import build_tune21, build_final21  # noqa: E402

BF = B20.BF
SM = BF.SM
if not getattr(BF.R.run8, '_with_v21', False):
    _b = BF.R.run8.build_tune8
    BF.R.run8.build_tune8 = lambda: list(_b()) + build_tune21() + build_final21()
    BF.R.run8._with_v21 = True
RES = A.RES

SUM_RULES = ('5. If there is no Battery line, do not mention the battery at all.\n'
             '6. If there is a "Main blocking cause seen by camera" line, say it as what the camera showed, without making it more certain. '
             'If there is a "Repeated stops at one spot" line, say how many times it stopped at the same spot.\n'
             '7. Output one JSON line only: {"summary": "..."}')
SYS21 = SM.SYS.replace('5. Output one JSON line only: {"summary": "..."}', SUM_RULES)
assert SYS21 != SM.SYS


def checks(text, f, facts_aug, purpose):
    r = BF.W.check(text, f, facts_aug, 'control', purpose, [])
    why = list(r['why']) + P.P20.extra19(text, facts_aug) + P.extra21(text, facts_aug)
    return r['ok'], (not why), why


def samples(kind):
    st, su = A.build(kind)
    if kind == 'final':
        st = [(k, x) for k, x in st if k.endswith(':A')]
    return st, su


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--server', default='192.168.0.26:39511')
    ap.add_argument('--sample', required=True)
    ap.add_argument('--name', required=True)
    ap.add_argument('--no-summary', action='store_true')
    a = ap.parse_args()
    status, sums = samples(a.sample)
    snaps = BF.snapshots('test', status)
    c = BF.B.Client(a.server)
    print('서버:', c.hello, '표본:', a.sample, len(status), len(sums), flush=True)
    fo = open(os.path.join(RES, f'{a.name}.jsonl'), 'w', encoding='utf-8', newline='\n')
    cache = {}
    for key, x in status:
        purpose = x.get('purpose')
        fa = x['facts_aug']
        ck = (fa, purpose)
        f = snaps[key][round(x['t_start'], 2)]
        dup = ck in cache
        if not dup:
            outs, calls = {}, []
            built = P.build(fa, purpose)
            for name, sys_, user, shots, mt in built:
                r = c.ask(sys_, user, mt, shots)
                outs[name] = r.get('text')
                calls.append({'call': name, 'ms': r.get('ms'), 'tin': (r.get('info') or {}).get('prompt'), 'tout': (r.get('info') or {}).get('gen'), 'error': r.get('error')})
            rec = {'outs': outs, 'calls': calls, 'user_control': [b[2] for b in built if b[0] == 'control'][0]}
            pc = P.P15.parse('v15b', outs)
            rec['parsed'] = pc is not None
            if pc is not None:
                pub, ctl = pc[0].strip(), pc[1].strip()
                ok15, okC, whyC = checks(ctl, f, fa, purpose)
                rec.update(public=pub, control=ctl, ok15=ok15, okC=okC, whyC=whyC,
                           check_public_ok=BF.W.check(pub, f, x['facts'], 'public', purpose, [])['ok'] if purpose else None)
            cache[ck] = rec
        rec = dict(cache[ck])
        out, src = (rec['control'], 'llm') if rec.get('parsed') and rec.get('okC') else (x.get('control_tmpl'), 'tmpl')
        rec.update(kind='status', run=key, t_run=x['t_start'], purpose=purpose, dup=dup, out=out, out_src=src, new=x['new'], facts_aug=fa,
                   ms_total=sum(k['ms'] or 0 for k in rec['calls']), control_tmpl=x.get('control_tmpl'))
        fo.write(json.dumps(rec, ensure_ascii=False) + '\n')
        fo.flush()
    if not a.no_summary:
        for key, m in sums:
            facts = '\n'.join(m['facts_aug'])
            r = c.ask(SYS21, '[Facts]\n' + facts, 140, [[SM.EX_U, SM.EX_A]])
            txt = None
            try:
                s, e = r['text'].find('{'), r['text'].rfind('}')
                txt = json.loads(r['text'][s:e + 1]).get('summary')
            except (ValueError, AttributeError, TypeError):
                pass
            fo.write(json.dumps({'kind': 'summary', 'run': key, 't_run': m['t'], 'ms_total': r.get('ms'), 'summary': txt, 'tmpl': m.get('tmpl_en'),
                                 'facts_aug': m['facts_aug'], 'new': m['new'],
                                 'check_ok': SM.check(txt, facts, m['kind'], m['n_stops'])['ok'] if txt else False}, ensure_ascii=False) + '\n')
            fo.flush()
    fo.close()
    print(a.name, '끝', flush=True)


if __name__ == '__main__':
    main()
