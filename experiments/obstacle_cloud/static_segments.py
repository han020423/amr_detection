"""기록 폴더별로 카메라가 안 움직인 구간 찾기: 이전 프레임과 깊이 차이(둘 다 유효한 픽셀, |차|>15cm 비율) 작으면 정지."""
import glob, json, os, sys
import cv2, numpy as np
for folder in sorted(glob.glob(os.path.expanduser("~/amr_vision_records/2026*"))):
    recs = []
    for p in glob.glob(os.path.join(folder, "*_scene.json")):
        try: recs.append(json.load(open(p)))
        except Exception: pass
    if len(recs) < 30: continue
    recs.sort(key=lambda r: r["stamp_ns"])
    h = [r["obstacle_config"]["camera_height_m"] for r in recs]
    if not (0.15 < np.median(h) < 0.75): continue
    prev, segs, start, n = None, [], 0, 0
    flags = []
    for i, r in enumerate(recs[::2]):
        d = cv2.imread(os.path.join(folder, r["depth_file"]), cv2.IMREAD_UNCHANGED)
        if d is None: flags.append(False); continue
        d = cv2.resize(d.astype(np.float32) * r["depth_16u_scale_m"], (160, 120), interpolation=cv2.INTER_NEAREST)
        if prev is not None:
            v = (d > 0.3) & (prev > 0.3) & (d < 5) & (prev < 5)
            flags.append(v.sum() > 2000 and np.mean(np.abs(d - prev)[v] > 0.15) < 0.10)
        prev = d
    # 연속 정지 구간
    best, cur, bs = 0, 0, 0
    for i, f in enumerate(flags):
        cur = cur + 1 if f else 0
        if cur > best: best, bs = cur, i - cur + 1
    people = sum(1 for r in recs if any(y["class_name"] == "person" for y in (r.get("yolo") or [])))
    t = lambda i: (recs[min(i * 2, len(recs) - 1)]["stamp_ns"] - recs[0]["stamp_ns"]) / 1e9
    print(f"{os.path.basename(folder)} n={len(recs)} h={np.median(h):.2f} 정지비율={np.mean(flags):.2f} 최장정지 {best*2}장 t={t(bs):.0f}~{t(bs+best):.0f}s 사람프레임={people}")
