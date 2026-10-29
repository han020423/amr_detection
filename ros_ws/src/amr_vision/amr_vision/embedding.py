"""등록 물체 검색용 이미지 임베딩(OpenVINO). 모델 선택·기준값은 VLM 프로젝트 PoC가 정한다.

모델 폴더 규격(embedding.json + OpenVINO IR 또는 ONNX):
  {"schema_version": 1, "name": "MobileCLIP2-S0", "version": "<저장소@revision 정밀도>",
   "model_file": "image_encoder.xml", "input_size": 256,
   "resize": "shortest_side_center_crop" | "stretch",
   "interpolation": "area" | "linear" | "cubic", "color_order": "RGB" | "BGR",
   "scale": 255.0, "mean": [0, 0, 0], "std": [1, 1, 1]}
입력: (x/scale - mean)/std, NCHW float32, batch 1, 정적 크기. 출력: (1, D) → L2 정규화.
갤러리 색인과 실시간 검색은 이 모듈의 같은 전처리를 쓴다. PoC 기준값도 이 전처리로 정해야 한다.
"""
import hashlib
import json
import math
from pathlib import Path
import time

import cv2
import numpy as np

from .inference import resolve_openvino_device

SPEC_FILE = "embedding.json"
INTERPOLATION = {"area": cv2.INTER_AREA, "linear": cv2.INTER_LINEAR, "cubic": cv2.INTER_CUBIC}


def load_spec(model_dir):
    model_dir = Path(model_dir).expanduser().resolve()
    path = model_dir / SPEC_FILE
    if not path.is_file():
        raise FileNotFoundError(f"임베딩 모델 폴더에 {SPEC_FILE}이 없습니다: {model_dir}")
    spec = json.loads(path.read_text(encoding="utf-8"))
    required = ("schema_version", "name", "version", "model_file", "input_size", "resize",
                "interpolation", "color_order", "scale", "mean", "std")
    missing = [key for key in required if key not in spec]
    if missing:
        raise ValueError(f"{SPEC_FILE} 항목 누락: {missing}")
    if spec["schema_version"] != 1 or spec["resize"] not in ("shortest_side_center_crop", "stretch") or \
            spec["interpolation"] not in INTERPOLATION or spec["color_order"] not in ("RGB", "BGR") or \
            not (isinstance(spec["input_size"], int) and 16 <= spec["input_size"] <= 1024) or \
            len(spec["mean"]) != 3 or len(spec["std"]) != 3 or min(spec["std"]) <= 0 or \
            not (math.isfinite(spec["scale"]) and spec["scale"] > 0):
        raise ValueError(f"{SPEC_FILE} 값이 규격과 다릅니다: {path}")
    model_file = model_dir / spec["model_file"]
    files = [model_file]
    if model_file.suffix.lower() == ".xml":
        files.append(model_file.with_suffix(".bin"))
    elif model_file.suffix.lower() != ".onnx":
        raise ValueError("model_file은 OpenVINO .xml 또는 .onnx여야 합니다.")
    for file in files:
        if not file.is_file():
            raise FileNotFoundError(f"임베딩 모델 파일이 없습니다: {file}")
    return model_dir, spec, files


def model_sha256(spec_path, files):
    """모델 파일과 embedding.json을 함께 해시한다. 전처리만 바뀌어도 색인을 다시 만들게 한다."""
    digest = hashlib.sha256()
    for path in [spec_path, *files]:
        digest.update(path.name.encode())
        with open(path, "rb") as stream:
            for block in iter(lambda: stream.read(1 << 20), b""):
                digest.update(block)
    return digest.hexdigest()


def crop_box(image, box, padding):
    """박스를 가로·세로 padding 비율만큼 넓혀 자른다(영상 밖은 잘라냄). box=None이면 전체."""
    height, width = image.shape[:2]
    if box is None:
        return image
    x1, y1, x2, y2 = (float(v) for v in box)
    pad_x, pad_y = (x2 - x1) * padding, (y2 - y1) * padding
    x1, y1 = max(0, int(math.floor(x1 - pad_x))), max(0, int(math.floor(y1 - pad_y)))
    x2, y2 = min(width, int(math.ceil(x2 + pad_x))), min(height, int(math.ceil(y2 + pad_y)))
    if x2 - x1 < 2 or y2 - y1 < 2:
        raise ValueError(f"자를 영역이 너무 작습니다: {box}")
    return image[y1:y2, x1:x2]


class Embedder:
    """OpenVINO 컴파일 모델 하나. 호출은 한 스레드에서만 한다(노드의 장면 worker)."""

    def __init__(self, model_dir, device="intel:cpu", num_threads=0):
        import openvino as ov
        self.model_dir, self.spec, files = load_spec(model_dir)
        core = ov.Core()
        self.device, target = resolve_openvino_device(device, core.available_devices)
        config = {"PERFORMANCE_HINT": "LATENCY"}
        if target == "CPU" and num_threads > 0:
            # YOLO와 같은 CPU를 나눠 쓰므로 임베딩 스레드 수를 제한할 수 있게 한다.
            config["INFERENCE_NUM_THREADS"] = int(num_threads)
        model = core.read_model(str(files[0]))
        size = self.spec["input_size"]
        if model.input().partial_shape.is_dynamic or list(model.input().shape) != [1, 3, size, size]:
            raise ValueError(f"임베딩 모델 입력은 [1,3,{size},{size}] 정적 크기여야 합니다: {model.input().partial_shape}")
        self.compiled = core.compile_model(model, target, config)
        self.request = self.compiled.create_infer_request()
        actual = [str(d) for d in self.compiled.get_property("EXECUTION_DEVICES")]
        if not actual or any(d != target and not (target == "GPU" and d.startswith("GPU.")) for d in actual):
            raise RuntimeError(f"임베딩 실행 장치가 요청과 다릅니다: requested={target}, actual={actual}")
        output = self.compiled.output(0)
        if output.partial_shape.is_dynamic or len(output.shape) != 2 or output.shape[0] != 1:
            raise ValueError(f"임베딩 모델 출력은 (1, D)여야 합니다: {output.partial_shape}")
        self.dimension = int(output.shape[1])
        self.mean = np.asarray(self.spec["mean"], np.float32).reshape(3, 1, 1)
        self.std = np.asarray(self.spec["std"], np.float32).reshape(3, 1, 1)
        self.identity = dict(
            name=self.spec["name"], version=self.spec["version"], dimension=self.dimension,
            sha256=model_sha256(self.model_dir / SPEC_FILE, files),
            preprocess={k: self.spec[k] for k in ("input_size", "resize", "interpolation",
                                                   "color_order", "scale", "mean", "std")})
        precision = self.compiled.get_property("INFERENCE_PRECISION_HINT")
        self.details = dict(embedding_model=self.label, embedding_device=",".join(actual),
                            embedding_device_name=str(core.get_property(target, "FULL_DEVICE_NAME")),
                            embedding_precision=precision.get_type_name() if hasattr(precision, "get_type_name") else str(precision),
                            embedding_dimension=self.dimension)

    @property
    def label(self):
        """registry_info의 embedding_model 문자열: 이름@버전 sha256 앞 12자리."""
        return f"{self.identity['name']}@{self.identity['version']} sha256:{self.identity['sha256'][:12]}"

    def preprocess(self, bgr):
        size, spec = self.spec["input_size"], self.spec
        interpolation = INTERPOLATION[spec["interpolation"]]
        height, width = bgr.shape[:2]
        if spec["resize"] == "stretch":
            image = cv2.resize(bgr, (size, size), interpolation=interpolation)
        else:
            scale = size / min(height, width)
            resized = cv2.resize(bgr, (max(size, round(width * scale)), max(size, round(height * scale))),
                                 interpolation=interpolation)
            top, left = (resized.shape[0] - size) // 2, (resized.shape[1] - size) // 2
            image = resized[top:top + size, left:left + size]
        if spec["color_order"] == "RGB":
            image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        tensor = image.transpose(2, 0, 1).astype(np.float32) / float(spec["scale"])
        return ((tensor - self.mean) / self.std)[None]

    def embed_tensor(self, tensor):
        """전처리된 (1,3,S,S) 입력 → L2 정규화 (D,) 벡터."""
        output = np.asarray(self.request.infer({0: tensor})[self.compiled.output(0)], np.float32)[0]
        norm = float(np.linalg.norm(output))
        if not math.isfinite(norm) or norm <= 0:
            raise RuntimeError("임베딩 출력이 유효하지 않습니다.")
        return output / norm

    def embed(self, crops):
        """BGR crop 목록 → (N, D) L2 정규화 행렬과 소요 ms."""
        started = time.perf_counter()
        vectors = np.zeros((len(crops), self.dimension), np.float32)
        for index, crop in enumerate(crops):
            vectors[index] = self.embed_tensor(self.preprocess(crop))
        return vectors, (time.perf_counter() - started) * 1000.0
