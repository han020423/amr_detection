"""Addverb Validation에서 실사 단독/실사+합성 모델의 person 오류를 비교한다.

두 모델의 *같은* 이미지·정답 박스를 기준으로 IoU 0.5 일대일 매칭을 한다.
0.25 임계값의 미탐을 낮은 점수의 동일 클래스 박스, 위치 오류, 다른 클래스
혼동, 후보 자체가 없는 경우로 나눈다. Addverb에는 같은 원본의 색상·밝기
변형이 있으므로 박스 수와 함께 원본 촬영 키 수도 기록한다.

이 스크립트의 TP/FP는 고정 confidence의 진단값이다. Ultralytics 공식 mAP는
다양한 confidence에서 계산되므로 서로 같은 지표로 해석하면 안 된다.
원본 이미지·라벨과 기존 모델 가중치는 읽기만 한다.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image

from audit_paired_addverb_predictions import (
    ALL_CLASSES,
    iou,
    match,
    predict_all,
    scene_key,
    truth,
)
from compare_coco_synthetic_real_v3 import score


ROOT = Path(__file__).resolve().parents[1]
SPLITS = {
    "validation": {
        "images": ROOT / "data/processed/final_five_no_pallet/addverb_validation/valid.txt",
        "data": ROOT / "data/processed/final_five_no_pallet/addverb_validation/data.yaml",
        "yolo_split": "val", "expected": 2069,
    },
    "test": {
        "images": ROOT / "data/processed/final_five_no_pallet/addverb/test.txt",
        "data": ROOT / "data/processed/final_five_no_pallet/addverb/data.yaml",
        "yolo_split": "test", "expected": 1992,
    },
}
WEIGHTS = {
    "direct": ROOT / "runs/coco_synthetic_real_v3/direct_real30/weights/epoch24.pt",
    "mixed": ROOT / "runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/weights/epoch22.pt",
}
THRESHOLDS = (0.001, 0.01, 0.05, 0.10, 0.25, 0.50)
PERSON = 4


def area_group(fraction: float) -> str:
    """해상도에 의존하지 않도록 정답 박스 면적 비율로 작은 사람을 구분한다."""
    if fraction < 0.01:
        return "small_<1%"
    if fraction < 0.05:
        return "medium_1-5%"
    return "large_>=5%"


def lower_confidence_reason(
    target: tuple[float, ...],
    detections: dict[int, list[tuple[float, tuple[float, ...]]]],
) -> tuple[str, float, float, str]:
    """0.25 미탐의 후보가 실제로 있었는지 위치와 클래스로 분해한다.

    예를 들어 같은 위치의 person 박스가 0.08이면 '낮은 신뢰도'이며,
    person이 아니라 cart 등으로 높은 점수가 나오면 '클래스 혼동'이다.
    이는 오류의 단서일 뿐 라벨 오류/도메인 차이의 확정적 원인은 아니다.
    """
    same = [(iou(box, target), confidence) for confidence, box in detections[PERSON]]
    best_same = max(same, default=(0.0, 0.0), key=lambda value: (value[0], value[1]))
    others = [
        (iou(box, target), confidence, ALL_CLASSES[class_id])
        for class_id, values in detections.items() if class_id != PERSON
        for confidence, box in values
    ]
    best_other = max(others, default=(0.0, 0.0, "none"), key=lambda value: (value[0], value[1]))
    if best_same[0] >= 0.5 and best_same[1] < 0.25:
        reason = "same_class_low_confidence"
    elif best_other[0] >= 0.5 and best_other[1] >= 0.25:
        reason = "other_class_confusion"
    elif 0.1 <= best_same[0] < 0.5 and best_same[1] >= 0.25:
        reason = "person_localization"
    else:
        reason = "no_useful_prediction"
    return reason, best_same[0], best_same[1], best_other[2]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=tuple(SPLITS), default="validation")
    requested_split = parser.parse_args().split
    selected = SPLITS[requested_split]
    output = ROOT / f"reports/mixed_person_{requested_split}_audit"
    report_path = ROOT / f"reports/mixed_person_{requested_split}_audit.md"
    images_path = selected["images"]
    images = [Path(line) for line in images_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if len(images) != selected["expected"] or len(set(images)) != len(images):
        raise ValueError(f"Addverb {requested_split} 이미지 수 또는 중복 상태가 달라졌습니다")
    if not all(path.is_file() for path in WEIGHTS.values()):
        raise FileNotFoundError("선택된 모델 checkpoint가 없습니다")

    predictions = {name: predict_all(images, weight) for name, weight in WEIGHTS.items()}
    truths = {}
    for image in images:
        with Image.open(image) as picture:
            width, height = picture.size
        truths[image] = (truth(image, width, height)[PERSON], width, height)

    counts = {f"{threshold:g}": {name: Counter() for name in WEIGHTS}
              for threshold in THRESHOLDS}
    paired = Counter()
    reasons = Counter()
    size_categories: dict[str, Counter[str]] = defaultdict(Counter)
    category_scenes: dict[str, set[str]] = defaultdict(set)
    reason_scenes: dict[str, set[str]] = defaultdict(set)
    rows = []
    positive_scenes = set()
    for image in images:
        targets, width, height = truths[image]
        if targets:
            positive_scenes.add(scene_key(image))
        for threshold in THRESHOLDS:
            key = f"{threshold:g}"
            obtained = {}
            for arm in WEIGHTS:
                matched, fp, _ = match(targets, predictions[arm][image][PERSON], threshold)
                obtained[arm] = matched
                counter = counts[key][arm]
                counter["tp"] += len(matched)
                counter["fp"] += fp
                counter["fn"] += len(targets) - len(matched)
                counter["gt"] += len(targets)
                counter["positive_images"] += bool(targets)
                counter["fp_on_negative_images"] += fp if not targets else 0
            if threshold != 0.25:
                continue
            direct, mixed = obtained["direct"], obtained["mixed"]
            for index, target in enumerate(targets):
                category = (
                    "both_tp" if index in direct & mixed else
                    "direct_only_tp" if index in direct else
                    "mixed_only_tp" if index in mixed else "both_miss"
                )
                fraction = ((target[2] - target[0]) * (target[3] - target[1])) / (width * height)
                size = area_group(fraction)
                reason, overlap, confidence, other_class = lower_confidence_reason(
                    target, predictions["mixed"][image]
                )
                paired[category] += 1
                size_categories[category][size] += 1
                category_scenes[category].add(scene_key(image))
                if category == "direct_only_tp":
                    reasons[reason] += 1
                    reason_scenes[reason].add(scene_key(image))
                rows.append({
                    "image": str(image), "scene_key": scene_key(image),
                    "category": category, "area_fraction": round(fraction, 6),
                    "size_group": size, "mixed_miss_reason": reason if category == "direct_only_tp" else "",
                    "mixed_raw_person_best_iou": round(overlap, 4),
                    "mixed_raw_person_best_conf": round(confidence, 4),
                    "mixed_raw_other_class": other_class,
                    "gt_box_xyxy": " ".join(f"{value:.1f}" for value in target),
                })

    # 공식 per-class AP도 동일 Validation에서 별도로 계산한다. 고정 0.25
    # 진단 지표와 mAP가 다를 수 있으므로 결과 구조에서 분리해 둔다.
    official = {
        arm: score(weight, selected["data"], selected["yolo_split"])["classes"]["person"]
        for arm, weight in WEIGHTS.items()
    }
    summary = {
        "images": len(images),
        "person_gt_boxes": sum(len(truths[image][0]) for image in images),
        "positive_scenes": len(positive_scenes),
        "weights": {arm: str(path) for arm, path in WEIGHTS.items()},
        "official_validation_person": official,
        "threshold_counts": {key: {arm: dict(counter) for arm, counter in arms.items()}
                             for key, arms in counts.items()},
        "paired_at_0.25": dict(paired),
        "direct_only_reasons": dict(reasons),
        "category_scenes": {key: len(value) for key, value in category_scenes.items()},
        "reason_scenes": {key: len(value) for key, value in reason_scenes.items()},
        "size_categories": {key: dict(value) for key, value in size_categories.items()},
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    with (output / "gt_comparison.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    lines = [
        f"# Addverb {requested_split.title()} person 짝지은 예측 감사",
        "",
        f"- 이미지 {len(images):,}장, person 정답 {summary['person_gt_boxes']:,}박스, person 포함 원본 촬영 키 {len(positive_scenes):,}개",
        "- 비교 모델: 실사 단독 25 epoch / 실사+합성 동시혼합 23 epoch",
        "- 원본 이미지·라벨·가중치는 읽기 전용. 아래 TP/FP/FN은 IoU 0.5·고정 confidence 진단값",
        "",
        f"## 공식 {requested_split.title()} person 점수",
        "",
        "| 모델 | Precision | Recall | mAP@50 | mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for arm in WEIGHTS:
        value = official[arm]
        lines.append(f"| {arm} | {value['precision']:.4f} | {value['recall']:.4f} | {value['map50']:.4f} | {value['map50_95']:.4f} |")
    lines += [
        "",
        "## 고정 confidence 진단",
        "",
        "| confidence | 모델 | TP | FP | FN | Precision | Recall |",
        "| ---: | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for threshold in THRESHOLDS:
        for arm in WEIGHTS:
            value = counts[f"{threshold:g}"][arm]
            precision = value["tp"] / (value["tp"] + value["fp"]) if value["tp"] + value["fp"] else 0
            recall = value["tp"] / value["gt"] if value["gt"] else 0
            lines.append(f"| {threshold:g} | {arm} | {value['tp']} | {value['fp']} | {value['fn']} | {precision:.3f} | {recall:.3f} |")
    lines += [
        "",
        "## confidence 0.25에서 같은 정답 박스의 결과",
        "",
        "| 구분 | 정답 박스 | 서로 다른 원본 촬영 키 |",
        "| --- | ---: | ---: |",
    ]
    for key in ("both_tp", "direct_only_tp", "mixed_only_tp", "both_miss"):
        lines.append(f"| {key} | {paired[key]} | {len(category_scenes[key])} |")
    lines += ["", "실사 단독만 검출한 person 정답의 혼합 모델 후보 상태:", ""]
    for key in ("same_class_low_confidence", "other_class_confusion", "person_localization", "no_useful_prediction"):
        lines.append(f"- {key}: {reasons[key]}박스 / 원본 촬영 키 {len(reason_scenes[key])}개")
    lines += [
        "",
        "## 객체 크기",
        "",
        "| 구분 | 면적 <1% | 1–5% | ≥5% |",
        "| --- | ---: | ---: | ---: |",
    ]
    for key in ("both_tp", "direct_only_tp", "mixed_only_tp", "both_miss"):
        sizes = size_categories[key]
        lines.append(f"| {key} | {sizes['small_<1%']} | {sizes['medium_1-5%']} | {sizes['large_>=5%']} |")
    lines += [
        "",
        "## 해석 제한",
        "",
        "- Addverb 색상·밝기 변형 때문에 박스 수는 독립 장면 수보다 클 수 있다. 원본 촬영 키 수도 함께 본다.",
        "- 기존 라벨에 빠진 사람이 있으면 FP는 실제 오탐보다 크게 집계된다. 예시 이미지를 사람 눈으로 확인해야 한다.",
        "- 후보 상태 분류는 왜 놓쳤는지의 단서이며 합성 데이터가 원인이라는 인과 결론은 아니다.",
        "- confidence를 낮춰 TP가 늘어도 FP가 함께 늘 수 있으므로 운영 임계값은 Validation에서 별도로 선택한다.",
        "- Test의 오류 유형은 사후 진단에만 사용한다. Test를 기준으로 모델이나 임계값을 고르면 평가 누수가 발생한다.",
        "",
        f"박스별 상세: `{output / 'gt_comparison.csv'}`",
    ]
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
