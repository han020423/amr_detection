"""14:30 노트북 실시간 기록의 RAG 정확도. 정답은 crops*.jpg를 눈으로 보고 붙임(2026-10-28).
정답 종류: amr(AMR 본체 박스), part(AMR 일부 조각), mixed(AMR+책상·의자·사람이 한 박스), 나머지는 neg.
실행: python eval_rag.py  (같은 폴더의 boxes.csv 사용)"""
import csv
from collections import defaultdict
from pathlib import Path

AMR = {166, 167, 168, 169, 170, 171, 225, *range(226, 234), 234, 281, 282, *range(283, 288), *range(358, 363), *range(400, 404), 404}
PART = {328, 329, 357}
MIXED = {*range(212, 218), *range(405, 409)}

rows = list(csv.DictReader(open(Path(__file__).with_name("boxes.csv"))))
for r in rows:
    i = int(r["idx"])
    r["gt"] = "amr" if i in AMR else "part" if i in PART else "mixed" if i in MIXED else "neg"
    r["amr"] = float(r["amr"])
    r["named"] = r["label"] == "our_amr"


def report(title, pred):
    c = defaultdict(int)
    for r in rows:
        c[(r["gt"], pred(r))] += 1
    tp, fn = c[("amr", True)], c[("amr", False)]
    fp = c[("neg", True)]
    part, mixed = c[("part", True)], c[("mixed", True)]
    prec = tp / max(1, tp + fp)
    print(f"{title}: AMR 박스 {tp + fn}개 중 맞힘 {tp} (재현율 {tp / max(1, tp + fn):.0%}), "
          f"our_amr 이름 {tp + fp + part + mixed}개 중 AMR 본체 {tp}·조각 {part}·섞임 {mixed}·오인식 {fp} "
          f"(정밀도, 조각 제외 {prec:.0%})")


print(f"장애물 박스 {len(rows)}개: AMR {len(AMR)}, 조각 {len(PART)}, 섞임 {len(MIXED)}, 나머지 {len(rows) - len(AMR) - len(PART) - len(MIXED)}")
notcmp = [r for r in rows if r["gt"] == "amr" and r["amr"] < 0]
print(f"AMR 박스 중 아직 비교 안 됨(점수 없음): {len(notcmp)}개 (#{', #'.join(r['seq'] for r in notcmp)})")
report("실제 발행(기억 포함, 기준 0.55)", lambda r: r["named"])
for t in (0.55, 0.58, 0.60, 0.62, 0.65):
    report(f"점수만 기준 {t:.2f}", lambda r, t=t: r["amr"] >= t)
print("오인식(발행):")
for r in rows:
    if r["named"] and r["gt"] == "neg":
        print(f"  idx {r['idx']} #{r['seq']} o{r['track']} 점수 {r['amr']:.2f} z {r['z']}m")
print("AMR 본체 점수:", sorted(round(r["amr"], 2) for r in rows if r["gt"] == "amr" and r["amr"] >= 0))
print("나머지 상위 점수:", sorted((round(r["amr"], 2) for r in rows if r["gt"] == "neg"), reverse=True)[:15])
# 프레임 단위: AMR 본체 박스가 있는 프레임에서 그 박스에 이름이 붙었나
fr = defaultdict(lambda: [False, False])
for r in rows:
    if r["gt"] == "amr":
        fr[r["seq"]][0] = True
        fr[r["seq"]][1] |= r["named"]
hit = sum(v[1] for v in fr.values())
print(f"프레임 단위: AMR 박스 있는 {len(fr)}장 중 이름 붙음 {hit}장 ({hit / len(fr):.0%})")
fp_frames = {r["seq"] for r in rows if r["named"] and r["gt"] == "neg"}
print(f"오인식 이름이 하나라도 있는 프레임: {len(fp_frames)}장 / 전체 111장")
