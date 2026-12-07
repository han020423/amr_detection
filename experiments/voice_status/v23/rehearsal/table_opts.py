"""12/07 고침 판 표: analyze_reh.py --json 결과 여러 개를 기준값과 한 표로. python table_opts.py 이름=결과.json ..."""
import json
import statistics as st
import sys


def row(name, r, base4):
    v = r.get('voice', [])
    lat = [x['lat_s'] for x in v]
    n_ev = len(v) + len(r.get('voice_missing', []))
    vl = r['vlm']['4B'][0] if r['vlm'].get('4B') else None
    vc = r.get('voice_calls') or {}
    return {'판': name, '주변 ≤1.5s': f"{sum(x <= 1.5 for x in lat)}/{n_ev}", '주변 중앙·최대 s': f"{st.median(lat):.1f}·{max(lat):.1f}" if lat else '-',
            '빠진 안내': len(r.get('voice_missing', [])), 'LLM 주변': sum(x['mode'] == 'llm' for x in v),
            '관제 p90 s': r['llm']['p90_s'], '관제 요청/30분': r.get('control_req_per30'),
            '관제 갱신 중앙·p90 s': f"{r['control_update_s']['med']}·{r['control_update_s']['p90']}",
            '젯슨 남은 최소 GB': r['jetson']['mem_avail_min_gb'], 'VLM 4B 배': round(vl / base4, 2) if vl else None,
            '주변 호출 기다림 중앙·최대 ms': f"{vc.get('wait_running_ms_med')}·{vc.get('wait_running_ms_max')}" if vc else '-'}


def main():
    rows = []
    for a in sys.argv[1:]:
        name, p = a.split('=', 1)
        r = json.load(open(p, encoding='utf-8'))
        base4 = r['vlm_base']['4B'][0]
        rows.append(row(name, r, base4))
    keys = list(rows[0])
    print('| ' + ' | '.join(keys) + ' |')
    print('|' + '---|' * len(keys))
    for x in rows:
        print('| ' + ' | '.join(str(x[k]) for k in keys) + ' |')


if __name__ == '__main__':
    main()
