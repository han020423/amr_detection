"""12/07 리허설 분석. python analyze_reh.py <노트북 결과 폴더(로컬로 받은 것)> <젯슨 결과 폴더> [--base <기준 노트북 폴더>] [--json out]
- 가짜 AMR 시나리오 사건 시각(벽시계 = t0 + 시나리오 초)과 노드 출력 토픽 받은 시각(outputs.jsonl)을 맞춰 주변 안내 늦음
- 노드 기록(node_runs.jsonl): 관제 LLM 요청 끝-시작(대기 포함), 틀 문장 이유, 판단 간격
- 젯슨: 남은 메모리 최소, GPU(GR3D) 평균, VLM 2B(responses)·4B(situation) 추론 시간 — 기준과 비교
"""
import argparse
import collections
import json
import os
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'v4'))


def scenario_events():
    """가짜 AMR 시나리오에서 말해야 할 사건 시각(시나리오 초): start·obstacle_stop·arrive·lift."""
    import scen4
    log = []
    orig_at, orig_halt = scen4.Run.at, scen4.Run.halt

    def at(self, t, **kv):
        log.append((round(t, 2), 'at', kv))
        return orig_at(self, t, **kv)

    def halt(self, t, **kv):
        log.append((round(t, 2), 'halt', kv))
        return orig_halt(self, t, **kv)
    scen4.Run.at, scen4.Run.halt = at, halt
    import scen_rehearsal as S
    S.build()
    scen4.Run.at, scen4.Run.halt = orig_at, orig_halt
    ev = []
    for t, what, kv in log:
        if what == 'halt' and kv.get('det') and kv['det'] != 'empty':
            ev.append((t, 'obstacle_stop', kv['det']))
        elif what == 'at' and kv.get('phase') == 'arrived':
            ev.append((t, 'arrive', ''))
        elif what == 'at' and kv.get('lift') in ('raising', 'lowering'):
            ev.append((t, 'lift', kv['lift']))
        elif what == 'at' and kv.get('det') == 'empty':
            ev.append((t, 'start', 'restart'))  # 정지가 풀리고 다시 출발
    # 출발: 경로 계산(planning) 뒤 처음 움직이는 시각 = planning 시각 + 3초
    for t, what, kv in log:
        if what == 'at' and kv.get('phase') == 'planning':
            ev.append((round(t + 3, 2), 'start', ''))
    return sorted(ev)


def load_jsonl(p):
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()] if os.path.exists(p) else []


def vlm_times(d):
    r2 = [x['inference_ms'] for x in load_jsonl(os.path.join(d, 'ipc', 'responses.jsonl')) if x.get('inference_ms')]
    r4 = [x['inference_ms'] for x in load_jsonl(os.path.join(d, 'ipc', 'situation.jsonl')) if x.get('inference_ms')]
    q = lambda v: (round(st.median(v)), round(sorted(v)[int(len(v) * .9)]), len(v)) if v else None  # noqa: E731
    return {'2B': q(r2), '4B': q(r4)}


def jetson_stats(jd, t0, t1):
    mem = []
    for l in open(os.path.join(jd, 'memlog.txt')):
        p = l.split()
        if len(p) == 2 and t0 <= float(p[0]) <= t1:
            mem.append(int(p[1]) / 1024 / 1024)
    gr = [int(m) for m in re.findall(r'GR3D_FREQ (\d+)%', open(os.path.join(jd, 'tegrastats.log')).read())]
    return {'mem_avail_min_gb': round(min(mem), 2) if mem else None, 'mem_avail_med_gb': round(st.median(mem), 2) if mem else None,
            'gpu_mean_pct': round(st.mean(gr), 1) if gr else None, 'gpu_n': len(gr)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('lap')
    ap.add_argument('jet')
    ap.add_argument('--base', default='')
    ap.add_argument('--json', default='')
    ap.add_argument('--until', type=float, default=1e9, help='시나리오 초까지만 셈(12/07 고침 판 20분 비교)')
    a = ap.parse_args()
    t0 = float(open(os.path.join(a.lap, 't0.txt')).read().split()[0])
    out = [o for o in load_jsonl(os.path.join(a.lap, 'outputs.jsonl')) if o['wall'] <= t0 + a.until + 15]
    voice = [o for o in out if o['topic'] == '/amr/voice/text']
    ev = [e for e in scenario_events() if e[0] <= a.until]
    res = {'t0': t0}
    # 주변 안내: 사건마다 같은 종류의 첫 안내(사건 뒤 10초 안)까지 늦음
    lat, miss = [], []
    used = set()
    for t, kind, det in ev:
        tw = t0 + t
        cand = [(i, o) for i, o in enumerate(voice) if i not in used and json.loads(o['data'])['kind'] == kind and tw - 0.5 <= o['wall'] <= tw + 10]
        if cand:
            i, o = cand[0]
            used.add(i)
            d = json.loads(o['data'])
            lat.append({'t': t, 'kind': kind, 'det': det, 'lat_s': round(o['wall'] - tw, 2), 'mode': d['mode'], 'text': d['text']})
        else:
            miss.append((t, kind, det))
    res['voice_wall'] = lat
    res['voice_wall_missing'] = miss
    # 노트북 WSL 시스템 시계가 튀어(600초에 약 7초) 벽시계 비교는 틀어진다 → 노드 단조 시계(voice t) 기준으로 다시 잰다.
    # 노드 t → 시나리오 초: 처음 상태 출력에서 (발행 stamp − t)를 잰 값(시작 직후엔 단조·시스템 시계가 같음). 가짜 AMR도 단조 시계로 보낸다.
    nr0 = load_jsonl(os.path.join(a.lap, 'node_runs.jsonl'))
    st0 = [json.loads(o['data']) for o in out if o['topic'] == '/amr/status/text'][:20]
    if nr0 and st0:
        off = st0[5]['stamp'] / 1e9 - st0[5]['t'] - t0
        vs = [dict(v, ts=round(v['t'] + off, 2)) for v in nr0[-1]['voice']]
        lat2, miss2, used2 = [], [], set()
        for t, kind, det in ev:
            cand = [(i, v) for i, v in enumerate(vs) if i not in used2 and v['kind'] == kind and t - 0.5 <= v['ts'] <= t + 10]
            if cand:
                i, v = cand[0]
                used2.add(i)
                lat2.append({'t': t, 'kind': kind, 'det': det, 'lat_s': round(v['ts'] - t, 2), 'mode': v['mode'], 'text': v['text'],
                             'wait_s': v.get('wait_s')})  # wait_s: 안내 요청 → 말함(노드 안 줄). lat_s − wait_s ≈ 사건 → 요청(감지)
            else:
                miss2.append((t, kind, det))
        res['voice'] = lat2
        res['voice_missing'] = miss2
        res['voice_dropped'] = nr0[-1].get('dropped')
    res['voice_extra'] = [json.loads(o['data']) | {'wall_rel': round(o['wall'] - t0, 1)} for i, o in enumerate(voice) if i not in used]
    # 노드 기록
    nr = load_jsonl(os.path.join(a.lap, 'node_runs.jsonl'))
    if nr:
        r = nr[-1]
        tu = a.until - (off if nr0 and st0 else 0)  # 시나리오 초 → 노드 t
        L = [x for x in r['llm'] if x.get('kind') == 'status' and x.get('t_start', 0) <= tu]
        span_min = min(a.until, max([x['t_start'] for x in L] or [1]) + (off if nr0 and st0 else 0)) / 60
        res['control_req_per30'] = round(len(L) / span_min * 30) if span_min > 0 else None
        res['voice_purpose_req'] = sum(1 for x in L if x.get('purpose'))
        # 관제 문장 갱신 늦음: 틀 문장(상태 바뀜·숫자 낡음)이 나온 뒤 같은 상태의 LLM 문장이 나오기까지(다른 틀이 끼면 그 틀부터 다시)
        S = [s for s in r['status'] if s['t'] <= tu]
        upd, pend = [], None
        for s in S:
            if s['mode'] == 'template' and pend is None:
                pend = s['t']
            elif s['mode'] == 'llm' and pend is not None:
                upd.append(s['t'] - pend)
                pend = None
        res['control_update_s'] = {'n': len(upd), 'med': round(st.median(upd), 2) if upd else None,
                                   'p90': round(sorted(upd)[int(len(upd) * .9)], 2) if upd else None}
        res['llm_status_share'] = round(sum(s['mode'] == 'llm' for s in S) / max(1, len(S)), 2)
        res['opts'] = {k: r.get(k) for k in ('prebuilt_used', 'gated_n', 'ai_errors_n')}
        V = [x for x in r['llm'] if x.get('kind') == 'voice' and x.get('t_start', 0) <= tu]  # 고침3 주변 따로 호출
        if V:
            w = [x['wait_running_ms'] for x in V if x.get('wait_running_ms') is not None]
            m = [x['llm_ms'] for x in V if x.get('llm_ms') is not None]
            res['voice_calls'] = {'n': len(V), 'wait_running_ms_med': st.median(w) if w else None, 'wait_running_ms_max': max(w) if w else None,
                                  'llm_ms_med': st.median(m) if m else None, 'reused': sum(bool(x.get('reused')) for x in V),
                                  'used': collections.Counter(x.get('used') for x in V),
                                  'check_fail': sum(1 for x in V if not (x.get('check_public') or {}).get('ok'))}
        res['prebuilt'] = r.get('prebuilt')
        dur = [x['t_done'] - x['t_start'] for x in L if x.get('t_done') is not None and x.get('t_start') is not None]
        res['llm'] = {'n': len(L), 'modes': collections.Counter(x.get('control_mode') for x in L),
                      'done_minus_start_med_s': round(st.median(dur), 2) if dur else None,
                      'p90_s': round(sorted(dur)[int(len(dur) * .9)], 2) if dur else None, 'max_s': round(max(dur), 2) if dur else None,
                      'over3': sum(d > 3 for d in dur), 'llm_ms_med': st.median([x['llm_ms'] for x in L if x.get('llm_ms')] or [0]),
                      'template_why': collections.Counter(str(x.get('check_control', {}).get('why') or x.get('error') or x.get('why'))[:60]
                                                          for x in L if x.get('control_mode') == 'template')}
        res['status_modes'] = collections.Counter(s['mode'] for s in r['status'])
        res['summaries'] = [(m['t'], m.get('mode'), m.get('out')) for m in r['summaries']]
        res['tick_gap_max_s'] = r.get('tick_gap_max_s')
        res['recv'] = r.get('recv')
    res['outputs_count'] = collections.Counter(o['topic'] for o in out)
    span = (t0, max([o['wall'] for o in out] or [t0]))
    res['jetson'] = jetson_stats(a.jet, *span)
    res['vlm'] = vlm_times(a.lap)
    if a.base:
        res['vlm_base'] = vlm_times(a.base)
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str)[:20000])
    if a.json:
        json.dump(res, open(a.json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=str)


if __name__ == '__main__':
    main()
