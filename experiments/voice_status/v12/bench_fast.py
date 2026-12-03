"""v12 속도 시험(젯슨 LLM 서버, 4B INT4). 방법별로 같은 표본을 보낸다.
    python bench_fast.py --server 192.168.0.26:39511 --method base|cache|short_in|short_out|split --sample test|tune --name <이름>

표본 test = v11과 같은 관제 200(주변 60) + 요약 17. tune = 다듬기 전용 TUNE8 운행(v8_tune1, A·C 단계) 관제 전부 + 요약 전부(시험 표본과 안 겹침).
기록: results/v12_fast/<이름>.jsonl — 호출별 젯슨 안 시간(ms), 토큰, 문장(public/control), v9 검사.
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import prompts12 as P  # noqa: E402
sys.path.insert(0, os.path.join(HERE, '..', 'v10'))
import bench_jetson as B  # noqa: E402

R, W, W2 = B.R, B.W, B.W2
SM = B.SM


def tune_samples():
    rs = [json.loads(l) for l in open(os.path.join(HERE, '..', 'results', 'v8_tune1', 'runs.jsonl'), encoding='utf-8')]
    st, su = [], []
    for r in rs:
        for x in r['llm']:
            if x.get('raw') is not None:
                st.append((r['id'] + ':' + r['stage'], x))
        for m in r['summaries']:
            if m.get('raw'):
                su.append((r['id'] + ':' + r['stage'], m))
    return st, su


def snapshots(sample, status):
    cfg = json.load(open(os.path.join(HERE, '..', 'v2', 'config.json'), encoding='utf-8'))
    pool = {s.id: s for s in list(R.run8.build()) + R.run8.build_tune8()}
    snaps = {}
    for key in sorted({k for k, _ in status}):
        rid, stage = (key.split(':') + ['A'])[:2]
        snaps[key] = R.snapshots(pool[rid], stage, cfg, {round(x['t_start'], 2) for k, x in status if k == key})
    return snaps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--server', default='192.168.0.26:39511')
    ap.add_argument('--method', required=True)
    ap.add_argument('--sample', default='test')
    ap.add_argument('--name', required=True)
    ap.add_argument('--no-summary', action='store_true')
    a = ap.parse_args()
    status, sums = B.samples(140, 60, 99) if a.sample == 'test' else tune_samples()
    snaps = snapshots(a.sample, status)
    c = B.Client(a.server)
    print('서버:', c.hello, '방법:', a.method, flush=True)
    out_dir = os.path.join(HERE, '..', 'results', 'v12_fast')
    os.makedirs(out_dir, exist_ok=True)
    fo = open(os.path.join(out_dir, f'{a.name}.jsonl'), 'w', encoding='utf-8', newline='\n')
    for key, x in status:
        purpose = x.get('purpose')
        outs, calls = {}, []
        for name, sys_, user, shots, mt in P.build(a.method, x['facts'], purpose):
            r = c.ask(sys_, user, mt, shots)
            outs[name] = r.get('text')
            calls.append({'call': name, 'ms': r.get('ms'), 'tin': (r.get('info') or {}).get('prompt'), 'tout': (r.get('info') or {}).get('gen'),
                          'cache': (r.get('info') or {}).get('cache'), 'error': r.get('error')})
        pc = P.parse(a.method, outs)
        rec = {'kind': 'status', 'run': key, 't_run': x['t_start'], 'purpose': purpose, 'calls': calls, 'outs': outs,
               'ms_total': sum(k['ms'] or 0 for k in calls), 'parsed': pc is not None, 'ref': x['raw']}
        if pc is not None:
            pub, ctl = pc[0].strip(), pc[1].strip()
            f = snaps[key][round(x['t_start'], 2)]
            cc = W.check(ctl, f, x['facts'], 'control', purpose, [])
            cp = W.check(pub, f, x['facts'], 'public', purpose, []) if purpose else None
            rec.update(public=pub, control=ctl, check_control_ok=cc['ok'], check_public_ok=(cp['ok'] if cp else None),
                       check_why=cc['why'] + (cp['why'] if cp else []))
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
            rec = {'kind': 'summary', 'run': key, 't_run': m['t'], 'ms_total': r.get('ms'), 'tin': (r.get('info') or {}).get('prompt'),
                   'tout': (r.get('info') or {}).get('gen'), 'summary': txt, 'ref': m['raw'],
                   'check_ok': SM.check(txt, facts, m['kind'], m['n_stops'])['ok'] if txt else False, 'cache': (r.get('info') or {}).get('cache')}
            fo.write(json.dumps(rec, ensure_ascii=False) + '\n')
            fo.flush()
    fo.close()
    rows = [json.loads(l) for l in open(os.path.join(out_dir, f'{a.name}.jsonl'), encoding='utf-8')]
    st = sorted(r['ms_total'] for r in rows if r['kind'] == 'status')
    print(a.name, '관제(호출 합) 중앙', st[len(st) // 2], '90%', st[int(len(st) * .9)], '최대', st[-1], '3초 넘음', sum(x > 3000 for x in st), '/', len(st),
          '형식 실패', sum(1 for r in rows if r['kind'] == 'status' and not r['parsed']))


if __name__ == '__main__':
    main()
