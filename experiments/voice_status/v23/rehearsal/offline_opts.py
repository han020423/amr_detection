"""12/07 고침 1·2 오프라인 추정: 오늘 리허설 s1 관제 LLM 요청(node_runs llm)의 사실 글을 앞 요청과 비교해
무엇이 바뀌어 다시 불렀는지 나누고, 고침을 켰다면 남을 요청 수를 어림한다(실제 엔진 재실행 아님: 원시 메시지가 없어서).
  python offline_opts.py <node_runs.jsonl> [--until 1200]
- 사람: 'People nearby' 줄(수·거리)만 바뀜 → 고침1 디바운스 대상(수 2초 유지·거리 1m 경계 규칙을 줄 값에 그대로 적용)
- AI: AI 노드 Event 줄만 바뀜 → 고침2 대상
- 숫자만: 같은 줄인데 숫자(정지 초·남은 거리 등)만 바뀜 → 고침1 최소 간격 5초 대상(큰 상태가 같으면)
- 주변 안내 기다림이 붙은 요청(purpose)은 늘 남김
"""
import json
import re
import sys

AI = re.compile(r'^Event .*: (amr_vision|ipc_vlm|event_translator|jetson_|vlm_|camera)')
MAJOR = ('Drive state', 'Stop reason', 'Obstacle', 'Battery', 'Faults', 'Lift')


def parse(facts):
    d = {'people': None, 'ai': [], 'other': [], 'major': []}
    for l in facts.split('\n'):
        if l.startswith('People nearby'):
            m = re.match(r'People nearby: (\d+)(?:, nearest ([\d.]+) m)?', l)
            d['people'] = (int(m.group(1)), float(m.group(2)) if m.group(2) else None) if m else l
        elif AI.match(l):
            d['ai'].append(re.sub(r'\d+ s ago', '', l))
        elif l.startswith('Event'):
            d['other'].append(re.sub(r'\d+ s ago', '', l))
        else:
            d['other'].append(re.sub(r'\d+(\.\d+)?', '#', l))
            if l.startswith(MAJOR):
                k = re.sub(r' for \d+ s|, \d+%| [\d.]+ m', '', l)
                d['major'].append(k)
    return d


def main():
    a = sys.argv[1:]
    until = float(a[a.index('--until') + 1]) if '--until' in a else 1e9
    r = [json.loads(l) for l in open(a[0], encoding='utf-8')][-1]
    L = [x for x in r['llm'] if x.get('kind') == 'status' and x.get('facts') and x['t_start'] <= until]
    t_last = None
    cnt = {'all': len(L), 'voice': 0, 'people_only': 0, 'ai_only': 0, 'people_or_ai_only': 0, 'gap5_minor': 0}
    keep = {'1': 0, '2': 0, '12': 0}
    prev = None
    last_kept = {'1': -1e9, '2': -1e9, '12': -1e9}
    for x in L:
        d = parse(x['facts'])
        t = x['t_start']
        if x.get('purpose'):
            cnt['voice'] += 1
            for k in keep:
                keep[k] += 1
                last_kept[k] = t
            prev = d
            continue
        if prev is None:
            for k in keep:
                keep[k] += 1
                last_kept[k] = t
            prev = d
            continue
        same_other = d['other'] == prev['other']
        p_ch = d['people'] != prev['people']
        if isinstance(d['people'], tuple) and isinstance(prev['people'], tuple):
            c1, m1 = d['people']
            c0, m0 = prev['people']
            p_big = c1 != c0 or (m1 is not None and m0 is not None and (m1 < 1.0) != (m0 < 1.0))
        else:
            p_big = p_ch
        ai_ch = d['ai'] != prev['ai']
        major_same = d['major'] == prev['major']
        people_only = same_other and not ai_ch and p_ch
        ai_only = same_other and not p_ch and ai_ch
        cnt['people_only'] += people_only
        cnt['ai_only'] += ai_only
        cnt['people_or_ai_only'] += same_other and (p_ch or ai_ch)
        # 고침1: 사람 줄만 작게 바뀐 요청은 빠짐(수 변화는 2초 유지 규칙을 여기선 '바뀐 수'로만 어림), 큰 상태 같고 5초 안이면 빠짐
        drop1 = (same_other and not ai_ch and p_ch and not p_big) or (major_same and t - last_kept['1'] < 5)
        drop2 = same_other and not p_ch and ai_ch
        drop12 = (same_other and (p_ch and not p_big or ai_ch) and not (p_ch and p_big)) or (major_same and t - last_kept['12'] < 5)
        for k, dr in (('1', drop1), ('2', drop2), ('12', drop12)):
            if not dr:
                keep[k] += 1
                last_kept[k] = t
        cnt['gap5_minor'] += major_same and (t_last is not None and t - t_last < 5)
        t_last = t
        prev = d
    span = min(until, max(x['t_start'] for x in L)) / 60
    per30 = lambda n: round(n / span * 30)  # noqa: E731
    print(json.dumps({'span_min': round(span, 1), 'requests': cnt, 'per30': {'base': per30(len(L)), '+1': per30(keep['1']),
                      '+2': per30(keep['2']), '+1+2': per30(keep['12'])}}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
