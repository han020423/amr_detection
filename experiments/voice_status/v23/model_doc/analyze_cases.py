"""12/08 모델 성능 문서 측정 분석: 경우 × 모델 표(json·csv).
  python analyze_cases.py <결과 폴더 results/model_doc_20261208>
폴더 안: run_cases.log, lap_<경우>/(runs.log, t0.txt, node_runs.jsonl, outputs.jsonl, ipc/*.jsonl), jet_<경우>/(memlog.txt, tegrastats.log)
- VLM 2B: 물체 이름 묻기 한 번(raw_calls inference_ms), 프레임→결과(frame_to_output_ms, 2B를 부른 프레임만)
- VLM 4B: 한 번 추론(inference_ms), 젯슨 안 전체(queue+추론, jetson_total_ms), 막힘 시작→설명(막힘 첫 기록 → 사진 시각 + jetson_total_ms)
- LLM: 관제·주변·요약 호출 한 번(ms), 사건→주변 안내(노드 단조 시계, 출발·도착·리프트로 보정), 관제 요청→답(done−start)
- 젯슨: 남은 메모리(올리기 전·올린 뒤·실행 중 최소), GPU(GR3D) 평균·최대(실행 10분 구간)
"""
import csv
import json
import os
import re
import statistics as st
import sys
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'rehearsal'))
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'v4'))


def q(v):
    v = [x for x in v if x is not None]
    if not v:
        return None
    s = sorted(v)
    return {'n': len(v), 'med': round(st.median(s), 1), 'p90': round(s[int(len(s) * .9)] if len(s) > 1 else s[0], 1), 'max': round(s[-1], 1)}


def jl(p):
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()] if os.path.exists(p) else []


def mem_log(log):
    out = {}
    for l in open(log, encoding='utf-8'):
        m = re.match(r'\S+ CASE (\S+)', l)
        if m:
            cur = m.group(1)
            out[cur] = {}
        m = re.search(r'(mem0|mem_up) (\d+)MB', l)
        if m:
            out[cur][m.group(1)] = int(m.group(2))
        m = re.search(r'vlm (\S+) up (\d+)MB', l)
        if m:
            out[cur]['after_vlm'] = int(m.group(2))
        m = re.search(r'llm (\S+) up (\d+)MB', l)
        if m:
            out[cur]['after_llm'] = int(m.group(2))
    return out


def jetson(jd, t0, t1):
    mem = [int(p[1]) / 1024 for p in (l.split() for l in open(os.path.join(jd, 'memlog.txt'))) if len(p) == 2 and t0 <= float(p[0]) <= t1]
    gr = []
    for l in open(os.path.join(jd, 'tegrastats.log'), errors='ignore'):
        m = re.match(r'(\d\d-\d\d-\d{4} \d\d:\d\d:\d\d)', l)
        g = re.search(r'GR3D_FREQ (\d+)%', l)
        if not g:
            continue
        if m:
            ts = datetime.strptime(m.group(1), '%m-%d-%Y %H:%M:%S').timestamp()
            if not t0 <= ts <= t1:
                continue
        gr.append(int(g.group(1)))
    return {'mem_avail_min_mb': round(min(mem)) if mem else None, 'gpu_mean_pct': round(st.mean(gr), 1) if gr else None,
            'gpu_max_pct': max(gr) if gr else None, 'gpu_n': len(gr)}


def vlm(ld):
    R = jl(os.path.join(ld, 'ipc', 'responses.jsonl'))
    calls = [c.get('inference_ms') for r in R for c in (r.get('raw_calls') or [])]
    frames = [r.get('frame_to_output_ms') for r in R if r.get('raw_calls')]
    S = [s for s in jl(os.path.join(ld, 'ipc', 'situation.jsonl')) if s.get('success')]
    B = jl(os.path.join(ld, 'ipc', 'block.jsonl'))
    first = {}
    for b in B:
        if b.get('block_id') is not None and b.get('state') != 'clear':
            first.setdefault(b['block_id'], b['stamp_ns'])
    # 막힘 id마다 첫 4B 결과만. 막힘 시작(caution 첫 기록) → 설명 = A(IPC 막힘 확정 기다림, 사진은 확정 순간) + 젯슨 전체(대기+추론+그 밖)
    firsts, seen = [], set()
    for s in S:
        if s.get('block_id') in first and s.get('photo_moment') == 'block' and s['block_id'] not in seen:
            seen.add(s['block_id'])
            firsts.append(s)
    blk = [((s['stamps_ns'][-1] - first[s['block_id']]) / 1e6 + s['jetson_total_ms']) for s in firsts]
    parts = {'A_ipc_confirm_ms': q([(s['stamps_ns'][-1] - first[s['block_id']]) / 1e6 for s in firsts]),
             'B_wait_running_4b_ms': q([s.get('queue_ms') or 0 for s in firsts]),
             'C_infer_block_ms': q([s['inference_ms'] for s in firsts]),
             'D_other_jetson_ms': q([s['jetson_total_ms'] - (s.get('queue_ms') or 0) - s['inference_ms'] for s in firsts])}
    confirmed = [s['jetson_total_ms'] for s in firsts]
    out = {}
    if calls:
        out['vlm2b'] = {'call_ms': q(calls), 'frame_to_result_ms': q(frames), 'frames_with_call': len(frames)}
    if S:
        out['vlm4b'] = {'infer_ms': q([s['inference_ms'] for s in S]), 'jetson_total_ms': q([s['jetson_total_ms'] for s in S]),
                        'block_to_desc_ms': q(blk), 'block_confirmed_to_desc_ms': q(confirmed), 'block_parts': parts,
                        'regular_wait_running_4b_ms': q([s.get('queue_ms') or 0 for s in S if s.get('block_id') is None]),
                        'calls': len(S)}
    return out


def llm(ld):
    nr = jl(os.path.join(ld, 'node_runs.jsonl'))
    if not nr or nr[-1].get('model') in (None, 'none'):
        return {}
    r = nr[-1]
    L = r['llm']
    ctl = [c['ms'] for x in L if x.get('kind') == 'status' for c in x.get('calls', []) if c.get('call') == 'control']
    pub = [c['ms'] for x in L if x.get('kind') == 'status' for c in x.get('calls', []) if c.get('call') == 'public' and not c.get('reused')]
    pub += [x['llm_ms'] for x in L if x.get('kind') == 'voice' and not x.get('reused') and x.get('llm_ms')]
    summ = [m.get('ms') or m.get('llm_ms') for m in r['summaries'] if m.get('mode') == 'llm']
    dur = [x['t_done'] - x['t_start'] for x in L if x.get('kind') == 'status' and x.get('t_done') is not None]
    return {'model': r.get('model'), 'control_call_ms': q(ctl), 'public_call_ms': q(pub), 'summary_call_ms': q(summ),
            'control_request_to_answer_s': q(dur), 'control_requests': len(dur),
            'voice_calls': sum(1 for x in L if x.get('kind') == 'voice')}


def voice(ld, jd):
    """사건→주변 안내(노드 단조 시계, 출발·도착·리프트 감지로 벽시계 튐 보정)."""
    import subprocess
    p = os.path.join(ld, '_a.json')
    subprocess.run([sys.executable, os.path.join(HERE, '..', 'rehearsal', 'analyze_reh.py'), ld, jd, '--until', '590', '--json', p],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if not os.path.exists(p):
        return {}
    a = json.load(open(p, encoding='utf-8'))
    V = a.get('voice') or []
    if not V:
        return {}
    c = st.median([x['lat_s'] - x['wait_s'] for x in V if x['kind'] != 'obstacle_stop'] or [0.02]) - 0.02
    lat = [x['lat_s'] - c for x in V]
    return {'event_to_voice_s': q(lat), 'voice_got': len(V), 'voice_events': len(V) + len(a.get('voice_missing') or []),
            'voice_llm': sum(x['mode'] == 'llm' for x in V), 'control_req_per30': a.get('control_req_per30'),
            'within_1_5s': sum(l <= 1.5 for l in lat)}


def main():
    R = sys.argv[1]
    mem = mem_log(os.path.join(R, 'run_cases.log'))
    old = json.load(open(os.path.join(R, 'cases.json'), encoding='utf-8')) if os.path.exists(os.path.join(R, 'cases.json')) else {}
    res = {}
    for case in sorted(mem):
        if old.get(case, {}).get('verdict'):  # ⑦처럼 사실만 남긴 경우는 그대로
            res[case] = old[case]
            continue
        ld, jd = os.path.join(R, 'lap_' + case), os.path.join(R, 'jet_' + case)
        if not os.path.exists(os.path.join(ld, 't0.txt')):
            continue
        t0 = float(open(os.path.join(ld, 't0.txt')).read().split()[0])
        d = {'mem': mem[case], 'jetson': jetson(jd, t0, t0 + 600)}
        d.update(vlm(ld))
        lm = llm(ld)
        if lm:
            d['llm'] = lm
            d['llm'].update(voice(ld, jd))
        res[case] = d
    json.dump(res, open(os.path.join(R, 'cases.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    rows = []
    for case, d in res.items():
        for model in ('vlm2b', 'vlm4b', 'llm'):
            if model not in d:
                continue
            m = d[model]
            main_q = m.get('call_ms') or m.get('infer_ms') or m.get('control_call_ms')
            rows.append({'case': case, 'model': model if model != 'llm' else m.get('model'), 'n': (main_q or {}).get('n'),
                         'med_ms': (main_q or {}).get('med'), 'p90_ms': (main_q or {}).get('p90'), 'max_ms': (main_q or {}).get('max'),
                         'event_to_result': json.dumps(m.get('frame_to_result_ms') or m.get('block_to_desc_ms') or m.get('event_to_voice_s')),
                         'mem0_mb': d['mem'].get('mem0'), 'mem_up_mb': d['mem'].get('mem_up'), 'mem_min_mb': d['jetson']['mem_avail_min_mb'],
                         'gpu_mean': d['jetson']['gpu_mean_pct'], 'gpu_max': d['jetson']['gpu_max_pct']})
    with open(os.path.join(R, 'cases.csv'), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(json.dumps(res, ensure_ascii=False, indent=1)[:6000])


if __name__ == '__main__':
    main()
