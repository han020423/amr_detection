"""판마다 읽은 것 중 나간 틀림·지어냄(과 막힌 틀림) 목록. python badlist20.py <표본> 라벨=파일[:모드]..."""
import sys
import judge20 as J
import score20 as S

sample = sys.argv[1]
R = J.rv()
pick, byf = J.read_set(sample)
inread = {byf[fk][0] for fk in pick}
F = {(k, x['t_start']): x['facts'] for k, x in J.B.samples(sample)[0]}
for a in sys.argv[2:]:
    lab, spec = a.split('=', 1)
    name, mode = (spec.split(':') + ['C'])[:2]
    for r in S.load(name):
        if r['kind'] != 'status' or (r['run'], r['t_run']) not in inread:
            continue
        fx = F[(r['run'], r['t_run'])]
        first, ok, out, src = S.sent_text(r, mode)
        for t, shown in ((out, True), (first if not ok else None, False)):
            if t and J.judge(fx, t, R) in ('w', 'f') and (shown or mode != 'R'):
                print(lab, '나감' if shown else '막힘', src if shown else '', r['run'], r['t_run'], J.jid(fx, t), R.get(J.jid(fx, t), ['', ''])[1], '|', t)
