"""Jetson ipc 모드 결과(VLM results/ipc_mode_*/objects_ipc.jsonl, 512 좌표)를 같은 프레임의 A2(objects.jsonl)·새 IPC(eval json)와
eval_unify 지표로 비교. 인자: <objects_ipc.jsonl> <ipc/record> <eval_final json>"""
import json, os, sys
import numpy as np
sys.path.insert(0, r"C:\Users\RND-001\prj\amr_detection\ros_ws\src\amr_vision")
import eval_unify as E

jet = {}
for line in open(sys.argv[1], encoding="utf-8"):
    r = json.loads(line)
    jet[r["stamp"]] = [o for o in r["ipc"] if E.is_depth(o)]
a2 = {}
for line in open(os.path.join(sys.argv[2], "objects.jsonl"), encoding="utf-8"):
    r = json.loads(line)
    a2[r["stamp_ns"]] = [o for o in r["objects"] if E.is_depth(o)]
ev = json.load(open(sys.argv[3], encoding="utf-8"))
metas = []
for name in sorted(os.listdir(sys.argv[2])):
    if name.endswith("_meta.json"):
        m = json.load(open(os.path.join(sys.argv[2], name), encoding="utf-8"))
        if m["stamp_ns"] in a2 and m.get("detections") is not None:
            metas.append(m)
cols = dict(ipc_new=ev["boxes"]["new"], jetson_ipc=[], a2=[])
stats = {k: [] for k in cols}
missing = 0
for i, m in enumerate(metas):
    people = [E.corners(d["bbox"]) for d in m["detections"] if d["class_id"] == "person"]
    j = jet.get(m["stamp_ns"])
    if j is None:
        missing += 1
        j = []
    cols["jetson_ipc"].append(j)
    cols["a2"].append(a2[m["stamp_ns"]])
    for k in cols:
        stats[k].append(E.frame_stats(cols[k][i], people))
print(f"frames {len(metas)}, Jetson 결과 없는 프레임 {missing}")
keys = ["all", "all_contain", "near", "large", "small", "duplicates", "person_frag", "person_swallow"]
print("%-11s" % "", " ".join("%9s" % k[:9] for k in keys), "  keep", "  split", "  named")
for k in cols:
    r = {x: float(np.mean([s[x] for s in stats[k]])) for x in keys}
    split = np.mean([sum("-" in o["id"] for o in f) for f in cols[k]])
    named = np.mean([sum(o["class_id"].startswith("registered:") for o in f) for f in cols[k]])
    print("%-11s" % k, " ".join("%9.3f" % r[x] for x in keys), "%6.3f" % E.keep_rate(cols[k]), "%6.2f" % split, "%6.2f" % named)
