"""주변 안내 늦음(노드 기록 없이): 관제 상태 토픽에 사건이 처음 보인 노드 시각 → 주변 안내 노드 시각(12/15).
노드 기록(dump_path)이 없는 표준 설정 실행과, 시나리오 시계가 벽시계와 어긋난 실행에서도 같은 방법으로 비교하려고 쓴다.
python voice_lag_status.py <outputs.jsonl> [<outputs.jsonl> ...]
- 정지(obstacle_stop): 관제 문장에 'stopped'가 처음 나온 시각, 출발(start): 'driving'/'moving', 도착: 'arrived', 리프트: 'lift'(올림·내림).
- 같은 사건의 관제 문장은 앞 주변 안내 뒤에서 찾는다(앞 안내보다 늦게 처음 보인 것).
"""
import json
import statistics as st
import sys

KEY = {'obstacle_stop': ('stopped',), 'start': ('driving', 'moving'), 'arrive': ('arrived',), 'lift': ('raising', 'lowering', 'lift is')}


def lags(path):
    msgs = []
    for l in open(path, encoding='utf-8'):
        r = json.loads(l)
        if r['topic'] in ('/amr/status/text', '/amr/voice/text'):
            d = json.loads(r['data'])
            msgs.append((d['t'], r['topic'], d))
    msgs.sort(key=lambda x: x[0])
    out, prev_voice_t, last_state = [], -1e9, None
    first_seen = {}
    for t, tp, d in msgs:
        if tp == '/amr/status/text':
            low = d['text'].lower()
            for k, words in KEY.items():
                if any(w in low for w in words) and k not in first_seen:
                    first_seen[k] = t
            # 상태가 바뀌면 그 종류의 "처음 보임"을 새로 잡게 다른 종류는 지움
            for k, words in KEY.items():
                if not any(w in low for w in words):
                    first_seen.pop(k, None)
        else:
            k = d['kind']
            if k in first_seen and first_seen[k] >= prev_voice_t - 0.05:
                out.append((k, round(t - first_seen[k], 2), d.get('mode_ko')))
            prev_voice_t = t
    return out


def main():
    for p in sys.argv[1:]:
        L = lags(p)
        a = [x[1] for x in L]
        s = [x[1] for x in L if x[0] == 'obstacle_stop']
        print(p, '안내', len(L), '중앙 %.2f 최대 %.2f ≤1.5초 %d' % (st.median(a), max(a), sum(x <= 1.5 for x in a)) if a else '',
              '| 정지', len(s), ('중앙 %.2f' % st.median(s)) if s else '', s)


if __name__ == '__main__':
    main()
