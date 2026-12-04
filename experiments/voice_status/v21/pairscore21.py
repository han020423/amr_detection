"""짝 판정 집계: python pairscore21.py <L 파일> → 새 일마다 L 나음 / R1+ 나음 / 비슷 (요약은 E단계(위치·경로 토픽 빠짐) 따로)"""
import collections
import sys
import judge21 as J

P = J.load(J.PV)
c = collections.Counter()
for it in J.pair_items(sys.argv[1]):
    v = P.get(it['pid'])
    if not v:
        c[(it['cat'], '남음')] += 1
        continue
    w = '비슷' if v[0] == '=' else ('L 나음' if v[0] == it['L_is'] else 'R1+ 나음')
    cat = it['cat'] + (' (E단계)' if it['kind'] == 'summary' and it['run'].endswith(':E') else '')
    c[(cat, w)] += 1
    c[('전체', w)] += 1
for cat in sorted({k for k, _ in c}):
    print(cat, {w: c[(cat, w)] for w in ('L 나음', 'R1+ 나음', '비슷', '남음') if c[(cat, w)]})
