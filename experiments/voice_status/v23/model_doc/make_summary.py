"""cases.json → summary.md(경우 × 모델 표, 따로 대비 같이 배수)·summary.csv. python make_summary.py <결과 폴더>"""
import csv
import json
import os
import sys

NAMES = {'c1_vlm2b': '① VLM 2B만', 'c2_vlm4b': '② VLM 4B만', 'c3_llm17': '③ LLM 1.7B만', 'c4_llm4b': '④ LLM 4B만',
         'c5_vlm2b4b': '⑤ VLM 2B+4B(지금 운영)', 'c6_all17': '⑥ VLM 2B+4B+LLM 1.7B(배치안)', 'c7_all4b': '⑦ VLM 2B+4B+LLM 4B'}
SOLO = {'vlm2b': 'c1_vlm2b', 'vlm4b': 'c2_vlm4b', 'llm17': 'c3_llm17', 'llm4b': 'c4_llm4b'}


def g(d, *ks):
    for k in ks:
        d = (d or {}).get(k)
    return d


def fmt(qd, unit=1.0, nd=0):
    if not qd:
        return '—'
    f = (lambda v: f'{v / unit:.{nd}f}')
    return f"{f(qd['med'])} / {f(qd['p90'])} / {f(qd['max'])}"


def main():
    R = sys.argv[1]
    C = json.load(open(os.path.join(R, 'cases.json'), encoding='utf-8'))
    rows = []
    for case in NAMES:
        d = C.get(case)
        if not d:
            continue
        mem = d['mem']
        if d.get('verdict'):  # ⑦: 시간은 재지 않고 사실만(사용자 결정 12/08)
            rows.append({'경우': NAMES[case], '모델': 'VLM 2B+4B + LLM 4B', '한 번(ms) 중앙/90%/최대': '— (not measured)', '호출 수(10분)': '—',
                         '사건→결과': d['verdict'], '따로 대비 배수': '—',
                         '젯슨 남은 메모리 올리기 전→올린 뒤→실행 중 최소(GB)': d['mem_text'], 'GPU 평균·최대(%)': '—'})
            continue
        base = {'경우': NAMES[case], '젯슨 남은 메모리 올리기 전→올린 뒤→실행 중 최소(GB)':
                f"{mem.get('mem0', 0) / 1024:.2f} → {mem.get('mem_up', 0) / 1024:.2f} → {(d['jetson']['mem_avail_min_mb'] or 0) / 1024:.2f}",
                'GPU 평균·최대(%)': f"{d['jetson']['gpu_mean_pct']} · {d['jetson']['gpu_max_pct']}"}
        if 'vlm2b' in d:
            m = d['vlm2b']
            solo = g(C, SOLO['vlm2b'], 'vlm2b', 'call_ms', 'med')
            rows.append({**base, '모델': 'VLM 2B', '한 번(ms) 중앙/90%/최대': fmt(m['call_ms']), '호출 수(10분)': m['call_ms']['n'],
                         '사건→결과': 'Frame→result (ms) ' + fmt(m['frame_to_result_ms']),
                         '따로 대비 배수': f"{m['call_ms']['med'] / solo:.2f}" if solo else '—'})
        if 'vlm4b' in d:
            m = d['vlm4b']
            solo = g(C, SOLO['vlm4b'], 'vlm4b', 'infer_ms', 'med')
            rows.append({**base, '모델': 'VLM 4B', '한 번(ms) 중앙/90%/최대': fmt(m['infer_ms']), '호출 수(10분)': m['calls'],
                         '사건→결과': ('Block start→description (s) ' + fmt(m['block_to_desc_ms'], 1000, 1)
                                    + f" = IPC confirm {m['block_parts']['A_ipc_confirm_ms']['med'] / 1000:.1f} + wait for running 4B {m['block_parts']['B_wait_running_4b_ms']['med'] / 1000:.1f}"
                                    + f" + infer {m['block_parts']['C_infer_block_ms']['med'] / 1000:.1f} + other {m['block_parts']['D_other_jetson_ms']['med'] / 1000:.1f} (medians);"
                                    + ' block confirmed→description (s) ' + fmt(m['block_confirmed_to_desc_ms'], 1000, 1)),
                         '따로 대비 배수': f"{m['infer_ms']['med'] / solo:.2f}" if solo else '—'})
        if 'llm' in d:
            m = d['llm']
            key = 'llm17' if '1.7B' in m['model'] else 'llm4b'
            solo = g(C, SOLO[key], 'llm', 'control_call_ms', 'med')
            rows.append({**base, '모델': 'LLM 1.7B' if key == 'llm17' else 'LLM 4B',
                         '한 번(ms) 중앙/90%/최대': f"Control {fmt(m['control_call_ms'])}; voice {fmt(m['public_call_ms'])}; summary {fmt(m['summary_call_ms'])}",
                         '호출 수(10분)': f"Control {m['control_requests']}, voice {m['voice_calls']}",
                         '사건→결과': f"Event→voice (s) {fmt(m.get('event_to_voice_s'), 1, 1)} (within 1.5 s: {m.get('within_1_5s')}/{m.get('voice_events')}); "
                                    f"control request→answer (s) {fmt(m['control_request_to_answer_s'], 1, 1)}",
                         '따로 대비 배수': f"{m['control_call_ms']['med'] / solo:.2f}" if solo else '—'})
    keys = ['경우', '모델', '한 번(ms) 중앙/90%/최대', '호출 수(10분)', '사건→결과', '따로 대비 배수', '젯슨 남은 메모리 올리기 전→올린 뒤→실행 중 최소(GB)', 'GPU 평균·최대(%)']
    with open(os.path.join(R, 'summary.csv'), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    md = ['| ' + ' | '.join(keys) + ' |', '|' + '---|' * len(keys)] + ['| ' + ' | '.join(str(r[k]) for k in keys) + ' |' for r in rows]
    open(os.path.join(R, 'summary.md'), 'w', encoding='utf-8').write('\n'.join(md) + '\n')
    print('\n'.join(md))


if __name__ == '__main__':
    main()
