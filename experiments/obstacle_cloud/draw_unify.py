"""eval_unify 결과로 같은 프레임의 IPC 예전 / IPC 새 / Jetson A2 깊이 물체 박스를 나란히 그린다.
고르게 절반 + 새 IPC와 A2의 3m 안 박스 수 차이가 큰 장면 절반. 인자: <eval json> <ipc/record 폴더> <출력 jpg> [장수]"""
import json
import os
import sys

import cv2
import numpy as np


def corners(b):
    cx, cy, w, h = b
    return int(cx - w / 2), int(cy - h / 2), int(cx + w / 2), int(cy + h / 2)


def tile(img, objs, title):
    out = img.copy()
    for o in objs:
        x1, y1, x2, y2 = corners(o["bbox"])
        z = o["position"][2] if o.get("position") and o["position"][2] == o["position"][2] else None
        c = (60, 200, 255) if z is not None and z <= 3 else (160, 160, 160)
        cv2.rectangle(out, (x1, y1), (x2, y2), c, 2)
        cv2.putText(out, f"{o['id']} {z:.1f}m" if z else o["id"], (x1 + 2, max(12, y1 - 3)), 0, .4, c, 1)
    cv2.rectangle(out, (0, 0), (512, 22), (0, 0, 0), -1)
    cv2.putText(out, f"{title}: {len(objs)} boxes", (6, 16), 0, .5, (255, 255, 255), 1)
    return out


def main():
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    record, out, n = sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 6
    a2 = {}
    for line in open(os.path.join(record, "objects.jsonl"), encoding="utf-8"):
        row = json.loads(line)
        a2[row["stamp_ns"]] = [o for o in row["objects"] if o["class_id"] == "obstacle" or o["class_id"].startswith("registered:")]
    metas = []
    for name in sorted(os.listdir(record)):
        if name.endswith("_meta.json"):
            meta = json.load(open(os.path.join(record, name), encoding="utf-8"))
            if meta["stamp_ns"] in a2 and meta.get("detections") is not None:
                metas.append((name, meta["stamp_ns"]))
    old, new = data["boxes"]["old"], data["boxes"]["new"]
    near = lambda objs: sum(1 for o in objs if o.get("position") and o["position"][2] == o["position"][2] and o["position"][2] <= 3)
    gap = np.argsort([-abs(near(new[i]) - near(a2[s])) for i, (_, s) in enumerate(metas)])
    pick = list(np.linspace(0, len(metas) - 1, n // 2).astype(int))
    for i in gap:
        if len(pick) >= n:
            break
        if all(abs(int(i) - p) > 5 for p in pick):
            pick.append(int(i))
    rows = []
    for i in sorted(pick):
        name, stamp = metas[i]
        img = cv2.imread(os.path.join(record, name.replace("_meta.json", "_image.png")))
        rows.append(np.hstack([tile(img, old[i], f"#{i} IPC old"), tile(img, new[i], "IPC new (A2 rules)"), tile(img, a2[stamp], "Jetson A2")]))
    cv2.imwrite(out, np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 80])
    print(out, [int(i) for i in sorted(pick)])


if __name__ == "__main__":
    main()
