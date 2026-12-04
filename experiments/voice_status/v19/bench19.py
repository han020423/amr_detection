"""v19 측정. python bench19.py --method v15b|v19m|v19e|v19|v19r --sample tune|new|test --name <이름> [--no-summary]
tune = TUNE8·TUNE15(v15) + TUNE18 A~F(v18·v19). new = 이번에 만든 R5·R6 A~F(최종 시험 (a)). test = 평소 시험 표본(관제 200·주변 60·요약 17).
기록: 요청마다 첫 답(LLM), v15 검사·v19 검사 결과, (v19r) 재요청 답과 검사, 나간 문장(첫 답/재요청/틀 문장), 젯슨 안 시간.
같은 (사실 글, 안내 종류)는 한 번만 보낸다(temperature 0이라 같은 입력이면 같은 글).
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v15'))
sys.path.insert(0, os.path.join(HERE, '..', 'v18'))
import prompts19 as P  # noqa: E402
import bench15 as B15  # noqa: E402
from scen18 import build_tune18  # noqa: E402
from scen19 import build_v19  # noqa: E402

BF = B15.BF
SM = BF.SM
if not getattr(BF.R.run8, '_with_v19', False):
    _b = BF.R.run8.build_tune8
    BF.R.run8.build_tune8 = lambda: list(_b()) + build_tune18() + build_v19()
    BF.R.run8._with_v19 = True
RES = os.path.join(HERE, '..', 'results', 'v19')


def runs_file(path):
    st, su = [], []
    for l in open(path, encoding='utf-8'):
        r = json.loads(l)
        st += [(r['id'] + ':' + r['stage'], x) for x in r['llm']]
        su += [(r['id'] + ':' + r['stage'], m) for m in r['summaries']]
    return st, su


def samples(kind):
    if kind == 'new':
        return runs_file(os.path.join(RES, 'new_unseen.jsonl'))
    if kind == 'tune':
        a, b = B15.tune_samples()
        c, d = runs_file(os.path.join(HERE, '..', 'results', 'v18', 'tune18.jsonl'))
        e, g = runs_file(os.path.join(RES, 'tune18_bdf.jsonl'))
        return a + c + e, b + d + g
    return BF.B.samples(140, 60, 99)


def checks(text, f, facts, who, purpose):
    r = BF.W.check(text, f, facts, who, purpose, [])
    why19 = list(r['why']) + (P.extra19(text, facts) if who == 'control' else [])
    return r['ok'], (not why19), why19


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
        f = snaps[key][round(x['t_start'], 2)]
        dup = ck in cache
        if not dup:
            outs, calls = {}, []
            built = P.build(a.method, x['facts'], purpose)
            for name, sys_, user, shots, mt in built:
                r = c.ask(sys_, user, mt, shots)
                outs[name] = r.get('text')
                calls.append({'call': name, 'ms': r.get('ms'), 'tin': (r.get('info') or {}).get('prompt'), 'tout': (r.get('info') or {}).get('gen'), 'error': r.get('error')})
            rec = {'outs': outs, 'calls': calls}
            pc = P.parse(a.method, outs)
            rec['parsed'] = pc is not None
            if pc is not None:
                pub, ctl = pc[0].strip(), pc[1].strip()
                ok15, ok19, why19 = checks(ctl, f, x['facts'], 'control', purpose)
                pok = BF.W.check(pub, f, x['facts'], 'public', purpose, [])['ok'] if purpose else None
                rec.update(public=pub, control=ctl, ok15=ok15, ok19=ok19, why19=why19, check_public_ok=pok)
                if a.method == 'v19r' and not ok19:
                    name, sys_, user, shots, mt = [b for b in built if b[0] == 'control'][0]
                    r = c.ask(sys_, P.retry_user(user, ctl, why19), mt, shots)
                    t2 = (r.get('text') or '').strip().split('\n')[0].strip().strip('"')
                    _, ok2, why2 = checks(t2, f, x['facts'], 'control', purpose)
                    calls.append({'call': 'retry', 'ms': r.get('ms'), 'tin': (r.get('info') or {}).get('prompt'), 'tout': (r.get('info') or {}).get('gen'), 'error': r.get('error')})
                    rec.update(retry=t2, retry_ok=ok2, retry_why=why2)
            cache[ck] = rec
        rec = dict(cache[ck])
        ok_main = rec.get('ok19') if a.method in ('v19', 'v19r', 'v19m', 'v19e') else rec.get('ok15')
        if rec.get('parsed') and ok_main:
            out, src = rec['control'], 'llm'
        elif rec.get('retry_ok'):
            out, src = rec['retry'], 'retry'
        else:
            out, src = x.get('control_tmpl'), 'tmpl'
        rec.update(kind='status', run=key, t_run=x['t_start'], purpose=purpose, dup=dup, out=out, out_src=src,
                   ms_total=sum(k['ms'] or 0 for k in rec['calls']), control_tmpl=x.get('control_tmpl'), public_tmpl=x.get('public_tmpl'))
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
