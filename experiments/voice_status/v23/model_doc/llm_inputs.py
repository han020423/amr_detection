"""12/08 모델 문서용: 예시마다 LLM에 실제로 들어간 입력(B′)을 노드와 같은 함수로 다시 만든다.
  python llm_inputs.py <결과 폴더>    (io_examples/llm_examples.json을 읽어 llm_inputs.json·llm_prompts.json을 씀)
- 관제·주변: amr_status_voice.writer23.Writer23('v23_bprime').calls(사실 글, 안내 종류) — 노드가 LLM에 보내는 것과 같다.
  관제 = 지시문 + 예시(고정 4 + 골라 넣은 2) + 사용자 글(④ 문장형 사실 글, D 줄 빼기·★ 표시). 주변 = 주변 지시문 + 예시 1 + 주변용 사실 줄.
- 요약: check23.summary_write와 같음(SYS21 + 예시 2 + '[Facts]' + 사실 줄).
지시문 전문은 llm_prompts.json에 한 번만.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', '..', '..', 'ros_ws', 'src', 'amr_status_voice'))
from amr_status_voice import core, writer23  # noqa: E402


class _NoLLM:
    name = 'none'

    def chat(self, *a, **k):
        raise RuntimeError('쓰지 않음')


def first_line(u):
    t = u.replace('[Facts]\n', '').strip().split('\n')
    return ' / '.join(t[:3])[:200]


def calls_view(w, facts, purpose):
    out = {}
    for name, sys_, user, shots, mt in w.calls(facts, purpose):
        out[name] = {'system_ref': name, 'user': user, 'max_tokens': mt, 'n_examples': len(shots),
                     'examples': [{'user_head': first_line(u), 'answer': a} for u, a in shots]}
    return out


def main():
    R = sys.argv[1]
    ex = json.load(open(os.path.join(R, 'io_examples', 'llm_examples.json'), encoding='utf-8'))
    w = writer23.Writer23(_NoLLM(), 'v23_bprime', True, writer23.PublicCache(0))
    prompts = {}
    res = {}
    for case, d in ex.items():
        r = {'model': d['model']}
        if 'control' in d:
            c = calls_view(w, d['control']['input_facts'], None)
            r['control'] = {'engine_facts': d['control']['input_facts'], 'llm_input': c['control'], 'output': d['control']['output_control']}
        if 'voice' in d:
            v = d['voice']
            c = calls_view(w, v['input_facts'], v['purpose'])
            r['voice'] = {'engine_facts': v['input_facts'], 'purpose': v['purpose'], 'llm_input': c['public'],
                          'output': v.get('output_public')}
        if 'summary' in d:
            s = d['summary']
            facts = '\n'.join(s['input_facts']) if isinstance(s['input_facts'], list) else s['input_facts']
            r['summary'] = {'engine_facts': facts, 'llm_input': {'system_ref': 'summary', 'user': '[Facts]\n' + facts, 'max_tokens': 120,
                                                                  'examples': [{'user_head': first_line(u), 'answer': a}
                                                                               for u, a in core.C23.summary_shots(True)]},
                            'output': s.get('output')}
        res[case] = r
    # 지시문 전문(한 번만): 관제·주변은 아무 사실 글로 calls를 불러 지시문만 꺼낸다
    any_facts = next(d['voice']['input_facts'] for d in ex.values() if 'voice' in d)
    for name, sys_, user, shots, mt in w.calls(any_facts, 'obstacle_stop'):
        prompts[name] = sys_
    prompts['summary'] = core.C23.SYS21
    json.dump(res, open(os.path.join(R, 'io_examples', 'llm_inputs.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(prompts, open(os.path.join(R, 'io_examples', 'llm_prompts.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    for case, r in res.items():
        print('=====', case, r['model'])
        for k in ('control', 'voice', 'summary'):
            if k in r:
                print('--', k, '| 예시', len(r[k]['llm_input']['examples']), '| 사용자 글:\n' + r[k]['llm_input']['user'][:900])
    print('지시문 길이', {k: len(v) for k, v in prompts.items()})


if __name__ == '__main__':
    main()
