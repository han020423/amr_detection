"""등록 갤러리 폴더·색인·검색. ROS 없이 동작한다(노드와 등록 도구가 같이 쓴다).

registry/
  objects/<이름>/images/*.jpg   등록 사진 원본(JPEG로 저장)
  objects/<이름>/meta.json      이름, 분류, 영어 설명 한 문장, 사진별 박스, 등록·수정 시각
  index/embeddings.npy          (행 수, D) float32, L2 정규화
  index/index.json              모델 이름·버전·해시, crop 여백, 행 대응, 사진 해시, 갤러리 버전
폴더만 복사하면 다른 IPC로 옮길 수 있다. 모델이나 사진이 색인과 다르면 노드는 그 갤러리를
쓰지 않는다(조용히 오래된 색인으로 검색하지 않음). 등록 도구가 색인을 다시 만든다.
"""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil

import cv2
import numpy as np

from .embedding import crop_box

SCHEMA_VERSION = 1
CATEGORIES = ("transport_equipment", "obstacle", "fixed_equipment")
NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp"}


def file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def object_dir(root, name):
    return Path(root).expanduser() / "objects" / name


def validate_meta(meta, folder_name=None):
    if meta.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"meta.json schema_version이 {SCHEMA_VERSION}이 아닙니다: {meta.get('name')}")
    name = meta.get("name", "")
    if not NAME_PATTERN.match(name) or (folder_name is not None and name != folder_name):
        raise ValueError(f"이름은 소문자·숫자·_·- 48자 이내이고 폴더 이름과 같아야 합니다: {name!r}")
    if meta.get("category") not in CATEGORIES:
        raise ValueError(f"분류는 {CATEGORIES} 중 하나여야 합니다: {meta.get('category')!r}")
    description = meta.get("description", "")
    if not description.strip() or not description.isascii() or "\n" in description:
        raise ValueError(f"설명은 영어 한 문장(ASCII, 한 줄)이어야 합니다: {name}")
    images = meta.get("images")
    if not images:
        raise ValueError(f"등록 사진이 없습니다: {name}")
    for image in images:
        box = image.get("box")
        if box is not None and (len(box) != 4 or not box[0] < box[2] or not box[1] < box[3]):
            raise ValueError(f"사진 박스는 [x1,y1,x2,y2]여야 합니다: {name}/{image.get('file')}")
    return meta


def load_objects(root):
    """objects/*/meta.json을 이름 순으로 읽고 검증한다.

    "."로 시작하는 폴더는 건너뛴다. add_object가 쓰는 임시 폴더(.이름.staging)가 등록 중단으로
    남아도 갤러리 전체를 못 읽게 되지 않게 한다(등록 이름은 NAME_PATTERN상 "."로 시작할 수 없음).
    """
    base = Path(root).expanduser() / "objects"
    objects = []
    if not base.is_dir():
        return objects
    for folder in sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith(".")):
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        validate_meta(meta, folder.name)
        for image in meta["images"]:
            if not (folder / "images" / image["file"]).is_file():
                raise FileNotFoundError(f"등록 사진이 없습니다: {folder / 'images' / image['file']}")
        objects.append(meta)
    return objects


def write_json_atomic(path, data):
    path = Path(path)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    os.replace(temporary, path)


def add_object(root, name, category, description, images, replace=False):
    """images: [(원본 경로, 박스 또는 None)]. 사진은 JPEG(품질 95)로 다시 저장한다."""
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    folder = object_dir(root, name)
    previous = None
    if folder.exists():
        if not replace:
            raise FileExistsError(f"이미 등록된 이름입니다: {name} (바꾸려면 --replace)")
        previous = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    entries, encoded = [], []
    for index, (source, box) in enumerate(images, 1):
        image = cv2.imread(str(source), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError(f"사진을 읽을 수 없습니다: {source}")
        if box is not None:
            h, w = image.shape[:2]
            if not (0 <= box[0] < box[2] <= w and 0 <= box[1] < box[3] <= h):
                raise ValueError(f"박스가 사진 범위({w}x{h}) 밖입니다: {source} {box}")
        ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 95])
        if not ok:
            raise RuntimeError(f"JPEG 변환 실패: {source}")
        file = f"{index:03d}.jpg"
        encoded.append((file, data.tobytes()))
        entries.append(dict(file=file, box=[float(v) for v in box] if box is not None else None,
                            source_name=Path(source).name, sha256=hashlib.sha256(data.tobytes()).hexdigest()))
    meta = validate_meta(dict(schema_version=SCHEMA_VERSION, name=name, category=category,
                              description=description.strip(), images=entries,
                              created_at=previous.get("created_at", now) if previous else now, updated_at=now))
    # 새 폴더를 다 만든 뒤 교체한다. 중간 실패 시 기존 등록을 지우지 않는다.
    staging = folder.with_name(f".{name}.staging")
    if staging.exists():
        shutil.rmtree(staging)
    (staging / "images").mkdir(parents=True)
    for file, data in encoded:
        (staging / "images" / file).write_bytes(data)
    write_json_atomic(staging / "meta.json", meta)
    if folder.exists():
        shutil.rmtree(folder)
    os.replace(staging, folder)
    return meta


def remove_object(root, name):
    folder = object_dir(root, name)
    if not (folder / "meta.json").is_file():
        raise FileNotFoundError(f"등록되지 않은 이름입니다: {name}")
    shutil.rmtree(folder)


def build_index(root, embedder, crop_padding):
    """모든 등록 사진을 같은 crop·전처리로 임베딩해 색인을 새로 쓴다."""
    root = Path(root).expanduser()
    objects = load_objects(root)
    rows, vectors = [], []
    for meta in objects:
        folder = object_dir(root, meta["name"]) / "images"
        for image in meta["images"]:
            path = folder / image["file"]
            if file_sha256(path) != image["sha256"]:
                raise ValueError(f"사진 해시가 meta.json과 다릅니다: {path}")
            bgr = cv2.imread(str(path), cv2.IMREAD_COLOR)
            if bgr is None:
                raise ValueError(f"사진을 읽을 수 없습니다: {path}")
            vector, _ = embedder.embed([crop_box(bgr, image["box"], crop_padding)])
            vectors.append(vector[0])
            rows.append(dict(name=meta["name"], file=image["file"], sha256=image["sha256"]))
    matrix = np.asarray(vectors, np.float32).reshape(len(rows), embedder.dimension)
    index_dir = root / "index"
    index_dir.mkdir(parents=True, exist_ok=True)
    temporary = index_dir / "embeddings.npy.tmp"
    with open(temporary, "wb") as stream:
        np.save(stream, matrix, allow_pickle=False)
    os.replace(temporary, index_dir / "embeddings.npy")
    index = dict(schema_version=SCHEMA_VERSION,
                 gallery_version=datetime.now().strftime("%Y%m%d_%H%M%S"),
                 created_at=datetime.now().astimezone().isoformat(timespec="seconds"),
                 embedding_model=embedder.identity, crop_padding=float(crop_padding),
                 embeddings_sha256=file_sha256(index_dir / "embeddings.npy"), rows=rows)
    # index.json을 마지막에 바꾼다. 읽는 쪽은 embeddings 해시로 짝이 맞는지 확인한다.
    write_json_atomic(index_dir / "index.json", index)
    return index


class Gallery:
    """읽기 전용 검색 갤러리. 사물별 점수 = 그 사물 등록 사진들과의 코사인 유사도 최대값."""

    def __init__(self, objects, index, embeddings):
        self.objects = {meta["name"]: meta for meta in objects}
        self.index, self.embeddings = index, embeddings
        self.names = sorted(self.objects)
        self.row_object = np.array([self.names.index(row["name"]) for row in index["rows"]], np.int64)

    @property
    def version(self):
        return self.index["gallery_version"]

    def search(self, queries, top_k=3):
        """queries (N, D) → 각 질의의 [(이름, 유사도)] 상위 top_k."""
        results = []
        if not self.names:
            return [[] for _ in range(len(queries))]
        similarity = queries @ self.embeddings.T
        for row in similarity:
            best = np.full(len(self.names), -np.inf, np.float32)
            np.maximum.at(best, self.row_object, row)
            order = np.argsort(-best)[:top_k]
            results.append([(self.names[i], float(best[i])) for i in order])
        return results

    def info(self, embedding_label):
        """/amr/vision/registry_info JSON 내용."""
        return dict(schema_version=SCHEMA_VERSION, gallery_version=self.version, embedding_model=embedding_label,
                    objects=[dict(name=name, category=self.objects[name]["category"],
                                  description=self.objects[name]["description"],
                                  images=len(self.objects[name]["images"])) for name in self.names])


def load_gallery(root, embedding_identity, crop_padding):
    """폴더·색인·현재 모델이 모두 맞을 때만 Gallery를 돌려준다. 다르면 이유와 함께 예외."""
    root = Path(root).expanduser()
    objects = load_objects(root)
    index_path, matrix_path = root / "index" / "index.json", root / "index" / "embeddings.npy"
    if not objects:
        # 마지막 물체를 지운 경우도 정상 상태다. 빈 갤러리로 알리고 검색하지 않는다.
        return Gallery([], dict(gallery_version=None, rows=[]),
                       np.zeros((0, embedding_identity["dimension"]), np.float32))
    if not index_path.is_file() or not matrix_path.is_file():
        raise FileNotFoundError(f"색인이 없습니다. registry_tool reindex 필요: {root / 'index'}")
    index = json.loads(index_path.read_text(encoding="utf-8"))
    if index.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("index.json schema_version이 다릅니다.")
    if index["embedding_model"].get("sha256") != embedding_identity["sha256"]:
        raise ValueError("색인을 만든 임베딩 모델이 현재 모델과 다릅니다. registry_tool reindex 필요")
    if abs(float(index["crop_padding"]) - float(crop_padding)) > 1e-9:
        raise ValueError(f"색인 crop 여백({index['crop_padding']})과 노드 설정({crop_padding})이 다릅니다.")
    if file_sha256(matrix_path) != index["embeddings_sha256"]:
        raise ValueError("embeddings.npy가 index.json과 짝이 맞지 않습니다(색인 갱신 중이면 다시 시도).")
    expected = sorted((meta["name"], image["file"], image["sha256"]) for meta in objects for image in meta["images"])
    actual = sorted((row["name"], row["file"], row["sha256"]) for row in index["rows"])
    if expected != actual:
        raise ValueError("등록 폴더와 색인이 다릅니다(사진 추가·삭제 후 색인 미갱신). registry_tool reindex 필요")
    embeddings = np.load(matrix_path, allow_pickle=False)
    if embeddings.dtype != np.float32 or embeddings.shape != (len(index["rows"]), embedding_identity["dimension"]):
        raise ValueError(f"embeddings.npy 모양이 다릅니다: {embeddings.shape}")
    return Gallery(objects, index, embeddings)


def collect_images(paths):
    """파일·폴더 목록 → 사진 파일 목록(폴더는 이름 순, 하위 폴더 제외)."""
    files = []
    for path in map(Path, paths):
        if path.is_dir():
            files.extend(sorted(p for p in path.iterdir() if p.suffix.lower() in IMAGE_SUFFIXES))
        elif path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES:
            files.append(path)
        else:
            raise FileNotFoundError(f"사진 파일/폴더가 아닙니다: {path}")
    if not files:
        raise FileNotFoundError("등록할 사진이 없습니다.")
    return files
