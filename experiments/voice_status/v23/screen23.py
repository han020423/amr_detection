"""판정 목록 거르기(사람 확인용): 사실 글 전체로 기계 검사해 의심 표시. python screen23.py <표본> <파일>"""
import json
import re
import sys
import ana23
import judge23 as J
import score23 as S

smp, name = sys.argv[1], sys.argv[2]
pick, byf = J.read_set(smp)
inread = {byf[fk][0] for fk in pick} if smp == 'nm' else None
F = {(k, x['t_start']): x['facts'] for k, x in J.B.samples(smp)[0]}
R = J.rv()
seen = set()
for r in S.load(name):
    if r['kind'] != 'status' or not r.get('control'):
        continue
    k = (r['run'], r['t_run'])
    if inread is not None and k not in inread:
        continue
    fx, t = F[k], r['control']
    jj = J.jid(fx, t)
    if jj in seen or J.judge(fx, t, R) is not None:
        continue
    seen.add(jj)
    f = J.P15.facts15(fx)
    why = []
    if ana23.ago_dur(fx, t):
        why.append('전동안')
    bat = re.search(r'^Battery: (\d+)%', f, re.M)
    for x in re.findall(r'(\d+)%', t):
        if not bat or x != bat.group(1):
            why.append(f'배터리{x}%')
    if re.search(r'battery (level )?is unknown|unknown battery', t, re.I) and bat:
        why.append('배터리unknown')
    if 'lift' in t.lower() and not re.search(r'^Lift: (up|down|going)', f, re.M):
        why.append('리프트없음')
    if re.search(r'\blifting\b', t, re.I):
        why.append('lifting')
    if re.search(r'active again[^.]*\bis down|became active[^.]*and is down', t):
        why.append('노드반대')
    if re.search(r'waypoint', t) and not re.search(r'^Waypoints', f, re.M):
        why.append('경유지없음')
    if re.search(r'final goal', t) and re.search(r'^Route: none', f, re.M) and re.search(r'\d+ m', t):
        why.append('경로없음')
    if re.search(r'\bnode\b', t) and 'node' not in f:
        why.append('노드없음')
    if re.search(r'motor', t) and 'motor' not in f:
        why.append('모터없음')
    ss = [x.strip().lower() for x in re.split(r'(?<=[.!?])\s+', t) if x.strip()]
    if len(ss) != len(set(ss)):
        why.append('같은문장')
    print(f"{jj} {'OK' if r.get('okC') else 'BLK'} {','.join(why) or '-'} | {t}")
