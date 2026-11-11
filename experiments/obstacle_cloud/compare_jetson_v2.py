"""IPC 최종 + Jetson 판단(objects_ipc_v2.jsonl, 합치기 힌트 반영)을 같은 프레임의 IPC 최종(eval)·A2(기록)·A2 재실행과 eval_unify 지표로 비교.
인자: <objects_ipc_v2.jsonl> <ipc/record> <eval json(new 포함)>"""
import json, os, sys
import numpy as np
sys.path.insert(0, r"C:\Users\RND-001\prj\amr_detection\ros_ws\src\amr_vision")
import eval_unify as E


def apply_merges(objs, hints):
    by = {o["id"]: dict(o) for o in objs}
    for h in hints:
        if h.get("action") != "merge":
            continue
        a, b = h["id"], h.get("merge_with")
        if a in by and b in by and a != b:
            A, B = by[a], by.pop(b)
            ca, cb = E.corners(A["bbox"]), E.corners(B["bbox"])
            x1, y1, x2, y2 = min(ca[0], cb[0]), min(ca[1], cb[1]), max(ca[2], cb[2]), max(ca[3], cb[3])
            near = A if (A["position"][2] if A.get("position") else 9e9) <= (B["position"][2] if B.get("position") else 9e9) else B
            A.update(bbox=[(x1 + x2) / 2, (y1 + y2) / 2, x2 - x1, y2 - y1], position=near.get("position"))
    return list(by.values())


rows = {json.loads(l)["stamp"]: json.loads(l) for l in open(sys.argv[1], encoding="utf-8")}
a2rec = {}
for line in open(os.path.join(sys.argv[2], "objects.jsonl"), encoding="utf-8"):
    r = json.loads(line)
    a2rec[r["stamp_ns"]] = [o for o in r["objects"] if E.is_depth(o)]
ev = json.load(open(sys.argv[3], encoding="utf-8"))
metas = []
for name in sorted(os.listdir(sys.argv[2])):
    if name.endswith("_meta.json"):
        m = json.load(open(os.path.join(sys.argv[2], name), encoding="utf-8"))
        if m["stamp_ns"] in a2rec and m.get("detections") is not None:
            metas.append(m)
cols = {"ipc_final": ev["boxes"]["new"], "ipc+jetson": [], "a2_record": [], "a2_rerun": []}
ms = {"ipc+jetson": [], "a2_rerun": []}
stats = {k: [] for k in cols}
for i, m in enumerate(metas):
    r = rows[m["stamp_ns"]]
    people = [E.corners(d["bbox"]) for d in m["detections"] if d["class_id"] == "person"]
    cols["ipc+jetson"].append(apply_merges([o for o in r["ipc"] if E.is_depth(o)], r.get("hints") or []))
    cols["a2_record"].append(a2rec[m["stamp_ns"]])
    cols["a2_rerun"].append([o for o in r["a2"] if E.is_depth(o)])
    ms["ipc+jetson"].append(r["ipc_ms"]); ms["a2_rerun"].append(r["a2_ms"])
    for k in cols:
        stats[k].append(E.frame_stats(cols[k][i], people))
keys = ["all", "near", "large", "small", "duplicates", "person_frag", "person_swallow"]
print("frames", len(metas))
print("%-11s" % "", " ".join("%9s" % k[:9] for k in keys), "   keep  named  pieces   ms")
for k in cols:
    r = {x: float(np.mean([s[x] for s in stats[k]])) for x in keys}
    named = np.mean([sum(o["class_id"].startswith("registered:") for o in f) for f in cols[k]])
    pieces = np.mean([sum("-" in str(o.get("id", "")) for o in f) for f in cols[k]])
    t = "%5.1f" % np.median(ms[k]) if k in ms else "    -"
    print("%-11s" % k, " ".join("%9.3f" % r[x] for x in keys), "%6.3f %6.2f %6.2f" % (E.keep_rate(cols[k]), named, pieces), t)
