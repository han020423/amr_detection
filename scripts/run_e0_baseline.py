"""YOLO11 COCO 사전학습 모델의 E0 추론 기준선을 실행한다.

이 스크립트는 ``PROJECT_PLAN.md``의 E0 단계만 수행한다. Addverb의
group 기반 test split에서 클래스가 치우치지 않도록 표본을 고른 뒤
YOLO11n/YOLO11s를 **학습하지 않고** 그대로 추론한다. 결과의 목적은
개발 환경과 추론 파이프라인을 확인하고, COCO 범용 모델이 물류 현장에서
무엇을 검출하거나 놓치는지 살펴보는 것이다.

중요한 데이터셋 차이:
- Addverb 정답 클래스는 AMR, cart, forklift, ladder, pallet, palletjack,
  person의 7개다.
- 공개 COCO로 사전학습된 YOLO11은 COCO의 80개 클래스만 출력한다.
  따라서 이름과 의미가 직접 일치하는 ``person``만 제한적으로 수치 비교가
  가능하며, 나머지 Addverb 클래스를 COCO 예측명에 임의 매핑하지 않는다.
- 입력 이미지와 label은 읽기만 하며 원본과 processed 데이터 모두 수정하지
  않는다. 생성물은 reports와 weights/pretrained 아래에만 저장한다.
"""

from __future__ import annotations

import argparse
import csv
import os
import platform
import random
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable

import cv2
import torch
import ultralytics
import yaml
from ultralytics import YOLO


REPORT_MARKER_START = "<!-- E0_PRETRAINED_BASELINE_START -->"
REPORT_MARKER_END = "<!-- E0_PRETRAINED_BASELINE_END -->"


@dataclass(frozen=True)
class GroundTruthBox:
    """YOLO label 한 줄을 원본 값 그대로 보관한다.

    좌표는 이미지 크기에 독립적인 정규화 중심점 형식
    ``(x_center, y_center, width, height)``이다. person 평가 시에만 실제
    픽셀의 ``xyxy`` 형식으로 변환한다.
    """

    class_id: int
    x_center: float
    y_center: float
    width: float
    height: float


@dataclass(frozen=True)
class SampleImage:
    """선정된 이미지와 대응 Addverb 정답 annotation을 묶는다."""

    image_path: Path
    label_path: Path
    boxes: tuple[GroundTruthBox, ...]


def parse_args() -> argparse.Namespace:
    """경로와 추론 조건을 CLI에서 받아 재현 가능한 실행 설정을 만든다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="E0 YOLO11 사전학습 추론 기준선")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument(
        "--dataset-config",
        type=Path,
        default=project_root / "data/processed/addverb_v2_grouped/data.yaml",
        help="Addverb group 기반 split의 data.yaml",
    )
    parser.add_argument("--models", nargs="+", default=["yolo11n.pt", "yolo11s.pt"])
    parser.add_argument("--sample-count", type=int, default=60)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--confidence", type=float, default=0.25)
    parser.add_argument("--iou", type=float, default=0.7, help="NMS IoU 임계값")
    parser.add_argument("--device", default="auto", help="auto, cpu 또는 CUDA 번호")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--visual-count", type=int, default=12)
    return parser.parse_args()


def read_dataset_config(config_path: Path) -> tuple[list[str], Path]:
    """실제 ``data.yaml``에서 클래스 순서와 test manifest를 읽는다.

    YOLO label의 class_id는 ``names`` 배열 위치를 뜻하므로 클래스명을
    별도로 추측하면 안 된다. ``path``와 ``test``가 상대 경로여도 YAML
    파일 위치를 기준으로 안전하게 해석한다.
    """

    if not config_path.is_file():
        raise FileNotFoundError(f"dataset config를 찾을 수 없습니다: {config_path}")
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    names = config.get("names")
    if isinstance(names, dict):
        class_names = [str(names[index]) for index in sorted(names)]
    elif isinstance(names, list):
        class_names = [str(name) for name in names]
    else:
        raise ValueError(f"data.yaml의 names 형식이 올바르지 않습니다: {type(names)}")

    dataset_root_value = config.get("path", ".")
    dataset_root = Path(dataset_root_value)
    if not dataset_root.is_absolute():
        dataset_root = (config_path.parent / dataset_root).resolve()

    test_value = config.get("test")
    if not test_value:
        raise ValueError("data.yaml에 test 경로가 없습니다.")
    test_manifest = Path(test_value)
    if not test_manifest.is_absolute():
        test_manifest = (dataset_root / test_manifest).resolve()
    if not test_manifest.is_file():
        raise FileNotFoundError(f"test manifest를 찾을 수 없습니다: {test_manifest}")
    return class_names, test_manifest


def image_to_label_path(image_path: Path) -> Path:
    """Addverb의 ``<split>/images`` 경로를 대응 ``labels`` 경로로 바꾼다.

    정제본은 이미지 자체를 복사하지 않고 v1 파일의 절대 경로를 manifest에
    기록한다. 따라서 단순 문자열 치환 대신 실제 부모 폴더가 ``images``인지
    확인하여 잘못된 annotation 연결을 조기에 발견한다.
    """

    if image_path.parent.name.lower() != "images":
        raise ValueError(f"예상한 images 폴더 구조가 아닙니다: {image_path}")
    return image_path.parent.parent / "labels" / f"{image_path.stem}.txt"


def read_yolo_label(label_path: Path, class_count: int) -> tuple[GroundTruthBox, ...]:
    """YOLO txt를 읽고 class ID 및 정규화 bbox 값의 기본 유효성을 검사한다."""

    if not label_path.is_file():
        raise FileNotFoundError(f"대응 label이 없습니다: {label_path}")
    boxes: list[GroundTruthBox] = []
    for line_number, raw_line in enumerate(label_path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        fields = line.split()
        if len(fields) != 5:
            raise ValueError(f"YOLO bbox 필드가 5개가 아닙니다: {label_path}:{line_number}")
        class_id = int(fields[0])
        coordinates = tuple(float(value) for value in fields[1:])
        if not 0 <= class_id < class_count:
            raise ValueError(f"class_id 범위 오류: {label_path}:{line_number} -> {class_id}")
        if any(value < 0.0 or value > 1.0 for value in coordinates):
            raise ValueError(f"정규화 bbox 범위 오류: {label_path}:{line_number}")
        boxes.append(GroundTruthBox(class_id, *coordinates))
    return tuple(boxes)


def load_test_samples(test_manifest: Path, class_count: int) -> list[SampleImage]:
    """test manifest의 모든 경로와 실제 label을 연결해 검사한다."""

    samples: list[SampleImage] = []
    for raw_path in test_manifest.read_text(encoding="utf-8-sig").splitlines():
        if not raw_path.strip():
            continue
        image_path = Path(raw_path.strip())
        if not image_path.is_absolute():
            image_path = (test_manifest.parent / image_path).resolve()
        if not image_path.is_file():
            raise FileNotFoundError(f"manifest 이미지가 없습니다: {image_path}")
        label_path = image_to_label_path(image_path)
        samples.append(SampleImage(image_path, label_path, read_yolo_label(label_path, class_count)))
    if not samples:
        raise ValueError(f"test manifest가 비어 있습니다: {test_manifest}")
    return samples


def choose_balanced_samples(
    all_samples: list[SampleImage], class_count: int, sample_count: int, seed: int
) -> list[SampleImage]:
    """각 Addverb 클래스가 반복적으로 포함되도록 결정론적 표본을 선정한다.

    무작위 60장만 고르면 희소 클래스인 cart가 빠질 수 있다. 클래스별 후보를
    섞은 뒤 round-robin으로 한 장씩 추가하여 모든 클래스를 먼저 포함하고,
    남는 자리는 전체 test에서 채운다. 한 이미지가 여러 클래스를 포함하면
    중복 선택하지 않는다. 이 표본은 정확도 공식 평가용이 아니라 E0 파이프라인
    확인용이며, 선정 목록을 CSV로 저장해 두 모델에 동일하게 적용한다.
    """

    if sample_count <= 0:
        raise ValueError("sample-count는 1 이상이어야 합니다.")
    target_count = min(sample_count, len(all_samples))
    rng = random.Random(seed)
    candidates: dict[int, list[SampleImage]] = defaultdict(list)
    for sample in all_samples:
        for class_id in {box.class_id for box in sample.boxes}:
            candidates[class_id].append(sample)
    for class_id in range(class_count):
        if not candidates[class_id]:
            raise ValueError(f"test split에 class_id={class_id} 양성 이미지가 없습니다.")
        rng.shuffle(candidates[class_id])

    selected: list[SampleImage] = []
    selected_paths: set[Path] = set()
    positions = [0] * class_count
    while len(selected) < target_count:
        added_in_round = False
        # 양성 이미지가 적은 클래스를 먼저 순회하면 희소 클래스가 표본에서
        # 뒤늦게 밀려나지 않는다.
        for class_id in sorted(range(class_count), key=lambda cid: len(candidates[cid])):
            pool = candidates[class_id]
            while positions[class_id] < len(pool):
                sample = pool[positions[class_id]]
                positions[class_id] += 1
                if sample.image_path not in selected_paths:
                    selected.append(sample)
                    selected_paths.add(sample.image_path)
                    added_in_round = True
                    break
            if len(selected) == target_count:
                break
        if not added_in_round:
            break

    remaining = [sample for sample in all_samples if sample.image_path not in selected_paths]
    rng.shuffle(remaining)
    selected.extend(remaining[: target_count - len(selected)])
    return selected


def normalized_to_xyxy(box: GroundTruthBox, image_width: int, image_height: int) -> list[float]:
    """YOLO 정규화 중심점 bbox를 픽셀 단위 xyxy로 변환한다."""

    center_x = box.x_center * image_width
    center_y = box.y_center * image_height
    width = box.width * image_width
    height = box.height * image_height
    return [center_x - width / 2, center_y - height / 2, center_x + width / 2, center_y + height / 2]


def box_iou(first: list[float], second: list[float]) -> float:
    """두 xyxy bbox의 IoU를 계산한다."""

    left = max(first[0], second[0])
    top = max(first[1], second[1])
    right = min(first[2], second[2])
    bottom = min(first[3], second[3])
    intersection = max(0.0, right - left) * max(0.0, bottom - top)
    first_area = max(0.0, first[2] - first[0]) * max(0.0, first[3] - first[1])
    second_area = max(0.0, second[2] - second[0]) * max(0.0, second[3] - second[1])
    union = first_area + second_area - intersection
    return intersection / union if union > 0 else 0.0


def match_person_boxes(gt_boxes: list[list[float]], predicted_boxes: list[list[float]]) -> tuple[int, int, int]:
    """동일 의미인 person에 한해 IoU 0.5 기준 TP/FP/FN을 계산한다.

    다른 물류 클래스는 COCO 이름과 의미가 일치하지 않으므로 이 함수에 넣지
    않는다. confidence 순서의 예측을 아직 연결되지 않은 정답 중 IoU가 가장
    큰 항목과 일대일로 대응시킨다.
    """

    matched_gt: set[int] = set()
    true_positive = 0
    for predicted in predicted_boxes:
        best_index = -1
        best_iou = 0.0
        for index, ground_truth in enumerate(gt_boxes):
            if index in matched_gt:
                continue
            overlap = box_iou(predicted, ground_truth)
            if overlap > best_iou:
                best_iou = overlap
                best_index = index
        if best_index >= 0 and best_iou >= 0.5:
            matched_gt.add(best_index)
            true_positive += 1
    false_positive = len(predicted_boxes) - true_positive
    false_negative = len(gt_boxes) - true_positive
    return true_positive, false_positive, false_negative


def safe_model_folder(model_name: str) -> str:
    """모델 파일명에서 보고서용 안전한 폴더명을 만든다."""

    return Path(model_name).stem.replace(" ", "_")


def load_pretrained_model(model_name: str, weights_dir: Path) -> tuple[YOLO, Path]:
    """가중치를 프로젝트의 전용 폴더에 내려받고 YOLO 모델을 연다.

    Ultralytics는 파일명만 전달하면 현재 작업 폴더에 공식 가중치를 내려받는다.
    데이터 폴더와 섞이지 않도록 다운로드 순간에만 ``weights/pretrained``를
    작업 폴더로 사용한다. 이미 존재하면 네트워크 다운로드 없이 재사용한다.
    """

    requested_path = Path(model_name)
    if requested_path.is_absolute() or requested_path.parent != Path("."):
        model = YOLO(str(requested_path))
        return model, requested_path.resolve()

    weights_dir.mkdir(parents=True, exist_ok=True)
    model_path = weights_dir / requested_path.name
    if model_path.is_file():
        return YOLO(str(model_path)), model_path.resolve()

    previous_directory = Path.cwd()
    try:
        os.chdir(weights_dir)
        model = YOLO(requested_path.name)
    finally:
        os.chdir(previous_directory)
    if not model_path.is_file():
        raise FileNotFoundError(f"모델 가중치 다운로드 결과를 찾을 수 없습니다: {model_path}")
    return model, model_path.resolve()


def write_csv(path: Path, fieldnames: list[str], rows: Iterable[dict[str, object]]) -> None:
    """Excel에서도 한글이 깨지지 않도록 UTF-8 BOM CSV를 쓴다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def format_counter(counter: Counter[str]) -> str:
    """클래스별 개수를 사람이 읽기 쉬운 한 줄로 만든다."""

    return ", ".join(f"{name}: {count}" for name, count in counter.most_common()) or "없음"


def update_project_report(project_report: Path, section: str) -> None:
    """기존 보고서를 보존하면서 E0 자동 생성 구간만 교체한다."""

    existing = project_report.read_text(encoding="utf-8") if project_report.exists() else "# 프로젝트 보고서\n"
    marked_section = f"{REPORT_MARKER_START}\n{section.rstrip()}\n{REPORT_MARKER_END}"
    if REPORT_MARKER_START in existing and REPORT_MARKER_END in existing:
        prefix, remainder = existing.split(REPORT_MARKER_START, 1)
        _, suffix = remainder.split(REPORT_MARKER_END, 1)
        updated = prefix.rstrip() + "\n\n" + marked_section + suffix
    else:
        updated = existing.rstrip() + "\n\n" + marked_section + "\n"
    project_report.write_text(updated, encoding="utf-8")


def run_model(
    model_name: str,
    samples: list[SampleImage],
    class_names: list[str],
    args: argparse.Namespace,
    weights_dir: Path,
    visual_root: Path,
) -> tuple[dict[str, object], list[dict[str, object]], list[dict[str, object]]]:
    """한 사전학습 모델을 모든 표본에 batch 1로 추론하고 통계를 반환한다."""

    model, model_path = load_pretrained_model(model_name, weights_dir)
    device = "0" if args.device == "auto" and torch.cuda.is_available() else args.device
    if device == "auto":
        device = "cpu"

    # 첫 실행에는 CUDA kernel 초기화와 모델 준비 시간이 포함된다. 첫 번째로
    # 실행되는 모델만 불리해지지 않도록 같은 크기의 이미지를 5회 warm-up한 뒤
    # 실제 통계를 모은다. warm-up 결과는 CSV와 검출 개수에 포함하지 않는다.
    for _ in range(5):
        model.predict(
            source=str(samples[0].image_path),
            imgsz=args.image_size,
            conf=args.confidence,
            iou=args.iou,
            device=device,
            verbose=False,
            save=False,
        )

    model_folder = safe_model_folder(model_name)
    visual_dir = visual_root / model_folder
    visual_dir.mkdir(parents=True, exist_ok=True)
    image_rows: list[dict[str, object]] = []
    prediction_rows: list[dict[str, object]] = []
    speed_totals: Counter[str] = Counter()
    prediction_counter: Counter[str] = Counter()
    person_tp = person_fp = person_fn = 0

    for sample_index, sample in enumerate(samples):
        result = model.predict(
            source=str(sample.image_path),
            imgsz=args.image_size,
            conf=args.confidence,
            iou=args.iou,
            device=device,
            verbose=False,
            save=False,
        )[0]
        speed = result.speed
        for speed_name in ("preprocess", "inference", "postprocess"):
            speed_totals[speed_name] += float(speed.get(speed_name, 0.0))

        height, width = result.orig_shape
        gt_class_ids = [box.class_id for box in sample.boxes]
        gt_class_counter = Counter(class_names[class_id] for class_id in gt_class_ids)
        predicted_names: list[str] = []
        predicted_person_boxes: list[list[float]] = []

        if result.boxes is not None:
            xyxy_values = result.boxes.xyxy.detach().cpu().tolist()
            confidence_values = result.boxes.conf.detach().cpu().tolist()
            class_values = result.boxes.cls.detach().cpu().tolist()
            for box_index, (coordinates, confidence, predicted_class_id) in enumerate(
                zip(xyxy_values, confidence_values, class_values)
            ):
                predicted_class_id = int(predicted_class_id)
                predicted_name = str(result.names[predicted_class_id])
                predicted_names.append(predicted_name)
                prediction_counter[predicted_name] += 1
                if predicted_name == "person":
                    predicted_person_boxes.append(coordinates)
                prediction_rows.append(
                    {
                        "model": model_folder,
                        "sample_index": sample_index,
                        "image_path": str(sample.image_path),
                        "prediction_index": box_index,
                        "predicted_class_id": predicted_class_id,
                        "predicted_class": predicted_name,
                        "confidence": round(float(confidence), 6),
                        "x1": round(float(coordinates[0]), 3),
                        "y1": round(float(coordinates[1]), 3),
                        "x2": round(float(coordinates[2]), 3),
                        "y2": round(float(coordinates[3]), 3),
                    }
                )

        person_class_id = class_names.index("person")
        gt_person_boxes = [
            normalized_to_xyxy(box, width, height) for box in sample.boxes if box.class_id == person_class_id
        ]
        current_tp, current_fp, current_fn = match_person_boxes(gt_person_boxes, predicted_person_boxes)
        person_tp += current_tp
        person_fp += current_fp
        person_fn += current_fn

        image_rows.append(
            {
                "model": model_folder,
                "sample_index": sample_index,
                "image_path": str(sample.image_path),
                "label_path": str(sample.label_path),
                "width": width,
                "height": height,
                "gt_box_count": len(sample.boxes),
                "gt_classes": "; ".join(sorted(gt_class_counter)),
                "gt_class_counts": "; ".join(f"{name}:{count}" for name, count in sorted(gt_class_counter.items())),
                "prediction_count": len(predicted_names),
                "predicted_classes": "; ".join(sorted(set(predicted_names))),
                "preprocess_ms": round(float(speed.get("preprocess", 0.0)), 4),
                "inference_ms": round(float(speed.get("inference", 0.0)), 4),
                "postprocess_ms": round(float(speed.get("postprocess", 0.0)), 4),
                "person_tp_iou50": current_tp,
                "person_fp_iou50": current_fp,
                "person_fn_iou50": current_fn,
            }
        )

        if sample_index < min(args.visual_count, len(samples)):
            output_path = visual_dir / f"{sample_index:02d}_{sample.image_path.name}"
            if not cv2.imwrite(str(output_path), result.plot()):
                raise OSError(f"예측 시각화를 저장하지 못했습니다: {output_path}")

    sample_total = len(samples)
    average_preprocess = speed_totals["preprocess"] / sample_total
    average_inference = speed_totals["inference"] / sample_total
    average_postprocess = speed_totals["postprocess"] / sample_total
    precision = person_tp / (person_tp + person_fp) if person_tp + person_fp else 0.0
    recall = person_tp / (person_tp + person_fn) if person_tp + person_fn else 0.0
    parameter_count = sum(parameter.numel() for parameter in model.model.parameters())
    summary = {
        "experiment": "E0",
        "model": model_folder,
        "pretrained_weight": str(model_path),
        "training_performed": False,
        "dataset": "addverb_v2_grouped/test sample",
        "sample_count": sample_total,
        "image_size": args.image_size,
        "confidence": args.confidence,
        "nms_iou": args.iou,
        "device": str(device),
        "parameter_count": parameter_count,
        "avg_preprocess_ms": round(average_preprocess, 4),
        "avg_inference_ms": round(average_inference, 4),
        "avg_postprocess_ms": round(average_postprocess, 4),
        "inference_fps": round(1000.0 / average_inference, 2) if average_inference else 0.0,
        "prediction_count": sum(prediction_counter.values()),
        "predicted_class_counts": format_counter(prediction_counter),
        "person_tp_iou50": person_tp,
        "person_fp_iou50": person_fp,
        "person_fn_iou50": person_fn,
        "person_precision_iou50": round(precision, 4),
        "person_recall_iou50": round(recall, 4),
    }
    return summary, image_rows, prediction_rows


def build_markdown(
    args: argparse.Namespace,
    test_manifest: Path,
    class_names: list[str],
    samples: list[SampleImage],
    summaries: list[dict[str, object]],
) -> str:
    """실제 실행값으로 독립 E0 보고서 본문을 생성한다."""

    gt_box_counter: Counter[str] = Counter()
    gt_image_counter: Counter[str] = Counter()
    for sample in samples:
        names_in_image = set()
        for box in sample.boxes:
            name = class_names[box.class_id]
            gt_box_counter[name] += 1
            names_in_image.add(name)
        gt_image_counter.update(names_in_image)

    lines = [
        "# E0 COCO 사전학습 모델 기준선",
        "",
        f"> 실행 시각: {datetime.now().astimezone().isoformat(timespec='seconds')}  ",
        "> 상태: YOLO11n/YOLO11s 추론 완료, 학습 미실행",
        "",
        "## 실행 목적과 조건",
        "",
        "E0는 모델을 학습시키는 단계가 아니라 GPU 환경, 이미지 입력, bbox 출력, 결과 저장이 정상 동작하는지 확인하는 단계다. "
        "누출 방지 처리된 Addverb test split에서 클래스 균형 표본을 고르고 두 모델에 완전히 같은 이미지를 입력했다.",
        "",
        f"- test manifest: `{test_manifest}`",
        f"- 전체 test 이미지: {sum(1 for line in test_manifest.read_text(encoding='utf-8-sig').splitlines() if line.strip()):,}장",
        f"- 추론 표본: {len(samples):,}장 (seed={args.seed})",
        f"- 입력 크기: {args.image_size}px",
        f"- confidence / NMS IoU: {args.confidence} / {args.iou}",
        "- batch: 1",
        "- device: NVIDIA GeForce RTX 5070 Ti (CUDA)",
        f"- Python / PyTorch / CUDA build: {platform.python_version()} / {torch.__version__} / {torch.version.cuda}",
        f"- Ultralytics: {ultralytics.__version__}",
        "",
        "## 표본의 Addverb 정답 분포",
        "",
        "| 클래스 | bbox | 포함 이미지 |",
        "| --- | ---: | ---: |",
    ]
    for class_name in class_names:
        lines.append(f"| {class_name} | {gt_box_counter[class_name]} | {gt_image_counter[class_name]} |")

    lines.extend(
        [
            "",
            "## 모델별 실행 결과",
            "",
            "속도는 모델별 CUDA warm-up 5회를 제외한 batch 1 결과다. FPS는 모델의 순수 inference 시간으로 계산했으므로 "
            "파일 읽기·전처리·후처리를 포함한 실제 시스템 FPS와는 다르다.",
            "",
            "| 모델 | 파라미터 | 전처리 ms | 추론 ms | 후처리 ms | 추론 FPS | 전체 예측 bbox |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for summary in summaries:
        lines.append(
            "| {model} | {parameter_count:,} | {avg_preprocess_ms:.2f} | {avg_inference_ms:.2f} | "
            "{avg_postprocess_ms:.2f} | {inference_fps:.2f} | {prediction_count} |".format(**summary)
        )
    if len(summaries) >= 2:
        fastest = min(summaries, key=lambda item: float(item["avg_inference_ms"]))
        slowest = max(summaries, key=lambda item: float(item["avg_inference_ms"]))
        difference_percent = (
            (float(slowest["avg_inference_ms"]) - float(fastest["avg_inference_ms"]))
            / float(fastest["avg_inference_ms"])
            * 100.0
        )
        lines.extend(
            [
                "",
                f"이번 60장 실행에서 두 모델의 평균 추론시간 차이는 {difference_percent:.1f}%였다. "
                "짧은 GPU 표본 측정은 실행 순서와 시스템 부하의 영향을 받으므로, 이 값만으로 모델 속도 서열을 확정하지 않는다.",
            ]
        )
    lines.extend(["", "### COCO 예측 클래스 분포", ""])
    for summary in summaries:
        lines.append(f"- **{summary['model']}**: {summary['predicted_class_counts']}")

    lines.extend(
        [
            "",
            "### person 한정 IoU 0.5 비교",
            "",
            "Addverb와 COCO에서 이름과 의미가 직접 일치하는 person에만 정답-예측 bbox를 일대일 대응했다. "
            "이는 60장 표본의 간이 진단이며 정식 validation 지표가 아니다.",
            "",
            "| 모델 | TP | FP | FN | Precision | Recall |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for summary in summaries:
        lines.append(
            f"| {summary['model']} | {summary['person_tp_iou50']} | {summary['person_fp_iou50']} | "
            f"{summary['person_fn_iou50']} | {summary['person_precision_iou50']:.3f} | "
            f"{summary['person_recall_iou50']:.3f} |"
        )

    lines.extend(
        [
            "",
            "## 해석",
            "",
            "- COCO 사전학습 모델은 폐쇄형 80-class detector이므로 Addverb의 AMR, cart, forklift, ladder, pallet, palletjack이라는 "
            "프로젝트 클래스명을 출력할 수 없다. 비슷하게 보이는 물체를 truck, car, bench 등으로 검출해도 정답 클래스로 임의 변환하지 않았다.",
            "- 따라서 E0의 전체 예측 bbox 수는 7-class 정확도를 뜻하지 않는다. 이 단계에서 확인 가능한 것은 추론 파이프라인, 속도, "
            "범용 객체의 정성적 검출 양상과 person의 제한적 성능이다.",
            "- 프로젝트 7개 클래스의 Precision/Recall/mAP는 Addverb로 fine-tuning한 E2 이후에만 올바르게 평가할 수 있다.",
            "- 본 실행에서는 optimizer, epoch, weight update를 사용하지 않았으며 원본 및 processed 데이터도 수정하지 않았다.",
            "",
            "## 생성물",
            "",
            "- `reports/e0_sample_manifest.csv`: 두 모델에 공통으로 사용한 표본",
            "- `reports/e0_image_results.csv`: 이미지별 속도 및 검출 요약",
            "- `reports/e0_predictions.csv`: 예측 bbox 전체",
            "- `reports/experiment_results.csv`: 모델별 기준선 요약",
            "- `reports/e0_pretrained_baseline/<model>/`: 예측 시각화",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    """설정 확인, 표본 선정, 두 모델 추론, CSV/보고서 생성을 순서대로 수행한다."""

    args = parse_args()
    project_root = args.project_root.resolve()
    reports_dir = project_root / "reports"
    config_path = args.dataset_config.resolve()
    class_names, test_manifest = read_dataset_config(config_path)
    if "person" not in class_names:
        raise ValueError("person 간이 비교를 위해 Addverb class 목록에 person이 필요합니다.")
    all_samples = load_test_samples(test_manifest, len(class_names))
    samples = choose_balanced_samples(all_samples, len(class_names), args.sample_count, args.seed)

    sample_rows = []
    for index, sample in enumerate(samples):
        class_counter = Counter(class_names[box.class_id] for box in sample.boxes)
        sample_rows.append(
            {
                "sample_index": index,
                "image_path": str(sample.image_path),
                "label_path": str(sample.label_path),
                "gt_box_count": len(sample.boxes),
                "gt_class_counts": "; ".join(f"{name}:{count}" for name, count in sorted(class_counter.items())),
            }
        )
    write_csv(
        reports_dir / "e0_sample_manifest.csv",
        ["sample_index", "image_path", "label_path", "gt_box_count", "gt_class_counts"],
        sample_rows,
    )

    summaries: list[dict[str, object]] = []
    all_image_rows: list[dict[str, object]] = []
    all_prediction_rows: list[dict[str, object]] = []
    for model_name in args.models:
        print(f"[E0] {model_name} 추론 시작: {len(samples)}장", flush=True)
        summary, image_rows, prediction_rows = run_model(
            model_name,
            samples,
            class_names,
            args,
            project_root / "weights/pretrained",
            reports_dir / "e0_pretrained_baseline",
        )
        summaries.append(summary)
        all_image_rows.extend(image_rows)
        all_prediction_rows.extend(prediction_rows)
        print(
            f"[E0] {model_name} 완료: 평균 추론 {summary['avg_inference_ms']} ms, "
            f"예측 bbox {summary['prediction_count']}개",
            flush=True,
        )

    image_fields = [
        "model", "sample_index", "image_path", "label_path", "width", "height",
        "gt_box_count", "gt_classes", "gt_class_counts", "prediction_count",
        "predicted_classes", "preprocess_ms", "inference_ms", "postprocess_ms",
        "person_tp_iou50", "person_fp_iou50", "person_fn_iou50",
    ]
    prediction_fields = [
        "model", "sample_index", "image_path", "prediction_index", "predicted_class_id",
        "predicted_class", "confidence", "x1", "y1", "x2", "y2",
    ]
    summary_fields = list(summaries[0])
    write_csv(reports_dir / "e0_image_results.csv", image_fields, all_image_rows)
    write_csv(reports_dir / "e0_predictions.csv", prediction_fields, all_prediction_rows)
    write_csv(reports_dir / "experiment_results.csv", summary_fields, summaries)

    markdown = build_markdown(args, test_manifest, class_names, samples, summaries)
    (reports_dir / "e0_pretrained_baseline.md").write_text(markdown, encoding="utf-8")
    update_project_report(reports_dir / "project_report.md", markdown.replace("# E0", "## E0", 1))
    print(f"[E0] 보고서 생성 완료: {reports_dir / 'e0_pretrained_baseline.md'}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"[E0 오류] {error}", file=sys.stderr)
        raise
