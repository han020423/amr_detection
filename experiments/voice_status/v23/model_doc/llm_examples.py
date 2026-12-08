"""12/08 모델 문서용 LLM 입력·출력 예시(실제 측정 기록 node_runs에서). python llm_examples.py <결과 폴더> <경우>...
- 관제+주변: 주변 안내를 같이 만든 요청 하나(사실 글 → 관제 문장·주변 문장), 관제만 요청 하나
- 요약: 도착 요약 하나(사실 줄 → 요약 문장)
- 같은 입력 비교: 1.7B 판의 관제 사실 글을 4B 판 기록에서 같은 종류 순간으로 찾지 않고, 각 판의 대표를 그대로 보인다(입력이 판마다 조금 다름).
"""
import json
import os
import sys


def jl(p):
    return [json.loads(l) for l in open(p, encoding='utf-8') if l.strip()] if os.path.exists(p) else []


def pick(nr):
    L = nr['llm']
    voice = next((x for x in L if x.get('kind') == 'status' and x.get('purpose') == 'obstacle_stop' and x.get('control_mode') == 'llm'), None)
    vjob = next((x for x in L if x.get('kind') == 'voice' and x.get('purpose') == 'obstacle_stop' and x.get('public_llm')), None)
    ctl = next((x for x in L if x.get('kind') == 'status' and not x.get('purpose') and x.get('control_mode') == 'llm'
                and 'stop' in (x.get('control') or '')), None)
    summ = next((m for m in nr['summaries'] if m.get('mode') == 'llm'), None)
    out = {}
    if ctl:
        out['control'] = {'input_facts': ctl['facts'], 'output_control': ctl['control'], 'template_control': ctl.get('control_tmpl'),
                          'calls': ctl.get('calls'), 't': ctl.get('t_start')}
    if vjob:
        out['voice'] = {'input_facts': vjob['facts'], 'purpose': vjob['purpose'], 'output_public': vjob['public_llm'],
                        'llm_ms': vjob.get('llm_ms'), 'check': vjob.get('check_public'), 't': vjob.get('t_start')}
    elif voice:
        out['voice'] = {'input_facts': voice['facts'], 'purpose': voice['purpose'], 'output_public': voice.get('public'),
                        'output_control': voice.get('control'), 'calls': voice.get('calls'), 't': voice.get('t_start')}
    if summ:
        out['summary'] = {'input_facts': summ['facts'], 'kind': summ['kind'], 'output': summ.get('out'), 'template': summ.get('tmpl_en'),
                          'template_ko': summ.get('tmpl_ko'), 't': summ['t']}
    return out


def main():
    R = sys.argv[1]
    res = {}
    for case in sys.argv[2:]:
        nr = jl(os.path.join(R, 'lap_' + case, 'node_runs.jsonl'))
        if nr:
            res[case] = {'model': nr[-1].get('model'), **pick(nr[-1])}
    os.makedirs(os.path.join(R, 'io_examples'), exist_ok=True)
    json.dump(res, open(os.path.join(R, 'io_examples', 'llm_examples.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    for c, d in res.items():
        print('=====', c, d['model'])
        for k in ('control', 'voice', 'summary'):
            if k in d:
                v = d[k]
                print('--', k, '| out:', v.get('output_control') or v.get('output_public') or v.get('output'))
                print(v['input_facts'] if isinstance(v['input_facts'], str) else '\n'.join(v['input_facts']))


if __name__ == '__main__':
    main()
