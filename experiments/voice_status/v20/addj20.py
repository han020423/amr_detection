"""판정 넣기: python addj20.py < 줄들("id 코드 [근거]") → review20.json"""
import json
import os
import sys

P = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'review20.json')
R = json.load(open(P, encoding='utf-8')) if os.path.exists(P) else {}
n = 0
for l in sys.stdin.buffer.read().decode('utf-8').splitlines():
    l = l.strip()
    if not l or l.startswith('#'):
        continue
    p = l.split(' ', 2)
    assert p[1] in ('o', 'u', 'w', 'f'), l
    R[p[0]] = [p[1], p[2] if len(p) > 2 else '']
    n += 1
tmp = P + '.tmp'
json.dump(R, open(tmp, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
os.replace(tmp, P)
print('넣음', n, '전체', len(R))
