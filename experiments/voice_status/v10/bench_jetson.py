"""젯슨 LLM 서버 속도 측정(개발 PC에서 실행). v8 지시문·예시 그대로, v8 운행에서 나온 사실 글 표본을 보낸다.
    python bench_jetson.py --server 192.168.0.26:39511 --cond A [--rounds 2] [--gap 0]

표본: results/v8_q4b(R1~R4)에서 관제 실시간·주변 60개(주변 안내 있는 것 15개 포함), 요약 10개. 고르는 규칙은 고정(시각 순 등간격).
기록: results/v10_jetson/<cond>.jsonl — 서버 시간(ms, 젯슨 안 생성 시간), 왕복 시간, 토큰 수, 젯슨 문장, 개발 PC 16비트 원문, v9 검사 결과.
"""
import argparse
import json
import os
import socket
import statistics as st
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v9'))
import recheck9 as R  # noqa: E402  (v8 엔진·지시문 + v9 검사)

E8, W, W2 = R.engine8, R.W, R.W2
SM = E8.engine6.engine4.SM


def pick(xs, n):
    if len(xs) <= n:
        return xs
    step = len(xs) / n
    return [xs[int(i * step)] for i in range(n)]


def samples(n_plain=45, n_pub=15, n_sum=10):
    rs = [json.loads(l) for l in open(os.path.join(HERE, '..', 'results', 'v8_q4b', 'runs.jsonl'), encoding='utf-8')]
    st_plain, st_pub, sums = [], [], []
    for r in rs:
        for x in r['llm']:
            if x.get('raw') is None:
                continue
            (st_pub if x.get('purpose') else st_plain).append((r['id'], x))
        for m in r['summaries']:
            if m.get('raw'):
                sums.append((r['id'], m))
    status = pick(st_plain, n_plain) + pick(st_pub, n_pub)
    return status, pick(sums, n_sum)


class Client:
    def __init__(self, addr):
        host, port = addr.rsplit(':', 1)
        self.s = socket.create_connection((host, int(port)), timeout=120)
        self.fi = self.s.makefile('r', encoding='utf-8')
        self.fo = self.s.makefile('w', encoding='utf-8')
        self.hello = json.loads(self.fi.readline())

    def ask(self, system, user, max_tokens, shots):
        t0 = time.perf_counter()
        self.fo.write(json.dumps({'system': system, 'user': user, 'max_tokens': max_tokens, 'shots': shots}) + '\n')
        self.fo.flush()
        r = json.loads(self.fi.readline())
        r['rtt_ms'] = round((time.perf_counter() - t0) * 1e3)
        return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--server', default='192.168.0.26:39511')
    ap.add_argument('--cond', required=True)
    ap.add_argument('--rounds', type=int, default=1)
    ap.add_argument('--gap', type=float, default=0.0, help='요청 사이 쉬는 초(0 = 쉬지 않고)')
    ap.add_argument('--n', default='45,15,10', help='표본 수: 주변 없는 관제, 주변 있는 관제, 요약(12/03 모델 비교: 140,60,99)')
    a = ap.parse_args()
    status, sums = samples(*[int(x) for x in a.n.split(',')])
    # v9 검사용 사실(f): 같은 운행을 LLM 없이 돌려 되살림
    cfg = json.load(open(os.path.join(HERE, '..', 'v2', 'config.json'), encoding='utf-8'))
    pool = {s.id: s for s in R.run8.build()}
    snaps = {}
    for rid in sorted({rid for rid, _ in status}):
        snaps[rid] = R.snapshots(pool[rid], 'A', cfg, {round(x['t_start'], 2) for r2, x in status if r2 == rid})
    c = Client(a.server)
    print('서버:', c.hello, flush=True)
    out_dir = os.path.join(HERE, '..', 'results', 'v10_jetson')
    os.makedirs(out_dir, exist_ok=True)
    fo = open(os.path.join(out_dir, f'{a.cond}.jsonl'), 'a', encoding='utf-8', newline='\n')
    shots8 = [list(s) for s in E8.SHOTS8]
    shots_sum = [[SM.EX_U, SM.EX_A]]
    for rnd in range(a.rounds):
        for kind, items in (('status', status), ('summary', sums)):
            for rid, x in items:
                if kind == 'status':
                    r = c.ask(E8.SYS8, '[Facts]\n' + x['facts'], 160, shots8)
                    rec = {'kind': kind, 'run': rid, 't_run': x['t_start'], 'purpose': x.get('purpose'), 'ref': x['raw'], 'ref_ms': x['llm_ms']}
                    d = W2.parse(r.get('text') or '')
                    if d is not None:
                        f = snaps[rid][round(x['t_start'], 2)]
                        cc = W.check(d['control'].strip(), f, x['facts'], 'control', x.get('purpose'), [])
                        cp = W.check(d['public'].strip(), f, x['facts'], 'public', x['purpose'], []) if x.get('purpose') else None
                        rec['check_control_ok'], rec['check_public_ok'] = cc['ok'], (cp['ok'] if cp else None)
                        rec['check_why'] = cc['why'] + (cp['why'] if cp else [])
                    rec['parsed'] = d is not None
                else:
                    facts = '\n'.join(x['facts'])
                    r = c.ask(SM.SYS, '[Facts]\n' + facts, 120, shots_sum)
                    rec = {'kind': kind, 'run': rid, 't_run': x['t'], 'ref': x['raw'], 'ref_ms': x.get('ms')}
                    if r.get('text'):
                        try:
                            s, e = r['text'].find('{'), r['text'].rfind('}')
                            txt = json.loads(r['text'][s:e + 1]).get('summary', '')
                            rec['check_ok'] = SM.check(txt, facts, x['kind'], x['n_stops'])['ok']
                        except ValueError:
                            rec['check_ok'] = False
                rec.update(round=rnd, wall=round(time.time(), 2), ms=r.get('ms'), rtt_ms=r['rtt_ms'], text=r.get('text'), error=r.get('error'),
                           tokens_in=(r.get('info') or {}).get('prompt'), tokens_out=(r.get('info') or {}).get('gen'),
                           same_as_ref=(r.get('text') or '').strip() == (x['raw'] or '').strip())
                fo.write(json.dumps(rec, ensure_ascii=False) + '\n')
                fo.flush()
                print(f"{kind} {rid} {rec['t_run']} {rec['ms']}ms rtt {rec['rtt_ms']} same={rec['same_as_ref']}", flush=True)
                if a.gap:
                    time.sleep(a.gap)
    fo.close()
    rs = [json.loads(l) for l in open(os.path.join(out_dir, f'{a.cond}.jsonl'), encoding='utf-8')]
    for kind in ('status', 'summary'):
        ms = sorted(r['ms'] for r in rs if r['kind'] == kind and r.get('ms'))
        if ms:
            print(kind, '중앙', st.median(ms), '90%', ms[int(len(ms) * .9)], '최대', ms[-1], '3초 넘음', sum(m > 3000 for m in ms), '/', len(ms))


if __name__ == '__main__':
    main()
