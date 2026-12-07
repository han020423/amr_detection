"""v22 측정. python bench22.py --method b|A|B|C --sample tune|nn|nm --name <이름> [--no-summary]
(bench20 바탕. nn·nm은 v22 새 표본 R19~R22 / R23·R24. 요약은 v21 고친 지시문 SYS21.)
표본: tune = v19 다듬기 표본(TUNE8·TUNE15·TUNE18 A~F, 314). nn = 새 평소 운행 R7·R8·R9·R12(A, 193). nm = 새 토픽 빠짐 R10·R11 A~F(314).
      ot = 기존 평소 시험 표본(관제 200). o5 = 기존 v19 토픽 빠짐 R5·R6(378).
기록: 요청마다 첫 답, v15 검사(ok15)·C 검사(okC = v15 검사 + v19 보강) 결과, (--retry) 재요청 답과 C 검사, 나간 문장(첫 답/재요청/틀 문장), 젯슨 안 시간.
나간 문장: 방법 b는 v15 검사 기준(out)과 C 검사 기준(outC)을 둘 다 적는다(판 1·2). 그 밖은 C 검사 기준.
같은 (사실 글, 안내 종류)는 한 번만 보낸다(temperature 0).
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v19'))
import prompts22 as P  # noqa: E402
sys.path.insert(0, os.path.join(HERE, '..', 'v20'))
import bench19 as B19  # noqa: E402
from scen22 import build_normal22, build_missing22  # noqa: E402

BF = B19.BF
SM = BF.SM
if not getattr(BF.R.run8, '_with_v22', False):
    _b = BF.R.run8.build_tune8
    BF.R.run8.build_tune8 = lambda: list(_b()) + build_normal22() + build_missing22()
    BF.R.run8._with_v22 = True
RES = os.path.join(HERE, '..', 'results', 'v22')
# 요약: v21에서 고친 규칙 5(배터리 줄이 없으면 배터리를 말하지 않기)만 더함(카메라 줄은 v22에 없음)
SUM_RULES = ('5. If there is no Battery line, do not mention the battery at all.\n'
             '6. Output one JSON line only: {"summary": "..."}')
SYS21 = SM.SYS.replace('5. Output one JSON line only: {"summary": "..."}', SUM_RULES)
assert SYS21 != SM.SYS


def samples(kind):
    if kind == 'nn':
        return B19.runs_file(os.path.join(RES, 'new_normal.jsonl'))
    if kind == 'nm':
        return B19.runs_file(os.path.join(RES, 'new_missing.jsonl'))
    if kind == 'o5':
        return B19.samples('new')
    if kind == 'ot':
        return B19.samples('test')
    return B19.samples('tune')


def checks(text, f, facts, who, purpose):
    r = BF.W.check(text, f, facts, who, purpose, [])
    whyC = list(r['why']) + (P.P20.extra19(text, facts) if who == 'control' else [])
    return r['ok'], (not whyC), whyC


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--server', default='192.168.0.26:39511')
    ap.add_argument('--method', required=True)
    ap.add_argument('--retry', action='store_true')
    ap.add_argument('--sample', required=True)
    ap.add_argument('--name', required=True)
    ap.add_argument('--no-summary', action='store_true')
    ap.add_argument('--summary-only', action='store_true')
    a = ap.parse_args()
    status, sums = samples(a.sample)
    snaps = BF.snapshots('test', status)
    c = BF.B.Client(a.server)
    print('서버:', c.hello, '방법:', a.method, '재요청' if a.retry else '', '표본:', a.sample, len(status), len(sums), flush=True)
    os.makedirs(RES, exist_ok=True)
    fo = open(os.path.join(RES, f'{a.name}.jsonl'), 'w', encoding='utf-8', newline='\n')
    cache = {}
    for key, x in ([] if a.summary_only else status):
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
            rec = {'outs': outs, 'calls': calls, 'user_control': [b[2] for b in built if b[0] == 'control'][0]}
            pc = P.parse(a.method, outs)
            rec['parsed'] = pc is not None
            if pc is not None:
                pub, ctl = pc[0].strip(), pc[1].strip()
                ok15, okC, whyC = checks(ctl, f, x['facts'], 'control', purpose)
                pok = BF.W.check(pub, f, x['facts'], 'public', purpose, [])['ok'] if purpose else None
                rec.update(raw_control=outs.get('control'), public=pub, control=ctl, ok15=ok15, okC=okC, whyC=whyC, check_public_ok=pok)
                if a.retry and not okC:
                    name, sys_, user, shots, mt = [b for b in built if b[0] == 'control'][0]
                    r = c.ask(sys_, P.retry_user(user, ctl, whyC), mt, shots)
                    t2 = (r.get('text') or '').strip().split('\n')[0].strip().strip('"')
                    _, ok2, why2 = checks(t2, f, x['facts'], 'control', purpose)
                    calls.append({'call': 'retry', 'ms': r.get('ms'), 'tin': (r.get('info') or {}).get('prompt'), 'tout': (r.get('info') or {}).get('gen'), 'error': r.get('error')})
                    rec.update(retry=t2, retry_ok=ok2, retry_why=why2)
            cache[ck] = rec
        rec = dict(cache[ck])
        tm = x.get('control_tmpl')
        if rec.get('parsed') and rec.get('okC'):
            outC, srcC = rec['control'], 'llm'
        elif rec.get('retry_ok'):
            outC, srcC = rec['retry'], 'retry'
        else:
            outC, srcC = tm, 'tmpl'
        out, src = outC, srcC
        rec.update(kind='status', run=key, t_run=x['t_start'], purpose=purpose, dup=dup, out=out, out_src=src, outC=outC, out_srcC=srcC,
                   ms_total=sum(k['ms'] or 0 for k in rec['calls']), control_tmpl=tm, public_tmpl=x.get('public_tmpl'))
        fo.write(json.dumps(rec, ensure_ascii=False) + '\n')
        fo.flush()
    if not a.no_summary:
        for key, m in sums:
            facts = '\n'.join(m['facts'])
            r = c.ask(SYS21, '[Facts]\n' + facts, 120, [[SM.EX_U, SM.EX_A]])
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
