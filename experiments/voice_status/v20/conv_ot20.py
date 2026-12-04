"""기존 평소 시험 표본의 v15b 결과(results/v12_fast/v15b_{17b,4b}_test.jsonl, v15 검사)를 v20 형식(ok15·okC·whyC)으로 옮긴다.
C 검사 = 그때 v15 검사 결과 + v19 보강(prompts19.extra19). LLM 다시 안 돌림.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bench20 as B  # noqa: E402

F = {(k, x['t_start']): x['facts'] for k, x in B.samples('ot')[0]}
for m in ('17b', '4b'):
    with open(os.path.join(B.RES, f'ot_{m}_b.jsonl'), 'w', encoding='utf-8', newline='\n') as fo:
        for l in open(os.path.join(B.RES, '..', 'v12_fast', f'v15b_{m}_test.jsonl'), encoding='utf-8'):
            r = json.loads(l)
            if r['kind'] == 'status':
                why = list(r.get('check_why') or [])
                ok15 = bool(r.get('parsed') and r.get('check_control_ok'))
                whyC = why + (B.P.extra19(r['control'], F[(r['run'], r['t_run'])]) if r.get('control') else [])
                r.update(ok15=ok15, okC=ok15 and not whyC, whyC=whyC if r.get('control') else ['empty'], dup=False)
            fo.write(json.dumps(r, ensure_ascii=False) + '\n')
print('ok')
