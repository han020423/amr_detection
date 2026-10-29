"""14:30 노트북 기록 장애물 박스 423개 분류(crops*.jpg 눈으로, 2026-10-28) 집계.
real: 실제 물체 하나(기둥·책상·상자·의자·사람 발·AMR·소화기 등), wall: 벽·문·벽 조각(벽 판정 실패),
glass: 유리문 틀, part: 한 물체의 일부 조각(AMR 윗판·책상 상판 띠), mixed: 여러 물체가 한 박스, unclear: 흐려서 판단 불가.
실행: python eval_obstacles.py"""
import csv
from collections import Counter, defaultdict
from pathlib import Path

def rng(a, b):
    return set(range(a, b + 1))

CAT = {}
for cat, idx in {
    "wall": rng(109, 112) | rng(114, 159) | {177} | rng(185, 191) | rng(195, 199) | {203, 204, 205} | rng(294, 296) | rng(304, 306)
            | rng(368, 370) | rng(375, 376) | rng(414, 415) | rng(391, 392),
    "glass": rng(102, 108),
    "part": {328, 329, 357, 404} | rng(267, 274),
    "mixed": rng(212, 217) | rng(405, 408),
    "unclear": {113} | rng(412, 413) | rng(416, 419) | {421},
}.items():
    for i in idx:
        CAT[i] = cat
rows = list(csv.DictReader(open(Path(__file__).with_name("boxes.csv"))))
c, zc, tracks = Counter(), defaultdict(Counter), defaultdict(set)
frames = defaultdict(Counter)
for r in rows:
    k = CAT.get(int(r["idx"]), "real")
    z = float(r["z"])
    band = "<2m" if z < 2 else "2-3m" if z < 3 else "3-4m" if z < 4 else "4-5m"
    c[k] += 1; zc[band][k] += 1; tracks[k].add(r["track"]); frames[r["seq"]][k] += 1
n = len(rows)
print(f"장애물 박스 {n}개 (111장, 장당 {n / 111:.1f})")
for k, v in c.most_common():
    print(f"  {k}: {v} ({v / n:.0%}), 추적 {len(tracks[k])}개")
print("거리별:")
for b in ("<2m", "2-3m", "3-4m", "4-5m"):
    t = sum(zc[b].values())
    print(f"  {b}: {t}개  " + ", ".join(f"{k} {v}" for k, v in zc[b].most_common()))
print("벽 조각이 있는 프레임:", sum(1 for f in frames.values() if f["wall"]), "/ 111")
