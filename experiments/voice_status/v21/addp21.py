"""짝 판정 넣기: python addp21.py < 줄들("pid A|B|= [이유]") → pairs21.json"""
import json
import os
import sys

P = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'pairs21.json')
R = json.load(open(P, encoding='utf-8')) if os.path.exists(P) else {}
n = 0
for l in sys.stdin.buffer.read().decode('utf-8').splitlines():
    l = l.strip()
    if not l or l.startswith('#'):
        continue
    p = l.split(' ', 2)
    assert p[1] in ('A', 'B', '='), l
    R[p[0]] = [p[1], p[2] if len(p) > 2 else '']
    n += 1
json.dump(R, open(P + '.tmp', 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
os.replace(P + '.tmp', P)
print('넣음', n, '전체', len(R))
