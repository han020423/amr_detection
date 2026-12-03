"""v16 정리: python analyze16.py → 표 숫자 + results/v16/summary.json
조건(태그): base(VLM만) / m17a·m17b(1.7B 흐름·최악) / m4a·m4b(4B 흐름·최악).
- LLM: 요청별 젯슨 안 시간(호출 ms 합, 재사용 0), 흐름에서는 '대기 포함'(예정 시각 → 문장 나옴)도. 주변은 주변 호출(먼저 부름).
- VLM: 노트북 IPC 기록 responses.jsonl(2B, 이름 부른 프레임만, raw_calls 있음)·situation.jsonl(4B) inference_ms. 배수는 같은 날 base 대비.
- 겹침: LLM 요청 [시작, 끝]이 4B 막힘 설명 [프레임 시각, +inference_ms]과 겹치는지. 막힘 정지 안내(block_stop)는 따로.
- 메모리: 젯슨 memlog_v16(MemAvailable) 최솟값, GPU: tegrastats GR3D_FREQ 평균/최대(재생 시간 안).
- 글: LLM 혼자 v15b 결과(results/v12_fast/v15b_{17b,4b}_test.jsonl)와 같은 요청끼리 비교.
시계: 노트북 ≈ 개발 PC −0.3초, 젯슨 ≈ 개발 PC +1.0초(results/v16/clocks.txt) — 초 단위 비교라 보정하지 않음.
"""
import datetime as dt
import glob
import json
import os
import re
import statistics as st

HERE = os.path.dirname(os.path.abspath(__file__))
R = os.path.join(HERE, '..', 'results', 'v16')
DAY = dt.date(2026, 12, 3)
TAGS = {'base': None, 'm17a': '17b', 'm17b': '17b', 'm4a': '4b', 'm4b': '4b'}


def load(p):
    return [json.loads(l) for l in open(p, encoding='utf-8')] if os.path.exists(p) else []


def stat(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    return {'n': len(xs), 'median': round(st.median(xs)), 'p90': round(xs[min(len(xs) - 1, int(len(xs) * .9))]), 'max': round(xs[-1]),
            'over3s': sum(x > 3000 for x in xs)}


def subdirs(tag):
    # m4a는 두 바퀴를 m4a_p1·m4a_p2로 따로 기록(m17a는 같은 태그로 두 바퀴를 돌려 두 번째 바퀴가 첫 바퀴 VLM 기록을 덮어씀)
    return sorted(d for d in glob.glob(os.path.join(R, 'laptop', tag + '*')) if os.path.basename(d) == tag or os.path.basename(d).startswith(tag + '_'))


def window(tag):
    ts = []
    for d in subdirs(tag):
        p = os.path.join(d, 'runs.log')
        if os.path.exists(p):
            ts += [dt.datetime.combine(DAY, dt.time.fromisoformat(x)).timestamp() for x in re.findall(r'(\d\d:\d\d:\d\d) (?:START|END|ALLDONE)', open(p).read())]
    return (min(ts), max(ts)) if ts else None


# VLM 기록이 덮어써져 남은 구간(이 시각 뒤만 4B 겹침을 셈)
COVER = {'m17a': dt.datetime.combine(DAY, dt.time(15, 32, 20)).timestamp()}


def vlm(tag):
    n2, s4, iv = [], [], []
    for d in [x for sd in subdirs(tag) for x in glob.glob(os.path.join(sd, '2026*'))]:
        n2 += [x['inference_ms'] for x in load(os.path.join(d, 'responses.jsonl')) if x.get('raw_calls') and x.get('inference_ms')]
        for x in load(os.path.join(d, 'situation.jsonl')):
            if x.get('inference_ms'):
                s4.append(x['inference_ms'])
                t = int(x['request_id'].split(':')[-1]) / 1e9
                iv.append((t, t + x['inference_ms'] / 1e3))
    return n2, s4, iv


def mem_min(t0, t1):
    xs = []
    for l in open(os.path.join(R, 'jetson', 'memlog_v16.txt')):
        p = l.split()
        if len(p) == 2 and t0 <= float(p[0]) <= t1:
            xs.append(int(p[1]))
    return round(min(xs) / 1024) if xs else None


def gpu(t0, t1):
    vals = []
    for line in open(os.path.join(R, 'jetson', 'tegra_v16.log'), encoding='utf-8', errors='ignore'):
        m = re.search(r'GR3D_FREQ (\d+)%', line)
        tm = re.match(r'(\d\d)-(\d\d)-(\d{4}) (\d\d:\d\d:\d\d)', line)
        if m and tm:
            ts = dt.datetime.strptime(f'{tm.group(3)}-{tm.group(1)}-{tm.group(2)} {tm.group(4)}', '%Y-%m-%d %H:%M:%S').timestamp()
            if t0 <= ts <= t1:
                vals.append(int(m.group(1)))
    return {'mean': round(st.mean(vals), 1), 'max': max(vals), 'n': len(vals)} if vals else None


def overlaps(a, b, iv):
    return any(s < b and a < e for s, e in iv)


def main():
    out = {}
    base_n2, base_s4, _ = vlm('base')
    for tag, model in TAGS.items():
        w = window(tag)
        if w is None:
            continue
        n2, s4, iv = vlm(tag)
        o = {'window': [round(w[0]), round(w[1])], 'name2b': stat(n2), 'situation4b': stat(s4),
             'mem_min_mb': mem_min(w[0] + 1, w[1] + 1), 'gpu': gpu(w[0] + 1, w[1] + 1)}
        if tag != 'base':
            o['ratio_name2b'] = round(st.median(n2) / st.median(base_n2), 2) if n2 else None
            o['ratio_name2b_p90'] = round(o['name2b']['p90'] / stat(base_n2)['p90'], 2) if n2 else None
            o['ratio_situation4b'] = round(st.median(s4) / st.median(base_s4), 2) if s4 else None
            o['ratio_situation4b_p90'] = round(o['situation4b']['p90'] / stat(base_s4)['p90'], 2) if s4 else None
            rows = [x for x in load(os.path.join(R, f'{tag}.jsonl')) if x['kind'] in ('status', 'summary')]
            rows = [x for x in rows if w[0] - 30 <= x['start'] <= w[1] + 5]
            sts = [x for x in rows if x['kind'] == 'status']
            ctl = [sum(k['ms'] or 0 for k in x['calls']) for x in sts]
            pub = [x['calls'][0]['ms'] for x in sts if x.get('purpose')]
            o['n_requests'] = len(rows)
            o['control_ms'] = stat(ctl)
            o['public_ms'] = stat(pub)
            o['summary_ms'] = stat([x['calls'][0]['ms'] for x in rows if x['kind'] == 'summary'])
            o['reused_calls'] = sum(k['reused'] for x in sts for k in x['calls'])
            o['llm_calls'] = sum(len(x['calls']) for x in sts)
            if tag.endswith('a'):
                o['control_wait_ms'] = stat([(x['end'] - x['due']) * 1e3 for x in sts if x.get('due')])
                o['public_wait_ms'] = stat([(x['calls'][0]['end'] - x['due']) * 1e3 for x in sts if x.get('due') and x.get('purpose')])
                bs = [x for x in sts if x.get('block_stop')]
                o['block_stop'] = [{'due_to_public_ms': round((x['calls'][0]['end'] - x['due']) * 1e3), 'due_to_control_ms': round((x['end'] - x['due']) * 1e3),
                                    'public_call_ms': x['calls'][0]['ms'], 'control_call_ms': x['calls'][-1]['ms'],
                                    'overlap_4b': overlaps(x['start'], x['end'], iv) if x['start'] >= COVER.get(tag, 0) else None} for x in bs]
            cov = [x for x in sts if x['start'] >= COVER.get(tag, 0)]
            ov = [sum(k['ms'] or 0 for k in x['calls']) for x in cov if overlaps(x['start'], x['end'], iv)]
            nov = [sum(k['ms'] or 0 for k in x['calls']) for x in cov if not overlaps(x['start'], x['end'], iv)]
            o['control_ms_overlap4b'] = stat(ov)
            o['control_ms_no_overlap4b'] = stat(nov)
            o['errors'] = sum(1 for x in rows for k in x['calls'] if k.get('error'))
            # 글 비교
            ref = {}
            for x in load(os.path.join(HERE, '..', 'results', 'v12_fast', f'v15b_{model}_test.jsonl')):
                ref[(x['kind'], x['run'], x['t_run'])] = x
            same = diff = 0
            dl = []
            for x in rows:
                r = ref.get((x['kind'], x['run'], x['t_run']))
                if r is None:
                    continue
                for f in (('summary',) if x['kind'] == 'summary' else ('public', 'control')):
                    if x['kind'] == 'status' and f == 'public' and not x.get('purpose'):
                        continue
                    if x.get(f) == r.get(f):
                        same += 1
                    else:
                        diff += 1
                        dl.append({'run': x['run'], 't': x['t_run'], 'field': f, 'together': x.get(f), 'alone': r.get(f)})
            o['text_same'], o['text_diff'] = same, diff
            o['text_diff_list'] = dl
            o['check_fail_control'] = sum(1 for x in sts if not x.get('check_control_ok'))
        out[tag] = o
    out['base_gpu'] = out.get('base', {}).get('gpu')
    json.dump(out, open(os.path.join(R, 'summary.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    for tag, o in out.items():
        if isinstance(o, dict) and 'window' in o:
            print(tag, json.dumps({k: v for k, v in o.items() if k != 'text_diff_list'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
