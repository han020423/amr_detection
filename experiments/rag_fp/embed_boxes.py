"""14:30 노트북 기록의 장애물 박스(정답 표시한 423개)를 노드와 같은 방식으로 임베딩해 저장한다.
WSL(ROS 작업공간 source 후)에서: python3 embed_boxes.py <세션 폴더> <boxes.csv> <출력.npz>
갤러리·모델은 vision.yaml과 같은 ~/rag_test(저장소 rag/)를 쓴다."""
import csv, json, sys
from pathlib import Path
import cv2, numpy as np
from amr_vision.embedding import Embedder, crop_box
from amr_vision.registry import load_gallery

folder, csv_path, out = Path(sys.argv[1]).expanduser(), sys.argv[2], sys.argv[3]
emb = Embedder(Path("~/rag_test/dinov2_small").expanduser(), "intel:cpu", 2)
gallery = load_gallery("~/rag_test/gallery_dinov2_cam_clean", emb.identity, 0.1)
rows = list(csv.DictReader(open(csv_path)))
vectors, cache = [], {}
for r in rows:
    if r["rgb"] not in cache:
        cache = {r["rgb"]: cv2.imread(str(folder / r["rgb"]))}
    v, _ = emb.embed([crop_box(cache[r["rgb"]], json.loads(r["box"]), 0.1)])
    vectors.append(v[0])
np.savez(out, idx=np.array([int(r["idx"]) for r in rows]), seq=np.array([int(r["seq"]) for r in rows]),
         track=np.array([int(r["track"]) for r in rows]), live_label=np.array([r["label"] for r in rows]),
         z=np.array([float(r["z"]) for r in rows]), vectors=np.array(vectors),
         gallery=gallery.embeddings, gallery_object=gallery.row_object, gallery_names=np.array(gallery.names))
print(len(rows), "박스 임베딩 저장:", out, "| 갤러리", gallery.embeddings.shape, list(gallery.names))
