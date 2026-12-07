"""나간 문장 중 틀림·지어냄·애매 목록(판별 표와 같은 범위). python badlist22.py <표본> <파일>..."""
import json
import sys
import judge23 as J
import score23 as S

smp = sys.argv[1]
pick, byf = J.read_set(smp)
inread = {byf[fk][0] for fk in pick} if smp == 'nm' else None
F = {(k, x['t_start']): x['facts'] for k, x in J.B.samples(smp)[0]}
R = J.rv()
for name in sys.argv[2:]:
    seen = set()
    for r in S.load(name):
        if r['kind'] != 'status':
            continue
        k = (r['run'], r['t_run'])
        if inread is not None and k not in inread:
            continue
        first, ok, out, src = S.sent_text(r, 'C')
        if out is None:
            continue
        jk = J.jid(F[k], out)
        if jk in seen:
            continue
        seen.add(jk)
        v = R.get(jk)
        if v and v[0] in ('w', 'f', 'u'):
            print(name, k[0], k[1], v[0], v[1], '|', out)
