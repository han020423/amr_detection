"""LOCO 전용 cart·person 모델로 미검수 이미지의 후보를 갱신한다.

이미 계산해 둔 YOLOE·Grounding DINO·기존 5-class YOLO 후보는 버리지 않고,
수동 검수 LOCO로 새로 학습한 2-class 모델의 예측을 합친다. cart 성능은 아직
단독 자동 라벨에 충분하지 않으므로 합집합으로 미탐을 줄이고, 같은 클래스에서
IoU 0.6 이상 겹치는 박스만 전용 모델 박스를 우선해 하나로 정리한다.

기검수 1,295장은 다시 후보화하지 않는다. 산출물은 모두 별도 processed 폴더에
저장하며 원본 LOCO와 기존 후보·검수본은 수정하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ultralytics import YOLO


FINAL_NAMES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}
DEDICATED_TO_FINAL = {0: 1, 1: 4}


@dataclass
class Box:
    """정규화 xyxy 좌표로 통일한 후보 박스다."""

    class_id: int
    x1: float
    y1: float
    x2: float
    y2: float
    score: float
    source: str


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="LOCO 전용 모델 후보 갱신")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/processed/final_five_class/loco_person_cart_candidates_v1"),
    )
    parser.add_argument(
        "--reviewed",
        type=Path,
        default=Path("data/processed/final_five_class/loco_reviewed_v1"),
    )
    parser.add_argument(
        "--group-split", type=Path, default=Path("reports/e3_loco_group_split.csv")
    )
    parser.add_argument(
        "--weight",
        type=Path,
        default=Path("runs/loco_cart_person/yolo11s_loco_cart_person_v1/weights/best.pt"),
    )
    parser.add_argument(
        "--output", type=Path, default=Path("data/processed/loco_cart_person_candidates_v2")
    )
    parser.add_argument(
        "--report", type=Path, default=Path("reports/loco_cart_person_candidates_v2.md")
    )
    parser.add_argument(
        "--cart-confidence", type=float, default=0.15,
        help="Validation에서 Recall 0.75를 유지하는 cart 후보 기준",
    )
    parser.add_argument(
        "--person-confidence", type=float, default=0.10,
        help="Validation에서 Recall 0.78을 유지하는 person 후보 기준",
    )
    parser.add_argument(
        "--cart-auto-confidence", type=float, default=0.85,
        help="Validation Precision 0.92 수준의 cart 자동 채택 후보 기준",
    )
    parser.add_argument(
        "--person-auto-confidence", type=float, default=0.80,
        help="Validation Precision 0.98 수준의 person 자동 채택 후보 기준",
    )
    parser.add_argument("--iou", type=float, default=0.60)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--device", default="0")
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def normalized_group(value: str) -> str:
    """전체 후보 경로의 접두사를 기존 촬영 그룹 ID 형식에 맞춘다."""

    value = value.replace("\\", "/").strip("/")
    for prefix in ("dataset/dataset/", "dataset/"):
        if value.startswith(prefix):
            return value[len(prefix) :]
    return value


def reviewed_sequences(reviewed: Path) -> set[int]:
    """검수 정제본 파일명에 보존된 원본 sequence ID를 모은다."""

    values: set[int] = set()
    pattern = re.compile(r"loco_(\d{6})_")
    for image in (reviewed / "images").rglob("*"):
        if not image.is_file():
            continue
        match = pattern.search(image.name)
        if match:
            values.add(int(match.group(1)))
    if len(values) != 1_295:
        raise ValueError(f"기검수 sequence가 1,295개가 아닙니다: {len(values):,}")
    return values


def read_yolo(path: Path) -> list[Box]:
    """기존 혼합 후보 라벨을 정규화 xyxy로 읽는다."""

    boxes: list[Box] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        values = raw.split()
        if len(values) != 5:
            raise ValueError(f"YOLO 라벨 형식 오류: {path}: {raw}")
        class_id, cx, cy, width, height = map(float, values)
        boxes.append(
            Box(
                int(class_id), cx - width / 2, cy - height / 2,
                cx + width / 2, cy + height / 2, 1.0, "existing_union",
            )
        )
    return boxes


def iou(left: Box, right: Box) -> float:
    x1, y1 = max(left.x1, right.x1), max(left.y1, right.y1)
    x2, y2 = min(left.x2, right.x2), min(left.y2, right.y2)
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    union = (
        (left.x2 - left.x1) * (left.y2 - left.y1)
        + (right.x2 - right.x1) * (right.y2 - right.y1)
        - intersection
    )
    return intersection / union if union > 0 else 0.0


def merge(boxes: list[Box], threshold: float) -> list[Box]:
    """전용 모델을 우선하고 같은 클래스 중복만 제거한다."""

    priority = {"dedicated": 2, "existing_union": 1}
    ordered = sorted(boxes, key=lambda item: (priority[item.source], item.score), reverse=True)
    kept: list[Box] = []
    for candidate in ordered:
        if any(
            candidate.class_id == accepted.class_id and iou(candidate, accepted) >= threshold
            for accepted in kept
        ):
            continue
        kept.append(candidate)
    return kept


def prediction_boxes(
    result: Any, cart_confidence: float, person_confidence: float
) -> list[Box]:
    """2-class 예측을 최종 5-class ID와 정규화 좌표로 바꾼다."""

    boxes: list[Box] = []
    if result.boxes is None:
        return boxes
    height, width = result.orig_shape
    for item in result.boxes:
        source_id = int(item.cls.item())
        score = float(item.conf.item())
        threshold = cart_confidence if source_id == 0 else person_confidence
        if score < threshold:
            continue
        final_id = DEDICATED_TO_FINAL[source_id]
        x1, y1, x2, y2 = map(float, item.xyxy[0].tolist())
        boxes.append(
            Box(
                final_id,
                max(0.0, min(1.0, x1 / width)),
                max(0.0, min(1.0, y1 / height)),
                max(0.0, min(1.0, x2 / width)),
                max(0.0, min(1.0, y2 / height)),
                score,
                "dedicated",
            )
        )
    return boxes


def write_yolo(path: Path, boxes: list[Box]) -> None:
    lines: list[str] = []
    for box in boxes:
        cx, cy = (box.x1 + box.x2) / 2, (box.y1 + box.y2) / 2
        width, height = box.x2 - box.x1, box.y2 - box.y1
        lines.append(f"{box.class_id} {cx:.8f} {cy:.8f} {width:.8f} {height:.8f}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    input_root = resolve(root, args.input)
    reviewed = resolve(root, args.reviewed)
    output = resolve(root, args.output)
    report = resolve(root, args.report)
    weight = resolve(root, args.weight)

    done = reviewed_sequences(reviewed)
    rows = [
        row for row in read_csv(input_root / "review_manifest.csv")
        if int(row["sequence"]) not in done
    ]
    if len(rows) != 4_298:
        raise ValueError(f"남은 이미지가 4,298장이 아닙니다: {len(rows):,}")
    split_map = {
        row["group_id"]: row["split"] for row in read_csv(resolve(root, args.group_split))
    }
    model = YOLO(str(weight))
    if {int(key): str(value) for key, value in model.names.items()} != {0: "cart", 1: "person"}:
        raise ValueError(f"전용 모델 클래스가 다릅니다: {model.names}")

    output.mkdir(parents=True, exist_ok=True)
    output_rows: list[dict[str, Any]] = []
    totals: Counter[str] = Counter()
    for start in range(0, len(rows), args.batch):
        chunk = rows[start : start + args.batch]
        images = [row["pool_image_path"] for row in chunk]
        predictions = model.predict(
            source=images, imgsz=args.image_size, batch=args.batch,
            conf=min(args.cart_confidence, args.person_confidence),
            iou=args.iou, device=args.device, verbose=False,
        )
        for row, result in zip(chunk, predictions):
            sequence = int(row["sequence"])
            existing = read_yolo(Path(row["candidate_label_path"]))
            dedicated = prediction_boxes(
                result, args.cart_confidence, args.person_confidence
            )
            combined = merge(dedicated + existing, args.iou)
            label_path = output / "labels" / f"{sequence:06d}.txt"
            write_yolo(label_path, combined)
            old_cart = sum(box.class_id == 1 for box in existing)
            old_person = sum(box.class_id == 4 for box in existing)
            new_cart = sum(box.class_id == 1 for box in dedicated)
            new_person = sum(box.class_id == 4 for box in dedicated)
            final_cart = sum(box.class_id == 1 for box in combined)
            final_person = sum(box.class_id == 4 for box in combined)
            target_boxes = [box for box in combined if box.class_id in {1, 4}]
            high_confidence = [
                box
                for box in target_boxes
                if box.source == "dedicated"
                and box.score >= (
                    args.cart_auto_confidence
                    if box.class_id == 1
                    else args.person_auto_confidence
                )
            ]
            # 기존 YOLOE·DINO 후보가 전용 모델의 고신뢰 박스와 겹치지 않고 남았거나
            # 전용 모델 confidence가 낮으면 사람이 확인한다. 대상 박스가 전부 고신뢰
            # 전용 모델 박스일 때만 자동 채택 후보로 분리한다.
            if not target_boxes:
                review_tier = "none"
            elif len(high_confidence) == len(target_boxes):
                review_tier = "auto_accept"
            else:
                review_tier = "manual"
            metadata_path = output / "metadata" / f"{sequence:06d}.json"
            metadata_path.parent.mkdir(parents=True, exist_ok=True)
            metadata_path.write_text(
                json.dumps(
                    {
                        "sequence": sequence,
                        "image": row["pool_image_path"],
                        "review_tier": review_tier,
                        "boxes": [box.__dict__ for box in combined],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            group = normalized_group(row["group"])
            split = split_map.get(group)
            if split is None:
                raise ValueError(f"split을 찾지 못한 촬영 그룹: {group}")
            output_rows.append(
                {
                    "sequence": sequence,
                    "split": split,
                    "group": group,
                    "source_image_path": row["source_image_path"],
                    "pool_image_path": row["pool_image_path"],
                    "candidate_label_path": str(label_path.resolve()),
                    "old_cart": old_cart,
                    "old_person": old_person,
                    "dedicated_cart": new_cart,
                    "dedicated_person": new_person,
                    "final_cart": final_cart,
                    "final_person": final_person,
                    "review_required": int(final_cart + final_person > 0),
                    "review_tier": review_tier,
                    "metadata_path": str(metadata_path.resolve()),
                }
            )
            totals.update(
                old_cart=old_cart, old_person=old_person,
                dedicated_cart=new_cart, dedicated_person=new_person,
                final_cart=final_cart, final_person=final_person,
            )
        print(f"진행: {min(start + args.batch, len(rows)):,}/{len(rows):,}", flush=True)

    write_csv(output / "manifest.csv", output_rows)
    split_counts = Counter(row["split"] for row in output_rows)
    review_counts = Counter(
        row["split"] for row in output_rows if int(row["review_required"])
    )
    tier_counts = Counter(row["review_tier"] for row in output_rows)
    train_tier_counts = Counter(
        row["review_tier"] for row in output_rows if row["split"] == "train"
    )
    summary = {
        "images": len(output_rows),
        "split_images": dict(split_counts),
        "review_images": sum(int(row["review_required"]) for row in output_rows),
        "review_images_by_split": dict(review_counts),
        "review_tiers": dict(tier_counts),
        "train_review_tiers": dict(train_tier_counts),
        "candidate_boxes": dict(totals),
        "cart_confidence": args.cart_confidence,
        "person_confidence": args.person_confidence,
        "cart_auto_confidence": args.cart_auto_confidence,
        "person_auto_confidence": args.person_auto_confidence,
        "weight": str(weight),
    }
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        "\n".join(
            [
                "# LOCO cart·person 전용 모델 후보 v2",
                "",
                "- 기존 수동 검수 1,295장은 제외",
                f"- 재추론 이미지: {len(output_rows):,}장",
                f"- cart/person 후보가 있어 검수가 필요한 이미지: {summary['review_images']:,}장",
                f"- split별 전체: Train {split_counts['train']:,} / Validation {split_counts['valid']:,} / Test {split_counts['test']:,}",
                f"- split별 후보: Train {review_counts['train']:,} / Validation {review_counts['valid']:,} / Test {review_counts['test']:,}",
                f"- 기존 후보 cart/person: {totals['old_cart']:,} / {totals['old_person']:,}",
                f"- 전용 모델 추가 후보 cart/person: {totals['dedicated_cart']:,} / {totals['dedicated_person']:,}",
                f"- 병합 후 후보 cart/person: {totals['final_cart']:,} / {totals['final_person']:,}",
                f"- 고신뢰 자동 채택 후보 이미지: {tier_counts['auto_accept']:,}장(Train {train_tier_counts['auto_accept']:,}장)",
                f"- 수동 검수 필요 이미지: {tier_counts['manual']:,}장(Train {train_tier_counts['manual']:,}장)",
                "- 자동 후보는 정답이 아니며 CVAT 사람 검수 전 학습에 사용하지 않음",
                "- 원본 LOCO 및 기존 후보·검수본 수정 없음",
            ]
        ) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"report={report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
