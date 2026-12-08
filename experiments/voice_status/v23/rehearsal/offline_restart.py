"""12/08 ③ "다시 출발" 안내 빠짐 오프라인 확인(리허설 노드 기록 node_runs).
지금 규칙: 정지 안내(우선 3)가 기다리는 중에 출발 안내(우선 4)가 오면 버린다(lower_than_pending).
바꾼 규칙(안): 버리지 않고 정지 안내 뒤에 세워 두고, 말할 차례에 아직 주행 중이면 낸다(같은 글 10초 안이면 지금처럼 버림).
기록의 사건(start/stop/arrive)과 안내 시각으로 흉내 낸다(노드 t 기준):
  말할 시각 = max(정지 안내가 끝나는 시각(말함 + 글자수×0.07초) 또는 버려진 시각, 출발 요청 + 출발 문장 준비 시간)
  출발 문장 준비 = 그 판 출발 안내의 요청→말함 중앙값
  python offline_restart.py 이름=<node_runs.jsonl> ... [--until 노드t]
"""
import json
import statistics as st
import sys

SPEECH = 0.07


def drive_at(events, t):
    last = None
    for e in events:
        if e['t'] <= t and e['kind'] in ('start', 'stop', 'arrive'):
            last = e['kind']
    return last


def run(path, until):
    r = [json.loads(l) for l in open(path, encoding='utf-8') if l.strip()][-1]
    ev = sorted(r['events'], key=lambda e: e['t'])
    V = [v for v in r['voice'] if v['t'] <= until]
    D = [d for d in r['dropped'] if d['t'] <= until]
    prep = st.median([v['wait_s'] for v in V if v['kind'] == 'start'] or [0.7])
    revived, still_drop = [], []
    for d in D:
        if d['kind'] != 'start' or not d['why'].startswith('lower_than_pending'):
            continue
        # 기다리던 정지 안내가 어떻게 끝났나: 그 뒤 처음 말한 정지 안내 또는 버려진 정지 안내
        sv = [v for v in V if v['kind'] == 'obstacle_stop' and v['t'] >= d['t'] - 15 and v['t'] - v['wait_s'] <= d['t']]
        sd = [x for x in D if x['kind'] == 'obstacle_stop' and x['t'] >= d['t']]
        if sv:
            end = sv[0]['t'] + len(sv[0]['text']) * SPEECH
            how = 'spoken'
        elif sd:
            end, how = sd[0]['t'], 'stop_dropped'
        else:
            end, how = d['t'], '?'
        t_sp = max(end, d['t'] + prep)
        moving = drive_at(ev, t_sp) == 'start'
        last_start = max([v['t'] for v in V if v['kind'] == 'start' and v['t'] <= t_sp] or [-1e9])
        same10 = t_sp - last_start < 10
        rec = {'t_drop': d['t'], 'stop_voice': how, 't_speak': round(t_sp, 1), 'moving': moving, 'same_text_10s': same10,
               'gap_after_stop_voice_s': round(t_sp - sv[0]['t'], 1) if sv else None}
        (revived if moving and not same10 else still_drop).append(rec)
    # 시끄러움: 지금 말한 "멈춤→출발" 쌍(정지 안내 뒤 20초 안 출발 안내)과 바꾼 뒤 늘어나는 쌍
    pairs = []
    for i, v in enumerate(V):
        if v['kind'] == 'obstacle_stop':
            nxt = [w for w in V[i + 1:] if w['kind'] == 'start' and w['t'] - v['t'] <= 20]
            if nxt:
                pairs.append(round(nxt[0]['t'] - v['t'], 1))
    pairs_new = pairs + [x['gap_after_stop_voice_s'] for x in revived if x['gap_after_stop_voice_s'] is not None]
    span = min(until, max([v['t'] for v in V] or [1])) / 60
    per30 = lambda n: round(n / span * 30, 1)  # noqa: E731
    n_ev = sum(1 for e in ev if e['kind'] in ('start', 'stop', 'arrive') and e['t'] <= until)
    return {'span_min': round(span, 1), 'robot_events': n_ev, 'voices': len(V), 'start_drops': len(revived) + len(still_drop),
            'revived': len(revived), 'still_dropped': still_drop, 'revived_detail': revived,
            'stop_then_start_pairs_before': len(pairs), 'gaps_before_s': sorted(pairs),
            'stop_then_start_pairs_after': len(pairs_new), 'gaps_after_s': sorted(pairs_new),
            'voices_per30_before': per30(len(V)), 'voices_per30_after': per30(len(V) + len(revived))}


def main():
    a = sys.argv[1:]
    until = float(a[a.index('--until') + 1]) if '--until' in a else 1e9
    for x in a:
        if '=' in x:
            name, p = x.split('=', 1)
            print(name, json.dumps(run(p, until), ensure_ascii=False))


if __name__ == '__main__':
    main()
