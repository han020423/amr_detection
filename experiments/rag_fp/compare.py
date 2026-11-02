"""RAG 오인식 줄이기 비교(14:30 노트북 기록, 정답 = reports/.../rag_live_143024/gt/eval_rag.py와 같은 분류).
A 지금: our_amr 점수 ≥ 기준이고 1등이면 이름.
B 점수 차: + (1등 − 2등 등록 물체) ≥ m.
C '아님' 사진: 헷갈린 물체(정답 neg) 사진을 갤러리에 '아님'으로 넣고, our_amr 점수가 '아님' 최고 점수보다 높아야 이름.
   같은 기록 안에서 앞(#<400)·뒤(#≥400) 두 묶음으로 나눠, 한쪽의 '아님' 사진으로 다른 쪽을 평가(같은 프레임 재사용 없음).
실행: python compare.py  (embed_boxes.py가 만든 boxes_1430.npz 사용)"""
from collections import defaultdict
from pathlib import Path
import numpy as np

AMR = {166, 167, 168, 169, 170, 171, 225, *range(226, 234), 234, 281, 282, *range(283, 288), *range(358, 363), *range(400, 404), 404}
PART = {328, 329, 357}
MIXED = {*range(212, 218), *range(405, 409)}
d = np.load(Path(__file__).with_name("boxes_1430.npz"))
idx, seq, track, v = d["idx"], d["seq"], d["track"], d["vectors"]
gt = np.array(["amr" if i in AMR else "part" if i in PART else "mixed" if i in MIXED else "neg" for i in idx])
names = list(d["gallery_names"])
sim = v @ d["gallery"].T
per_obj = np.stack([sim[:, d["gallery_object"] == k].max(1) for k in range(len(names))], 1)
amr_k = names.index("our_amr")
amr_s = per_obj[:, amr_k]
other = np.delete(per_obj, amr_k, 1).max(1)
fold = (seq >= 400).astype(int)


def neg_best(per_track):
    """다른 묶음의 정답 neg 박스를 '아님' 사진으로: 추적(물체)마다 최대 per_track장(시간 고르게)."""
    out = np.full(len(v), -1.0)
    for f in (0, 1):
        pool = np.nonzero((fold != f) & (gt == "neg"))[0]
        if per_track:
            keep = []
            for t in np.unique(track[pool]):
                rows = pool[track[pool] == t]
                keep += list(rows[np.linspace(0, len(rows) - 1, min(per_track, len(rows))).round().astype(int)])
            pool = np.array(sorted(set(keep)))
        test = np.nonzero(fold == f)[0]
        out[test] = (v[test] @ v[pool].T).max(1)
        sizes[f] = len(pool)
    return out


def report(title, named):
    tp = int((named & (gt == "amr")).sum()); fn = int((~named & (gt == "amr")).sum())
    fp = int((named & (gt == "neg")).sum()); part = int((named & (gt == "part")).sum()); mixed = int((named & (gt == "mixed")).sum())
    fp_frames = len(set(seq[named & (gt == "neg")]))
    print(f"  {title:<34} 재현율 {tp / (tp + fn):4.0%} ({tp}/{tp + fn})  정밀도 {tp / max(1, tp + fp):4.0%}  오인식 {fp:2d}개(프레임 {fp_frames:2d})  조각 {part} 섞임 {mixed}")
    return tp / (tp + fn), tp / max(1, tp + fp)


sizes = {}
top1 = amr_s >= other
print(f"박스 {len(v)}개: AMR {int((gt == 'amr').sum())}, 조각 {int((gt == 'part').sum())}, 섞임 {int((gt == 'mixed').sum())}, 나머지 {int((gt == 'neg').sum())}")
print("AMR 점수:", np.round(np.sort(amr_s[gt == "amr"]), 2))
print("오인식 후보(neg) our_amr 상위:", np.round(np.sort(amr_s[gt == "neg"])[::-1][:12], 2))
for t in (0.55, 0.58, 0.60, 0.62):
    print(f"\n기준 {t:.2f}")
    report("A 지금", top1 & (amr_s >= t))
    for m in (0.10, 0.20):
        report(f"B 점수 차 ≥ {m:.2f}", top1 & (amr_s >= t) & (amr_s - other >= m))
    for k, label in ((2, "물체당 2장"), (0, "전부")):
        nb = neg_best(k)
        report(f"C '아님' 사진 {label}({sizes[0]}+{sizes[1]}장)", top1 & (amr_s >= t) & (amr_s > nb))
