"""12/07 고침2(AI 노드 /rosout ERROR 따로) 오프라인 평가: 오늘 리허설 노드 기록(node_runs)으로
- AI 노드 ERROR 사건 수(사실 글 Event 줄로 들어간 것)·관제 요청 중 사실 글에 AI 줄이 있던 비율
- 나간 관제 LLM 문장에 AI 로그가 섞인 수(고침2를 켜면 0이 돼야 함: 사실 글에 그 줄이 없음)
- 'AI 처리 지연' 상태를 core.LiveEngine.ai_state 규칙(최근 30초 ERROR)으로 다시 돌린 구간 — 녹화 재생(카메라) 시각과 비교
  python offline_ai.py <node_runs.jsonl> <t0.txt> <outputs.jsonl> [--until 1200]
"""
import json
import re
import sys

AI = ('amr_vision', 'ipc_vlm', 'event_translator', 'jetson_vlm', 'jetson_objects', 'jetson_situation', 'vlm_', 'camera')
LEAK = re.compile(r'amr_vision|ipc_vlm|ValueError|CameraInfo|Traceback|stale', re.I)


def main():
    a = sys.argv[1:]
    until = float(a[a.index('--until') + 1]) if '--until' in a else 1e9
    r = [json.loads(l) for l in open(a[0], encoding='utf-8')][-1]
    t0 = float(open(a[1]).read().split()[0])
    out = [json.loads(l) for l in open(a[2], encoding='utf-8') if l.strip()]
    st0 = [json.loads(o['data']) for o in out if o['topic'] == '/amr/status/text'][:20]
    off = st0[5]['stamp'] / 1e9 - st0[5]['t'] - t0  # 노드 t → 시나리오 초
    tu = until - off
    ev = [e for e in r['events'] if e['kind'] == 'error' and str(e.get('detail', '')).startswith(AI) and e['t'] <= tu]
    L = [x for x in r['llm'] if x.get('kind') == 'status' and x.get('facts') and x['t_start'] <= tu]
    with_ai = [x for x in L if any(l.startswith('Event') and ': ' in l and l.split(': ', 1)[1].startswith(AI) for l in x['facts'].split('\n'))]
    S = [s for s in r['status'] if s['t'] <= tu and s['mode'] == 'llm']
    leak = [s['text'] for s in S if LEAK.search(s['text'])]
    # AI 처리 지연 상태 다시 돌리기(1초 칸)
    times = sorted(e['t'] for e in ev)
    spans, on = [], None
    T = int(min(tu, r['status'][-1]['t'])) + 1
    for s in range(T):
        d = any(s - 30 <= t <= s for t in times)
        if d and on is None:
            on = s
        elif not d and on is not None:
            spans.append((round(on + off), round(s + off)))
            on = None
    if on is not None:
        spans.append((round(on + off), round(T + off)))
    kinds = {}
    for e in ev:
        k = re.sub(r'\d+(\.\d+)?', '#', e['detail'])[:70]
        kinds[k] = kinds.get(k, 0) + 1
    res = {'ai_error_events': len(ev), 'kinds': kinds, 'control_requests': len(L), 'requests_with_ai_line': len(with_ai),
           'llm_status_texts': len(S), 'llm_texts_with_ai_log': len(leak), 'leak_examples': leak[:5],
           'ai_delay_spans_scen_s': spans, 'ai_delay_total_s': sum(b - a for a, b in spans)}
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
