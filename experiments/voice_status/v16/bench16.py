"""v16: 젯슨에서 객체탐지 + VLM과 같이 돌릴 때 v15b 상태 안내 LLM 시간 재기(1.7B·4B).
    python bench16.py --mode flow --duration 600 --name <이름> [--block-offsets 26.5,175.5,...]
    python bench16.py --mode worst --duration 300 --name <이름>

flow(실제 흐름): 시험 표본(관제 200 + 요약 17)을 운행(R1→R4)·시각 순서대로, 표본 안의 실제 간격을 K(=2.08)로 나눠 보낸다.
  K = v8 운행 실제 요청 수 451 / 표본 217 → 보내는 빈도가 실제 노드와 같은 1분 약 2.7번이 된다(표본이 실제 요청의 절반쯤이라 간격을 그만큼 줄임).
  운행이 바뀔 때는 30초/K 쉰다. --block-offsets 시각(시작부터 초)에는 막힘이 시작될 때 노드가 내는 정지 안내
  (표본의 obstacle_stop 요청, 주변 + 관제)를 끼워 넣는다. 노드처럼 LLM 일꾼은 하나라 앞 요청이 끝나야 다음을 보낸다.
  같은 호출 입력이면 LLM을 다시 부르지 않는다(v15b 재사용, LRU 64).
worst(최악): 표본을 쉬지 않고 연달아 보낸다(재사용 끔).
기록: results/v16/<이름>.jsonl — 요청별 예정·시작·끝 시각(벽시계), 호출별 젯슨 안 시간·토큰·재사용 여부, 글, v15 검사.
"""
import argparse
import collections
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v15'))
import bench15 as B15  # noqa: E402  (v12 bench_fast + v15 지시문·검사)

BF = B15.BF
P = B15.P
SM = BF.SM
METHOD = 'v15b'
K = 451 / 217
RUN_ORDER = ('R1', 'R2', 'R3', 'R4')


def schedule():
    status, sums = BF.B.samples(140, 60, 99)
    items = [('status', k, x, x['t_start']) for k, x in status] + [('summary', k, m, m['t']) for k, m in sums]
    items.sort(key=lambda it: (RUN_ORDER.index(it[1].split(':')[0]), it[3]))
    out, t, prev = [], 0.0, None
    for it in items:
        if prev is not None:
            t += (it[3] - prev[3]) / K if it[1] == prev[1] else 30 / K
        out.append((t, it))
        prev = it
    return out, status


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--server', default='192.168.0.26:39511')
    ap.add_argument('--mode', required=True, choices=('flow', 'worst'))
    ap.add_argument('--duration', type=float, required=True)
    ap.add_argument('--name', required=True)
    ap.add_argument('--block-offsets', default='')
    a = ap.parse_args()
    sched, status = schedule()
    snaps = BF.snapshots('test', status)
    stops = [it for _, it in sched if it[0] == 'status' and it[2].get('purpose') == 'obstacle_stop']
    blocks = [float(x) for x in a.block_offsets.split(',') if x]
    c = BF.B.Client(a.server)
    print('서버:', c.hello, '모드:', a.mode, flush=True)
    os.makedirs(os.path.join(HERE, '..', 'results', 'v16'), exist_ok=True)
    fo = open(os.path.join(HERE, '..', 'results', 'v16', f'{a.name}.jsonl'), 'w', encoding='utf-8', newline='\n')
    lru = collections.OrderedDict()
    t0 = time.time()
    fo.write(json.dumps({'kind': 'start', 'wall': t0, 'mode': a.mode, 'K': K, 'blocks': blocks}) + '\n')
    queue = []
    if a.mode == 'flow':
        queue = [(t, it, False) for t, it in sched]
        for i, b in enumerate(blocks):
            queue.append((b, stops[i % len(stops)], True))
        queue.sort(key=lambda q: q[0])
    n = 0
    while time.time() - t0 < a.duration:
        if a.mode == 'flow':
            if n >= len(queue):
                break
            due, it, is_block = queue[n]
            wait = t0 + due - time.time()
            if wait > 0:
                if t0 + due - t0 > a.duration:
                    break
                time.sleep(wait)
        else:
            due, it, is_block = None, sched[n % len(sched)][1], False
        n += 1
        kind, key, x = it[0], it[1], it[2]
        start = time.time()
        rec = {'kind': kind, 'run': key, 't_run': it[3], 'due': (t0 + due) if due is not None else None, 'start': start, 'block_stop': is_block}
        if kind == 'summary':
            facts = '\n'.join(x['facts'])
            r = c.ask(SM.SYS, '[Facts]\n' + facts, 120, [[SM.EX_U, SM.EX_A]])
            txt = None
            try:
                s, e = r['text'].find('{'), r['text'].rfind('}')
                txt = json.loads(r['text'][s:e + 1]).get('summary')
            except (ValueError, AttributeError, TypeError):
                pass
            rec.update(calls=[{'call': 'summary', 'ms': r.get('ms'), 'tin': (r.get('info') or {}).get('prompt'),
                               'tout': (r.get('info') or {}).get('gen'), 'reused': False, 'error': r.get('error')}],
                       summary=txt, check_ok=SM.check(txt, facts, x['kind'], x['n_stops'])['ok'] if txt else False)
        else:
            purpose = x.get('purpose')
            outs, calls = {}, []
            for name, sys_, user, shots, mt in P.build(METHOD, x['facts'], purpose):
                ck = json.dumps([sys_, user, shots], ensure_ascii=False)
                if a.mode == 'flow' and ck in lru:
                    lru.move_to_end(ck)
                    outs[name] = lru[ck]
                    calls.append({'call': name, 'ms': 0, 'tin': None, 'tout': None, 'reused': True, 'end': time.time()})
                    continue
                r = c.ask(sys_, user, mt, shots)
                outs[name] = r.get('text')
                calls.append({'call': name, 'ms': r.get('ms'), 'tin': (r.get('info') or {}).get('prompt'),
                              'tout': (r.get('info') or {}).get('gen'), 'reused': False, 'error': r.get('error'), 'end': time.time()})
                if a.mode == 'flow' and r.get('text') is not None:
                    lru[ck] = r['text']
                    if len(lru) > 64:
                        lru.popitem(last=False)
            pc = P.parse(METHOD, outs)
            rec.update(purpose=purpose, calls=calls, outs=outs, parsed=pc is not None)
            if pc is not None:
                pub, ctl = pc[0].strip(), pc[1].strip()
                f = snaps[key][round(x['t_start'], 2)]
                cc = BF.W.check(ctl, f, x['facts'], 'control', purpose, [])
                cp = BF.W.check(pub, f, x['facts'], 'public', purpose, []) if purpose else None
                rec.update(public=pub, control=ctl, check_control_ok=cc['ok'], check_public_ok=(cp['ok'] if cp else None),
                           check_why=cc['why'] + (cp['why'] if cp else []))
        rec['end'] = time.time()
        fo.write(json.dumps(rec, ensure_ascii=False) + '\n')
        fo.flush()
    fo.close()
    print(a.name, '요청', n, '걸린', round(time.time() - t0), '초', flush=True)


if __name__ == '__main__':
    main()
