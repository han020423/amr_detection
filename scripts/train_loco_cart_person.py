"""수동 검수한 LOCO로 cart·person 전용 YOLO11s를 학습한다.

LOCO 원본에는 사람과 Addverb 기준 cart 라벨이 없기 때문에 원본 5,593장을
곧바로 5-class 학습에 넣으면 실제 사람·카트를 배경으로 가르치게 된다. 이
스크립트는 CVAT 검수가 끝난 1,295장만 이용해 두 클래스 전용 정제본을 만들고,
현재 5-class 가중치의 시각 특징을 이어받아 LOCO 도메인 전용 모델을 학습한다.

파생 데이터셋에는 cart와 person 박스만 남긴다. forklift·palletjack 객체가 있는
이미지를 버리지 않는 이유는, 두 클래스 전용 모델 입장에서는 물류 장비를
cart/person으로 잘못 탐지하지 않도록 가르치는 유용한 어려운 배경이기 때문이다.
원본 이미지와 기존 annotation은 절대 수정하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from ultralytics import YOLO


SOURCE_TO_TARGET = {1: 0, 4: 1}  # 5-class cart/person -> 2-class cart/person
TARGET_NAMES = {0: "cart", 1: "person"}


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="LOCO cart·person 전용 모델 학습")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--source",
        type=Path,
        default=Path("data/processed/final_five_class/loco_reviewed_v1"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/loco_cart_person_v1"),
    )
    parser.add_argument(
        "--initial-weight",
        type=Path,
        default=Path(
            "runs/final_five_no_pallet/"
            "yolo11s_final_five_loco_reviewed_continue_v2/weights/multidomain_best.pt"
        ),
    )
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--device", default="0")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--patience", type=int, default=8)
    parser.add_argument("--learning-rate", type=float, default=0.0005)
    parser.add_argument("--run-name", default="yolo11s_loco_cart_person_v1")
    parser.add_argument(
        "--report", type=Path, default=Path("reports/loco_cart_person_training_v1.md")
    )
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    """상대경로를 프로젝트 루트 기준 절대경로로 고정한다."""

    return path.resolve() if path.is_absolute() else (root / path).resolve()


def source_label(image: Path) -> Path:
    """YOLO의 images/labels 대칭 구조를 이용해 정답 파일 경로를 구한다."""

    parts = list(image.parts)
    try:
        index = len(parts) - 1 - parts[::-1].index("images")
    except ValueError as exc:
        raise ValueError(f"images 폴더가 없는 경로입니다: {image}") from exc
    parts[index] = "labels"
    return Path(*parts).with_suffix(".txt")


def link_or_copy(source: Path, target: Path) -> str:
    """용량을 아끼기 위해 hardlink를 우선 사용하고 불가능할 때만 복사한다."""

    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        return "existing"
    try:
        os.link(source, target)
        return "hardlink"
    except OSError:
        shutil.copy2(source, target)
        return "copy"


def convert_label(source: Path, target: Path) -> Counter[int]:
    """5-class 라벨에서 검수된 cart와 person만 0·1 ID로 다시 기록한다."""

    lines: list[str] = []
    counts: Counter[int] = Counter()
    for raw in source.read_text(encoding="utf-8").splitlines():
        values = raw.split()
        if len(values) != 5:
            raise ValueError(f"YOLO 라벨 형식 오류: {source}: {raw}")
        source_id = int(float(values[0]))
        target_id = SOURCE_TO_TARGET.get(source_id)
        if target_id is None:
            continue
        lines.append(" ".join([str(target_id), *values[1:]]))
        counts[target_id] += 1
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return counts


def prepare_dataset(source: Path, output: Path) -> dict[str, Any]:
    """기존 split을 그대로 유지한 2-class 파생 데이터셋을 생성·검증한다."""

    summary: dict[str, Any] = {"splits": {}, "links": Counter()}
    seen: dict[str, set[str]] = {}
    for split in ("train", "valid", "test"):
        manifest = source / f"{split}.txt"
        images = [Path(line) for line in manifest.read_text(encoding="utf-8").splitlines() if line]
        output_images: list[Path] = []
        class_counts: Counter[int] = Counter()
        empty = 0
        keys: set[str] = set()
        for image in images:
            key = image.name
            if key in keys:
                raise ValueError(f"{split} 내 중복 이미지 이름: {key}")
            keys.add(key)
            target_image = output / "images" / split / image.name
            target_label = output / "labels" / split / f"{image.stem}.txt"
            summary["links"][link_or_copy(image, target_image)] += 1
            counts = convert_label(source_label(image), target_label)
            class_counts.update(counts)
            if not counts:
                empty += 1
            output_images.append(target_image.resolve())
        seen[split] = keys
        (output / f"{split}.txt").write_text(
            "\n".join(str(path) for path in output_images) + "\n", encoding="utf-8"
        )
        summary["splits"][split] = {
            "images": len(output_images),
            "empty": empty,
            "cart": class_counts[0],
            "person": class_counts[1],
        }

    # 촬영 그룹 기준으로 이미 분리된 기존 split을 복사하더라도, 구현 실수로 같은
    # 파일이 둘 이상의 split에 들어가지 않았는지 최종 산출물에서 다시 확인한다.
    for left, right in (("train", "valid"), ("train", "test"), ("valid", "test")):
        overlap = seen[left] & seen[right]
        if overlap:
            raise ValueError(f"split 이미지 중복 {left}/{right}: {len(overlap)}")

    config = {
        "path": str(output.resolve()),
        "train": str((output / "train.txt").resolve()),
        "val": str((output / "valid.txt").resolve()),
        "test": str((output / "test.txt").resolve()),
        "nc": 2,
        "names": TARGET_NAMES,
    }
    (output / "data.yaml").write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    summary["links"] = dict(summary["links"])
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


def metrics(result: Any, names: dict[int, str]) -> dict[str, Any]:
    """Ultralytics 평가 결과를 전체·클래스별 일반 JSON 값으로 변환한다."""

    values = result.results_dict
    overall = {
        "precision": round(float(values["metrics/precision(B)"]), 6),
        "recall": round(float(values["metrics/recall(B)"]), 6),
        "map50": round(float(values["metrics/mAP50(B)"]), 6),
        "map50_95": round(float(values["metrics/mAP50-95(B)"]), 6),
    }
    classes: list[dict[str, Any]] = []
    for index, class_value in enumerate(result.box.ap_class_index):
        class_id = int(class_value)
        precision, recall, map50, map50_95 = result.box.class_result(index)
        classes.append(
            {
                "class_id": class_id,
                "class_name": names[class_id],
                "precision": round(float(precision), 6),
                "recall": round(float(recall), 6),
                "map50": round(float(map50), 6),
                "map50_95": round(float(map50_95), 6),
            }
        )
    return {"overall": overall, "classes": classes}


def write_report(
    path: Path,
    dataset: dict[str, Any],
    validation: dict[str, Any],
    test: dict[str, Any],
    run_dir: Path,
) -> None:
    """데이터 구성과 고정 Test 결과를 사람이 바로 읽을 수 있게 기록한다."""

    lines = [
        "# LOCO cart·person 전용 YOLO11s 학습",
        "",
        f"> 완료: {datetime.now().astimezone().isoformat(timespec='seconds')}",
        "",
        "## 데이터 구성",
        "",
        "| split | 이미지 | 빈 라벨 | cart | person |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for split in ("train", "valid", "test"):
        row = dataset["splits"][split]
        lines.append(
            f"| {split} | {row['images']:,} | {row['empty']:,} | "
            f"{row['cart']:,} | {row['person']:,} |"
        )
    lines += [
        "",
        "- 기존 LOCO 촬영 그룹 split 유지, split 간 이미지 중복 0건",
        "- forklift·palletjack만 있는 이미지는 cart/person 오탐 억제용 배경으로 유지",
        "- 원본 이미지 및 기존 annotation 수정 없음",
        "",
        "## 평가 결과",
        "",
        "| 평가 | Precision | Recall | mAP@50 | mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for label, result in (("Validation", validation), ("Test", test)):
        row = result["overall"]
        lines.append(
            f"| {label} | {row['precision']:.4f} | {row['recall']:.4f} | "
            f"{row['map50']:.4f} | {row['map50_95']:.4f} |"
        )
    lines += [
        "",
        "### Test 클래스별 결과",
        "",
        "| 클래스 | Precision | Recall | mAP@50 | mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in test["classes"]:
        lines.append(
            f"| {row['class_name']} | {row['precision']:.4f} | {row['recall']:.4f} | "
            f"{row['map50']:.4f} | {row['map50_95']:.4f} |"
        )
    lines += [
        "",
        "## 활용 제한",
        "",
        "- 이 모델의 출력은 남은 LOCO의 검수 후보이며 사람 검수 전 정답이 아님",
        f"- 수동 검수 Test {dataset['splits']['test']['images']:,}장은 학습 및 checkpoint 선택에서 제외",
        f"- best weight: `{run_dir / 'weights' / 'best.pt'}`",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    source = resolve(root, args.source)
    output = resolve(root, args.output)
    initial_weight = resolve(root, args.initial_weight)
    report = resolve(root, args.report)
    output.mkdir(parents=True, exist_ok=True)
    dataset = prepare_dataset(source, output)

    model = YOLO(str(initial_weight))
    training = model.train(
        data=str(output / "data.yaml"),
        epochs=args.epochs,
        imgsz=args.image_size,
        batch=args.batch,
        workers=args.workers,
        device=args.device,
        seed=args.seed,
        deterministic=True,
        patience=args.patience,
        optimizer="AdamW",
        lr0=args.learning_rate,
        cos_lr=True,
        close_mosaic=5,
        project=str(root / "runs/loco_cart_person"),
        name=args.run_name,
        exist_ok=False,
        plots=True,
        verbose=True,
    )
    run_dir = Path(training.save_dir)
    best = YOLO(str(run_dir / "weights" / "best.pt"))

    validation_result = best.val(
        data=str(output / "data.yaml"), split="val", imgsz=args.image_size,
        batch=args.batch, workers=args.workers, device=args.device,
        project=str(run_dir), name="validation_final", exist_ok=True, plots=True,
    )
    # Test는 학습·checkpoint 선택이 모두 끝난 뒤 여기서 한 번만 평가한다.
    test_result = best.val(
        data=str(output / "data.yaml"), split="test", imgsz=args.image_size,
        batch=args.batch, workers=args.workers, device=args.device,
        project=str(run_dir), name="test_final", exist_ok=True, plots=True,
    )
    validation = metrics(validation_result, TARGET_NAMES)
    test = metrics(test_result, TARGET_NAMES)
    result = {
        "dataset": dataset,
        "validation": validation,
        "test": test,
        "best_weight": str((run_dir / "weights" / "best.pt").resolve()),
    }
    (run_dir / "summary.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_report(report, dataset, validation, test, run_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"report={report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
