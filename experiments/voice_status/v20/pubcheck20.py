"""주변 안내 문장 점검(직접 읽기용 묶음): (안내 종류, 사실 글의 장애물 종류·리프트 방향, 문장)별 개수. python pubcheck20.py <표본> <파일>"""
import collections
import json
import re
import sys
import judge20 as J

F = {(k, x['t_start']): x['facts'] for k, x in J.B.samples(sys.argv[1])[0]}
c = collections.Counter()
for r in map(json.loads, open(J.B.RES + '/' + sys.argv[2] + '.jsonl', encoding='utf-8')):
    if r['kind'] == 'status' and r.get('purpose'):
        fx = F[(r['run'], r['t_run'])]
        ob = (re.search(r'type (\w+)', fx) or [None, '-'])[1]
        lift = (re.search(r'^Lift: (\w+)', fx, re.M) or [None, '-'])[1]
        st = (re.search(r'^Drive state: ([\w ]+)', fx, re.M) or [None, '-'])[1]
        c[(r['purpose'], st, ob, lift, r.get('check_public_ok'), r.get('public'))] += 1
for k, n in sorted(c.items(), key=str):
    print(n, k)
