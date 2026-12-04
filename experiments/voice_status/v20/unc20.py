"""나간 문장 중 애매·틀림을 근거별로 묶어 센다. python unc20.py <표본> 라벨=파일:모드..."""
import collections
import sys
import judge20 as J
import score20 as S

CAT = [('배터리 단계 빠뜨림', ('배터리 low', '배터리 critical')), ('고장 빠뜨림', ('고장(',)), ('"is about N m left" 어색', ('m left"', 'm to the final goal" 어색', 'is about')),
       ('라벨 말투(type person, motor warnings 3 등)', ('라벨',)), ('"tracking"·"no place name" 군말', ('tracking', 'no place name')), ('"Cause unknown." 덧붙임', ('Cause unknown',)),
       ('추정 주행을 확정처럼', ('assumed',)), ('리프트 동작 말투', ('리프트', 'lift up"')), ('멈춘 적 없는데 "driving again"', ('멈춘 적 없는데',)),
       ('위치 잃음·되찾음 시각', ('잃은 건', '되찾았는데', '되찾은 건')), ('뺀 배터리를 "unknown"', ('뺀 줄',)), ('예측 지어냄', ('예측',))]


def cat(note):
    for name, keys in CAT:
        if any(k in note for k in keys):
            return name
    return '그 밖: ' + note[:30]


sample = sys.argv[1]
R = J.rv()
pick, byf = J.read_set(sample)
inread = {byf[fk][0] for fk in pick}
F = {(k, x['t_start']): x['facts'] for k, x in J.B.samples(sample)[0]}
for a in sys.argv[2:]:
    lab, spec = a.split('=', 1)
    name, mode = (spec.split(':') + ['C'])[:2]
    c = collections.Counter()
    for r in S.load(name):
        if r['kind'] != 'status' or (r['run'], r['t_run']) not in inread:
            continue
        _, _, out, _ = S.sent_text(r, mode)
        if not out:
            continue
        v = R.get(J.jid(F[(r['run'], r['t_run'])], out))
        if v and v[0] in ('u', 'w', 'f'):
            c[(v[0], cat(v[1]))] += 1
    print(lab, dict(sorted(c.items(), key=lambda x: (-x[1]))))
