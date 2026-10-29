"""기존 양자화 HAR로 카메라·사진·영상의 객체탐지를 실행한다(장치 불필요).

일반 Linux는 Hailo SDK를 직접 사용한다. Windows는 UVC 수신/파일 읽기/창
표시를 Windows에서 처리하고, 기존 WSL SDK 프로세스에 RGB 입력을 파이프로
전달한다. 네트워크 포트·USB 전달·프레임 임시 파일 없이 한 모델을 재사용한다.

현재 HAR는 YOLO raw head 6개를 반환하므로 이미 ONNX와 동등성을 검사한
DFL/sigmoid 복원기를 재사용한다. NMS와 좌표 복원도 실제 전처리와 맞춘다.
이는 SDK_QUANTIZED CPU 에뮬레이션이며 HEF/Hailo-10H 실기기 실행, 실시간
속도 보장, 재학습 또는 정확도 평가가 아니다. 기본 confidence는 PT와 같은 0.25.
"""

from __future__ import annotations

import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PureWindowsPath
import queue
import struct
import subprocess
import sys
import threading
import time

import cv2
import numpy as np
import yaml

if __package__:
    from .evaluate_hailo_yolo import decode_heads
    from .prepare_hailo_yolo import digest
else:
    from evaluate_hailo_yolo import decode_heads
    from prepare_hailo_yolo import digest

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".cache"))
os.environ.setdefault("YOLO_AUTOINSTALL", "false")
DEFAULT_HAR = ROOT / "data/processed/hailo_yolo11s_v1/amr_yolo11s_quantized.har"


def parse_args(argv=None):
    """카메라/파일 입력을 구분하고 에뮬레이션 설정을 명시한다.

    인자가 없으면 Windows/Linux 카메라 표시이다. --input은 사진/영상 저장 검사,
    --worker는 Windows 연결의 내부 전용 모드이다. 모델 크기는 export에서
    읽으며 사용자가 다른 imgsz를 강제로 넣어 잘못된 HAR 입력을 만들지 않는다.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="사진·영상·폴더; 생략하면 RGB 카메라")
    parser.add_argument("--output", type=Path, help="파일 모드의 새 결과 폴더")
    parser.add_argument("--har", type=Path, default=DEFAULT_HAR)
    parser.add_argument("--export-report", type=Path, default=ROOT / "reports/hailo_yolo11s_export_v1.json")
    parser.add_argument("--quantization-report", type=Path, default=ROOT / "reports/hailo_yolo11s_optimize_cpu_v1.json")
    parser.add_argument("--config", type=Path, default=ROOT / "configs/har_inference.yaml")
    parser.add_argument("--transport", choices=("auto", "direct", "wsl"), default="auto")
    parser.add_argument("--linux-camera", action="store_true", help="Windows에서 시작하되 카메라 수신도 WSL V4L2에서 수행")
    parser.add_argument("--wsl-distro", help="설정 파일 대신 사용할 배포판")
    parser.add_argument("--wsl-python", help="설정 파일 대신 사용할 Linux SDK Python 절대 경로")
    parser.add_argument("--threads", type=int, help="0: 프로그램 제한 없이 런타임 기본값(기본), 양수: 명시적 스레드 제한")
    parser.add_argument("--timeout", type=float, help="WSL 로딩/프레임 응답 제한(초)")
    parser.add_argument("--conf", type=float, default=0.25)
    parser.add_argument("--iou", type=float, default=0.7)
    parser.add_argument("--max-frames", type=int, default=0)
    parser.add_argument("--output-max-width", type=int, default=1920)
    parser.add_argument("--show", action="store_true", help="파일 모드 결과 창 표시; 카메라는 기본 표시")
    parser.add_argument("--headless", action="store_true", help="카메라 창 없이 실행; max-frames 필요")
    parser.add_argument("--list-cameras", action="store_true", help="SDK를 로드하지 않고 실제 카메라 목록만 출력")
    parser.add_argument("--camera-name", help="장치명의 일부; Linux 기본은 유일한 RGB 장치 자동 선택")
    parser.add_argument("--camera-index", type=int)
    parser.add_argument("--camera-device", type=Path, help="Linux V4L2 장치 경로 (자동 선택 대신 지정)")
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--fps", type=float, default=30)
    parser.add_argument("--data", type=Path, default=ROOT / "data/processed/final_five_coco_synthetic_mixed_v1/data.yaml")
    parser.add_argument("--report", type=Path, help="카메라 모드의 선택적 새 JSON 기록")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.camera_name is None:
        args.camera_name = "Orbbec Gemini 335L RGB Camera" if sys.platform == "win32" and not args.linux_camera else ""
    if args.linux_camera and (sys.platform != "win32" or args.input or args.worker):
        parser.error("--linux-camera는 Windows에서 Linux 카메라를 시작하는 옵션입니다. Linux는 옵션 없이 실행하세요.")
    if args.list_cameras and args.input:
        parser.error("--list-cameras는 파일 입력과 함께 사용하지 마세요.")
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    # 누락된 설정도 모사 허용으로 해석하지 않는다. 장치 조회는 추론 없이 가능하다.
    args.allow_sdk_emulation = config.get("allow_sdk_emulation") is True
    args.wsl_distro = args.wsl_distro or config["wsl_distro"]
    args.wsl_python = args.wsl_python or config["wsl_python"]
    args.threads = args.threads if args.threads is not None else config["threads"]
    args.timeout = args.timeout if args.timeout is not None else config["timeout_seconds"]
    if not 0 <= args.conf <= 1 or not 0 <= args.iou <= 1:
        parser.error("conf/IoU는 0~1이어야 합니다.")
    if args.threads < 0 or not np.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("threads는 0 이상, timeout은 양수이어야 합니다.")
    if args.max_frames < 0 or args.output_max_width < 0:
        parser.error("max-frames/output-max-width는 0 이상이어야 합니다.")
    if args.camera_device and ((sys.platform != "linux" and not args.linux_camera) or args.camera_index is not None):
        parser.error("--camera-device는 Linux 전용이며 --camera-index와 동시에 지정하지 마세요.")
    if not args.worker and not args.list_cameras and args.headless and not args.input and not args.max_frames:
        parser.error("창 없는 카메라 실행은 --max-frames로 종료 범위를 지정하세요.")
    if args.input and args.report:
        parser.error("파일 모드는 --output 안에 summary.json을 저장합니다. --report는 카메라용입니다.")
    if not args.input and args.output and not args.worker:
        parser.error("--output은 파일 모드용이며 카메라는 녹화하지 않습니다.")
    return args


def model_spec(args):
    """실제 HAR의 해시와 export 기록을 대조한다. 임의의 다른 모델은 거부한다."""
    export = json.loads(args.export_report.read_text(encoding="utf-8"))
    quant = json.loads(args.quantization_report.read_text(encoding="utf-8"))
    if quant.get("status") != "actual_yolo_cpu_quantization_passed":
        raise ValueError("성공한 양자화 기록이 아닙니다.")
    if digest(args.har) != quant["quantized_sha256"]:
        raise ValueError("HAR 해시가 양자화 기록과 다릅니다. 해당 HAR의 보고서를 지정하세요.")
    if export.get("status") != "onnx_export_and_parity_passed":
        raise ValueError("동등성이 확인된 export 기록이 아닙니다.")
    shape = export["input_shape"]
    if len(shape) != 4 or shape[:2] != [1, 3] or shape[2] != shape[3]:
        raise ValueError(f"지원하지 않는 입력 shape: {shape}")
    if len(export["heads"]) != 6 or export["reg_max"] <= 0:
        raise ValueError("기존 6-head DFL 구조가 아닙니다.")
    return export, quant


def prepare_frame(frame, size):
    """원본 BGR→정사각 letterbox→uint8 RGB. HAR 내부 정규화 때문에 /255 금지.

    int8이라고 입력 픽셀을 signed int8로 바꾸지 않는다. SDK 모델 스크립트는
    0..255 RGB를 받아 내부에서 정규화한다. 전처리한 실제 padding을 반환해
    NMS 박스를 원본 좌표로 되돌릴 때 원본 종횡비/가림 영역을 보존한다.
    """
    from ultralytics.data.augment import LetterBox
    if frame is None or frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype != np.uint8:
        raise ValueError("uint8 BGR 컬러 입력이 필요합니다.")
    height, width = frame.shape[:2]
    if min(height, width) <= 0:
        raise ValueError("빈 프레임입니다.")
    ratio = min(size / height, size / width)
    left = round((size - round(width * ratio)) / 2 - 0.1)
    top = round((size - round(height * ratio)) / 2 - 0.1)
    image = LetterBox(new_shape=(size, size), auto=False, scaleup=True)(image=frame)
    return np.ascontiguousarray(image[:, :, ::-1]), (ratio, left, top)


def restore_boxes(boxes, transform, shape):
    """letterbox padding을 제거하고 원본 프레임 경계 안으로 좌표를 복원한다."""
    boxes = np.asarray(boxes, dtype=np.float32).reshape(-1, 6).copy()
    ratio, left, top = transform
    height, width = shape[:2]
    boxes[:, [0, 2]] = np.clip((boxes[:, [0, 2]] - left) / ratio, 0, width)
    boxes[:, [1, 3]] = np.clip((boxes[:, [1, 3]] - top) / ratio, 0, height)
    return boxes


def configure_cpu_threads(threads, tf, torch, opencv):
    """0이면 TF·PyTorch·OpenCV의 병렬성 설정을 건드리지 않는다.

    0을 PyTorch에 그대로 전달하면 오류, OpenCV에 전달하면 단일 스레드가
    되어 '제한 해제'와 반대가 된다. 따라서 setter 자체를 호출하지 않는다.
    양수는 사용자가 비교용으로 명시한 경우만 기존 제한 정책을 적용한다.
    CPU affinity·메모리·전력·OS 우선순위 제한은 설정하지 않는다.
    """
    if threads > 0:
        tf.config.threading.set_intra_op_parallelism_threads(threads)
        tf.config.threading.set_inter_op_parallelism_threads(1)
        torch.set_num_threads(threads)
        opencv.setNumThreads(1)
    return {"cpu_threads": threads,
            "cpu_thread_policy": "runtime defaults; no application cap" if threads == 0 else "explicit application cap",
            "available_cpu_count": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count(),
            "tf_intra_op_threads_setting": tf.config.threading.get_intra_op_parallelism_threads(),
            "tf_inter_op_threads_setting": tf.config.threading.get_inter_op_parallelism_threads(),
            "torch_intra_op_threads": torch.get_num_threads(),
            "torch_inter_op_threads": torch.get_num_interop_threads(),
            "opencv_threads": opencv.getNumThreads()}


class HarEngine:
    """검증된 HAR의 양자화 모델·추론 함수를 한 번 준비해 재사용한다.

    SDK5.4의 runner.infer는 내부 모델은 재사용하지만 dataset 실행 함수는
    호출마다 새로 정의한다. 카메라처럼 한 프레임씩 요청하면 TensorFlow
    tracing 준비가 반복되어 연산보다 준비에 오래 걸린다. 공개 API인
    get_keras_model(SDK_QUANTIZED)로 같은 HAR 모델을 받고, 고정 입력의
    tf.function 하나를 재사용한다. 가중치·양자화·SDK 내부를 수정하거나
    PT/ONNX 모델로 교체하지 않는다. 최초 tracing 비용은 여전히 존재한다.
    """

    def __init__(self, args):
        if not getattr(args, "allow_sdk_emulation", False):
            raise RuntimeError("HAR SDK 모사가 비활성화되어 있습니다. 실제 Hailo 추론은 HEF와 연결된 Hailo 장치가 필요합니다.")
        if sys.platform != "linux":
            raise RuntimeError("Hailo SDK 직접 실행은 설치된 Linux 환경이 필요합니다. Windows는 --transport wsl을 쓰세요.")
        self.export, quant = model_spec(args)
        # 기존 RTX/TF 바이너리 문제를 재발시키지 않는 CPU SDK 경로이다.
        # 이미 검증된 SDK를 그대로 사용하며 의존성/GPU 라이브러리를 교체하지 않는다.
        os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
        import tensorflow as tf
        tf.config.set_visible_devices([], "GPU")
        import torch
        thread_settings = configure_cpu_threads(args.threads, tf, torch, cv2)
        from hailo_sdk_client import ClientRunner, InferenceContext
        self.runner = ClientRunner(har=str(args.har))
        hn = self.runner.get_hn_dict()
        order = hn["net_params"]["output_layers_order"]
        if len(order) != len(self.export["heads"]):
            raise ValueError("HAR 출력 수와 export head 수가 다릅니다.")
        for name, head in zip(order, self.export["heads"]):
            layer = hn["layers"][name]
            if head["node_name"] not in layer["original_names"]:
                raise ValueError(f"HAR 출력 순서가 export와 다릅니다: {name}")
        self.metadata = {"backend": "HAR SDK_QUANTIZED", "device": "CPU",
                         "compute_precision": "quantized SDK emulation",
                         "hailo_hardware_test": False, "har_sha256": quant["quantized_sha256"],
                         "sdk_context": "SDK_QUANTIZED", **thread_settings,
                         "sdk_call_path": "get_keras_model + persistent tf.function (jit_compile=False)",
                         "speed_note": "CPU SDK emulation throughput; not Hailo-10H FPS"}
        self.stack = ExitStack()
        try:
            self.stack.enter_context(tf.device("/CPU:0"))
            self.context = self.stack.enter_context(self.runner.infer_context(InferenceContext.SDK_QUANTIZED))
            self.tf = tf
            self.keras_model = self.runner.get_keras_model(self.context)
            n, channels, height, width = self.export["input_shape"]
            input_shape = (n, height, width, channels)
            sample = tf.zeros(input_shape, dtype=tf.float32)
            # SDK의 build는 shape 튜플이 아니라 batched Dataset을 받는다.
            # 공개 추론 경로와 같은 signature로 한 번만 준비한다.
            self.keras_model.build(tf.data.Dataset.from_tensors((sample, {})))

            @tf.function(input_signature=[tf.TensorSpec(input_shape, tf.float32)],
                         autograph=False, jit_compile=False)
            def forward(batch):
                # 현재 양자화 모델의 XLA 미지원 기록이 있어 JIT를 강제하지 않는다.
                return self.keras_model(batch, training=False)

            self.forward = forward
        except BaseException:
            self.stack.close()
            raise

    def infer(self, pixels, conf, iou):
        """NHWC head→검증된 DFL 복원→클래스별 NMS. 카메라와 같이 single-label 사용."""
        import torch
        from ultralytics.utils.nms import non_max_suppression
        started = time.perf_counter()
        tensor = self.tf.convert_to_tensor(pixels.astype(np.float32)[None], dtype=self.tf.float32)
        # numpy 변환까지 기다려 실제 CPU 연산 완료 시간을 측정한다.
        heads = [value.numpy() for value in self.tf.nest.flatten(self.forward(tensor))]
        inference_ms = (time.perf_counter() - started) * 1000
        if len(heads) != 6:
            raise ValueError("HAR에서 6개 raw head를 받지 못했습니다.")
        for value, head in zip(heads, self.export["heads"]):
            shape = head["shape_nchw"]
            if list(np.asarray(value).shape) != [shape[0], shape[2], shape[3], shape[1]]:
                raise ValueError("HAR head의 실제 shape가 export와 다릅니다.")
        decoded = decode_heads([np.asarray(x).transpose(0, 3, 1, 2) for x in heads],
                               self.export["heads"], self.export["reg_max"], len(self.export["classes"]))
        boxes = non_max_suppression(torch.from_numpy(decoded), conf_thres=conf, iou_thres=iou,
                                    multi_label=False, nc=len(self.export["classes"]), max_det=300)[0]
        return boxes.cpu().numpy(), inference_ms

    def close(self):
        """SDK context 자원을 해제한다. 모델/원본 파일은 저장하거나 수정하지 않는다."""
        self.stack.close()


def read_exact(handle, size):
    """파이프는 한 번 read로 모든 바이트를 주지 않을 수 있으므로 끝까지 읽는다."""
    parts = []
    remaining = size
    while remaining:
        part = handle.read(remaining)
        if not part:
            raise EOFError("HAR 입력 파이프가 중간에 닫혔습니다.")
        parts.append(part)
        remaining -= len(part)
    return b"".join(parts)


def worker(args):
    """고정 크기 RGB 바이트만 받는 로컬 자식 프로세스. pickle/포트/파일 교환 없음.

    SDK C 라이브러리도 stdout으로 로그를 출력하므로 fd 자체를 stderr로
    돌리고, 복제해 둔 원래 stdout에만 JSON 응답을 쓴다. 로그가 응답에
    섞여 Windows 쪽 JSON 해석을 깨뜨리는 것을 막는다.
    """
    response = os.fdopen(os.dup(sys.stdout.fileno()), "wb", buffering=0)
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    engine = None
    try:
        engine = HarEngine(args)
        size = engine.export["input_shape"][2]
        response.write((json.dumps({"ready": True, "metadata": engine.metadata}) + "\n").encode())
        while True:
            raw = sys.stdin.buffer.read(4)
            if not raw:
                break
            if len(raw) < 4:
                raw += read_exact(sys.stdin.buffer, 4 - len(raw))
            length = struct.unpack("!I", raw)[0]
            if length == 0:
                break
            if length != size * size * 3:
                raise ValueError("프레임 크기가 HAR 입력과 다릅니다.")
            pixels = np.frombuffer(read_exact(sys.stdin.buffer, length), np.uint8).reshape(size, size, 3)
            boxes, milliseconds = engine.infer(pixels, args.conf, args.iou)
            message = {"boxes": boxes.tolist(), "inference_ms": milliseconds}
            response.write((json.dumps(message, allow_nan=False) + "\n").encode())
        return 0
    except Exception as exc:
        response.write((json.dumps({"error": str(exc)}, ensure_ascii=False) + "\n").encode("utf-8"))
        return 1
    finally:
        if engine is not None:
            engine.close()
        response.close()


def wsl_path(path):
    """Windows 드라이브 경로만 /mnt로 연결한다. shell 문자열을 만들지 않는다."""
    absolute = str(Path(path).resolve())
    win = PureWindowsPath(absolute)
    if not win.drive or len(win.drive) != 2 or win.drive[1] != ":":
        raise ValueError("WSL 연결은 로컬 Windows 드라이브의 파일을 사용하세요.")
    return str(Path("/mnt") / win.drive[0].lower() / Path(*win.parts[1:])).replace("\\", "/")


class WslEngine:
    """Windows의 BGR 전처리 입력을 기존 WSL Python으로 보내는 단순 파이프."""

    def __init__(self, args):
        if os.name != "nt":
            raise ValueError("--transport wsl은 Windows에서만 사용합니다. Linux에서는 direct를 쓰세요.")
        self.export, _ = model_spec(args)
        self.timeout = args.timeout
        self.messages = queue.Queue()
        command = ["wsl.exe", "-d", args.wsl_distro, "--cd", wsl_path(ROOT), "--exec",
                   args.wsl_python, "-u", wsl_path(Path(__file__)), "--worker", "--transport", "direct",
                   "--har", wsl_path(args.har), "--export-report", wsl_path(args.export_report),
                   "--quantization-report", wsl_path(args.quantization_report), "--config", wsl_path(args.config),
                   "--threads", str(args.threads), "--conf", str(args.conf), "--iou", str(args.iou)]
        # 네이티브 창이 튀어나오지 않게 하고, 로그는 현재 터미널로 흘려 pipe를 막지 않는다.
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        creationflags=subprocess.CREATE_NO_WINDOW)
        self.reader = threading.Thread(target=self._read_responses, daemon=True)
        self.reader.start()
        try:
            message = self._response()
            if not message.get("ready"):
                raise RuntimeError("HAR SDK 준비 응답을 받지 못했습니다.")
            self.metadata = dict(message["metadata"], transport="Windows to WSL pipe", wsl_distro=args.wsl_distro)
        except BaseException:
            self.close()
            raise

    def _read_responses(self):
        """대기 시간 제한을 적용하도록 stdout 읽기만 별도 스레드에서 수행한다."""
        try:
            for line in self.process.stdout:
                self.messages.put(line)
        except (OSError, ValueError):
            # 메인 루프의 정상 종료로 stdout이 닫힌 경우 불필요한 스레드 예외를 숨긴다.
            pass
        finally:
            self.messages.put(None)

    def _response(self):
        """worker 오류·종료·시간 초과를 정상 빈 검출과 구분한다."""
        try:
            line = self.messages.get(timeout=self.timeout)
        except queue.Empty as exc:
            raise TimeoutError(f"HAR 응답이 {self.timeout:g}초를 초과했습니다. 종료 후 SDK 로그를 확인하세요.") from exc
        if line is None:
            raise RuntimeError("WSL HAR 프로세스가 종료됐습니다. 배포판/Python/SDK 및 터미널 로그를 확인하세요.")
        try:
            message = json.loads(line)
        except (ValueError, UnicodeError) as exc:
            raise RuntimeError(f"HAR 응답을 해석할 수 없습니다: {line[:300]!r}") from exc
        if "error" in message:
            raise RuntimeError(message["error"])
        return message

    def infer(self, pixels, conf, iou):
        """한 프레임만 보내고 응답을 기다린다. 느린 SDK에 프레임을 쌓지 않는다."""
        payload = pixels.tobytes()
        self.process.stdin.write(struct.pack("!I", len(payload)))
        self.process.stdin.write(payload)
        self.process.stdin.flush()
        message = self._response()
        return np.asarray(message["boxes"], dtype=np.float32).reshape(-1, 6), message["inference_ms"]

    def close(self):
        """카메라 종료/오류 시 자식 SDK도 종료한다. 다른 WSL 작업은 건드리지 않는다."""
        if self.process.poll() is None:
            try:
                self.process.stdin.write(struct.pack("!I", 0))
                self.process.stdin.flush()
            except (OSError, ValueError):
                pass
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                self.process.wait(timeout=10)
        self.process.stdin.close()
        self.process.stdout.close()


class HarDetector:
    """기존 사진·영상·카메라 코드에 연결하는 작은 Results 어댑터(추론은 HAR만)."""

    task = "detect"

    def __init__(self, args):
        transport = args.transport
        if transport == "auto":
            transport = "wsl" if os.name == "nt" else "direct"
        self.engine = WslEngine(args) if transport == "wsl" else HarEngine(args)
        self.names = dict(enumerate(self.engine.export["classes"]))
        self.size = self.engine.export["input_shape"][2]
        self.execution_metadata = dict(self.engine.metadata, transport=transport)
        self.conf, self.iou = args.conf, args.iou

    def predict(self, source, **options):
        """박스 표시/JSONL 인터페이스만 재사용한다. PT 모델은 로드하지 않는다."""
        import torch
        from ultralytics.engine.results import Results
        if options.get("imgsz", self.size) != self.size:
            raise ValueError("HAR의 고정 입력 크기와 imgsz가 다릅니다.")
        conf, iou = options.get("conf", self.conf), options.get("iou", self.iou)
        if conf != self.conf or iou != self.iou:
            raise ValueError("HAR 실행 중 임계값 변경은 지원하지 않습니다. 재실행하세요.")
        started = time.perf_counter()
        pixels, transform = prepare_frame(source, self.size)
        boxes, inference_ms = self.engine.infer(pixels, conf, iou)
        boxes = restore_boxes(boxes, transform, source.shape)
        result = Results(source, path="HAR SDK emulation", names=self.names, boxes=torch.from_numpy(boxes))
        # 공유 카메라 루프가 표시하는 것은 실제 SDK 호출 시간뿐이다.
        # 분리 측정하지 않은 전후처리 시간을 임의의 0ms로 기록하지 않는다.
        result.speed = {"inference": inference_ms}
        # 모델 실행 시간과 Windows 왕복/전후처리를 포함한 시간을 구분한다.
        result.har_roundtrip_ms = (time.perf_counter() - started) * 1000
        result.har_execution_label = "HAR SDK_QUANTIZED CPU emulation - NOT Hailo hardware"
        return [result]

    def close(self):
        self.engine.close()


def media_run(args, model):
    """기존 파일 표시·인코딩·JSONL 기능을 재사용하고 실행 엔진을 정확히 기록한다."""
    if __package__:
        from . import predict_real_media as media
    else:
        import predict_real_media as media
    if model.names != media.EXPECTED_NAMES:
        raise ValueError("기존 파일 검사기의 클래스와 HAR 클래스가 다릅니다.")
    files = media.media_files(args.input)
    destination = media.output_dir(args.output)
    args.imgsz, args.device = model.size, "cpu"
    summary = {"har": str(args.har.resolve()), "classes": model.names,
               "settings": {"confidence": args.conf, "nms_iou": args.iou, "imgsz": model.size,
                            "max_frames_per_video": args.max_frames, "output_max_width": args.output_max_width,
                            "square_input": True, "show": args.show},
               **model.execution_metadata, "ground_truth_evaluation": False, "files": [], "status": "running"}
    try:
        with (destination / "detections.jsonl").open("x", encoding="utf-8") as handle:
            for index, path in enumerate(files, 1):
                is_video = path.suffix.lower() in media.VIDEO_SUFFIXES
                target = destination / "annotated" / (f"{index:04d}_{media.safe_stem(path)}_har" +
                                                       (".mp4" if is_video else ".jpg"))
                print(f"[{index}/{len(files)}] HAR SDK emulation: {path}", flush=True)
                function = media.video_result if is_video else media.image_result
                summary["files"].append(function(path, target, model, args, handle))
                handle.flush()
                if summary["files"][-1]["stopped_by_user"]:
                    break
        summary["status"] = "completed"
    except BaseException as exc:
        summary.update(status="interrupted" if isinstance(exc, KeyboardInterrupt) else "failed", error=str(exc))
        raise
    finally:
        (destination / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"HAR 결과: {destination}", flush=True)


def camera_run(args, model):
    """OS별 DirectShow/V4L2 수신과 기존 표시/보고 루프를 공유한다."""
    if __package__:
        from . import predict_camera as camera
    else:
        import predict_camera as camera
    values = ["--conf", str(args.conf), "--iou", str(args.iou), "--imgsz", str(model.size),
              "--width", str(args.width), "--height", str(args.height), "--fps", str(args.fps),
              "--camera-name", args.camera_name, "--data", str(args.data), "--max-frames", str(args.max_frames)]
    if args.camera_index is not None:
        values += ["--camera-index", str(args.camera_index)]
    if args.camera_device is not None:
        values += ["--camera-device", str(args.camera_device)]
    if args.headless:
        values += ["--headless"]
    if args.report:
        values += ["--report", str(args.report)]
    camera_args = camera.parse_args(values)
    camera_args.weight = args.har
    report = {"status": "failed", "started_at_utc": datetime.now(timezone.utc).isoformat()}
    try:
        camera.run(camera_args, report, model=model)
    except Exception as exc:
        report.update(status="failed", error=str(exc))
        raise
    finally:
        report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        if args.report:
            with args.report.open("x", encoding="utf-8") as handle:
                json.dump(report, handle, ensure_ascii=False, indent=2, allow_nan=False)
                handle.write("\n")
        print(json.dumps(report, ensure_ascii=False), flush=True)


def launch_linux_camera(args):
    """Windows 클릭 시작용. Windows 수신 브리지와 달리 카메라도 Linux V4L2에서 연다.

    이미 연결된 USB만 사용하며 설치·bind·attach·권한 변경은 자동 수행하지
    않는다. 명령은 토큰 배열로 전달해 공백·한글 경로를 shell로 재해석하지 않는다.
    """
    command = ["wsl.exe", "-d", args.wsl_distro, "--cd", wsl_path(ROOT), "--exec", args.wsl_python,
               "-u", wsl_path(Path(__file__)), "--transport", "direct", "--conf", str(args.conf),
               "--iou", str(args.iou), "--width", str(args.width), "--height", str(args.height),
               "--fps", str(args.fps), "--max-frames", str(args.max_frames), "--threads", str(args.threads),
               "--camera-name", args.camera_name]
    for option, path in (("--config", args.config), ("--har", args.har), ("--data", args.data),
                         ("--export-report", args.export_report), ("--quantization-report", args.quantization_report)):
        command += [option, wsl_path(path)]
    if args.camera_device is not None:
        command += ["--camera-device", str(args.camera_device).replace("\\", "/")]
    if args.camera_index is not None:
        command += ["--camera-index", str(args.camera_index)]
    if args.report:
        command += ["--report", wsl_path(args.report)]
    if args.headless:
        command += ["--headless"]
    if args.list_cameras:
        command += ["--list-cameras"]
    print("Linux V4L2에서 카메라 수신 + HAR 직접 추론. USB는 WSL에 연결되어 있어야 합니다.", flush=True)
    return subprocess.call(command)


def main(argv=None):
    """환경을 자동 대체하지 않으며 실패·중단·정상 빈 검출을 구분해 종료한다."""
    args = parse_args(argv)
    if not args.list_cameras and not args.allow_sdk_emulation:
        # SDK 로딩/WSL 자식 실행/카메라 점유 전에 거부한다. CPU/PT로 자동 대체하지 않는다.
        print("HAR SDK 모사는 사용자 요청으로 중단되었습니다. "
              "실기기 실행은 HEF + Hailo 장치가 필요하며 PT 실행은 별도 프로그램입니다.",
              file=sys.stderr, flush=True)
        return 1
    if args.worker:
        return worker(args)
    if args.linux_camera:
        try:
            return launch_linux_camera(args)
        except KeyboardInterrupt:
            return 130
    model = None
    try:
        if not args.input:
            if __package__:
                from . import predict_camera as camera
            else:
                import predict_camera as camera
            # 카메라가 전혀 없는 WSL에서 모델 로딩에 수십 초를 낭비하지 않는다.
            # 조회/선택만 수행하며 스트림 점유·USB attach/권한 변경은 하지 않는다.
            camera.camera_selection(args)
            if args.list_cameras:
                return 0
        print("HAR SDK_QUANTIZED CPU 에뮬레이션 준비 중. 최초 로딩/추론은 느릴 수 있습니다.", flush=True)
        model = HarDetector(args)
        print(json.dumps(model.execution_metadata, ensure_ascii=False), flush=True)
        if args.input:
            media_run(args, model)
        else:
            camera_run(args, model)
        return 0
    except KeyboardInterrupt:
        print("사용자 중단. 처리 자원을 해제합니다.", flush=True)
        return 130
    except Exception as exc:
        print(f"HAR 오류: {exc}", file=sys.stderr, flush=True)
        if args.report and not args.report.exists() and args.report.parent.is_dir():
            # SDK 로딩 이전의 카메라 preflight 실패도 실행 성공으로 오인하지 않게 기록한다.
            with args.report.open("x", encoding="utf-8") as handle:
                json.dump({"status": "failed", "error": str(exc), "frames": 0,
                           "checked_at_utc": datetime.now(timezone.utc).isoformat(),
                           "confidence": args.conf, "hailo_hardware_test": False}, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
        return 1
    finally:
        if model is not None:
            model.close()


if __name__ == "__main__":
    raise SystemExit(main())
