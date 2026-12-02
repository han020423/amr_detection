"""v10 젯슨 측정 정리. python analyze10.py → 표 숫자 출력 + results/v10_jetson/summary.json
A: LLM 혼자(A.jsonl), B: 노트북 재생(11:49:42~11:54:38) 중 젯슨 VLM(2B 이름 + 4B 상황)과 같이(B.jsonl 중 그 시간 안 요청만).
VLM: 노트북 IPC 기록 responses.jsonl(2B, 이름 부른 프레임만) · situation.jsonl(4B), base(LLM 꺼짐) vs withllm(LLM 쉬지 않고 요청).
메모리: 젯슨 sv_mem(MemAvailable), GPU: tegrastats GR3D_FREQ.
"""
import datetime as dt
import json
import os
import re
import statistics as st

HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.join(HERE, '..', 'results', 'v10_jetson')
RECS = ('20261125_155329', '20261125_155630')


def stat(xs):
    xs = sorted(xs)
    if not xs:
        return None
    return {'n': len(xs), 'median': round(st.median(xs)), 'p90': round(xs[int(len(xs) * .9)]), 'max': round(xs[-1]),
            'over3s': sum(x > 3000 for x in xs)}


def load(p):
    return [json.loads(l) for l in open(p, encoding='utf-8')]


def window(log):
    ts = re.findall(r'(\d\d:\d\d:\d\d) (START|END|ALLDONE)', open(log).read())
    day = dt.date(2026, 12, 2)
    t = [dt.datetime.combine(day, dt.time.fromisoformat(x)).timestamp() for x, _ in ts]
    return min(t), max(t)


def tegra(path, t0=None, t1=None):
    vals = []
    for line in open(path, encoding='utf-8', errors='ignore'):
        m = re.search(r'GR3D_FREQ (\d+)%', line)
        tm = re.match(r'(\d\d)-(\d\d)-(\d{4}) (\d\d:\d\d:\d\d)', line)
        if not m:
            continue
        if tm and t0 is not None:
            ts = dt.datetime.strptime(f'{tm.group(3)}-{tm.group(1)}-{tm.group(2)} {tm.group(4)}', '%Y-%m-%d %H:%M:%S').timestamp()
            if not (t0 <= ts <= t1):
                continue
        vals.append(int(m.group(1)))
    return {'mean': round(st.mean(vals), 1), 'max': max(vals), 'n': len(vals)} if vals else None


def mem_min(path, t0, t1):
    xs = [x['avail_mb'] for x in load(path) if t0 <= x['t'] <= t1]
    return min(xs) if xs else None


def main():
    out = {}
    A = load(os.path.join(R, 'A.jsonl'))
    B = load(os.path.join(R, 'B.jsonl'))
    b0, b1 = window(os.path.join(R, 'laptop', 'withllm_runs.log'))
    Bw = [x for x in B if b0 <= x['wall'] <= b1]
    a0, a1 = min(x['wall'] for x in A) - 5, max(x['wall'] for x in A) + 1
    for name, rows in (('A', A), ('B', Bw)):
        out[name] = {k: stat([x['ms'] for x in rows if x['kind'] == k and x.get('ms')]) for k in ('status', 'summary')}
        out[name]['status_rtt'] = stat([x['rtt_ms'] for x in rows if x['kind'] == 'status'])
        out[name]['tokens_in_median'] = st.median([x['tokens_in'] for x in rows if x['kind'] == 'status' and x.get('tokens_in')])
        out[name]['tokens_out_median'] = st.median([x['tokens_out'] for x in rows if x['kind'] == 'status' and x.get('tokens_out')])
        out[name]['parsed'] = sum(1 for x in rows if x['kind'] == 'status' and x.get('parsed')), sum(1 for x in rows if x['kind'] == 'status')
        out[name]['same_as_devpc'] = sum(1 for x in rows if x.get('same_as_ref')), len(rows)
        cc = [x for x in rows if x['kind'] == 'status' and 'check_control_ok' in x]
        out[name]['check_control_ok'] = sum(x['check_control_ok'] for x in cc), len(cc)
        out[name]['window'] = [round(min(x['wall'] for x in rows)), round(max(x['wall'] for x in rows))]
    # VLM
    for tag in ('base', 'withllm'):
        n2, s4 = [], []
        for rec in RECS:
            d = os.path.join(R, 'laptop', tag, rec)
            n2 += [x['inference_ms'] for x in load(os.path.join(d, 'responses.jsonl')) if x.get('raw_calls') and x.get('inference_ms')]
            s4 += [x['inference_ms'] for x in load(os.path.join(d, 'situation.jsonl')) if x.get('inference_ms')]
        out['vlm_' + tag] = {'name2b': stat(n2), 'situation4b': stat(s4)}
    for k in ('name2b', 'situation4b'):
        a, b = out['vlm_base'][k], out['vlm_withllm'][k]
        out['vlm_ratio_' + k] = round(b['median'] / a['median'], 2)
    # 메모리·GPU
    out['mem_min_A'] = mem_min(os.path.join(R, 'jetson', 'sv_mem_111751.jsonl'), a0, a1)
    out['mem_min_B'] = mem_min(os.path.join(R, 'jetson', 'sv_mem_114349.jsonl'), b0, b1)
    bw0, bw1 = window(os.path.join(R, 'laptop', 'base_runs.log'))
    out['gpu_A'] = tegra(os.path.join(R, 'jetson', 'tegra_A.log'), a0, a1)
    out['gpu_base_vlm_only'] = tegra(os.path.join(R, 'jetson', 'tegra_B.log'), bw0, bw1)
    out['gpu_B'] = tegra(os.path.join(R, 'jetson', 'tegra_B.log'), b0, b1)
    json.dump(out, open(os.path.join(R, 'summary.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
