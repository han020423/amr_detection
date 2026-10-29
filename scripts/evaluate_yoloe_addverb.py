"""Addverb test split을 YOLOE text prompt 방식으로 학습 없이 평가한다.

YOLOE 공개 가중치는 instance segmentation 모델이지만 Addverb annotation은
bbox-only YOLO 형식이다. Ultralytics의 segmentation validator는 mask가 없는
데이터를 거부하므로, 이 파일은 YOLOE 결과 중 ``boxes``만 사용해 detection
metric을 계산한다. 원본 이미지와 label은 읽기만 하며 어떤 pseudo-label도
Ground Truth로 저장하지 않는다.

공정한 비교를 위해 fine-tuned YOLO11s도 같은 evaluator로 다시 계산한다.
- AP50/AP50-95: confidence 0.001 이상 예측을 confidence 순으로 누적하고
  101-point interpolation으로 계산한다.
- Precision/Recall/오류 샘플: confidence 0.25, IoU 0.5 고정 조건이다.
- YOLOE prompt 순서는 Addverb class_id 순서와 정확히 같게 유지한다.

이 결과는 zero-shot text prompt 성능 확인용이다. YOLOE를 학습하거나 Addverb
annotation을 segmentation label로 변환하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import cv2
import matplotlib.pyplot as plt
import numpy as np
import torch
import ultralytics
import yaml
from ultralytics import YOLO, YOLOE

from run_e0_baseline import (
    GroundTruthBox,
    SampleImage,
    box_iou,
    load_test_samples,
    normalized_to_xyxy,
    read_dataset_config,
)


@dataclass(frozen=True)
class PixelGroundTruth:
    """평가에 사용하는 이미지별 픽셀 단위 정답 bbox."""

    image_index: int
    class_id: int
    box: tuple[float, float, float, float]


@dataclass(frozen=True)
class Prediction:
    """모델이 출력한 class, confidence, 픽셀 bbox."""

    image_index: int
    class_id: int
    confidence: float
    box: tuple[float, float, float, float]


def parse_args() -> argparse.Namespace:
    """모델·데이터·metric 조건을 CLI에서 구성한다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="YOLOE Addverb test split bbox 평가")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument(
        "--data",
        type=Path,
        default=project_root / "data/processed/addverb_v2_grouped/data.yaml",
    )
    parser.add_argument(
        "--prompt-config",
        type=Path,
        default=project_root / "data/processed/addverb_v2_grouped/yoloe_prompts.yaml",
    )
    parser.add_argument(
        "--yoloe-weight",
        type=Path,
        default=project_root / "weights/pretrained/yoloe-11s-seg.pt",
    )
    parser.add_argument(
        "--reference-weight",
        type=Path,
        default=project_root / "runs/e2_addverb/yolo11s_e2_addverb/weights/best.pt",
    )
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--device", default="0")
    parser.add_argument("--ap-confidence", type=float, default=0.001)
    parser.add_argument("--report-confidence", type=float, default=0.25)
    parser.add_argument("--nms-iou", type=float, default=0.7)
    parser.add_argument("--match-iou", type=float, default=0.5)
    parser.add_argument("--visual-count", type=int, default=20)
    return parser.parse_args()


def read_prompts(config_path: Path, expected_count: int) -> list[str]:
    """별도 prompt config에서 실제 평가에 사용할 영문 설명을 읽는다.

    ``AMR`` 같은 약어는 text encoder가 일반 명사처럼 이해하지 못할 수 있어
    ``autonomous mobile robot``으로 확장한다. 단, 순서와 class_id는 Addverb
    원본과 동일하며 의미가 다른 클래스로 매핑하지 않는다.
    """

    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    names = config.get("names")
    if isinstance(names, dict):
        prompts = [str(names[index]) for index in sorted(names)]
    elif isinstance(names, list):
        prompts = [str(name) for name in names]
    else:
        raise ValueError(f"prompt config의 names 형식 오류: {config_path}")
    if len(prompts) != expected_count:
        raise ValueError(f"prompt {len(prompts)}개와 Addverb class {expected_count}개가 다릅니다.")
    return prompts


def chunks(items: list[SampleImage], size: int) -> Iterable[list[SampleImage]]:
    """GPU batch 추론을 위해 test 목록을 순서를 보존한 채 나눈다."""

    if size <= 0:
        raise ValueError("batch는 1 이상이어야 합니다.")
    for start in range(0, len(items), size):
        yield items[start : start + size]


def load_yoloe(weight: Path, prompts: list[str]) -> YOLOE:
    """YOLOE를 열고 MobileCLIP text embedding을 한 번만 설정한다.

    MobileCLIP asset은 weight 폴더에 저장되어 있다. 작업 폴더를 잠시 이동해
    프로젝트 루트에 같은 572MB 파일이 중복 다운로드되지 않게 한다.
    """

    # 지정 가중치가 없으면 Ultralytics의 공식 asset downloader가 이 경로에
    # 내려받게 한다. 원본 데이터 폴더가 아니라 weights/pretrained만 사용한다.
    weight.parent.mkdir(parents=True, exist_ok=True)
    previous_directory = Path.cwd()
    try:
        os.chdir(weight.parent)
        model = YOLOE(str(weight))
        model.set_classes(prompts)
    finally:
        os.chdir(previous_directory)
    return model


def yoloe_model_name(weight: Path) -> str:
    """가중치 파일명에서 보고서에 사용할 YOLOE 모델명을 얻는다.

    ``yoloe-26s-seg.pt``와 ``yoloe-11s-seg.pt``가 같은 평가 코드를 사용해야
    하므로 모델명을 코드에 고정하지 않는다. ``-seg``는 task 표시이므로 비교표
    모델명에서는 제외한다.
    """

    name = weight.stem.lower()
    if name.endswith("-seg"):
        name = name[: -len("-seg")]
    if not name.startswith("yoloe-"):
        raise ValueError(f"YOLOE 공식 가중치 이름을 확인해 주세요: {weight.name}")
    return name


def artifact_names(model_name: str) -> tuple[str, str]:
    """모델별 결과 경로와 project_report marker 이름을 반환한다.

    먼저 생성한 11S 산출물 경로는 호환성을 위해 그대로 유지하고, 이후 모델은
    이름을 포함해 기존 결과를 덮어쓰지 않는다.
    """

    if model_name == "yoloe-11s":
        return "yoloe_addverb", "YOLOE_ADDVERB_TEST"
    compact_name = model_name.replace("-", "")
    return f"{compact_name}_addverb", f"{compact_name.upper()}_ADDVERB_TEST"


def run_inference(
    model: YOLO | YOLOE,
    samples: list[SampleImage],
    args: argparse.Namespace,
    model_name: str,
) -> tuple[list[PixelGroundTruth], list[Prediction], dict[str, float], dict[int, tuple[int, int]]]:
    """전체 test split에 batch 추론하고 bbox와 속도를 메모리에 모은다.

    GT 좌표 변환에는 모델 결과의 원본 이미지 크기를 사용한다. 두 모델이 같은
    test manifest 순서를 사용하므로 image_index로 prediction과 GT를 연결한다.
    """

    # 첫 batch의 kernel 준비 시간이 latency 평균을 왜곡하지 않도록 한 장을
    # warm-up한다. 이 결과는 metric이나 prediction 수에 포함하지 않는다.
    for _ in range(3):
        model.predict(
            str(samples[0].image_path),
            imgsz=args.image_size,
            conf=args.ap_confidence,
            iou=args.nms_iou,
            device=args.device,
            verbose=False,
            save=False,
            agnostic_nms=True if isinstance(model, YOLOE) else False,
        )

    ground_truths: list[PixelGroundTruth] = []
    predictions: list[Prediction] = []
    speed_totals = {"preprocess": 0.0, "inference": 0.0, "postprocess": 0.0}
    image_shapes: dict[int, tuple[int, int]] = {}
    processed = 0
    for batch_samples in chunks(samples, args.batch):
        results = model.predict(
            [str(sample.image_path) for sample in batch_samples],
            imgsz=args.image_size,
            conf=args.ap_confidence,
            iou=args.nms_iou,
            device=args.device,
            batch=args.batch,
            verbose=False,
            save=False,
            max_det=300,
            agnostic_nms=True if isinstance(model, YOLOE) else False,
        )
        if len(results) != len(batch_samples):
            raise RuntimeError("추론 결과 수와 입력 이미지 수가 다릅니다.")
        for local_index, (sample, result) in enumerate(zip(batch_samples, results)):
            image_index = processed + local_index
            height, width = result.orig_shape
            image_shapes[image_index] = (height, width)
            for box in sample.boxes:
                xyxy = normalized_to_xyxy(box, width, height)
                ground_truths.append(PixelGroundTruth(image_index, box.class_id, tuple(xyxy)))
            if result.boxes is not None:
                for coordinates, confidence, class_id in zip(
                    result.boxes.xyxy.detach().cpu().tolist(),
                    result.boxes.conf.detach().cpu().tolist(),
                    result.boxes.cls.detach().cpu().tolist(),
                ):
                    integer_class_id = int(class_id)
                    if 0 <= integer_class_id < 7:
                        predictions.append(
                            Prediction(
                                image_index,
                                integer_class_id,
                                float(confidence),
                                tuple(float(value) for value in coordinates),
                            )
                        )
            for key in speed_totals:
                speed_totals[key] += float(result.speed.get(key, 0.0))
        processed += len(batch_samples)
        if processed % 320 == 0 or processed == len(samples):
            print(f"[{model_name}] {processed}/{len(samples)}장 완료", flush=True)

    average_speed = {key: value / len(samples) for key, value in speed_totals.items()}
    return ground_truths, predictions, average_speed, image_shapes


def match_one_class(
    gt_boxes: list[tuple[float, float, float, float]],
    predictions: list[Prediction],
    iou_threshold: float,
) -> tuple[list[int], list[int]]:
    """한 이미지·한 클래스의 예측을 confidence 순서로 정답과 일대일 매칭한다."""

    matched_gt: set[int] = set()
    true_positive: list[int] = []
    false_positive: list[int] = []
    for prediction in sorted(predictions, key=lambda item: item.confidence, reverse=True):
        best_index = -1
        best_overlap = 0.0
        for gt_index, gt_box in enumerate(gt_boxes):
            if gt_index in matched_gt:
                continue
            overlap = box_iou(list(prediction.box), list(gt_box))
            if overlap > best_overlap:
                best_overlap = overlap
                best_index = gt_index
        if best_index >= 0 and best_overlap >= iou_threshold:
            matched_gt.add(best_index)
            true_positive.append(1)
            false_positive.append(0)
        else:
            true_positive.append(0)
            false_positive.append(1)
    return true_positive, false_positive


def interpolated_ap(recalls: np.ndarray, precisions: np.ndarray) -> float:
    """COCO/Ultralytics 계열과 같은 101-point 보간 AP를 계산한다."""

    if recalls.size == 0:
        return 0.0
    padded_recall = np.concatenate(([0.0], recalls, [1.0]))
    padded_precision = np.concatenate(([1.0], precisions, [0.0]))
    padded_precision = np.flip(np.maximum.accumulate(np.flip(padded_precision)))
    sample_points = np.linspace(0.0, 1.0, 101)
    return float(np.trapezoid(np.interp(sample_points, padded_recall, padded_precision), sample_points))


def evaluate_class(
    class_id: int,
    ground_truths: list[PixelGroundTruth],
    predictions: list[Prediction],
    report_confidence: float,
    match_iou: float,
) -> dict[str, float | int]:
    """한 클래스의 고정-threshold P/R과 AP50:95를 계산한다."""

    gt_by_image: dict[int, list[tuple[float, float, float, float]]] = defaultdict(list)
    for ground_truth in ground_truths:
        if ground_truth.class_id == class_id:
            gt_by_image[ground_truth.image_index].append(ground_truth.box)
    class_predictions = [item for item in predictions if item.class_id == class_id]
    prediction_by_image: dict[int, list[Prediction]] = defaultdict(list)
    for prediction in class_predictions:
        prediction_by_image[prediction.image_index].append(prediction)
    gt_count = sum(len(items) for items in gt_by_image.values())

    ap_values: list[float] = []
    for iou_threshold in np.arange(0.5, 0.96, 0.05):
        ranked_predictions = sorted(class_predictions, key=lambda item: item.confidence, reverse=True)
        matched_by_image: dict[int, set[int]] = defaultdict(set)
        true_positive: list[int] = []
        false_positive: list[int] = []
        for prediction in ranked_predictions:
            best_index = -1
            best_overlap = 0.0
            for gt_index, gt_box in enumerate(gt_by_image[prediction.image_index]):
                if gt_index in matched_by_image[prediction.image_index]:
                    continue
                overlap = box_iou(list(prediction.box), list(gt_box))
                if overlap > best_overlap:
                    best_overlap = overlap
                    best_index = gt_index
            if best_index >= 0 and best_overlap >= float(iou_threshold):
                matched_by_image[prediction.image_index].add(best_index)
                true_positive.append(1)
                false_positive.append(0)
            else:
                true_positive.append(0)
                false_positive.append(1)
        cumulative_tp = np.cumsum(np.asarray(true_positive, dtype=float))
        cumulative_fp = np.cumsum(np.asarray(false_positive, dtype=float))
        recalls = cumulative_tp / max(gt_count, 1)
        precisions = cumulative_tp / np.maximum(cumulative_tp + cumulative_fp, 1e-12)
        ap_values.append(interpolated_ap(recalls, precisions))

    fixed_tp = fixed_fp = 0
    for image_index in set(gt_by_image) | set(prediction_by_image):
        filtered = [
            item for item in prediction_by_image[image_index] if item.confidence >= report_confidence
        ]
        tp_flags, fp_flags = match_one_class(gt_by_image[image_index], filtered, match_iou)
        fixed_tp += sum(tp_flags)
        fixed_fp += sum(fp_flags)
    fixed_fn = gt_count - fixed_tp
    precision = fixed_tp / (fixed_tp + fixed_fp) if fixed_tp + fixed_fp else 0.0
    recall = fixed_tp / gt_count if gt_count else 0.0
    return {
        "gt_count": gt_count,
        "prediction_count_conf025": sum(
            1 for item in class_predictions if item.confidence >= report_confidence
        ),
        "tp": fixed_tp,
        "fp": fixed_fp,
        "fn": fixed_fn,
        "precision": precision,
        "recall": recall,
        "ap50": ap_values[0],
        "map50_95": float(np.mean(ap_values)),
    }


def evaluate_model(
    model_name: str,
    class_names: list[str],
    ground_truths: list[PixelGroundTruth],
    predictions: list[Prediction],
    speed: dict[str, float],
    args: argparse.Namespace,
    parameter_count: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """7개 클래스별 지표와 macro 평균을 보고서 행으로 만든다."""

    rows: list[dict[str, Any]] = []
    for class_id, class_name in enumerate(class_names):
        metrics = evaluate_class(
            class_id,
            ground_truths,
            predictions,
            args.report_confidence,
            args.match_iou,
        )
        rows.append(
            {
                "model": model_name,
                "class_id": class_id,
                "class_name": class_name,
                **{key: round(value, 6) if isinstance(value, float) else value for key, value in metrics.items()},
            }
        )
    is_yoloe = model_name.startswith("yoloe-")
    experiment = (
        "E0-YOLOE" if model_name == "yoloe-11s" else f"E0-{model_name.upper()}"
    ) if is_yoloe else "E2-reference-fixed"
    summary = {
        "experiment": experiment,
        "model": model_name,
        "training_performed": not is_yoloe,
        "dataset": "addverb_v2_grouped/test",
        "test_images": 1992,
        "image_size": args.image_size,
        "batch": args.batch,
        "evaluation_method": f"custom bbox AP101; P/R conf={args.report_confidence}, IoU={args.match_iou}",
        "parameter_count": parameter_count,
        "test_precision": round(float(np.mean([row["precision"] for row in rows])), 6),
        "test_recall": round(float(np.mean([row["recall"] for row in rows])), 6),
        "test_map50": round(float(np.mean([row["ap50"] for row in rows])), 6),
        "test_map50_95": round(float(np.mean([row["map50_95"] for row in rows])), 6),
        "avg_preprocess_ms": round(speed["preprocess"], 4),
        "avg_inference_ms": round(speed["inference"], 4),
        "avg_postprocess_ms": round(speed["postprocess"], 4),
        "prediction_count_conf025": sum(int(row["prediction_count_conf025"]) for row in rows),
    }
    return summary, rows


def build_confusion_matrix(
    ground_truths: list[PixelGroundTruth],
    predictions: list[Prediction],
    image_count: int,
    class_names: list[str],
    confidence: float,
    iou_threshold: float,
) -> np.ndarray:
    """고정 threshold에서 오분류와 background 누락을 포함한 행렬을 만든다."""

    class_count = len(class_names)
    background = class_count
    matrix = np.zeros((class_count + 1, class_count + 1), dtype=int)
    gt_by_image: dict[int, list[PixelGroundTruth]] = defaultdict(list)
    pred_by_image: dict[int, list[Prediction]] = defaultdict(list)
    for item in ground_truths:
        gt_by_image[item.image_index].append(item)
    for item in predictions:
        if item.confidence >= confidence:
            pred_by_image[item.image_index].append(item)

    for image_index in range(image_count):
        image_gt = gt_by_image[image_index]
        image_predictions = pred_by_image[image_index]
        pairs: list[tuple[float, int, int]] = []
        for gt_index, gt in enumerate(image_gt):
            for pred_index, prediction in enumerate(image_predictions):
                overlap = box_iou(list(gt.box), list(prediction.box))
                if overlap >= iou_threshold:
                    pairs.append((overlap, gt_index, pred_index))
        matched_gt: set[int] = set()
        matched_pred: set[int] = set()
        for _, gt_index, pred_index in sorted(pairs, reverse=True):
            if gt_index in matched_gt or pred_index in matched_pred:
                continue
            matched_gt.add(gt_index)
            matched_pred.add(pred_index)
            matrix[image_predictions[pred_index].class_id, image_gt[gt_index].class_id] += 1
        for gt_index, gt in enumerate(image_gt):
            if gt_index not in matched_gt:
                matrix[background, gt.class_id] += 1
        for pred_index, prediction in enumerate(image_predictions):
            if pred_index not in matched_pred:
                matrix[prediction.class_id, background] += 1
    return matrix


def save_confusion_matrix(
    matrix: np.ndarray,
    class_names: list[str],
    output_path: Path,
    model_name: str,
) -> None:
    """true class 열 기준으로 정규화한 confusion matrix PNG를 저장한다."""

    labels = [*class_names, "background"]
    column_sums = matrix.sum(axis=0, keepdims=True)
    normalized = np.divide(matrix, column_sums, out=np.zeros_like(matrix, dtype=float), where=column_sums != 0)
    figure, axis = plt.subplots(figsize=(12, 10))
    image = axis.imshow(normalized, cmap="Blues", vmin=0.0, vmax=1.0)
    axis.set_xticks(range(len(labels)), labels=labels, rotation=45, ha="right")
    axis.set_yticks(range(len(labels)), labels=labels)
    axis.set_xlabel("True")
    axis.set_ylabel("Predicted")
    axis.set_title(f"{model_name.upper()} Addverb Test Confusion Matrix (normalized)")
    for row in range(normalized.shape[0]):
        for column in range(normalized.shape[1]):
            value = normalized[row, column]
            if value >= 0.01:
                axis.text(column, row, f"{value:.2f}", ha="center", va="center", color="white" if value > 0.5 else "black")
    figure.colorbar(image, ax=axis)
    figure.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output_path, dpi=180)
    plt.close(figure)


def image_error_rows(
    samples: list[SampleImage],
    class_names: list[str],
    ground_truths: list[PixelGroundTruth],
    predictions: list[Prediction],
    confidence: float,
    iou_threshold: float,
) -> list[dict[str, Any]]:
    """이미지·클래스별 TP/FP/FN을 계산해 실패 샘플 선정 근거를 남긴다."""

    gt_by_key: dict[tuple[int, int], list[tuple[float, float, float, float]]] = defaultdict(list)
    pred_by_key: dict[tuple[int, int], list[Prediction]] = defaultdict(list)
    for item in ground_truths:
        gt_by_key[(item.image_index, item.class_id)].append(item.box)
    for item in predictions:
        if item.confidence >= confidence:
            pred_by_key[(item.image_index, item.class_id)].append(item)
    rows: list[dict[str, Any]] = []
    for image_index, sample in enumerate(samples):
        for class_id, class_name in enumerate(class_names):
            gt_boxes = gt_by_key[(image_index, class_id)]
            pred_boxes = pred_by_key[(image_index, class_id)]
            tp_flags, fp_flags = match_one_class(gt_boxes, pred_boxes, iou_threshold)
            tp = sum(tp_flags)
            fp = sum(fp_flags)
            fn = len(gt_boxes) - tp
            if gt_boxes or pred_boxes:
                rows.append(
                    {
                        "image_index": image_index,
                        "image_path": str(sample.image_path),
                        "class_id": class_id,
                        "class_name": class_name,
                        "gt": len(gt_boxes),
                        "pred": len(pred_boxes),
                        "tp": tp,
                        "fp": fp,
                        "fn": fn,
                    }
                )
    return rows


def save_error_visuals(
    samples: list[SampleImage],
    class_names: list[str],
    ground_truths: list[PixelGroundTruth],
    predictions: list[Prediction],
    error_rows: list[dict[str, Any]],
    output_dir: Path,
    confidence: float,
    visual_count: int,
) -> list[Path]:
    """FN을 우선한 실제 실패 이미지에 GT(초록)와 YOLOE 예측(빨강)을 그린다."""

    score_by_image: dict[int, int] = defaultdict(int)
    for row in error_rows:
        score_by_image[int(row["image_index"])] += int(row["fn"]) * 3 + int(row["fp"])
    selected = [index for index, score in sorted(score_by_image.items(), key=lambda item: (-item[1], item[0])) if score > 0]
    selected = selected[:visual_count]
    gt_by_image: dict[int, list[PixelGroundTruth]] = defaultdict(list)
    pred_by_image: dict[int, list[Prediction]] = defaultdict(list)
    for item in ground_truths:
        gt_by_image[item.image_index].append(item)
    for item in predictions:
        if item.confidence >= confidence:
            pred_by_image[item.image_index].append(item)

    output_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for rank, image_index in enumerate(selected):
        image = cv2.imread(str(samples[image_index].image_path))
        if image is None:
            raise OSError(f"오류 시각화 이미지를 읽지 못했습니다: {samples[image_index].image_path}")
        for gt in gt_by_image[image_index]:
            x1, y1, x2, y2 = (int(round(value)) for value in gt.box)
            cv2.rectangle(image, (x1, y1), (x2, y2), (40, 200, 40), 2)
            cv2.putText(image, f"GT {class_names[gt.class_id]}", (x1, max(18, y1 - 5)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (40, 200, 40), 2)
        for prediction in pred_by_image[image_index]:
            x1, y1, x2, y2 = (int(round(value)) for value in prediction.box)
            cv2.rectangle(image, (x1, y1), (x2, y2), (30, 30, 230), 2)
            cv2.putText(
                image,
                f"PRED {class_names[prediction.class_id]} {prediction.confidence:.2f}",
                (x1, min(image.shape[0] - 8, y1 + 20)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (30, 30, 230),
                2,
            )
        output_path = output_dir / f"{rank:02d}_{samples[image_index].image_path.name}"
        if not cv2.imwrite(str(output_path), image):
            raise OSError(f"오류 시각화를 저장하지 못했습니다: {output_path}")
        paths.append(output_path)
    return paths


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """dict 행을 UTF-8 BOM CSV로 저장한다."""

    if not rows:
        raise ValueError(f"CSV에 기록할 행이 없습니다: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def merge_experiment_result(path: Path, summary: dict[str, Any]) -> None:
    """기존 E0/E2 결과를 보존하고 YOLOE 행만 최신 값으로 교체한다."""

    rows: list[dict[str, Any]] = []
    fields: list[str] = []
    if path.is_file():
        with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            fields = list(reader.fieldnames or [])
            rows = [row for row in reader if row.get("experiment") != summary["experiment"]]
    for key in summary:
        if key not in fields:
            fields.append(key)
    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows([*rows, summary])


def build_report(
    args: argparse.Namespace,
    class_names: list[str],
    prompts: list[str],
    summaries: list[dict[str, Any]],
    metric_rows: list[dict[str, Any]],
    visual_paths: list[Path],
    yoloe_name: str,
    artifact_stem: str,
    previous_yoloe: dict[str, Any] | None,
) -> str:
    """YOLOE와 동일 evaluator의 fine-tuned reference 결과를 문서화한다."""

    by_model = {str(item["model"]): item for item in summaries}
    yoloe = by_model[yoloe_name]
    reference = by_model["yolo11s-finetuned"]
    lines = [
        f"# {yoloe_name.upper()} Addverb test 결과",
        "",
        f"> 실행 시각: {datetime.now().astimezone().isoformat(timespec='seconds')}  ",
        "> 상태: text-prompt zero-shot inference 완료, YOLOE 학습 미실행",
        "",
        "## 조건",
        "",
        f"- test: `addverb_v2_grouped/test.txt` 전체 {yoloe['test_images']:,}장",
        f"- YOLOE weight: `{args.yoloe_weight.resolve()}`",
        f"- 입력 크기 / batch: {args.image_size} / {args.batch}",
        f"- AP용 confidence / NMS IoU: {args.ap_confidence} / {args.nms_iou}",
        f"- 고정 Precision·Recall: confidence {args.report_confidence}, IoU {args.match_iou}",
        "- metric: bbox-only 101-point interpolation; segmentation mask 미평가",
        f"- 환경: Python {platform.python_version()}, PyTorch {torch.__version__}, CUDA {torch.version.cuda}, Ultralytics {ultralytics.__version__}",
        "",
        "YOLOE 공식 checkpoint는 segmentation 모델이지만 Addverb는 bbox annotation만 제공한다. "
        "따라서 mask를 요구하는 공식 segmentation validator 대신 동일 class_id의 box를 직접 매칭했다. "
        "비교용 fine-tuned YOLO11s도 같은 코드로 재평가했다.",
        "",
        "## Text prompt",
        "",
        "| Addverb 클래스 | YOLOE prompt |",
        "| --- | --- |",
    ]
    for class_name, prompt in zip(class_names, prompts):
        lines.append(f"| {class_name} | {prompt} |")
    lines.extend(
        [
            "",
            "## 동일 evaluator 비교",
            "",
            "| 모델 | 학습 | Precision@0.25 | Recall@0.25 | mAP50 | mAP50-95 | 추론 ms/장 |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for summary in summaries:
        lines.append(
            f"| {summary['model']} | {'O' if summary['training_performed'] else 'X'} | "
            f"{summary['test_precision']:.4f} | {summary['test_recall']:.4f} | "
            f"{summary['test_map50']:.4f} | {summary['test_map50_95']:.4f} | "
            f"{summary['avg_inference_ms']:.2f} |"
        )

    if previous_yoloe is not None:
        recall_change = (float(yoloe["test_recall"]) - float(previous_yoloe["test_recall"])) * 100
        map_change = (float(yoloe["test_map50_95"]) - float(previous_yoloe["test_map50_95"])) * 100
        lines.extend(
            [
                "",
                "## YOLOE 세대 비교",
                "",
                "| 모델 | Precision@0.25 | Recall@0.25 | mAP50 | mAP50-95 | 추론 ms/장 |",
                "| --- | ---: | ---: | ---: | ---: | ---: |",
                f"| {previous_yoloe['model']} | {previous_yoloe['test_precision']:.4f} | "
                f"{previous_yoloe['test_recall']:.4f} | {previous_yoloe['test_map50']:.4f} | "
                f"{previous_yoloe['test_map50_95']:.4f} | {previous_yoloe['avg_inference_ms']:.2f} |",
                f"| {yoloe['model']} | {yoloe['test_precision']:.4f} | {yoloe['test_recall']:.4f} | "
                f"{yoloe['test_map50']:.4f} | {yoloe['test_map50_95']:.4f} | "
                f"{yoloe['avg_inference_ms']:.2f} |",
                "",
                f"26S는 11S보다 macro Recall이 {recall_change:+.2f}%p, "
                f"mAP50-95가 {map_change:+.2f}%p 변했다.",
            ]
        )

    lines.extend(["", "## 클래스별 YOLOE 결과", "", "| 클래스 | GT bbox | 예측@0.25 | Precision | Recall | AP50 | AP50-95 |", "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"])
    for row in metric_rows:
        if row["model"] == yoloe_name:
            lines.append(
                f"| {row['class_name']} | {row['gt_count']} | {row['prediction_count_conf025']} | "
                f"{row['precision']:.4f} | {row['recall']:.4f} | {row['ap50']:.4f} | {row['map50_95']:.4f} |"
            )

    recall_gap = (float(reference["test_recall"]) - float(yoloe["test_recall"])) * 100
    map_gap = (float(reference["test_map50_95"]) - float(yoloe["test_map50_95"])) * 100
    lines.extend(
        [
            "",
            "## 해석",
            "",
            f"동일 평가기에서 fine-tuned YOLO11s는 zero-shot YOLOE보다 macro Recall이 {recall_gap:.2f}%p, "
            f"mAP50-95가 {map_gap:.2f}%p 높았다.",
            "",
            "- YOLOE는 사용자 입력 단어를 바꿔 즉시 새 대상을 시험할 수 있다는 장점이 있지만, 현장 용어와 촬영 시점·거리·가림에 대한 보장은 없다.",
            "- AMR·pallet jack처럼 일반 공개 데이터에서 표현이 일정하지 않은 물류 객체는 텍스트 prompt만으로 안정적인 안전 탐지를 기대하기 어렵다.",
            "- YOLOE 결과를 pseudo-label Ground Truth로 사용하지 않았다. 향후에는 사용자 등록 후보를 찾거나 라벨링 보조용으로 활용하는 편이 적합하다.",
            "- AMR 주행 안전 모델은 현재처럼 검수된 현장 클래스 fine-tuning 결과를 기본으로 유지해야 한다.",
            "",
            "## 생성물",
            "",
            f"- `reports/{artifact_stem}_class_results.csv`: 클래스별 지표",
            f"- `reports/{artifact_stem}_error_images.csv`: 이미지·클래스별 TP/FP/FN",
            f"- `reports/confusion_matrix/{yoloe_name.replace('-', '')}_addverb_normalized.png`: 고정 threshold confusion matrix",
            f"- `reports/prediction_samples/{artifact_stem}/`: 오류 시각화 {len(visual_paths)}장 (GT 초록, 예측 빨강)",
            *( ["- `reports/yoloe_model_comparison.csv`: YOLOE-11S/26S 동일 조건 비교"] if previous_yoloe is not None else [] ),
        ]
    )
    return "\n".join(lines) + "\n"


def update_project_report(path: Path, report: str, marker_name: str) -> None:
    """누적 project_report에서 YOLOE 자동 생성 구간만 교체한다."""

    existing = path.read_text(encoding="utf-8") if path.is_file() else "# 프로젝트 보고서\n"
    marker_start = f"<!-- {marker_name}_START -->"
    marker_end = f"<!-- {marker_name}_END -->"
    embedded = report.replace("# YOLOE", "## YOLOE", 1)
    marked = f"{marker_start}\n{embedded.rstrip()}\n{marker_end}"
    if marker_start in existing and marker_end in existing:
        prefix, remainder = existing.split(marker_start, 1)
        _, suffix = remainder.split(marker_end, 1)
        updated = prefix.rstrip() + "\n\n" + marked + suffix
    else:
        updated = existing.rstrip() + "\n\n" + marked + "\n"
    path.write_text(updated, encoding="utf-8")


def main() -> None:
    """YOLOE와 reference를 전체 test에서 평가하고 보고서·시각화를 생성한다."""

    args = parse_args()
    project_root = args.project_root.resolve()
    reports_dir = project_root / "reports"
    yoloe_name = yoloe_model_name(args.yoloe_weight)
    artifact_stem, report_marker = artifact_names(yoloe_name)
    class_names, test_manifest = read_dataset_config(args.data.resolve())
    samples = load_test_samples(test_manifest, len(class_names))
    prompts = read_prompts(args.prompt_config.resolve(), len(class_names))
    if len(samples) != 1992:
        raise ValueError(f"예상한 Addverb test 1,992장과 다릅니다: {len(samples)}")

    models: list[tuple[str, YOLO | YOLOE]] = []
    yoloe_model = load_yoloe(args.yoloe_weight.resolve(), prompts)
    models.append((yoloe_name, yoloe_model))
    if not args.reference_weight.is_file():
        raise FileNotFoundError(f"fine-tuned reference weight가 없습니다: {args.reference_weight}")
    models.append(("yolo11s-finetuned", YOLO(str(args.reference_weight.resolve()))))

    summaries: list[dict[str, Any]] = []
    all_metric_rows: list[dict[str, Any]] = []
    yoloe_results: tuple[list[PixelGroundTruth], list[Prediction], dict[int, tuple[int, int]]] | None = None
    for candidate_name, model in models:
        print(f"[{candidate_name}] Addverb test {len(samples)}장 평가 시작", flush=True)
        ground_truths, predictions, speed, image_shapes = run_inference(
            model, samples, args, candidate_name
        )
        parameter_count = sum(parameter.numel() for parameter in model.model.parameters())
        summary, metric_rows = evaluate_model(
            candidate_name,
            class_names,
            ground_truths,
            predictions,
            speed,
            args,
            parameter_count,
        )
        summaries.append(summary)
        all_metric_rows.extend(metric_rows)
        if candidate_name.startswith("yoloe-"):
            yoloe_results = (ground_truths, predictions, image_shapes)
        print(
            f"[{candidate_name}] 완료: Recall={summary['test_recall']}, mAP50-95={summary['test_map50_95']}",
            flush=True,
        )

    if yoloe_results is None:
        raise RuntimeError("YOLOE 결과가 없습니다.")
    yoloe_ground_truths, yoloe_predictions, _ = yoloe_results
    error_rows = image_error_rows(
        samples,
        class_names,
        yoloe_ground_truths,
        yoloe_predictions,
        args.report_confidence,
        args.match_iou,
    )
    visual_paths = save_error_visuals(
        samples,
        class_names,
        yoloe_ground_truths,
        yoloe_predictions,
        error_rows,
        reports_dir / f"prediction_samples/{artifact_stem}",
        args.report_confidence,
        args.visual_count,
    )
    matrix = build_confusion_matrix(
        yoloe_ground_truths,
        yoloe_predictions,
        len(samples),
        class_names,
        args.report_confidence,
        args.match_iou,
    )
    save_confusion_matrix(
        matrix,
        class_names,
        reports_dir / f"confusion_matrix/{yoloe_name.replace('-', '')}_addverb_normalized.png",
        yoloe_name,
    )
    write_csv(reports_dir / f"{artifact_stem}_class_results.csv", all_metric_rows)
    write_csv(reports_dir / f"{artifact_stem}_error_images.csv", error_rows)
    (reports_dir / f"{artifact_stem}_summary.json").write_text(
        json.dumps({"summaries": summaries, "prompts": prompts}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    merge_experiment_result(reports_dir / "experiment_results.csv", summaries[0])
    previous_yoloe: dict[str, Any] | None = None
    previous_summary_path = reports_dir / "yoloe_addverb_summary.json"
    if yoloe_name != "yoloe-11s" and previous_summary_path.is_file():
        previous_payload = json.loads(previous_summary_path.read_text(encoding="utf-8"))
        previous_yoloe = next(
            (
                item
                for item in previous_payload.get("summaries", [])
                if str(item.get("model", "")).startswith("yoloe-")
            ),
            None,
        )
        if previous_yoloe is not None:
            write_csv(
                reports_dir / "yoloe_model_comparison.csv",
                [previous_yoloe, summaries[0]],
            )
    report = build_report(
        args,
        class_names,
        prompts,
        summaries,
        all_metric_rows,
        visual_paths,
        yoloe_name,
        artifact_stem,
        previous_yoloe,
    )
    report_path = reports_dir / f"{artifact_stem}_report.md"
    report_path.write_text(report, encoding="utf-8")
    update_project_report(reports_dir / "project_report.md", report, report_marker)
    print(f"[완료] {report_path}", flush=True)


if __name__ == "__main__":
    main()
