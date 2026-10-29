"""Windows/Linux RGB 카메라에 기존 YOLO 또는 HAR 어댑터를 연결한다.

Gemini 335L은 RGB와 Depth를 서로 다른 DirectShow 장치로 노출한다.
Linux는 V4L2 장치의 이름·capture capability·FourCC 형식을 조회한다.
따라서 카메라 번호 0을 가정하지 않고 실제 장치명/형식에서 RGB를 선택한다.
pygrabber는 이름 조회에만, OpenCV는 BGR 영상 수신과 표시, Ultralytics는
기존 .pt 가중치의 추론에 사용한다. predict_har.py는 같은 루프에 HAR 추론
어댑터를 전달한다. Depth/거리 계산, 추적, 학습, HEF 실기기 실행 및 안전
제어는 수행하지 않는다. RGB 입력을 위한 Orbbec SDK는 불필요하다.

프레임과 annotation은 저장하지 않는다. --report를 명시한 경우에만 장치,
가중치 해시, 클래스, 설정, 처리 속도를 JSON으로 기록한다. 화면의 FPS는
현재 PC의 영상 수신·추론·박스 표시 처리율이지 Hailo 속도나 탐지 정확도가 아니다.
"""

from __future__ import annotations

import argparse
from collections import Counter, deque
from datetime import datetime, timezone
import hashlib
import errno
import json
import math
import os
from pathlib import Path
import re
import struct
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".cache"))
os.environ.setdefault("YOLO_AUTOINSTALL", "false")

import cv2
import numpy as np
import yaml


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """설정은 CLI로 바꿀 수 있으며 기본값은 현재 HEF의 원본 모델과 동일하다."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list-cameras", action="store_true", help="실제 장치 목록만 출력(Windows DirectShow / Linux V4L2)")
    parser.add_argument("--camera-name", default="Orbbec Gemini 335L RGB Camera" if sys.platform == "win32" else "",
                        help="선택할 장치명; Linux 생략 시 RGB 지원 장치가 하나이면 자동 선택")
    parser.add_argument("--camera-index", type=int, help="장치 목록에서 확인한 번호; 이름 자동 선택 대신 사용")
    parser.add_argument("--camera-device", type=Path, help="Linux 장치 경로, 예: /dev/video2; index와 동시 지정 금지")
    parser.add_argument("--weight", type=Path,
                        default=ROOT / "runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/weights/epoch22.pt")
    parser.add_argument("--data", type=Path, default=ROOT / "data/processed/final_five_coco_synthetic_mixed_v1/data.yaml",
                        help="가중치의 클래스 순서를 대조할 실제 학습 YAML")
    parser.add_argument("--device", default="auto", help="auto: CUDA 가능 시 GPU0, 그 외 CPU; cpu 또는 GPU 번호도 가능")
    parser.add_argument("--imgsz", type=int, default=640, help="YOLO의 정사각형 입력 크기")
    parser.add_argument("--width", type=int, default=640, help="요청할 카메라 영상 너비; 실제 수신 크기도 출력")
    parser.add_argument("--height", type=int, default=480, help="카메라 높이. 모델 입력 크기와 별개이며 비율 유지 letterbox 사용")
    parser.add_argument("--fps", type=float, default=30, help="요청 카메라 FPS. 지원/실제 FPS를 보장하지 않음")
    parser.add_argument("--conf", type=float, default=0.25, help="박스 표시 최소 confidence; 기본 0.25, 낮추면 미탐뿐 아니라 오탐도 증가")
    parser.add_argument("--iou", type=float, default=0.7, help="NMS IoU 임계값")
    parser.add_argument("--max-frames", type=int, default=0, help="0은 Q/Esc/창 닫기까지 실행, 양수는 N프레임 후 종료")
    parser.add_argument("--headless", action="store_true", help="창 없이 짧은 실행 검사; --max-frames 필요")
    parser.add_argument("--report", type=Path, help="선택 사항: 새 JSON 실행 기록; 영상/사진 저장은 하지 않음")
    args = parser.parse_args(argv)
    if args.camera_device and (sys.platform != "linux" or args.camera_index is not None):
        parser.error("--camera-device는 Linux 전용이며 --camera-index와 동시에 지정할 수 없습니다.")
    if (min(args.width, args.height, args.imgsz) <= 0 or args.imgsz % 32
            or not math.isfinite(args.fps) or args.fps <= 0):
        parser.error("너비·높이·FPS는 양수이고 imgsz는 32의 배수여야 합니다.")
    if not 0 <= args.conf <= 1 or not 0 <= args.iou <= 1 or args.max_frames < 0:
        parser.error("conf/IoU는 0~1, max-frames는 0 이상이어야 합니다.")
    if args.headless and args.max_frames == 0 and not args.list_cameras:
        parser.error("창 없는 실행은 --max-frames로 종료 범위를 지정하세요.")
    if args.report and (args.report.exists() or not args.report.parent.is_dir()):
        parser.error("--report는 부모 폴더가 존재하는 새 파일이어야 합니다. 기존 기록을 덮어쓰지 않습니다.")
    return args


def list_cameras() -> list[str]:
    """OpenCV의 CAP_DSHOW와 같은 DirectShow 장치 범주의 실제 이름을 읽는다."""
    if sys.platform != "win32":
        raise RuntimeError("이 이름 조회 함수는 Windows DirectShow용입니다. Linux는 list_linux_cameras를 사용하세요.")
    try:
        from pygrabber.dshow_graph import FilterGraph
    except ImportError as exc:
        raise RuntimeError("장치명 조회 패키지가 없습니다. configs/requirements/requirements-camera.txt를 프로젝트 가상환경에 설치하세요.") from exc
    return FilterGraph().get_input_devices()


# Linux UAPI의 고정 크기 구조체이다. ioctl 번호/오프셋은 videodev2.h 기준이며
# 환경에 v4l2-ctl이 없어도 장치 capability와 형식을 조회할 수 있다.
# metadata node는 같은 카드 이름을 갖더라도 영상 capture가 아니므로 제외한다.
VIDIOC_QUERYCAP = 0x80685600  # _IOR('V', 0, struct v4l2_capability[104 bytes])
VIDIOC_ENUM_FMT = 0xC0405602  # _IOWR('V', 2, struct v4l2_fmtdesc[64 bytes])
COLOR_FORMATS = {"MJPG", "JPEG", "YUYV", "UYVY", "RGB3", "BGR3", "NV12", "NV21", "YU12", "YV12"}


def linux_camera_info(path: Path, sysfs_root: Path = Path("/sys/class/video4linux")) -> dict:
    """실제 V4L2 노드의 형식을 읽는다. 스트림 시작/설정/권한 변경은 하지 않는다.

    장치 전체 capabilities에는 다른 노드의 기능도 섞일 수 있으므로
    V4L2_CAP_DEVICE_CAPS가 있으면 해당 노드의 device_caps를 사용한다.
    픽셀 형식은 드라이버가 EINVAL을 반환할 때까지 열거한다. Y16/GREY
    같은 Depth/IR 형식은 RGB 후보에 넣지 않는다. 지원 범위는 UVC의
    single-planar capture이며 임의의 Bayer/멀티플레인 장치를 추측하지 않는다.
    """
    import fcntl
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    try:
        capability = bytearray(104)
        fcntl.ioctl(descriptor, VIDIOC_QUERYCAP, capability, True)
        card_name = bytes(capability[16:48]).split(b"\0", 1)[0].decode("utf-8", errors="replace")
        # Gemini의 실제 V4L2 card는 32바이트로 잘려 모든 노드가 같은 이름이다.
        # IR 노드도 NV12/YV12를 광고하므로 색상 형식만으로 RGB라 단정하지 않는다.
        # 실제 USB interface 문자열은 Depth/RGB를 구분하므로 있으면 우선 사용한다.
        interface_path = sysfs_root / path.name / "device/interface"
        interface_name = interface_path.read_text(encoding="utf-8").strip() if interface_path.is_file() else ""
        name = interface_name or card_name
        bus = bytes(capability[48:80]).split(b"\0", 1)[0].decode("utf-8", errors="replace")
        caps, device_caps = struct.unpack_from("=II", capability, 84)
        caps = device_caps if caps & 0x80000000 else caps
        formats = []
        if caps & 1:  # V4L2_CAP_VIDEO_CAPTURE (single planar)
            for index in range(256):
                description = bytearray(64)
                struct.pack_into("=II", description, 0, index, 1)  # VIDEO_CAPTURE buffer type
                try:
                    fcntl.ioctl(descriptor, VIDIOC_ENUM_FMT, description, True)
                except OSError as exc:
                    if exc.errno == errno.EINVAL:
                        break
                    raise
                code = struct.unpack_from("=I", description, 44)[0]
                formats.append(code.to_bytes(4, "little").decode("ascii", errors="replace"))
            else:
                raise RuntimeError(f"지원 형식 열거가 비정상적으로 길어 중단했습니다: {path}")
        excluded = any(word in name.casefold() for word in ("depth", "infrared", "ir camera"))
        return {"index": int(path.name.removeprefix("video")), "path": str(path), "name": name,
                "card_name": card_name, "usb_interface": interface_name, "bus": bus,
                "formats": formats, "rgb_supported": bool(set(formats) & COLOR_FORMATS) and not excluded}
    finally:
        os.close(descriptor)


def list_linux_cameras(device_root: Path = Path("/dev")) -> list[dict]:
    """/dev/videoN만 읽고 숫자로 정렬한다. video2를 목록의 두 번째 장치로 오인하지 않는다."""
    paths = sorted((p for p in device_root.glob("video*") if re.fullmatch(r"video\d+", p.name)),
                   key=lambda p: int(p.name[5:]))
    devices = []
    for path in paths:
        try:
            devices.append(linux_camera_info(path))
        except (OSError, RuntimeError) as exc:
            devices.append({"index": int(path.name[5:]), "path": str(path), "name": "조회 실패",
                            "formats": [], "rgb_supported": False, "error": str(exc)})
    return devices


def select_linux_camera(devices: list[dict], name: str, index: int | None, path: Path | None = None) -> dict:
    """RGB 후보만 선택한다. 여러 후보이면 명시적 선택을 요구하며 첫 장치를 임의 선택하지 않는다."""
    if not devices:
        raise RuntimeError("Linux에 /dev/video* 카메라가 없습니다. 일반 Linux는 USB/드라이버를, "
                           "WSL은 USB 연결(usbipd)과 UVC 드라이버를 확인하세요. Windows 장치는 자동 공유되지 않습니다.")
    if path is not None:
        candidates = [d for d in devices if Path(d["path"]).resolve() == path.resolve()]
    elif index is not None:
        candidates = [d for d in devices if d["index"] == index]
    else:
        candidates = [d for d in devices if d["rgb_supported"] and (not name or name.casefold() in d["name"].casefold())]
    if len(candidates) != 1:
        raise ValueError(f"RGB 카메라 후보가 {len(candidates)}개입니다. --list-cameras 확인 후 "
                         "--camera-device /dev/videoN 또는 --camera-name으로 선택하세요.")
    selected = candidates[0]
    if not selected["rgb_supported"]:
        raise ValueError(f"RGB 영상 capture를 지원하지 않거나 조회 권한이 없습니다: {selected}")
    return selected


def camera_selection(args) -> tuple[dict, object]:
    """OS별 실제 목록을 출력하고 backend와 장치 식별자를 함께 반환한다."""
    if sys.platform == "linux":
        devices = list_linux_cameras()
        for value in devices:
            print(json.dumps(value, ensure_ascii=False), flush=True)
        if args.list_cameras:
            return {"devices": devices, "backend": "V4L2"}, devices
        selected = select_linux_camera(devices, args.camera_name, args.camera_index, args.camera_device)
        return dict(selected, backend="V4L2"), devices
    if sys.platform != "win32":
        raise RuntimeError("현재 지원 OS는 Windows와 Linux입니다.")
    names = list_cameras()
    for i, name in enumerate(names):
        print(f"[{i}] {name}", flush=True)
    if args.list_cameras:
        return {"devices": names, "backend": "DSHOW"}, names
    index = select_camera(names, args.camera_name, args.camera_index)
    return {"index": index, "name": names[index], "backend": "DSHOW"}, names


def select_camera(names: list[str], name: str, index: int | None) -> int:
    """이름 중복/장치 누락을 실패로 처리하며 Depth를 RGB로 잘못 열지 않는다."""
    if index is None:
        matches = [i for i, value in enumerate(names) if name and name.casefold() in value.casefold()]
        if len(matches) != 1:
            raise ValueError(f"'{name}'에 해당하는 카메라가 {len(matches)}개입니다. --list-cameras로 확인하고 이름/번호를 지정하세요.")
        index = matches[0]
    if not 0 <= index < len(names):
        raise ValueError(f"카메라 번호가 범위를 벗어났습니다: {index}")
    # Depth를 3-channel 배열로 변환해도 컬러 영상이 되지는 않는다. RGB로 학습한
    # 모델에 그런 입력을 넣지 않도록, 사용자가 직접 번호를 지정해도 거부한다.
    if any(word in names[index].casefold() for word in ("depth", "infrared", "ir camera")):
        raise ValueError(f"RGB 모델에 Depth/IR 장치를 사용할 수 없습니다: {names[index]}")
    return index


def normalize_names(names: dict | list) -> dict[int, str]:
    """실제 YAML/가중치의 클래스명을 읽는다. 과거 taxonomy의 ID를 복사하지 않는다."""
    if isinstance(names, list):
        normalized = dict(enumerate(names))
    elif isinstance(names, dict):
        normalized = {int(key): value for key, value in names.items()}
    else:
        raise ValueError("클래스 names는 dict 또는 list여야 합니다.")
    if not normalized or set(normalized) != set(range(len(normalized))):
        raise ValueError("클래스 ID는 0부터 연속적이어야 합니다.")
    if any(not isinstance(value, str) or not value for value in normalized.values()):
        raise ValueError("클래스명은 비어 있지 않은 문자열이어야 합니다.")
    return dict(sorted(normalized.items()))


def check_classes(model_names: dict | list, data_path: Path) -> dict[int, str]:
    """기존 모델과 현재 학습 YAML의 이름·순서를 대조해 다른 모델 사용을 막는다."""
    data = yaml.safe_load(data_path.read_text(encoding="utf-8"))
    names = normalize_names(model_names)
    expected = normalize_names(data["names"])
    if names != expected or int(data.get("nc", len(expected))) != len(expected):
        raise ValueError(f"가중치/YAML 클래스 불일치: model={names}, YAML={expected}")
    return names


def check_frame(frame: np.ndarray | None) -> None:
    """UVC로 받은 uint8 BGR 영상인지 검사한다. 영상의 의미까지 검증하는 것은 아니다."""
    if frame is None or frame.ndim != 3 or frame.shape[2] != 3 or frame.size == 0 or frame.dtype != np.uint8:
        raise ValueError("정상적인 uint8 3-channel 컬러 프레임을 받지 못했습니다. RGB 장치/카메라 설정을 확인하세요.")


def resolve_device(requested: str) -> str:
    """자동 CPU 대체 여부를 분명히 출력하고 명시한 GPU가 없으면 실패시킨다."""
    import torch
    if requested == "auto":
        return "0" if torch.cuda.is_available() else "cpu"
    if requested == "cpu":
        return requested
    if not requested.isdigit() or not torch.cuda.is_available() or int(requested) >= torch.cuda.device_count():
        raise ValueError(f"사용할 수 없는 GPU 번호: {requested}; CPU는 --device cpu로 명시하세요.")
    return requested


def window_closed(window: str) -> bool:
    """창의 X 버튼으로 닫은 경우도 정상 종료로 처리한다. Windows backend 차이를 흡수한다."""
    try:
        return cv2.getWindowProperty(window, cv2.WND_PROP_VISIBLE) < 1
    except cv2.error:
        # 창이 사라진 뒤 속성을 조회하면 -1 대신 예외를 반환하는 backend도 있다.
        return True


def sha256(path: Path) -> str:
    """실행 기록에서 모델을 식별하고 읽기 전용 가중치의 보존을 확인한다."""
    with path.open("rb") as handle:
        # Linux SDK는 Python3.10이므로 3.11의 file_digest에 의존하지 않는다.
        hasher = hashlib.sha256()
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(chunk)
        return hasher.hexdigest()


def run(args: argparse.Namespace, report: dict, model=None) -> None:
    """카메라 루프를 공유한다. model 생략은 PT, 전달하면 검증된 HAR 어댑터이다.

    Windows DirectShow/Linux V4L2 수신을 선택하고 표시·종료 처리는 공유한다.
    HAR의 SDK 실행 위치/정밀도는 어댑터 메타데이터로 기록하므로 CPU
    에뮬레이션을 CUDA PT 추론이나 Hailo 장치 실행으로 오인하지 않는다.
    """
    selected, inventory = camera_selection(args)
    if args.list_cameras:
        report.update(status="camera_listed", cameras=inventory, camera_backend=selected["backend"])
        return
    index = selected["index"]
    weight = args.weight.resolve()
    suffix = ".pt" if model is None else ".har"
    if not weight.is_file() or weight.suffix.lower() != suffix:
        raise ValueError(f"기존 {suffix} 가중치를 지정하세요. 자동 다운로드/학습은 하지 않습니다: {weight}")
    if not args.data.is_file():
        raise FileNotFoundError(f"클래스를 대조할 학습 YAML이 없습니다: {args.data}")
    if model is None:
        device = resolve_device(args.device)
        from ultralytics import YOLO
        model = YOLO(str(weight))
    else:
        device = "SDK CPU emulation"
    if model.task != "detect":
        raise ValueError(f"객체탐지 가중치가 아닙니다: task={model.task}")
    classes = check_classes(model.names, args.data)
    weight_hash = sha256(weight)
    report.update(camera=selected,
                  weight=str(weight), weight_sha256=weight_hash, classes=classes, device=device,
                  settings={key: getattr(args, key) for key in
                            ("imgsz", "conf", "iou", "width", "height", "fps", "headless", "max_frames")},
                  frames=0, per_class_box_appearances={}, input_dtype="uint8 BGR",
                  compute_precision="FP32", media_saved=False, ground_truth_evaluation=False,
                  hailo_hardware_test=False,
                  count_note="box appearances summed across frames, not unique objects or ground truth")
    if suffix == ".har":
        report.update(model.execution_metadata)
    print(f"카메라: [{index}] {selected['name']} ({selected['backend']})\n가중치: {weight}\n클래스: {classes}\n추론 장치: {device}", flush=True)
    print("녹화/사진 저장 없음. Q 또는 Esc, 창 닫기, Ctrl+C로 종료합니다.", flush=True)
    capture = None
    window_open = False
    engine_label = "HAR SDK emulation" if suffix == ".har" else "YOLO PT"
    window = f"Gemini RGB - {engine_label} (Q / Esc to quit)"
    recent = deque(maxlen=30)
    counts = Counter()
    speed_samples = 0
    loop_seconds = 0.0
    inference_ms_total = 0.0
    try:
        # 이름 조회와 같은 DirectShow backend를 사용한다. MSMF 등 다른 backend로
        # 자동 전환하면 장치 번호가 달라질 수 있으므로 임의 fallback을 하지 않는다.
        if selected["backend"] == "DSHOW":
            if list_cameras() != inventory:
                raise RuntimeError("모델을 로드하는 동안 카메라 목록이 바뀌었습니다. 장치명을 다시 확인하고 실행하세요.")
            capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        else:
            # Linux 장치 번호는 빠지거나 바뀔 수 있으므로 실제 path/bus/name을
            # 다시 대조한다. Windows 번호를 Linux에 그대로 복사하지 않는다.
            current = select_linux_camera(list_linux_cameras(), "", None, Path(selected["path"]))
            if any(current.get(key) != selected.get(key) for key in ("name", "bus", "formats")):
                raise RuntimeError("모델을 로드하는 동안 Linux 카메라 식별자가 바뀌었습니다. 다시 실행하세요.")
            capture = cv2.VideoCapture(selected["path"], cv2.CAP_V4L2)
        if not capture.isOpened():
            raise RuntimeError("RGB 카메라를 열지 못했습니다. 점유 앱·카메라 접근 권한·USB 연결을 확인하세요. "
                               "Linux는 /dev/video* 접근 권한과 UVC 드라이버도 확인하세요.")
        for prop, value in ((cv2.CAP_PROP_FRAME_WIDTH, args.width), (cv2.CAP_PROP_FRAME_HEIGHT, args.height),
                            (cv2.CAP_PROP_FPS, args.fps)):
            if not capture.set(prop, value):
                print(f"주의: 카메라 설정 요청({prop}={value})이 적용되지 않았습니다. 실제 수신 크기로 진행합니다.", flush=True)
        if selected["backend"] == "V4L2":
            # 같은 노드가 컬러/그레이 형식을 모두 지원하더라도 컬러 형식을
            # 명시적으로 요청한다. 단순히 uint8 BGR 배열이 나왔다는 이유만으로
            # Depth를 회색 컬러 변환한 영상을 RGB라고 해석하지 않는다.
            # USB/IP에서는 YUYV 비압축 대역폭이 크므로 MJPG가 실제 지원될 때 우선한다.
            color_format = "MJPG" if "MJPG" in selected["formats"] else next(
                value for value in selected["formats"] if value in COLOR_FORMATS)
            requested_fourcc = cv2.VideoWriter_fourcc(*color_format)
            if not capture.set(cv2.CAP_PROP_FOURCC, requested_fourcc):
                raise RuntimeError(f"Linux 컬러 형식을 설정하지 못했습니다: {color_format}")
            actual_fourcc = capture.get(cv2.CAP_PROP_FOURCC)
            if not math.isfinite(actual_fourcc) or int(actual_fourcc) != requested_fourcc:
                raise RuntimeError("Linux 카메라의 실제 픽셀 형식이 요청한 컬러 형식과 다릅니다.")
            report["camera"]["actual_fourcc"] = color_format
        while not args.max_frames or report["frames"] < args.max_frames:
            begin = time.perf_counter()
            ok, frame = capture.read()
            if not ok:
                raise RuntimeError("영상 수신이 중단됐습니다. USB 연결·카메라 점유·Windows 카메라 접근 권한을 확인하세요.")
            check_frame(frame)
            if report["frames"] == 0:
                height, width = frame.shape[:2]
                reported_fps = float(capture.get(cv2.CAP_PROP_FPS))
                report["camera"].update(actual_width=width, actual_height=height,
                                        reported_fps=reported_fps if math.isfinite(reported_fps) else None)
                print(f"실제 영상: {width}x{height}, 장치 보고 FPS: {report['camera']['reported_fps']}", flush=True)
            # OpenCV 배열은 BGR이며 Ultralytics의 numpy 입력도 BGR을 요구한다.
            # RGB로 다시 뒤집거나 /255를 수동 적용하지 않는다. 정규화·비율 유지
            # letterbox·좌표 복원은 라이브러리가 수행한다. rect=False로 640 정사각형
            # 입력을 유지해 기존 평가/HEF와 입력 정책을 맞춘다(실행 엔진은 다름).
            result = model.predict(frame, imgsz=args.imgsz, rect=False, device=device,
                                   conf=args.conf, iou=args.iou, max_det=300,
                                   quantize=32, augment=False, save=False, verbose=False)[0]
            boxes = [] if result.boxes is None else result.boxes.cls.cpu().tolist()
            counts.update(classes[int(value)] for value in boxes)
            annotated = result.plot()
            # 첫 3프레임은 속도 표본이 없으므로 '0 FPS'가 아니라 측정 전 상태이다.
            # HAR는 1 FPS보다 훨씬 느릴 수 있어 소수 한 자리로 반올림하지 않는다.
            fps = len(recent) / sum(recent) if recent else None
            fps_text = f"{fps:.3f}" if fps is not None else "N/A (warm-up)"
            inference_ms = float(result.speed["inference"])
            for line, text in enumerate((f"PC loop FPS: {fps_text} | Infer: {inference_ms / 1000:.3f} s",
                                         f"Device: {device} | conf: {args.conf:.2f} | boxes: {len(boxes)}",
                                         f"Processed frames: {report['frames'] + 1} | {engine_label} | Q / Esc: quit")):
                cv2.putText(annotated, text, (12, 26 + line * 25), cv2.FONT_HERSHEY_SIMPLEX,
                            0.55, (0, 255, 255), 2, cv2.LINE_AA)
            key = -1
            if not args.headless:
                if not window_open:
                    cv2.namedWindow(window, cv2.WINDOW_NORMAL)
                    window_open = True
                    cv2.resizeWindow(window, min(frame.shape[1], 1280), min(frame.shape[0], 800))
                cv2.imshow(window, annotated)
                key = cv2.waitKey(1) & 0xFF
            report["frames"] += 1
            # GPU 초기화·모델 warm-up이 포함된 첫 3프레임은 속도 집계에서 제외한다.
            # 추론 시간은 YOLO가 동기화해 측정한 model inference만 의미한다. loop는
            # 카메라 대기·전후처리·박스 그리기·GUI 이벤트 처리를 포함하지만 센서 노출부터의
            # 지연은 아니다. 프레임/결과 배열이나 모든 시간을 계속 쌓아두지 않는다.
            elapsed = time.perf_counter() - begin
            if report["frames"] > 3:
                recent.append(elapsed)
                speed_samples += 1
                loop_seconds += elapsed
                inference_ms_total += inference_ms
            if not args.headless and (key in (ord("q"), ord("Q"), 27)
                                      or window_closed(window)):
                report["stop_reason"] = "user_window_or_key"
                break
            # 느린 HAR에서 30프레임마다만 출력하면 몇 분 동안 멈춘 것처럼 보인다.
            # 매 완료 프레임을 알리되 PT 고속 실행의 로그 빈도는 유지한다.
            if suffix == ".har" or report["frames"] % 30 == 0:
                print(f"처리 {report['frames']} frames | PC loop FPS {fps_text} | infer {inference_ms / 1000:.3f} s", flush=True)
        else:
            report["stop_reason"] = "max_frames"
        report["status"] = "camera_inference_completed"
    except KeyboardInterrupt:
        report.update(status="stopped_by_user", stop_reason="ctrl_c")
    finally:
        # 추론이나 화면 표시에 실패해도 USB 핸들과 미리보기 창을 해제한다.
        if capture is not None:
            capture.release()
        if window_open:
            cv2.destroyAllWindows()
        report.update(per_class_box_appearances=dict(counts),
                      speed_samples_after_three_warmup_frames=speed_samples,
                      loop_fps_after_warmup=speed_samples / loop_seconds if loop_seconds else None,
                      mean_model_inference_ms=inference_ms_total / speed_samples if speed_samples else None,
                      speed_note="PC loop throughput, not sensor-to-screen latency or Hailo FPS; headless excludes GUI display",
                      weight_unchanged=sha256(weight) == weight_hash)


def main(argv: list[str] | None = None) -> int:
    """오류 이유를 표시하고 종료하며 명시한 경우에만 새 실행 JSON을 기록한다."""
    args = parse_args(argv)
    report = {"status": "failed", "started_at_utc": datetime.now(timezone.utc).isoformat()}
    try:
        run(args, report)
    except Exception as exc:
        report.update(status="failed", error=str(exc))
        print(f"오류: {exc}", file=sys.stderr, flush=True)
    finally:
        report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        if args.report:
            # 새 파일만 생성하고 기존 JSON을 덮어쓰지 않는다. 사진·영상은 기록하지 않는다.
            with args.report.open("x", encoding="utf-8") as handle:
                json.dump(report, handle, ensure_ascii=False, indent=2, allow_nan=False)
                handle.write("\n")
        print(json.dumps(report, ensure_ascii=False), flush=True)
    return 1 if report["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
