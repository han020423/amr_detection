"""두 최종 모델의 Addverb Test 예측을 같은 정답 박스에 일대일로 비교한다.

mAP 수치만으로는 검출 실패가 누락인지 오탐인지 알 수 없다. 두 모델을 동일 이미지에
같은 추론 설정으로 적용하고, class별 IoU 0.5의 탐욕적 일대일 매칭을 수행한다.
여기서 계산한 정밀도·재현율은 고정 confidence에서의 진단값이며 공식 mAP와 다르다.
원본 이미지와 기존 라벨은 읽기만 하고, 진단 CSV·JSON만 reports에 기록한다.
"""

from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path

from ultralytics import YOLO


ROOT = Path(__file__).resolve().parents[1]
IMAGES = ROOT / "data/processed/final_five_no_pallet/addverb/test.txt"
WEIGHTS = {
    "direct": ROOT / "runs/coco_synthetic_real_v3/direct_real30/weights/epoch24.pt",
    "synthetic": ROOT / "runs/coco_synthetic_real_v3/synthetic_real30/weights/epoch27.pt",
}
OUT = ROOT / "reports/paired_addverb_coco_synthetic_v3"
ALL_CLASSES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}
CLASSES = {1: "cart", 4: "person"}
THRESHOLDS = (0.001, 0.01, 0.05, 0.10, 0.25, 0.50)


def label_path(image: Path) -> Path:
    """실제 정제본 경로의 마지막 images만 labels로 바꿔 동명 파일 혼동을 막는다."""
    parts = list(image.parts)
    indices = [index for index, item in enumerate(parts) if item.lower() == "images"]
    if not indices:
        raise ValueError(f"images 디렉터리가 없습니다: {image}")
    parts[indices[-1]] = "labels"
    return Path(*parts).with_suffix(".txt")


def truth(image: Path, width: int, height: int) -> dict[int, list[tuple[float, ...]]]:
    """YOLO 중심좌표를 원본 해상도의 xyxy로 변환해 예측과 비교한다."""
    result: dict[int, list[tuple[float, ...]]] = {index: [] for index in CLASSES}
    label = label_path(image)
    if not label.is_file():
        raise FileNotFoundError(label)
    for line in label.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        class_id, x, y, w, h = (float(value) for value in line.split()[:5])
        class_id = int(class_id)
        if class_id not in result:
            continue
        result[class_id].append(((x - w / 2) * width, (y - h / 2) * height,
                                 (x + w / 2) * width, (y + h / 2) * height))
    return result


def iou(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    """원본 좌표계의 두 직사각형 교집합/합집합 비율을 반환한다."""
    left, top = max(a[0], b[0]), max(a[1], b[1])
    right, bottom = min(a[2], b[2]), min(a[3], b[3])
    intersection = max(0.0, right - left) * max(0.0, bottom - top)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    return intersection / (area_a + area_b - intersection) if intersection else 0.0


def predict_all(images: list[Path], weight: Path) -> dict[Path, dict[int, list[tuple[float, tuple[float, ...]]]]]:
    """한 번 낮은 confidence로 추론해 여러 임계값을 추가 GPU 실행 없이 비교한다."""
    model = YOLO(str(weight))
    names = {int(key): str(value) for key, value in model.names.items()}
    if names != ALL_CLASSES:
        raise ValueError(f"모델 클래스 순서가 다릅니다: {weight}: {names}")
    predictions: dict[Path, dict[int, list[tuple[float, tuple[float, ...]]]]] = {}
    for start in range(0, len(images), 32):
        paths = images[start:start + 32]
        results = model.predict(
            source=[str(item) for item in paths], imgsz=640, batch=32, device="0",
            conf=0.001, iou=0.7, max_det=300, save=False, verbose=False,
        )
        if len(results) != len(paths):
            raise ValueError(f"추론 결과 수가 입력과 다릅니다: {start}")
        for image, result in zip(paths, results):
            detected = {index: [] for index in ALL_CLASSES}
            for class_id, score, box in zip(result.boxes.cls, result.boxes.conf, result.boxes.xyxy):
                index = int(class_id.item())
                if index in detected:
                    detected[index].append((float(score.item()), tuple(float(value) for value in box.tolist())))
            predictions[image] = detected
        if (start // 32 + 1) % 10 == 0:
            print(f"{weight.parent.parent.name}: {min(start + 32, len(images))}/{len(images)}", flush=True)
    return predictions


def match(
    gt: list[tuple[float, ...]],
    candidates: list[tuple[float, tuple[float, ...]]],
    threshold: float,
) -> tuple[set[int], int, list[tuple[float, float]]]:
    """높은 confidence부터 한 GT에 예측 하나만 배정해 TP·FP를 센다."""
    matched: set[int] = set()
    false_positives = 0
    best = [(0.0, 0.0) for _ in gt]
    for score, box in sorted(candidates, key=lambda row: row[0], reverse=True):
        if score < threshold:
            continue
        for index, target in enumerate(gt):
            overlap = iou(box, target)
            if overlap > best[index][0]:
                best[index] = (overlap, score)
        available = [(iou(box, target), index) for index, target in enumerate(gt) if index not in matched]
        overlap, index = max(available, default=(0.0, -1))
        if overlap >= 0.5:
            matched.add(index)
        else:
            false_positives += 1
    return matched, false_positives, best


def scene_key(image: Path) -> str:
    """같은 원본의 색상·밝기 변형을 예시로 중복 제시하지 않도록 원본 키를 찾는다."""
    found = re.search(r"(\d{19}_camera\d+)", image.stem)
    return found.group(1) if found else image.stem


def main() -> None:
    images = [Path(row.strip()) for row in IMAGES.read_text(encoding="utf-8").splitlines() if row.strip()]
    if len(images) != 1992 or len(set(images)) != len(images):
        raise ValueError("Addverb 고정 Test 1,992장의 경로/중복 상태가 달라졌습니다")
    for weight in WEIGHTS.values():
        if not weight.is_file():
            raise FileNotFoundError(weight)
    predicted = {name: predict_all(images, weight) for name, weight in WEIGHTS.items()}
    counts: dict[str, dict[str, dict[str, Counter[str]]]] = {}
    examples = []
    for threshold in THRESHOLDS:
        key = f"{threshold:g}"
        counts[key] = {name: {model: Counter() for model in (*WEIGHTS, "comparison")}
                       for name in CLASSES.values()}
        for image in images:
            # 원본 크기는 YOLO 입력 640이 아니라 이미지 메타데이터에서 읽는다.
            from PIL import Image
            with Image.open(image) as picture:
                width, height = picture.size
            labels = truth(image, width, height)
            for class_id, class_name in CLASSES.items():
                gt = labels[class_id]
                obtained = {}
                for arm in WEIGHTS:
                    matched, fp, best = match(gt, predicted[arm][image][class_id], threshold)
                    obtained[arm] = (matched, fp, best)
                    counter = counts[key][class_name][arm]
                    counter["tp"] += len(matched)
                    counter["fp"] += fp
                    counter["fn"] += len(gt) - len(matched)
                    counter["gt"] += len(gt)
                    counter["positive_images"] += bool(gt)
                    counter["fp_on_negative_images"] += fp if not gt else 0
                direct, synthetic = obtained["direct"][0], obtained["synthetic"][0]
                comparison = counts[key][class_name]["comparison"]
                comparison["both_tp"] += len(direct & synthetic)
                comparison["direct_only_tp"] += len(direct - synthetic)
                comparison["synthetic_only_tp"] += len(synthetic - direct)
                comparison["both_miss"] += len(set(range(len(gt))) - direct - synthetic)
                if threshold == 0.25:
                    for index, box in enumerate(gt):
                        category = ("both_tp" if index in direct & synthetic else
                                    "direct_only_tp" if index in direct else
                                    "synthetic_only_tp" if index in synthetic else "both_miss")
                        # 0.25 이상 예측이 없어도 낮은 confidence 박스가 같은 위치에
                        # 있는지, 혹은 다른 class로 혼동했는지 분리해 원인을 해석한다.
                        raw_synthetic = [
                            (iou(predicted_box, box), confidence, ALL_CLASSES[predicted_class])
                            for predicted_class, detections in predicted["synthetic"][image].items()
                            for confidence, predicted_box in detections
                        ]
                        raw_same = max(
                            (item for item in raw_synthetic if item[2] == class_name),
                            key=lambda item: (item[0], item[1]), default=(0.0, 0.0, "none"),
                        )
                        raw_any = max(raw_synthetic, key=lambda item: (item[0], item[1]),
                                      default=(0.0, 0.0, "none"))
                        examples.append({
                            "class": class_name, "category": category,
                            "image": str(image), "scene_key": scene_key(image),
                            "gt_box_xyxy": " ".join(f"{value:.1f}" for value in box),
                            "gt_area_fraction": round((box[2] - box[0]) * (box[3] - box[1]) / (width * height), 6),
                            "direct_best_iou": round(obtained["direct"][2][index][0], 4),
                            "direct_best_conf": round(obtained["direct"][2][index][1], 4),
                            "synthetic_best_iou": round(obtained["synthetic"][2][index][0], 4),
                            "synthetic_best_conf": round(obtained["synthetic"][2][index][1], 4),
                            "synthetic_raw_same_iou": round(raw_same[0], 4),
                            "synthetic_raw_same_conf": round(raw_same[1], 4),
                            "synthetic_raw_any_class": raw_any[2],
                            "synthetic_raw_any_iou": round(raw_any[0], 4),
                            "synthetic_raw_any_conf": round(raw_any[1], 4),
                        })
    summary = {threshold: {name: {arm: dict(values) for arm, values in arms.items()}
                           for name, arms in classes.items()} for threshold, classes in counts.items()}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    with (OUT / "gt_comparison.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(examples[0]))
        writer.writeheader()
        writer.writerows(examples)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
