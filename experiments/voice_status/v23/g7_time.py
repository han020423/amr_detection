"""⑦ 숫자 제한 생성 시간만 재기(다듬기 표본 40개, B′ 같은 입력으로 제한 없음/있음). 결과 results/v23/g7_time.jsonl"""
import json
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bench23 as B  # noqa: E402
import prompts23 as P  # noqa: E402

st, _ = B.samples('tune')
c = B.Client('192.168.0.26:39511')
fo = open(os.path.join(B.RES, 'g7_time.jsonl'), 'w', encoding='utf-8')
for k, x in st[::8][:40]:
    row = {'run': k, 't': x['t_start']}
    for m in ('P', 'Pg'):
        b = [z for z in P.build(m, x['facts'], None) if z[0] == 'control'][0]
        r = c.ask(b[1], b[2], b[4], b[3], b[5])
        row[m] = {'ms': r.get('ms'), 'text': r.get('text'), 'err': r.get('error')}
    row['nnum'] = len(set(P.NUM.findall(b[2])))
    fo.write(json.dumps(row, ensure_ascii=False) + '\n')
    fo.flush()
