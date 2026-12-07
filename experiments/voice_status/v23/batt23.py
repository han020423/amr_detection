"""v20과 같은 판정 기준 맞추기: 배터리 낮음·위험(★)인데 문장에 배터리가 아예 없으면 '맞음'을 '애매'로.
python batt22.py <표본> <파일>... (이미 틀림·애매·지어냄인 것은 그대로)"""
import json
import re
import sys
import judge23 as J

R = J.rv()
F = {(k, x['t_start']): x['facts'] for k, x in J.B.samples(sys.argv[1])[0]}
n = 0
for name in sys.argv[2:]:
    for l in open(f'{J.B.RES}/{name}.jsonl', encoding='utf-8'):
        r = json.loads(l)
        if r.get('kind') != 'status' or not r.get('control'):
            continue
        fx, t = F[(r['run'], r['t_run'])], r['control']
        m = re.search(r'^Battery: (low|critical), \d+%', fx, re.M)
        k = J.jid(fx, t)
        if m and 'battery' not in t.lower() and J.judge(fx, t, R) == 'o':
            R[k] = ['u', f'배터리 {m[1]} 빠짐']
            n += 1
json.dump(R, open(J.RV + '.tmp', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
import os
os.replace(J.RV + '.tmp', J.RV)
print('애매로 바꿈', n)
