"""기존 YOLO 가중치로 사진·영상의 박스 표시본과 프레임별 탐지 JSONL을 생성한다.

원본은 수정하지 않으며 정답 라벨 없이 수행하는 정성 검사이다. 기본 가중치는
과거 직접 실사 모델이므로 현재 카메라 모델을 검사할 때에는 --weight를 명시한다.
모델에는 정사각형 letterbox/FP32를 적용한다. --output-max-width는 저장 영상만
줄이며 추론 입력이나 원본 좌표의 탐지 JSONL은 바꾸지 않는다.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
# Keep Ultralytics' settings inside the workspace when the user's roaming
# profile is unavailable (for example, in a restricted execution environment).
os.environ.setdefault("YOLO_CONFIG_DIR", str(ROOT / ".cache"))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from ultralytics import YOLO  # noqa: E402


DEFAULT_WEIGHT = ROOT / "runs/coco_synthetic_real_v3/direct_real30/weights/epoch24.pt"
EXPECTED_NAMES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="기존 YOLO 가중치로 사진·영상을 검사하고 박스 표시본과 JSONL을 저장합니다."
    )
    parser.add_argument("--input", required=True, type=Path, help="사진, 영상 또는 해당 파일들이 든 폴더")
    parser.add_argument("--output", type=Path, help="새 결과 폴더 (기본: artifacts/real_media_test/날짜시각)")
    parser.add_argument("--weight", type=Path, default=DEFAULT_WEIGHT, help="기본: v3 직접 실사 선택 가중치")
    parser.add_argument("--conf", type=float, default=0.25, help="표시할 최소 confidence (기본 0.25)")
    parser.add_argument("--iou", type=float, default=0.7, help="NMS IoU (기본 0.7)")
    parser.add_argument("--imgsz", type=int, default=640, help="모델 입력 크기 (기본 640)")
    parser.add_argument("--device", default="auto", help="auto, cpu 또는 GPU 번호 (예: 0)")
    parser.add_argument("--max-frames", type=int, default=0, help="영상당 처음 N프레임만 시험; 0은 전체")
    parser.add_argument("--output-max-width", type=int, default=0,
                        help="저장 영상의 최대 너비; 0은 원본 크기. 추론/JSONL 원본 좌표는 유지")
    parser.add_argument("--show", action="store_true", help="사진·영상의 탐지 결과를 화면에 표시 (Q/Esc로 중단)")
    args = parser.parse_args()
    if not 0 <= args.conf <= 1 or not 0 <= args.iou <= 1:
        parser.error("--conf와 --iou는 0~1이어야 합니다.")
    if args.imgsz <= 0 or args.max_frames < 0 or args.output_max_width < 0:
        parser.error("--imgsz는 양수, --max-frames와 --output-max-width는 0 이상이어야 합니다.")
    return args


def media_files(source: Path) -> list[Path]:
    source = source.expanduser().resolve()
    if source.is_file():
        files = [source]
    elif source.is_dir():
        files = sorted(path for path in source.iterdir() if path.is_file())
    else:
        raise FileNotFoundError(f"입력을 찾을 수 없습니다: {source}")
    files = [path for path in files if path.suffix.lower() in IMAGE_SUFFIXES | VIDEO_SUFFIXES]
    if not files:
        raise ValueError(f"지원하는 사진/영상 파일이 없습니다: {source}")
    return files


def output_dir(requested: Path | None) -> Path:
    if requested is None:
        base = ROOT / "artifacts/real_media_test"
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = base / stamp
        counter = 2
        while path.exists():
            path = base / f"{stamp}_{counter}"
            counter += 1
    else:
        path = requested.expanduser().resolve()
        if path.exists():
            if not path.is_dir():
                raise FileExistsError(f"결과 경로가 폴더가 아닙니다: {path}")
            if any(path.iterdir()):
                raise FileExistsError(f"결과 폴더가 비어 있지 않습니다. 다른 --output을 지정하세요: {path}")
    path.mkdir(parents=True, exist_ok=True)
    (path / "annotated").mkdir(exist_ok=True)
    return path


def safe_stem(path: Path) -> str:
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", path.stem).strip("_")
    return stem[:60] or "media"


def load_image(path: Path) -> np.ndarray:
    # imdecode/fromfile works with Windows paths that include Korean characters.
    raw = np.fromfile(str(path), dtype=np.uint8)
    frame = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    if frame is None:
        raise ValueError(f"사진을 열 수 없습니다: {path}")
    return frame


def save_image(path: Path, frame: np.ndarray) -> None:
    ok, encoded = cv2.imencode(path.suffix, frame)
    if not ok:
        raise RuntimeError(f"사진을 저장할 수 없습니다: {path}")
    encoded.tofile(str(path))


def predict(model: YOLO, frame: np.ndarray, args: argparse.Namespace) -> Any:
    """카메라 프로그램과 같은 정사각형 letterbox·FP32 조건으로 추론한다.

    직사각형 자동 입력을 허용하면 카메라/변환 모델과 실제 입력 모양이 달라진다.
    설치된 Ultralytics의 quantize=32는 FP32 추론 설정이며 INT8 양자화가 아니다.
    원본 영상의 종횡비는 letterbox로 유지하고, 모델 자체 자동 저장은 끈다.
    """
    options: dict[str, Any] = {
        "source": frame,
        "imgsz": args.imgsz,
        "conf": args.conf,
        "iou": args.iou,
        "rect": False,
        "quantize": 32,
        "save": False,
        "verbose": False,
    }
    if args.device != "auto":
        options["device"] = args.device
    return model.predict(**options)[0]


def resize_video_preview(frame: np.ndarray, max_width: int) -> np.ndarray:
    """보기용 영상만 축소한다. 비율을 유지하고 MP4 인코딩을 위해 짝수 크기로 만든다.

    4K 전체 영상을 4K로 다시 인코딩하는 비용을 줄이기 위한 선택 사항이다.
    탐지 결과 JSONL의 좌표 및 모델 추론은 이 함수 호출 전에 원본 영상으로 계산한다.
    """
    height, width = frame.shape[:2]
    if max_width <= 0 or width <= max_width:
        return frame
    target_width = max(2, max_width // 2 * 2)
    target_height = max(2, round(height * target_width / width) // 2 * 2)
    return cv2.resize(frame, (target_width, target_height), interpolation=cv2.INTER_AREA)


def record(result: Any, source: Path, frame_index: int, timestamp_ms: float | None) -> dict[str, Any]:
    height, width = result.orig_shape
    detections = []
    if result.boxes is not None:
        for box, cls, conf in zip(result.boxes.xyxy, result.boxes.cls, result.boxes.conf):
            class_id = int(cls.item())
            detections.append(
                {
                    "class_id": class_id,
                    "class_name": EXPECTED_NAMES[class_id],
                    "confidence": round(float(conf.item()), 5),
                    "xyxy": [round(float(value), 2) for value in box.tolist()],
                }
            )
    item = {
        "source": str(source),
        "frame_index": frame_index,
        "timestamp_ms": round(timestamp_ms, 2) if timestamp_ms is not None else None,
        "width": width,
        "height": height,
        "detections": detections,
    }
    if hasattr(result, "har_roundtrip_ms"):
        item.update(sdk_inference_ms=round(result.speed["inference"], 3),
                    har_roundtrip_ms=round(result.har_roundtrip_ms, 3),
                    backend="HAR SDK_QUANTIZED CPU emulation")
    return item


def annotated_result(result: Any) -> np.ndarray:
    """박스를 그리며 HAR 파일에는 CPU 에뮬레이션 표시도 넣어 PT와 구분한다."""
    frame = result.plot()
    label = getattr(result, "har_execution_label", None)
    if label:
        cv2.rectangle(frame, (0, 0), (min(frame.shape[1], 900), 40), (0, 0, 0), -1)
        cv2.putText(frame, label, (8, 27), cv2.FONT_HERSHEY_SIMPLEX,
                    0.55, (0, 255, 255), 1, cv2.LINE_AA)
    return frame


def write_record(handle: Any, item: dict[str, Any]) -> None:
    handle.write(json.dumps(item, ensure_ascii=False) + "\n")


def show_image(path: Path, annotated: np.ndarray) -> bool:
    """이미지를 키 입력까지 표시한다. Q/Esc 또는 창 닫기는 전체 실행을 중단한다."""
    window_name = f"AMR detection - {path.name}"
    window_open = False
    height, width = annotated.shape[:2]
    try:
        cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
        window_open = True
        scale = min(1.0, 1280 / width, 720 / height)
        cv2.resizeWindow(window_name, round(width * scale), round(height * scale))
        cv2.imshow(window_name, annotated)
        print("사진 미리보기: 아무 키나 누르면 다음 사진, Q 또는 Esc는 종료합니다.", flush=True)
        while True:
            key = cv2.waitKey(50)
            if key >= 0:
                return key & 0xFF in (ord("q"), ord("Q"), 27)
            try:
                if cv2.getWindowProperty(window_name, cv2.WND_PROP_VISIBLE) < 1:
                    return True
            except cv2.error:
                return True
    except cv2.error as exc:
        raise RuntimeError(
            "미리보기 창을 열 수 없습니다. 데스크톱에서 실행하거나 --show를 빼고 다시 실행하세요."
        ) from exc
    finally:
        if window_open:
            try:
                cv2.destroyWindow(window_name)
            except cv2.error:
                pass


def image_result(
    path: Path, target: Path, model: YOLO, args: argparse.Namespace, handle: Any
) -> dict[str, Any]:
    started = time.perf_counter()
    frame = load_image(path)
    result = predict(model, frame, args)
    item = record(result, path, 0, None)
    annotated = annotated_result(result)
    save_image(target, annotated)
    write_record(handle, item)
    stopped_by_user = show_image(path, annotated) if args.show else False
    return {
        "source": str(path), "annotated": str(target), "type": "image", "frames": 1,
        "detections": dict(Counter(row["class_name"] for row in item["detections"])),
        "elapsed_s": round(time.perf_counter() - started, 3),
        "stopped_by_user": stopped_by_user,
    }


def video_result(
    path: Path, target: Path, model: YOLO, args: argparse.Namespace, handle: Any
) -> dict[str, Any]:
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise ValueError(f"영상을 열 수 없습니다: {path} (경로/코덱을 확인하세요)")
    writer = None
    counts: Counter[str] = Counter()
    frames = 0
    stopped_by_user = False
    window_name = f"AMR detection - {path.name}"
    window_open = False
    started = time.perf_counter()
    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS))
        if not math.isfinite(fps) or fps < 1 or fps > 240:
            print(f"경고: 영상 FPS 정보를 읽지 못해 30 FPS로 저장합니다: {path.name}", file=sys.stderr)
            fps = 30.0
        while args.max_frames == 0 or frames < args.max_frames:
            ok, frame = capture.read()
            if not ok:
                break
            height, width = frame.shape[:2]
            if writer is None:
                preview = resize_video_preview(frame, args.output_max_width)
                output_height, output_width = preview.shape[:2]
                writer = cv2.VideoWriter(
                    str(target), cv2.VideoWriter_fourcc(*"mp4v"), fps, (output_width, output_height)
                )
                if not writer.isOpened():
                    raise RuntimeError(f"MP4 영상을 저장할 수 없습니다: {target} (코덱/경로를 확인하세요)")
            result = predict(model, frame, args)
            item = record(result, path, frames, frames * 1000.0 / fps)
            annotated = annotated_result(result)
            writer.write(resize_video_preview(annotated, args.output_max_width))
            write_record(handle, item)
            counts.update(row["class_name"] for row in item["detections"])
            frames += 1
            if args.show:
                try:
                    if not window_open:
                        cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
                        scale = min(1.0, 1280 / width, 720 / height)
                        cv2.resizeWindow(window_name, round(width * scale), round(height * scale))
                        window_open = True
                        print("미리보기: Q 또는 Esc로 종료합니다.", flush=True)
                    cv2.imshow(window_name, annotated)
                    key = cv2.waitKey(1) & 0xFF
                except cv2.error as exc:
                    raise RuntimeError(
                        "미리보기 창을 열 수 없습니다. 데스크톱에서 실행하거나 --show를 빼고 다시 실행하세요."
                    ) from exc
                if key in (ord("q"), ord("Q"), 27):
                    stopped_by_user = True
                    break
            if frames % 100 == 0:
                print(f"  {path.name}: {frames} 프레임", flush=True)
        if frames == 0:
            raise ValueError(f"읽을 수 있는 영상 프레임이 없습니다: {path}")
    finally:
        capture.release()
        if writer is not None:
            writer.release()
        if window_open:
            cv2.destroyWindow(window_name)
    elapsed = time.perf_counter() - started
    return {
        "source": str(path), "annotated": str(target), "type": "video", "frames": frames,
        "source_fps": round(fps, 3), "detections": dict(counts),
        "source_width": width, "source_height": height,
        "output_width": output_width, "output_height": output_height,
        "elapsed_s": round(elapsed, 3), "file_processing_fps": round(frames / elapsed, 2),
        "stopped_by_user": stopped_by_user,
    }


def main() -> int:
    args = parse_args()
    try:
        files = media_files(args.input)
        weight = args.weight.expanduser().resolve()
        if not weight.is_file():
            raise FileNotFoundError(f"모델 가중치를 찾을 수 없습니다: {weight}")
        model = YOLO(str(weight))
        names = {int(index): str(name) for index, name in model.names.items()}
        if names != EXPECTED_NAMES:
            raise ValueError(f"모델 클래스 순서가 예상과 다릅니다: {names}")
        destination = output_dir(args.output)
        summaries = []
        with (destination / "detections.jsonl").open("w", encoding="utf-8") as handle:
            for index, path in enumerate(files, 1):
                is_video = path.suffix.lower() in VIDEO_SUFFIXES
                target = destination / "annotated" / (
                    f"{index:04d}_{safe_stem(path)}_pred" + (".mp4" if is_video else ".jpg")
                )
                print(f"[{index}/{len(files)}] {path}", flush=True)
                if is_video:
                    summaries.append(video_result(path, target, model, args, handle))
                else:
                    summaries.append(image_result(path, target, model, args, handle))
                handle.flush()
                if summaries[-1]["stopped_by_user"]:
                    print("사용자가 미리보기를 종료했습니다. 처리한 부분까지 저장했습니다.", flush=True)
                    break
        summary = {
            "weight": str(weight), "classes": EXPECTED_NAMES,
            "settings": {"confidence": args.conf, "nms_iou": args.iou, "imgsz": args.imgsz,
                         "device": args.device, "max_frames_per_video": args.max_frames,
                         "square_input": True, "compute_precision": "FP32",
                         "output_max_width": args.output_max_width,
                         "show": args.show},
            "files": summaries,
            "note": "정답 라벨 없이 실행한 정성 검사입니다. file_processing_fps는 카메라 실시간 FPS가 아닙니다.",
        }
        (destination / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"완료: {destination}")
        return 0
    except (FileNotFoundError, FileExistsError, ValueError, RuntimeError) as exc:
        print(f"오류: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
