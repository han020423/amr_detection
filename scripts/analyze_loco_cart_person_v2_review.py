"""LOCO cart·person v2 자동 후보와 CVAT 최종 검수 결과를 비교한다.

이번 검수 묶음에는 세 종류가 섞여 있다.

* ``manual_candidate``: 모델이 불확실해 사람이 반드시 확인할 이미지
* ``auto_accept_audit``: 고신뢰 후보를 나머지 이미지에도 적용할 수 있는지 보는 표본
* ``candidate_empty_audit``: 후보가 없던 이미지를 음성 데이터로 쓸 수 있는지 보는 표본

따라서 전체 박스 증감만 보면 자동 채택 가능 여부를 판단할 수 없다. 이 스크립트는
검수 목적별로 cart/person 후보의 정밀도·재현율과 이미지 단위 완전 일치율을 따로
계산한다. 원본과 CVAT 데이터는 읽기만 하며 결과 CSV와 Markdown 보고서만 만든다.
"""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE_DIR = ROOT / "data" / "processed" / "cvat_loco_cart_person_v2"
REVIEW_JSON = (
    ROOT
    / "data"
    / "processed"
    / "cvat_exports"
    / "loco_cart_person_v2_reviewed_raw.json"
)
DETAIL_CSV = ROOT / "reports" / "loco_cart_person_v2_review_audit.csv"
SUMMARY_CSV = ROOT / "reports" / "loco_cart_person_v2_review_summary.csv"
REPORT = ROOT / "reports" / "loco_cart_person_v2_review_audit.md"

CLASS_NAMES = ("AMR", "cart", "forklift", "palletjack", "person")
TARGET_CLASSES = {"cart", "person"}
IOU_THRESHOLD = 0.5


@dataclass(frozen=True)
class Box:
    """클래스명과 픽셀 기준 좌상단·우하단 좌표를 보관한다."""

    class_name: str
    x1: float
    y1: float
    x2: float
    y2: float


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def read_yolo(path: Path, width: int, height: int) -> list[Box]:
    """최종 5-class YOLO 후보를 픽셀 좌표로 되돌린다."""

    boxes: list[Box] = []
    if not path.is_file():
        return boxes
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        class_id = int(parts[0])
        cx, cy, box_width, box_height = map(float, parts[1:5])
        boxes.append(
            Box(
                CLASS_NAMES[class_id],
                (cx - box_width / 2) * width,
                (cy - box_height / 2) * height,
                (cx + box_width / 2) * width,
                (cy + box_height / 2) * height,
            )
        )
    return boxes


def iou(left: Box, right: Box) -> float:
    intersection_width = max(0.0, min(left.x2, right.x2) - max(left.x1, right.x1))
    intersection_height = max(0.0, min(left.y2, right.y2) - max(left.y1, right.y1))
    intersection = intersection_width * intersection_height
    left_area = max(0.0, left.x2 - left.x1) * max(0.0, left.y2 - left.y1)
    right_area = max(0.0, right.x2 - right.x1) * max(0.0, right.y2 - right.y1)
    union = left_area + right_area - intersection
    return intersection / union if union else 0.0


def match_boxes(candidates: list[Box], reviewed: list[Box]) -> tuple[int, int, int]:
    """동일 클래스끼리 IoU가 높은 순서로 1:1 대응해 TP·FP·FN을 계산한다."""

    pairs: list[tuple[float, int, int]] = []
    for candidate_index, candidate in enumerate(candidates):
        for reviewed_index, final in enumerate(reviewed):
            if candidate.class_name != final.class_name:
                continue
            overlap = iou(candidate, final)
            if overlap >= IOU_THRESHOLD:
                pairs.append((overlap, candidate_index, reviewed_index))
    pairs.sort(reverse=True)
    used_candidates: set[int] = set()
    used_reviewed: set[int] = set()
    for _, candidate_index, reviewed_index in pairs:
        if candidate_index in used_candidates or reviewed_index in used_reviewed:
            continue
        used_candidates.add(candidate_index)
        used_reviewed.add(reviewed_index)
    true_positive = len(used_candidates)
    return true_positive, len(candidates) - true_positive, len(reviewed) - true_positive


def safe_ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def format_rate(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def main() -> None:
    raw = json.loads(REVIEW_JSON.read_text(encoding="utf-8"))
    task_to_batch = {8: 1, 9: 2, 10: 3}
    details: list[dict[str, object]] = []

    for task in raw["tasks"]:
        task_id = int(task["task_id"])
        batch = task_to_batch[task_id]
        mapping_rows = read_csv(
            PACKAGE_DIR / f"loco_person_cart_batch{batch:02d}_mapping.csv"
        )
        mappings = {row["cvat_frame_name"]: row for row in mapping_rows}
        labels = {int(row["id"]): row["name"] for row in task["labels"]}
        final_by_frame: dict[int, list[Box]] = defaultdict(list)
        for shape in task["shapes"]:
            if shape.get("type") != "rectangle" or shape.get("outside"):
                continue
            x1, y1, x2, y2 = map(float, shape["points"][:4])
            final_by_frame[int(shape["frame"])].append(
                Box(labels[int(shape["label_id"])], x1, y1, x2, y2)
            )

        for frame_index, frame in enumerate(task["frames"]):
            frame_name = frame["name"]
            mapping = mappings.get(frame_name)
            if mapping is None:
                raise KeyError(f"Task {task_id} mapping 누락: {frame_name}")
            candidate_path = Path(mapping["source_candidate_label_path"])
            candidates_all = read_yolo(
                candidate_path, int(frame["width"]), int(frame["height"])
            )
            reviewed_all = final_by_frame.get(frame_index, [])
            candidates = [box for box in candidates_all if box.class_name in TARGET_CLASSES]
            reviewed = [box for box in reviewed_all if box.class_name in TARGET_CLASSES]
            true_positive, false_positive, false_negative = match_boxes(candidates, reviewed)
            candidate_counts = Counter(box.class_name for box in candidates_all)
            reviewed_counts = Counter(box.class_name for box in reviewed_all)
            details.append(
                {
                    "task_id": task_id,
                    "batch": batch,
                    "frame": frame_index,
                    "cvat_frame_name": frame_name,
                    "sequence": mapping["sequence"],
                    "group": mapping["group"],
                    "selection_reason": mapping["selection_reason"],
                    "source_image_path": mapping["source_image_path"],
                    "candidate_target_boxes": len(candidates),
                    "reviewed_target_boxes": len(reviewed),
                    "matched_iou50": true_positive,
                    "candidate_false_positive": false_positive,
                    "candidate_false_negative": false_negative,
                    "strict_image_pass": int(false_positive == 0 and false_negative == 0),
                    **{
                        f"candidate_{name}": candidate_counts[name]
                        for name in CLASS_NAMES
                    },
                    **{
                        f"reviewed_{name}": reviewed_counts[name]
                        for name in CLASS_NAMES
                    },
                }
            )

    if len(details) != 1_243:
        raise ValueError(f"검수 이미지 수 불일치: 예상 1243, 실제 {len(details)}")

    DETAIL_CSV.parent.mkdir(parents=True, exist_ok=True)
    with DETAIL_CSV.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(details[0]))
        writer.writeheader()
        writer.writerows(details)

    summary_rows: list[dict[str, object]] = []
    for reason in ("auto_accept_audit", "candidate_empty_audit", "manual_candidate"):
        rows = [row for row in details if row["selection_reason"] == reason]
        candidate_count = sum(int(row["candidate_target_boxes"]) for row in rows)
        reviewed_count = sum(int(row["reviewed_target_boxes"]) for row in rows)
        true_positive = sum(int(row["matched_iou50"]) for row in rows)
        false_positive = sum(int(row["candidate_false_positive"]) for row in rows)
        false_negative = sum(int(row["candidate_false_negative"]) for row in rows)
        strict_passes = sum(int(row["strict_image_pass"]) for row in rows)
        missed_images = sum(int(row["reviewed_target_boxes"] > 0) for row in rows if candidate_count == 0)
        summary_rows.append(
            {
                "selection_reason": reason,
                "images": len(rows),
                "candidate_target_boxes": candidate_count,
                "reviewed_target_boxes": reviewed_count,
                "true_positive_iou50": true_positive,
                "false_positive": false_positive,
                "false_negative": false_negative,
                "precision": safe_ratio(true_positive, true_positive + false_positive),
                "recall": safe_ratio(true_positive, true_positive + false_negative),
                "strict_image_pass_rate": safe_ratio(strict_passes, len(rows)),
                "images_with_reviewed_target": sum(
                    int(row["reviewed_target_boxes"] > 0) for row in rows
                ),
                "candidate_empty_miss_rate": (
                    safe_ratio(missed_images, len(rows))
                    if reason == "candidate_empty_audit"
                    else None
                ),
            }
        )

    with SUMMARY_CSV.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(summary_rows[0]))
        writer.writeheader()
        writer.writerows(summary_rows)

    auto = next(row for row in summary_rows if row["selection_reason"] == "auto_accept_audit")
    empty = next(row for row in summary_rows if row["selection_reason"] == "candidate_empty_audit")
    # 자동 채택은 작은 표본에서 한두 건의 오류도 전체 60장에 전파되므로 보수적으로
    # precision/recall 95%와 이미지 완전 일치율 90%를 모두 요구한다.
    auto_pass = (
        (auto["precision"] or 0) >= 0.95
        and (auto["recall"] or 0) >= 0.95
        and (auto["strict_image_pass_rate"] or 0) >= 0.90
    )
    # 후보 없음 표본은 단 한 장이라도 target 객체가 발견되면 1,801장 전체를 음성으로
    # 간주하지 않는다. 잘못된 음성 학습은 실제 객체를 배경으로 억제하기 때문이다.
    empty_pass = int(empty["images_with_reviewed_target"]) == 0

    class_before = Counter()
    class_after = Counter()
    for row in details:
        for name in CLASS_NAMES:
            class_before[name] += int(row[f"candidate_{name}"])
            class_after[name] += int(row[f"reviewed_{name}"])

    lines = [
        "# LOCO cart·person v2 검수 감사",
        "",
        f"- 검수 이미지: {len(details):,}장",
        f"- 후보 박스: {sum(class_before.values()):,}개",
        f"- 최종 박스: {sum(class_after.values()):,}개",
        f"- IoU 판정 기준: {IOU_THRESHOLD:.2f}",
        "",
        "## 목적별 결과",
        "",
        "| 구분 | 이미지 | 후보 target | 최종 target | Precision | Recall | 이미지 완전 일치 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in summary_rows:
        lines.append(
            f"| {row['selection_reason']} | {int(row['images']):,} | "
            f"{int(row['candidate_target_boxes']):,} | "
            f"{int(row['reviewed_target_boxes']):,} | "
            f"{format_rate(row['precision'])} | {format_rate(row['recall'])} | "
            f"{format_rate(row['strict_image_pass_rate'])} |"
        )
    lines.extend(
        [
            "",
            "## 클래스별 박스 변화",
            "",
            "| 클래스 | 후보 | 검수 후 | 증감 |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    for name in CLASS_NAMES:
        lines.append(
            f"| {name} | {class_before[name]:,} | {class_after[name]:,} | "
            f"{class_after[name] - class_before[name]:+,} |"
        )
    lines.extend(
        [
            "",
            "## 자동 반영 판정",
            "",
            f"- 남은 고신뢰 후보 60장 자동 채택: {'가능' if auto_pass else '보류'}",
            f"- 남은 후보 없음 1,801장 음성 데이터 채택: {'가능' if empty_pass else '보류'}",
            f"- 후보 없음 감사 표본에서 target이 발견된 이미지: "
            f"{int(empty['images_with_reviewed_target']):,}/{int(empty['images']):,}장",
            "- 보류된 집단은 이번 검수본으로 모델을 갱신한 뒤 다시 추론한다.",
            "- Validation/Test에는 자동 후보를 정답으로 사용하지 않는다.",
            "",
            f"- 상세 CSV: `{DETAIL_CSV}`",
            f"- 요약 CSV: `{SUMMARY_CSV}`",
        ]
    )
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"images={len(details)}")
    print(f"candidate_boxes={sum(class_before.values())}")
    print(f"reviewed_boxes={sum(class_after.values())}")
    print(f"auto_accept={auto_pass}")
    print(f"candidate_empty={empty_pass}")
    print(f"empty_missed_images={empty['images_with_reviewed_target']}/{empty['images']}")
    print(f"report={REPORT}")


if __name__ == "__main__":
    main()
