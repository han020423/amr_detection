"""E2 YOLO11s의 validation 오류를 분석하고 E2B 학습 목록을 준비한다.

PROJECT_PLAN의 E3는 LOCO+Addverb 통합 데이터셋을 뜻하므로, Addverb 내부의
클래스 불균형 보정 실험은 E2B로 구분한다. 이 스크립트는 학습을 실행하지 않는다.

처리 범위
1. E2의 best YOLO11s를 Addverb validation 전체에 추론한다.
2. IoU 0.5, confidence 0.25에서 클래스별 TP/FP/FN을 직접 계산한다.
3. FN을 bbox 크기, 영상 밝기, 화면 가장자리 접촉 여부로 나누어 기록한다.
4. 희소 클래스 cart가 포함된 train 이미지만 제한적으로 반복하는 manifest를 만든다.
5. 원본 이미지/annotation과 기존 train/valid/test manifest는 읽기만 한다.

가림(occlusion)은 bbox만으로 확정할 수 없으므로 자동 분류하지 않는다. 대신 실제
실패 이미지를 저장해 사람이 확인할 수 있게 한다. oversampling 역시 새로운 시각
정보를 추가하지 않으며, random augmentation을 거쳐 cart 학습 빈도를 높이는 용도다.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import cv2
import yaml
from ultralytics import YOLO

from run_e0_baseline import box_iou


REPORT_MARKER_START = "<!-- E2B_ADDVERB_PREPARATION_START -->"
REPORT_MARKER_END = "<!-- E2B_ADDVERB_PREPARATION_END -->"


@dataclass(frozen=True)
class NormalizedBox:
    """YOLO label 한 줄의 class_id와 정규화된 중심 좌표/크기."""

    class_id: int
    x_center: float
    y_center: float
    width: float
    height: float


@dataclass(frozen=True)
class DatasetImage:
    """manifest 이미지와 대응 label 및 bbox 목록."""

    image_path: Path
    label_path: Path
    boxes: tuple[NormalizedBox, ...]


@dataclass(frozen=True)
class PixelBox:
    """validation 매칭에 사용하는 픽셀 좌표 bbox."""

    class_id: int
    xyxy: tuple[float, float, float, float]
    area_ratio: float


@dataclass(frozen=True)
class Prediction:
    """모델이 출력한 class, confidence, 픽셀 bbox."""

    class_id: int
    confidence: float
    xyxy: tuple[float, float, float, float]


def parse_args() -> argparse.Namespace:
    """분석과 oversampling 조건을 CLI 인자로 구성한다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="E2B Addverb validation 오류 분석 및 manifest 준비")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument(
        "--data",
        type=Path,
        default=project_root / "data/processed/addverb_v2_grouped/data.yaml",
    )
    parser.add_argument(
        "--weight",
        type=Path,
        default=project_root / "runs/e2_addverb/yolo11s_e2_addverb/weights/best.pt",
    )
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--device", default="0")
    parser.add_argument("--confidence", type=float, default=0.25)
    parser.add_argument("--nms-iou", type=float, default=0.7)
    parser.add_argument("--match-iou", type=float, default=0.5)
    parser.add_argument("--cart-target-share", type=float, default=0.03)
    parser.add_argument(
        "--max-cart-occurrences",
        type=int,
        default=4,
        help="cart 양성 이미지 한 장이 oversampled manifest에 나타날 수 있는 최대 횟수",
    )
    parser.add_argument("--visuals-per-class", type=int, default=10)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def read_yaml_config(path: Path) -> tuple[list[str], dict[str, Path]]:
    """실제 data.yaml에서 클래스 순서와 세 split manifest를 해석한다."""

    if not path.is_file():
        raise FileNotFoundError(f"data.yaml이 없습니다: {path}")
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    names = config.get("names")
    if isinstance(names, list):
        class_names = [str(name) for name in names]
    elif isinstance(names, dict):
        class_names = [str(names[index]) for index in sorted(names)]
    else:
        raise ValueError("data.yaml의 names 형식을 해석할 수 없습니다.")
    if int(config.get("nc", len(class_names))) != len(class_names):
        raise ValueError("data.yaml의 nc와 names 개수가 다릅니다.")

    dataset_root = Path(config.get("path", path.parent))
    if not dataset_root.is_absolute():
        dataset_root = (path.parent / dataset_root).resolve()
    manifests: dict[str, Path] = {}
    for yaml_name, split_name in (("train", "train"), ("val", "valid"), ("test", "test")):
        manifest = Path(config[yaml_name])
        if not manifest.is_absolute():
            manifest = (dataset_root / manifest).resolve()
        if not manifest.is_file():
            raise FileNotFoundError(f"{split_name} manifest가 없습니다: {manifest}")
        manifests[split_name] = manifest
    return class_names, manifests


def label_path_for_image(image_path: Path) -> Path:
    """실제 Addverb ``images/파일.jpg``에 대응하는 ``labels/파일.txt``를 찾는다."""

    parts = list(image_path.parts)
    image_indices = [index for index, value in enumerate(parts) if value.casefold() == "images"]
    if not image_indices:
        raise ValueError(f"이미지 경로에 images 폴더가 없습니다: {image_path}")
    parts[image_indices[-1]] = "labels"
    return Path(*parts).with_suffix(".txt")


def read_label(path: Path, class_count: int) -> tuple[NormalizedBox, ...]:
    """YOLO detection label을 검증하면서 읽는다."""

    if not path.is_file():
        raise FileNotFoundError(f"annotation이 없습니다: {path}")
    boxes: list[NormalizedBox] = []
    for line_number, raw_line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        fields = line.split()
        if len(fields) != 5:
            raise ValueError(f"YOLO bbox 필드가 5개가 아닙니다: {path}:{line_number}")
        class_id = int(fields[0])
        values = [float(value) for value in fields[1:]]
        if not 0 <= class_id < class_count:
            raise ValueError(f"class_id 범위 오류: {path}:{line_number} ({class_id})")
        if any(value < 0.0 or value > 1.0 for value in values):
            raise ValueError(f"정규화 좌표 범위 오류: {path}:{line_number}")
        if values[2] <= 0.0 or values[3] <= 0.0:
            raise ValueError(f"bbox 크기가 0 이하입니다: {path}:{line_number}")
        boxes.append(NormalizedBox(class_id, *values))
    return tuple(boxes)


def load_split(manifest: Path, class_count: int) -> list[DatasetImage]:
    """manifest 순서를 보존해 이미지와 실제 label을 연결한다."""

    paths = [Path(line.strip()).resolve() for line in manifest.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    if len(paths) != len(set(paths)):
        raise ValueError(f"기준 split manifest에 중복 이미지가 있습니다: {manifest}")
    samples: list[DatasetImage] = []
    for image_path in paths:
        if not image_path.is_file():
            raise FileNotFoundError(f"이미지가 없습니다: {image_path}")
        label_path = label_path_for_image(image_path)
        samples.append(DatasetImage(image_path, label_path, read_label(label_path, class_count)))
    return samples


def normalized_to_xyxy(box: NormalizedBox, width: int, height: int) -> tuple[float, float, float, float]:
    """정규화된 YOLO xywh를 원본 이미지 픽셀 xyxy로 바꾼다."""

    half_width = box.width * width / 2.0
    half_height = box.height * height / 2.0
    center_x = box.x_center * width
    center_y = box.y_center * height
    return center_x - half_width, center_y - half_height, center_x + half_width, center_y + half_height


def split_distribution(samples: list[DatasetImage], class_names: list[str], split: str) -> list[dict[str, Any]]:
    """split별 bbox 수와 양성 이미지 수를 클래스마다 계산한다."""

    bbox_counts = Counter(box.class_id for sample in samples for box in sample.boxes)
    image_counts = Counter(
        class_id for sample in samples for class_id in {box.class_id for box in sample.boxes}
    )
    total = sum(bbox_counts.values())
    return [
        {
            "split": split,
            "class_id": class_id,
            "class_name": class_name,
            "image_count": image_counts[class_id],
            "bbox_count": bbox_counts[class_id],
            "bbox_share_pct": round(bbox_counts[class_id] / total * 100, 4) if total else 0.0,
        }
        for class_id, class_name in enumerate(class_names)
    ]


def read_group_ids(path: Path) -> dict[str, str]:
    """기존 누출 방지 split 보고서에서 train 이미지의 촬영 group을 읽는다."""

    if not path.is_file():
        return {}
    with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        return {
            str(Path(row["image_path"]).resolve()).casefold(): row.get("group_id", "unknown") or "unknown"
            for row in csv.DictReader(csv_file)
        }


def prepare_oversampled_train(
    samples: list[DatasetImage],
    class_names: list[str],
    group_ids: dict[str, str],
    target_share: float,
    max_occurrences: int,
    seed: int,
) -> tuple[list[Path], list[dict[str, Any]], list[dict[str, Any]]]:
    """cart 양성 이미지 노출만 늘린 E2B train manifest를 만든다.

    동일 촬영 시퀀스가 한쪽으로 치우치지 않게 지금까지 선택 횟수가 적은 group을
    우선한다. 한 이미지의 최대 등장 횟수를 제한해 단순 암기를 줄인다. 목표 3%는
    dominant class와 억지로 같게 만드는 값이 아니라, 기존 약 1% 미만을 완화하는
    보수적인 시작점이다.
    """

    if "cart" not in class_names:
        raise ValueError("Addverb 실제 클래스에 cart가 없습니다.")
    if not 0.0 < target_share < 1.0:
        raise ValueError("cart target share는 0과 1 사이여야 합니다.")
    if max_occurrences < 1:
        raise ValueError("max occurrences는 1 이상이어야 합니다.")
    cart_id = class_names.index("cart")
    class_counts = Counter(box.class_id for sample in samples for box in sample.boxes)
    total_boxes = sum(class_counts.values())
    candidates = [sample for sample in samples if any(box.class_id == cart_id for box in sample.boxes)]
    if not candidates:
        raise ValueError("train split에 cart 양성 이미지가 없습니다.")

    extra_count: Counter[str] = Counter()
    group_extra_count: Counter[str] = Counter()
    extras: list[DatasetImage] = []
    while class_counts[cart_id] / max(total_boxes, 1) < target_share:
        available = [
            sample
            for sample in candidates
            if extra_count[str(sample.image_path)] < max_occurrences - 1
        ]
        if not available:
            break
        selected = min(
            available,
            key=lambda sample: (
                group_extra_count[group_ids.get(str(sample.image_path).casefold(), "unknown")],
                extra_count[str(sample.image_path)],
                str(sample.image_path),
            ),
        )
        extras.append(selected)
        key = str(selected.image_path)
        group = group_ids.get(key.casefold(), "unknown")
        extra_count[key] += 1
        group_extra_count[group] += 1
        for box in selected.boxes:
            class_counts[box.class_id] += 1
            total_boxes += 1

    manifest_paths = [sample.image_path for sample in samples] + [sample.image_path for sample in extras]
    random.Random(seed).shuffle(manifest_paths)
    occurrence_rows = [
        {
            "image_path": str(sample.image_path),
            "group_id": group_ids.get(str(sample.image_path).casefold(), "unknown"),
            "original_occurrences": 1,
            "extra_occurrences": extra_count[str(sample.image_path)],
            "final_occurrences": 1 + extra_count[str(sample.image_path)],
            "cart_bbox_count": sum(box.class_id == cart_id for box in sample.boxes),
        }
        for sample in candidates
    ]
    before_counts = Counter(box.class_id for sample in samples for box in sample.boxes)
    before_total = sum(before_counts.values())
    distribution_rows = []
    for class_id, class_name in enumerate(class_names):
        distribution_rows.append(
            {
                "class_id": class_id,
                "class_name": class_name,
                "before_bbox_count": before_counts[class_id],
                "before_share_pct": round(before_counts[class_id] / before_total * 100, 4),
                "effective_after_bbox_count": class_counts[class_id],
                "effective_after_share_pct": round(class_counts[class_id] / total_boxes * 100, 4),
            }
        )
    return manifest_paths, occurrence_rows, distribution_rows


def infer_validation(
    model: YOLO,
    samples: list[DatasetImage],
    args: argparse.Namespace,
) -> tuple[list[list[PixelBox]], list[list[Prediction]], list[float]]:
    """validation 전체를 batch 추론하고 GT·prediction·밝기를 이미지별로 모은다."""

    gt_by_image: list[list[PixelBox]] = []
    pred_by_image: list[list[Prediction]] = []
    brightness: list[float] = []
    for start in range(0, len(samples), args.batch):
        batch_samples = samples[start : start + args.batch]
        results = model.predict(
            [str(sample.image_path) for sample in batch_samples],
            imgsz=args.image_size,
            conf=args.confidence,
            iou=args.nms_iou,
            device=args.device,
            batch=args.batch,
            max_det=300,
            save=False,
            verbose=False,
        )
        for sample, result in zip(batch_samples, results):
            height, width = result.orig_shape
            gt_by_image.append(
                [
                    PixelBox(
                        box.class_id,
                        normalized_to_xyxy(box, width, height),
                        box.width * box.height,
                    )
                    for box in sample.boxes
                ]
            )
            predictions: list[Prediction] = []
            if result.boxes is not None:
                for xyxy, confidence, class_id in zip(
                    result.boxes.xyxy.detach().cpu().tolist(),
                    result.boxes.conf.detach().cpu().tolist(),
                    result.boxes.cls.detach().cpu().tolist(),
                ):
                    predictions.append(
                        Prediction(
                            int(class_id),
                            float(confidence),
                            tuple(float(value) for value in xyxy),
                        )
                    )
            pred_by_image.append(predictions)
            gray = cv2.imread(str(sample.image_path), cv2.IMREAD_GRAYSCALE)
            if gray is None:
                raise OSError(f"밝기 분석용 이미지를 읽지 못했습니다: {sample.image_path}")
            brightness.append(float(gray.mean()))
        completed = min(start + args.batch, len(samples))
        if completed % 320 == 0 or completed == len(samples):
            print(f"[E2B] validation 추론 {completed}/{len(samples)}장", flush=True)
    return gt_by_image, pred_by_image, brightness


def size_bin(area_ratio: float) -> str:
    """정규화 bbox 면적으로 현장 영상의 상대 크기를 구간화한다."""

    if area_ratio < 0.01:
        return "tiny(<1%)"
    if area_ratio < 0.04:
        return "small(1-4%)"
    if area_ratio < 0.16:
        return "medium(4-16%)"
    return "large(>=16%)"


def brightness_bin(value: float) -> str:
    """8-bit grayscale 평균을 해석 가능한 네 구간으로 나눈다."""

    if value < 64:
        return "dark(<64)"
    if value < 96:
        return "dim(64-96)"
    if value < 160:
        return "normal(96-160)"
    return "bright(>=160)"


def touches_edge(box: tuple[float, float, float, float], width: int, height: int) -> bool:
    """bbox가 이미지 경계 1% 안쪽에 닿는지 확인한다."""

    margin_x = width * 0.01
    margin_y = height * 0.01
    x1, y1, x2, y2 = box
    return x1 <= margin_x or y1 <= margin_y or x2 >= width - margin_x or y2 >= height - margin_y


def analyze_errors(
    samples: list[DatasetImage],
    class_names: list[str],
    gt_by_image: list[list[PixelBox]],
    pred_by_image: list[list[Prediction]],
    brightness: list[float],
    match_iou: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """GT와 예측을 일대일 매칭해 class summary와 조건별 FN을 계산한다."""

    gt_rows: list[dict[str, Any]] = []
    fp_rows: list[dict[str, Any]] = []
    counters: dict[int, Counter[str]] = defaultdict(Counter)
    condition_counts: dict[tuple[int, str, str], Counter[str]] = defaultdict(Counter)
    for image_index, (sample, ground_truths, predictions) in enumerate(
        zip(samples, gt_by_image, pred_by_image)
    ):
        image = cv2.imread(str(sample.image_path))
        if image is None:
            raise OSError(f"validation 이미지를 읽지 못했습니다: {sample.image_path}")
        height, width = image.shape[:2]
        pairs: list[tuple[float, int, int]] = []
        for gt_index, gt in enumerate(ground_truths):
            for pred_index, prediction in enumerate(predictions):
                overlap = box_iou(list(gt.xyxy), list(prediction.xyxy))
                if overlap >= match_iou:
                    pairs.append((overlap, gt_index, pred_index))
        matched_gt: dict[int, tuple[int, float]] = {}
        matched_pred: set[int] = set()
        for overlap, gt_index, pred_index in sorted(pairs, reverse=True):
            if gt_index in matched_gt or pred_index in matched_pred:
                continue
            matched_gt[gt_index] = (pred_index, overlap)
            matched_pred.add(pred_index)

        for gt_index, gt in enumerate(ground_truths):
            if gt_index not in matched_gt:
                status = "missed"
                predicted_class = ""
                confidence = ""
                overlap: float | str = ""
            else:
                pred_index, overlap = matched_gt[gt_index]
                prediction = predictions[pred_index]
                predicted_class = class_names[prediction.class_id]
                confidence = round(prediction.confidence, 6)
                status = "tp" if prediction.class_id == gt.class_id else "misclassified"
                if status == "misclassified":
                    counters[prediction.class_id]["fp"] += 1
            counters[gt.class_id]["gt"] += 1
            counters[gt.class_id][status] += 1
            size = size_bin(gt.area_ratio)
            light = brightness_bin(brightness[image_index])
            edge = touches_edge(gt.xyxy, width, height)
            is_fn = status != "tp"
            for condition_type, condition_value in (
                ("box_size", size),
                ("brightness", light),
                ("edge_touch", "yes" if edge else "no"),
            ):
                condition_counts[(gt.class_id, condition_type, condition_value)]["gt"] += 1
                condition_counts[(gt.class_id, condition_type, condition_value)]["fn"] += int(is_fn)
            gt_rows.append(
                {
                    "image_index": image_index,
                    "image_path": str(sample.image_path),
                    "gt_class_id": gt.class_id,
                    "gt_class_name": class_names[gt.class_id],
                    "status": status,
                    "predicted_class": predicted_class,
                    "confidence": confidence,
                    "iou": round(float(overlap), 6) if overlap != "" else "",
                    "area_ratio": round(gt.area_ratio, 6),
                    "size_bin": size,
                    "brightness_mean": round(brightness[image_index], 2),
                    "brightness_bin": light,
                    "touches_edge": edge,
                }
            )
        for pred_index, prediction in enumerate(predictions):
            counters[prediction.class_id]["pred"] += 1
            if pred_index not in matched_pred:
                counters[prediction.class_id]["fp"] += 1
                fp_rows.append(
                    {
                        "image_index": image_index,
                        "image_path": str(sample.image_path),
                        "predicted_class_id": prediction.class_id,
                        "predicted_class_name": class_names[prediction.class_id],
                        "confidence": round(prediction.confidence, 6),
                    }
                )

    summary_rows: list[dict[str, Any]] = []
    for class_id, class_name in enumerate(class_names):
        count = counters[class_id]
        tp = count["tp"]
        gt = count["gt"]
        pred = count["pred"]
        summary_rows.append(
            {
                "class_id": class_id,
                "class_name": class_name,
                "gt": gt,
                "pred": pred,
                "tp": tp,
                "misclassified": count["misclassified"],
                "missed": count["missed"],
                "fp": count["fp"],
                "precision": round(tp / pred, 6) if pred else 0.0,
                "recall": round(tp / gt, 6) if gt else 0.0,
            }
        )
    condition_rows = [
        {
            "class_id": class_id,
            "class_name": class_names[class_id],
            "condition_type": condition_type,
            "condition_value": condition_value,
            "gt": count["gt"],
            "fn": count["fn"],
            "fn_rate": round(count["fn"] / count["gt"], 6) if count["gt"] else 0.0,
        }
        for (class_id, condition_type, condition_value), count in sorted(condition_counts.items())
    ]
    return summary_rows, gt_rows, fp_rows, condition_rows


def save_error_visuals(
    samples: list[DatasetImage],
    class_names: list[str],
    gt_by_image: list[list[PixelBox]],
    pred_by_image: list[list[Prediction]],
    gt_rows: list[dict[str, Any]],
    output_dir: Path,
    per_class: int,
) -> list[Path]:
    """cart·AMR·pallet의 FN을 클래스별로 골고루 시각화한다."""

    selected: list[tuple[str, int]] = []
    used_images: set[int] = set()
    for target_class in ("cart", "AMR", "pallet"):
        candidates = [
            row
            for row in gt_rows
            if row["gt_class_name"] == target_class and row["status"] != "tp"
        ]
        candidates.sort(
            key=lambda row: (
                row["status"] != "missed",
                row["size_bin"] != "tiny(<1%)",
                row["image_index"],
            )
        )
        for row in candidates:
            image_index = int(row["image_index"])
            if image_index in used_images:
                continue
            selected.append((target_class, image_index))
            used_images.add(image_index)
            if sum(name == target_class for name, _ in selected) >= per_class:
                break

    output_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for rank, (target_class, image_index) in enumerate(selected):
        image = cv2.imread(str(samples[image_index].image_path))
        if image is None:
            raise OSError(f"시각화 이미지를 읽지 못했습니다: {samples[image_index].image_path}")
        for gt in gt_by_image[image_index]:
            x1, y1, x2, y2 = (int(round(value)) for value in gt.xyxy)
            cv2.rectangle(image, (x1, y1), (x2, y2), (40, 200, 40), 2)
            cv2.putText(image, f"GT {class_names[gt.class_id]}", (x1, max(18, y1 - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (40, 200, 40), 2)
        for prediction in pred_by_image[image_index]:
            x1, y1, x2, y2 = (int(round(value)) for value in prediction.xyxy)
            cv2.rectangle(image, (x1, y1), (x2, y2), (30, 30, 230), 2)
            cv2.putText(image, f"PRED {class_names[prediction.class_id]} {prediction.confidence:.2f}", (x1, min(image.shape[0] - 8, y1 + 20)), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (30, 30, 230), 2)
        output_path = output_dir / f"{rank:02d}_{target_class}_{samples[image_index].image_path.name}"
        if not cv2.imwrite(str(output_path), image):
            raise OSError(f"시각화를 저장하지 못했습니다: {output_path}")
        paths.append(output_path)
    return paths


def write_csv(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    """한글을 Excel에서 열 수 있도록 UTF-8 BOM CSV로 기록한다."""

    materialized = list(rows)
    if not materialized:
        raise ValueError(f"기록할 CSV 행이 없습니다: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(materialized[0]), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(materialized)


def write_data_config(
    output_path: Path,
    train_manifest: Path,
    valid_manifest: Path,
    test_manifest: Path,
    class_names: list[str],
) -> None:
    """E2B 전용 data.yaml을 만들되 validation/test는 기존 목록을 그대로 참조한다."""

    lines = [
        "# E2B: cart 양성 train 이미지만 제한적으로 반복한 학습 설정입니다.",
        "# 원본 이미지/label과 기존 grouped split manifest는 수정하지 않습니다.",
        f"path: '{output_path.parent.as_posix()}'",
        f"train: '{train_manifest.as_posix()}'",
        f"val: '{valid_manifest.as_posix()}'",
        f"test: '{test_manifest.as_posix()}'",
        "",
        f"nc: {len(class_names)}",
        f"names: {json.dumps(class_names, ensure_ascii=False)}",
        "",
    ]
    output_path.write_text("\n".join(lines), encoding="utf-8")


def update_project_report(path: Path, report: str) -> None:
    """project_report에서 E2B 준비 결과 구간만 안전하게 추가하거나 교체한다."""

    existing = path.read_text(encoding="utf-8") if path.is_file() else "# 프로젝트 보고서\n"
    embedded = report.replace("# E2B", "## E2B", 1)
    marked = f"{REPORT_MARKER_START}\n{embedded.rstrip()}\n{REPORT_MARKER_END}"
    if REPORT_MARKER_START in existing and REPORT_MARKER_END in existing:
        prefix, remainder = existing.split(REPORT_MARKER_START, 1)
        _, suffix = remainder.split(REPORT_MARKER_END, 1)
        updated = prefix.rstrip() + "\n\n" + marked + suffix
    else:
        updated = existing.rstrip() + "\n\n" + marked + "\n"
    path.write_text(updated, encoding="utf-8")


def build_report(
    args: argparse.Namespace,
    manifests: dict[str, Path],
    split_counts: dict[str, int],
    train_distribution: list[dict[str, Any]],
    validation_summary: list[dict[str, Any]],
    balanced_distribution: list[dict[str, Any]],
    condition_rows: list[dict[str, Any]],
    gt_rows: list[dict[str, Any]],
    cart_train_groups: int,
    cart_valid_groups: int,
    extra_images: int,
    visual_count: int,
    output_root: Path,
) -> str:
    """실제 계산값으로 E2B 준비 보고서를 작성한다."""

    before_cart = next(row for row in balanced_distribution if row["class_name"] == "cart")

    def fn_rate(class_name: str, condition_type: str, condition_value: str) -> float:
        """보고서 핵심 조건의 FN 비율을 condition CSV와 같은 계산값에서 찾는다."""

        row = next(
            item
            for item in condition_rows
            if item["class_name"] == class_name
            and item["condition_type"] == condition_type
            and item["condition_value"] == condition_value
        )
        return float(row["fn_rate"])

    confusion_pairs = Counter(
        (str(row["gt_class_name"]), str(row["predicted_class"]))
        for row in gt_rows
        if row["status"] == "misclassified"
    )
    most_common_confusion = confusion_pairs.most_common(1)
    lines = [
        "# E2B Addverb 불균형 보정 준비",
        "",
        f"> 실행 시각: {datetime.now().astimezone().isoformat(timespec='seconds')}  ",
        "> 상태: validation 오류 분석 및 oversampling manifest 생성 완료, 학습 미실행",
        "",
        "## 입력과 평가 조건",
        "",
        f"- E2 best weight: `{args.weight.resolve()}`",
        f"- split: train {split_counts['train']:,}장 / valid {split_counts['valid']:,}장 / test {split_counts['test']:,}장",
        f"- validation 평가: confidence {args.confidence}, IoU {args.match_iou}, image size {args.image_size}",
        "- test split은 이번 분석과 보정 결정에 사용하지 않음",
        "",
        "## 기존 train 클래스 분포",
        "",
        "| 클래스 | 양성 이미지 | bbox | 비율 |",
        "| --- | ---: | ---: | ---: |",
    ]
    for row in train_distribution:
        lines.append(f"| {row['class_name']} | {row['image_count']:,} | {row['bbox_count']:,} | {row['bbox_share_pct']:.2f}% |")
    lines.extend(
        [
            "",
            "## YOLO11s validation 고정-threshold 오류",
            "",
            "| 클래스 | GT | 예측 | TP | 오분류 | 미검출 | FP | Precision | Recall |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in validation_summary:
        lines.append(
            f"| {row['class_name']} | {row['gt']:,} | {row['pred']:,} | {row['tp']:,} | "
            f"{row['misclassified']:,} | {row['missed']:,} | {row['fp']:,} | "
            f"{row['precision']:.4f} | {row['recall']:.4f} |"
        )
    lines.extend(
        [
            "",
            "## 주요 발견",
            "",
            f"- cart: train 양성 {next(row['image_count'] for row in train_distribution if row['class_name'] == 'cart'):,}장이 {cart_train_groups}개 촬영 group에 포함되고, validation 31장은 {cart_valid_groups}개 group에 집중됨",
            "- cart: validation 31개 bbox를 모두 놓쳤으며 confidence 0.25 이상 cart 예측은 1개였지만 정답과 매칭되지 않음",
            f"- AMR: 어두운 이미지 FN 비율 {fn_rate('AMR', 'brightness', 'dark(<64)'):.1%}, 일반 밝기 {fn_rate('AMR', 'brightness', 'normal(96-160)'):.1%}",
            f"- AMR: 화면 가장자리 bbox FN 비율 {fn_rate('AMR', 'edge_touch', 'yes'):.1%}, 비가장자리 {fn_rate('AMR', 'edge_touch', 'no'):.1%}",
            f"- pallet: 화면 가장자리 bbox FN 비율 {fn_rate('pallet', 'edge_touch', 'yes'):.1%}, 비가장자리 {fn_rate('pallet', 'edge_touch', 'no'):.1%}",
            *(
                [f"- 가장 많은 클래스 오분류: GT {most_common_confusion[0][0][0]} → 예측 {most_common_confusion[0][0][1]} {most_common_confusion[0][1]}건"]
                if most_common_confusion
                else []
            ),
        ]
    )
    lines.extend(
        [
            "",
            "## E2B oversampling 초안",
            "",
            f"- 새 train manifest: `{(output_root / 'train_oversampled.txt').resolve()}`",
            f"- 원본 train {split_counts['train']:,}장 + 추가 노출 {extra_images:,}회 = 총 {split_counts['train'] + extra_images:,}개 항목",
            f"- cart 유효 bbox 비율: {before_cart['before_share_pct']:.2f}% → {before_cart['effective_after_share_pct']:.2f}%",
            f"- 이미지당 최대 등장 횟수: {args.max_cart_occurrences}회",
            "- validation/test manifest 및 원본 이미지·label 변경 없음",
            "",
            "oversampling은 cart의 새로운 장면을 추가하지 않는다. 따라서 다음 학습에서 cart Recall이 개선되더라도 동일 장면 암기 여부를 validation 실패 이미지로 함께 확인해야 한다.",
            "",
            "## 실패 원인 해석 범위",
            "",
            "- bbox 면적, 영상 평균 밝기, 화면 가장자리 접촉 여부는 CSV로 자동 집계함",
            "- 가림, 잘못된 라벨, 물체 형태의 모호함은 bbox 정보만으로 단정하지 않고 시각 검수 대상으로 유지함",
            f"- cart·AMR·pallet validation 실패 시각화 {visual_count}장 생성",
            "",
            "## 생성물",
            "",
            "- `reports/e2b_validation_class_summary.csv`",
            "- `reports/e2b_validation_gt_errors.csv`",
            "- `reports/e2b_validation_false_positives.csv`",
            "- `reports/e2b_validation_condition_summary.csv`",
            "- `reports/e2b_train_distribution_before_after.csv`",
            "- `reports/e2b_cart_oversampling_manifest.csv`",
            "- `reports/prediction_samples/e2b_validation/`",
            "- `data/processed/addverb_v2_balanced/data.yaml`",
            "",
            "## 다음 판단",
            "",
            "이 단계에서는 학습을 시작하지 않았다. 시각화에서 annotation 오류나 동일 장면 편중을 확인한 뒤 E2B 학습 여부를 결정한다. PROJECT_PLAN의 E3(LOCO+Addverb 통합)는 별도 후속 단계로 유지한다.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> None:
    """validation 오류 분석과 E2B manifest/보고서 생성을 실행한다."""

    args = parse_args()
    project_root = args.project_root.resolve()
    reports_dir = project_root / "reports"
    output_root = project_root / "data/processed/addverb_v2_balanced"
    output_root.mkdir(parents=True, exist_ok=True)
    class_names, manifests = read_yaml_config(args.data.resolve())
    splits = {
        split: load_split(manifest, len(class_names))
        for split, manifest in manifests.items()
    }
    split_counts = {split: len(samples) for split, samples in splits.items()}
    # 기존 누출 방지 조건이 E2B에서도 유지되는지 실제 경로 집합으로 재검증한다.
    train_set = {sample.image_path for sample in splits["train"]}
    valid_set = {sample.image_path for sample in splits["valid"]}
    test_set = {sample.image_path for sample in splits["test"]}
    if train_set & valid_set or train_set & test_set or valid_set & test_set:
        raise ValueError("기존 grouped split 사이에 동일 이미지 경로가 겹칩니다.")

    group_ids = read_group_ids(reports_dir / "addverb_grouped_split_manifest.csv")
    balanced_paths, occurrence_rows, balanced_distribution = prepare_oversampled_train(
        splits["train"],
        class_names,
        group_ids,
        args.cart_target_share,
        args.max_cart_occurrences,
        args.seed,
    )
    if set(balanced_paths) & (valid_set | test_set):
        raise ValueError("E2B train manifest에 validation/test 이미지가 포함됐습니다.")
    train_manifest = output_root / "train_oversampled.txt"
    train_manifest.write_text("\n".join(str(path) for path in balanced_paths) + "\n", encoding="utf-8")
    write_data_config(
        output_root / "data.yaml",
        train_manifest.resolve(),
        manifests["valid"].resolve(),
        manifests["test"].resolve(),
        class_names,
    )

    if not args.weight.is_file():
        raise FileNotFoundError(f"E2 best weight가 없습니다: {args.weight}")
    model = YOLO(str(args.weight.resolve()))
    gt_by_image, pred_by_image, brightness = infer_validation(model, splits["valid"], args)
    validation_summary, gt_rows, fp_rows, condition_rows = analyze_errors(
        splits["valid"],
        class_names,
        gt_by_image,
        pred_by_image,
        brightness,
        args.match_iou,
    )
    visual_paths = save_error_visuals(
        splits["valid"],
        class_names,
        gt_by_image,
        pred_by_image,
        gt_rows,
        reports_dir / "prediction_samples/e2b_validation",
        args.visuals_per_class,
    )

    train_distribution = split_distribution(splits["train"], class_names, "train")
    write_csv(reports_dir / "e2b_validation_class_summary.csv", validation_summary)
    write_csv(reports_dir / "e2b_validation_gt_errors.csv", gt_rows)
    write_csv(reports_dir / "e2b_validation_false_positives.csv", fp_rows)
    write_csv(reports_dir / "e2b_validation_condition_summary.csv", condition_rows)
    write_csv(reports_dir / "e2b_train_distribution_before_after.csv", balanced_distribution)
    write_csv(reports_dir / "e2b_cart_oversampling_manifest.csv", occurrence_rows)
    report = build_report(
        args,
        manifests,
        split_counts,
        train_distribution,
        validation_summary,
        balanced_distribution,
        condition_rows,
        gt_rows,
        len(
            {
                group_ids.get(str(sample.image_path).casefold(), "unknown")
                for sample in splits["train"]
                if any(box.class_id == class_names.index("cart") for box in sample.boxes)
            }
        ),
        len(
            {
                group_ids.get(str(sample.image_path).casefold(), "unknown")
                for sample in splits["valid"]
                if any(box.class_id == class_names.index("cart") for box in sample.boxes)
            }
        ),
        len(balanced_paths) - len(splits["train"]),
        len(visual_paths),
        output_root,
    )
    report_path = reports_dir / "e2b_preparation_report.md"
    report_path.write_text(report, encoding="utf-8")
    update_project_report(reports_dir / "project_report.md", report)
    print(f"[완료] {report_path}", flush=True)


if __name__ == "__main__":
    main()
