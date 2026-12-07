"""v23 측정. python bench23.py --method A|B|P[opts] --sample tune|nn22|nm22|nn|nm --name <이름> [--word w1|w2] [--no-summary|--summary-only] [--sum-fix]
(bench22 바탕) 방법·옵션은 prompts23 참고. nn22·nm22 = v22 최종 표본, nn·nm = v23 새 표본.
⑨('t')는 관제를 두 번 부른다: 첫 문장 + 둘째 문장(NONE이면 첫 문장만). 시간은 두 번을 더한 값.
⑩('n')은 같은 운행의 직전 요청 사실 글과 비교한 바뀐 점 줄을 붙인다(표본 순서 = 운행 안 시각 순).
요약: --sum-fix면 배터리 줄 없는 예시를 하나 더 넣는다(B′의 요약 고치기). 지시문은 v21 SYS21.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v22'))
import bench22 as B22  # noqa: E402
import prompts23 as P  # noqa: E402

BF, SM, B19 = B22.BF, B22.SM, B22.B19
RES = os.path.join(HERE, '..', 'results', 'v23')
SUM_EX2_U = ('[Facts]\nSummary type: leg completed (the robot has arrived)\nTime since this leg started: 3 min 10 s\nDistance driven in this leg: 90 m\n'
             'Stops in this leg: 0\nReplans in this leg: 1\nFaults now: none')
SUM_EX2_A = '{"summary": "The robot has driven 90 m in 3 min 10 s and has completed the leg with no stops and one replan."}'


def samples(kind):
    if kind in ('nn', 'nm'):
        return B19.runs_file(os.path.join(RES, {'nn': 'new_normal.jsonl', 'nm': 'new_missing.jsonl'}[kind]))
    return B22.samples({'nn22': 'nn', 'nm22': 'nm'}.get(kind, kind))


class Client(BF.B.Client):
    def ask(self, system, user, max_tokens, shots, guided=None):
        import time
        t0 = time.perf_counter()
        q = {'system': system, 'user': user, 'max_tokens': max_tokens, 'shots': shots}
        if guided:
            q['guided'] = guided
        self.fo.write(json.dumps(q) + '\n')
        self.fo.flush()
        r = json.loads(self.fi.readline())
        r['rtt_ms'] = round((time.perf_counter() - t0) * 1e3)
        return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--server', default='192.168.0.26:39511')
    ap.add_argument('--method', required=True)
    ap.add_argument('--word', default='w1')
    ap.add_argument('--sample', required=True)
    ap.add_argument('--name', required=True)
    ap.add_argument('--no-summary', action='store_true')
    ap.add_argument('--summary-only', action='store_true')
    ap.add_argument('--sum-fix', action='store_true')
    a = ap.parse_args()
    P.WORD = a.word
    status, sums = samples(a.sample)
    if a.sample in ('nn', 'nm'):
        import scen23  # noqa: F401  (run8에 v23 운행을 붙임)
    snaps = BF.snapshots('test', status)
    c = Client(a.server)
    print('서버:', c.hello, '방법:', a.method, a.word, '표본:', a.sample, len(status), len(sums), flush=True)
    os.makedirs(RES, exist_ok=True)
    fo = open(os.path.join(RES, f'{a.name}.jsonl'), 'w', encoding='utf-8', newline='\n')
    cache = {}
    prev = {}
    for key, x in ([] if a.summary_only else status):
        purpose = x.get('purpose')
        pv = prev.get(key)
        prev[key] = x['facts']
        built = P.build(a.method, x['facts'], purpose, pv)
        uc = [b[2] for b in built if b[0] == 'control'][0]
        ck = (uc, purpose)
        f = snaps[key][round(x['t_start'], 2)]
        dup = ck in cache
        if not dup:
            outs, calls = {}, []
            for name, sys_, user, shots, mt, g in built:
                r = c.ask(sys_, user, mt, shots, g)
                outs[name] = r.get('text')
                calls.append({'call': name, 'ms': r.get('ms'), 'tin': (r.get('info') or {}).get('prompt'), 'tout': (r.get('info') or {}).get('gen'), 'error': r.get('error')})
            rec = {'outs': outs, 'calls': calls, 'user_control': uc}
            if 't' in P.opts_of(a.method) and outs.get('control') is not None:
                first = outs['control'].strip().split('\n')[0].strip().strip('"')
                sys2, u2, sh2, mt2 = P.build_t2(a.method, x['facts'], uc, first)
                r = c.ask(sys2, u2, mt2, sh2)
                second = (r.get('text') or '').strip().split('\n')[0].strip().strip('"')
                calls.append({'call': 'control2', 'ms': r.get('ms'), 'tin': (r.get('info') or {}).get('prompt'), 'tout': (r.get('info') or {}).get('gen'), 'error': r.get('error')})
                rec.update(first=first, second=second)
                outs['control'] = first if (not second or second.upper().startswith('NONE')) else first + ' ' + second
            pc = P.parse(a.method, outs)
            rec['parsed'] = pc is not None
            if pc is not None:
                pub, ctl = pc[0].strip(), pc[1].strip()
                ok15, okC, whyC = B22.checks(ctl, f, x['facts'], 'control', purpose)
                pok = BF.W.check(pub, f, x['facts'], 'public', purpose, [])['ok'] if purpose else None
                rec.update(raw_control=outs.get('control'), public=pub, control=ctl, ok15=ok15, okC=okC, whyC=whyC, check_public_ok=pok)
            cache[ck] = rec
        rec = dict(cache[ck])
        tm = x.get('control_tmpl')
        outC, srcC = (rec['control'], 'llm') if rec.get('parsed') and rec.get('okC') else (tm, 'tmpl')
        rec.update(kind='status', run=key, t_run=x['t_start'], purpose=purpose, dup=dup, out=outC, out_src=srcC, outC=outC, out_srcC=srcC,
                   ms_total=sum(k['ms'] or 0 for k in rec['calls']), control_tmpl=tm, public_tmpl=x.get('public_tmpl'))
        fo.write(json.dumps(rec, ensure_ascii=False) + '\n')
        fo.flush()
    if not a.no_summary:
        shots = [[SM.EX_U, SM.EX_A]] + ([[SUM_EX2_U, SUM_EX2_A]] if a.sum_fix else [])
        for key, m in sums:
            facts = '\n'.join(m['facts'])
            r = c.ask(B22.SYS21, '[Facts]\n' + facts, 120, shots)
            txt = None
            try:
                s, e = r['text'].find('{'), r['text'].rfind('}')
                txt = json.loads(r['text'][s:e + 1]).get('summary')
            except (ValueError, AttributeError, TypeError):
                pass
            fo.write(json.dumps({'kind': 'summary', 'run': key, 't_run': m['t'], 'ms_total': r.get('ms'), 'summary': txt, 'tmpl': m.get('tmpl_en'),
                                 'has_battery': any(l.startswith('Battery') for l in m['facts']),
                                 'check_ok': SM.check(txt, facts, m['kind'], m['n_stops'])['ok'] if txt else False}, ensure_ascii=False) + '\n')
            fo.flush()
    fo.close()
    print(a.name, '끝', flush=True)


if __name__ == '__main__':
    main()
