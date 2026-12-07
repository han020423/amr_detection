"""need 목록에서 기계적으로 가를 수 있는 것 표시: 배터리 %가 사실 글과 다르면 f, 리프트 없는데 lift면 f, 둘째 문장이 첫 문장 내용을 되풀이하면 u.
python mark23.py <need txt> <출력 j txt> [id=코드 근거 ...]  (나머지는 o로 적지 않고 '?'로 남겨 사람이 봄)"""
import re
import sys

src, out = sys.argv[1], sys.argv[2]
extra = dict(a.split('=', 1) for a in sys.argv[3:])
lines = open(src, encoding='utf-8').read().split('\n')
res, facts = [], ''
for l in lines:
    if l.startswith('  F: '):
        facts = l[5:]
        continue
    m = re.match(r'^  ([0-9a-f]{10}) \[[^\]]*\] (.*)$', l)
    if not m:
        continue
    jid, t = m.groups()
    if jid in extra:
        res.append(f'{jid} {extra[jid]}')
        continue
    bat = re.search(r'Battery: (\d+)%', facts)
    tb = re.findall(r'battery (?:is )?(?:low|critical|at) (?:at )?(\d+)%', t, re.I)
    if tb and (not bat or any(x != bat.group(1) for x in tb)):
        res.append(f'{jid} f 배터리 {",".join(tb)}%는 사실 글에 없음(사실 글 {bat.group(1) + "%" if bat else "없음"})')
        continue
    if 'lift' in t.lower() and 'Lift:' not in facts:
        res.append(f'{jid} f 리프트 없는 운행인데 lift를 말함')
        continue
    ss = [x.strip().rstrip('.').lower() for x in re.split(r'(?<=[.!?])\s+', t) if x.strip()]
    if len(ss) >= 2:
        key2 = re.sub(r'^the robot (is|has)\s*', '', ss[-1])
        core = re.findall(r'battery (?:is )?\w+ at \d+%|lift is \w+(?: and resting)?|motor warnings rose[^,]*|\d+ m to the final goal', ss[-1])
        if ss[-1] in ss[0] or key2 in ss[0] or (core and all(c.replace('battery is ', 'battery ') in ss[0].replace('battery is ', 'battery ') for c in core)):
            res.append(f'{jid} u 둘째 문장이 첫 문장을 되풀이')
            continue
    res.append(f'{jid} ?')
open(out, 'w', encoding='utf-8').write('\n'.join(res) + '\n')
print('f', sum(' f ' in r for r in res), 'u', sum(' u ' in r for r in res), '?', sum(r.endswith('?') for r in res))
