"""'아님' 사진 설명 그림 2장. WSL: python3 show_negatives.py <세션 폴더> <boxes.csv> <출력 폴더>
1) negatives.jpg: '아님'으로 넣은 사진 예(물체당 2장) — 박스 자른 사진 + 그 박스의 our_amr 점수
2) suppressed.jpg: 기준 0.55에서 지금은 our_amr로 잘못 붙던 박스가 '아님' 사진 덕에 빠진 예
   (전체 화면에 박스 | 자른 사진 | 가장 닮은 '아님' 사진과 점수)"""
import csv, json, sys
from pathlib import Path
import cv2, numpy as np
sys.path.insert(0, str(Path(__file__).parent))
import runpy, io, contextlib
with contextlib.redirect_stdout(io.StringIO()):
    g = runpy.run_path(str(Path(__file__).with_name("compare.py")))
folder, rows, out = Path(sys.argv[1]).expanduser(), list(csv.DictReader(open(sys.argv[2]))), Path(sys.argv[3])
out.mkdir(parents=True, exist_ok=True)
by_idx = {int(r["idx"]): r for r in rows}
v, gt, fold, track, idx, seq, amr_s, other = (g[k] for k in ("v", "gt", "fold", "track", "idx", "seq", "amr_s", "other"))


def crop(i, size=(160, 120)):
    r = by_idx[int(idx[i])]
    img = cv2.imread(str(folder / r["rgb"]))
    x1, y1, x2, y2 = json.loads(r["box"])
    pw, ph = int((x2 - x1) * .1), int((y2 - y1) * .1)
    c = img[max(0, y1 - ph):y2 + ph, max(0, x1 - pw):x2 + pw]
    s = min(size[0] / c.shape[1], size[1] / c.shape[0])
    c = cv2.resize(c, (max(1, int(c.shape[1] * s)), max(1, int(c.shape[0] * s))))
    t = np.full((size[1] + 24, size[0], 3), 35, np.uint8)
    t[24:24 + c.shape[0], :c.shape[1]] = c
    return t


def text(img, s, y=17, color=(255, 255, 255), scale=.45):
    cv2.putText(img, s, (4, y), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)
    return img


# 1) '아님' 사진 묶음(앞 묶음 #<400에서 고른 것) 예
pool = {}
for i in np.nonzero((fold == 0) & (gt == "neg"))[0]:
    pool.setdefault(int(track[i]), []).append(i)
picked = []
for t, rows_t in sorted(pool.items(), key=lambda kv: -max(amr_s[kv[1]])):
    rows_t = np.array(rows_t)
    picked += list(rows_t[np.linspace(0, len(rows_t) - 1, min(2, len(rows_t))).round().astype(int)])
picked = picked[:32]
tiles = [text(crop(i), f"o{track[i]} #{seq[i]} amr {amr_s[i]:.2f}") for i in picked]
while len(tiles) % 8:
    tiles.append(np.zeros_like(tiles[0]))
cv2.imwrite(str(out / "negatives.jpg"), np.vstack([np.hstack(tiles[k:k + 8]) for k in range(0, len(tiles), 8)]), [cv2.IMWRITE_JPEG_QUALITY, 85])

# 2) 빠진 오인식: 지금 기준 0.55에서 our_amr인데 '아님' 최고 점수가 더 높아 빠진 것
lines = []
for f in (0, 1):
    neg = np.nonzero((fold != f) & (gt == "neg"))[0]
    for i in np.nonzero((fold == f) & (gt == "neg") & (amr_s >= other) & (amr_s >= .55))[0]:
        s = v[neg] @ v[i]
        j = neg[int(np.argmax(s))]
        if s.max() >= amr_s[i]:
            lines.append((i, j, float(s.max())))
# AMR 본체 하나도: '아님' 사진보다 our_amr가 높아 그대로 남는 예
amr_i = int(np.nonzero((gt == "amr") & (seq == 451))[0][0])
neg = np.nonzero((fold != fold[amr_i]) & (gt == "neg"))[0]
s = v[neg] @ v[amr_i]
lines.append((amr_i, neg[int(np.argmax(s))], float(s.max())))
panels = []
for i, j, sj in lines[:6] + lines[-1:] if len(lines) > 7 else lines:
    r = by_idx[int(idx[i])]
    img = cv2.imread(str(folder / r["rgb"]))
    x1, y1, x2, y2 = json.loads(r["box"])
    amr = gt[i] == "amr"
    cv2.rectangle(img, (x1, y1), (x2, y2), (255, 0, 255) if amr else (0, 0, 255), 3)
    head = f"#{seq[i]} o{track[i]}: our_amr {amr_s[i]:.2f} vs '아님' {sj:.2f}"
    verdict = "-> our_amr 유지 (AMR 맞음)" if amr else "-> 이름 안 붙임 (지금은 our_amr 오인식)"
    frame = cv2.resize(img, (360, 270))
    text(frame, f"#{seq[i]}", 18, (255, 255, 255), .6)
    c1 = text(crop(i, (200, 246)), f"box  our_amr {amr_s[i]:.2f}", color=(255, 0, 255) if amr else (0, 0, 255))
    c2 = text(crop(j, (200, 246)), f"'not' o{track[j]} #{seq[j]} {sj:.2f}", color=(0, 200, 255))
    row = np.hstack([frame, c1, c2])
    bar = np.full((26, row.shape[1], 3), 20, np.uint8)
    text(bar, ("KEEP our_amr" if amr else "SUPPRESSED") + f"  (our_amr {amr_s[i]:.2f} {'>' if amr else '<='} not {sj:.2f})", 18,
         (255, 0, 255) if amr else (0, 200, 255), .55)
    panels.append(np.vstack([bar, row]))
cv2.imwrite(str(out / "suppressed.jpg"), np.vstack(panels), [cv2.IMWRITE_JPEG_QUALITY, 85])
print("빠진 오인식", len(lines) - 1, "개 / 그림:", out)
