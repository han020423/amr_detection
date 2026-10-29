"""LOCO cart/person Validation·Test가 대표성 있는 평가셋인지 점검한다.

현재 split은 cart/person을 새로 라벨링하기 전에 LOCO 원본 5개 클래스 분포를
기준으로 생성됐다. 이후 자동 후보 중심으로 이미지를 선별해 수동 검수했기 때문에
특정 카메라나 어려운 양성 장면이 Validation/Test에 몰렸을 가능성이 있다.

이 스크립트는 원본이나 annotation을 바꾸지 않고 다음을 확인한다.

* 촬영 그룹별 이미지·cart/person 박스 비중
* normalized bbox 면적 분포와 작은 객체 비율
* 동일 모델을 각 촬영 그룹에 개별 평가했을 때의 성능 편차

그룹별 표본이 작으므로 개별 mAP는 최종 성능이 아니라 편중 진단용으로만 사용한다.
"""

from __future__ import annotations

import csv
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import yaml
from ultralytics import YOLO


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "processed" / "final_five_class" / "loco_full_train_v2"
TWO_CLASS = ROOT / "data" / "processed" / "loco_cart_person_v2"
MODEL = (
    ROOT
    / "runs"
    / "loco_cart_person"
    / "yolo11s_loco_cart_person_v2"
    / "weights"
    / "best.pt"
)
AUDIT_DIR = ROOT / "runs" / "loco_cart_person" / "split_audit_v2"
GROUP_CSV = ROOT / "reports" / "loco_cart_person_split_group_metrics.csv"
REPORT = ROOT / "reports" / "loco_cart_person_split_audit.md"

CLASS_NAMES = {0: "cart", 1: "person"}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def label_path(image: Path) -> Path:
    parts = list(image.parts)
    index = len(parts) - 1 - parts[::-1].index("images")
    parts[index] = "labels"
    return Path(*parts).with_suffix(".txt")


def read_boxes(path: Path) -> list[tuple[int, float]]:
    """YOLO 한 줄에서 클래스와 이미지 대비 bbox 면적을 읽는다."""

    result: list[tuple[int, float]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) != 5:
            raise ValueError(f"YOLO label 형식 오류: {path}: {line}")
        class_id = int(parts[0])
        width, height = float(parts[3]), float(parts[4])
        result.append((class_id, width * height))
    return result


def safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", value).strip("_")[-80:]


def metric_values(result) -> dict[str, float]:
    values = result.results_dict
    return {
        "precision": float(values["metrics/precision(B)"]),
        "recall": float(values["metrics/recall(B)"]),
        "map50": float(values["metrics/mAP50(B)"]),
        "map50_95": float(values["metrics/mAP50-95(B)"]),
    }


def main() -> None:
    rows = [row for row in read_csv(SOURCE / "manifest.csv") if row["split"] in {"valid", "test"}]
    groups: dict[tuple[str, str], list[Path]] = defaultdict(list)
    group_counts: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    group_areas: dict[tuple[str, str], list[float]] = defaultdict(list)

    for row in rows:
        split = row["split"]
        # 2-class 파생 데이터셋은 원본 파일명을 그대로 유지한다.
        image = TWO_CLASS / "images" / split / Path(row["output_image_path"]).name
        if not image.is_file() or not label_path(image).is_file():
            raise FileNotFoundError(f"평가 이미지 또는 label 누락: {image}")
        key = (split, row["group"])
        groups[key].append(image.resolve())
        boxes = read_boxes(label_path(image))
        group_counts[key]["images"] += 1
        group_counts[key]["empty_images"] += int(not boxes)
        for class_id, area in boxes:
            group_counts[key][CLASS_NAMES[class_id]] += 1
            group_areas[key].append(area)

    AUDIT_DIR.mkdir(parents=True, exist_ok=True)
    model = YOLO(str(MODEL))
    output_rows: list[dict[str, object]] = []
    for (split, group), images in sorted(groups.items()):
        identifier = f"{split}_{safe_name(group)}"
        manifest = AUDIT_DIR / f"{identifier}.txt"
        manifest.write_text("\n".join(map(str, images)) + "\n", encoding="utf-8")
        config = AUDIT_DIR / f"{identifier}.yaml"
        config.write_text(
            yaml.safe_dump(
                {
                    "path": str(TWO_CLASS.resolve()),
                    "train": str(manifest.resolve()),
                    "val": str(manifest.resolve()),
                    "test": str(manifest.resolve()),
                    "nc": 2,
                    "names": CLASS_NAMES,
                },
                allow_unicode=True,
                sort_keys=False,
            ),
            encoding="utf-8",
        )
        result = model.val(
            data=str(config),
            split="val",
            imgsz=640,
            batch=32,
            workers=4,
            device="0",
            project=str(AUDIT_DIR),
            name=f"metrics_{identifier}",
            exist_ok=True,
            plots=False,
            verbose=False,
        )
        metrics = metric_values(result)
        counts = group_counts[(split, group)]
        areas = group_areas[(split, group)]
        output_rows.append(
            {
                "split": split,
                "group": group,
                "images": counts["images"],
                "empty_images": counts["empty_images"],
                "cart_boxes": counts["cart"],
                "person_boxes": counts["person"],
                "median_box_area_pct": round(statistics.median(areas) * 100, 4) if areas else "",
                "small_boxes_under_1pct": sum(area < 0.01 for area in areas),
                "precision": round(metrics["precision"], 6),
                "recall": round(metrics["recall"], 6),
                "map50": round(metrics["map50"], 6),
                "map50_95": round(metrics["map50_95"], 6),
            }
        )

    with GROUP_CSV.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(output_rows[0]))
        writer.writeheader()
        writer.writerows(output_rows)

    split_summaries = []
    for split in ("valid", "test"):
        selected = [row for row in output_rows if row["split"] == split]
        images = sum(int(row["images"]) for row in selected)
        sorted_shares = sorted((int(row["images"]) for row in selected), reverse=True)
        all_areas = [area for (row_split, _), areas in group_areas.items() if row_split == split for area in areas]
        split_summaries.append(
            {
                "split": split,
                "images": images,
                "groups": len(selected),
                "largest_group_share": sorted_shares[0] / images,
                "top_two_group_share": sum(sorted_shares[:2]) / images,
                "boxes": len(all_areas),
                "median_area": statistics.median(all_areas) if all_areas else 0.0,
                "small_share": sum(area < 0.01 for area in all_areas) / len(all_areas) if all_areas else 0.0,
            }
        )

    test_rows = sorted(
        (row for row in output_rows if row["split"] == "test"),
        key=lambda row: int(row["images"]),
        reverse=True,
    )
    lines = [
        "# LOCO cart/person 평가 split 감사",
        "",
        "## 분포",
        "",
        "| split | 이미지 | 촬영 그룹 | 최대 그룹 비중 | 상위 2개 그룹 비중 | bbox 중앙 면적 | 1% 미만 bbox 비중 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in split_summaries:
        lines.append(
            f"| {row['split']} | {row['images']:,} | {row['groups']} | "
            f"{row['largest_group_share']:.1%} | {row['top_two_group_share']:.1%} | "
            f"{row['median_area']:.2%} | {row['small_share']:.1%} |"
        )
    lines.extend(
        [
            "",
            "## Test 촬영 그룹별 성능",
            "",
            "| 촬영 그룹 | 이미지 | cart | person | mAP@50 | Recall |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in test_rows:
        lines.append(
            f"| {row['group']} | {int(row['images']):,} | {int(row['cart_boxes']):,} | "
            f"{int(row['person_boxes']):,} | {float(row['map50']):.3f} | "
            f"{float(row['recall']):.3f} |"
        )
    lines.extend(
        [
            "",
            "## 판단 기준",
            "",
            "- 수동 검수 라벨이므로 단순 annotation 누락 문제보다는 표본 대표성을 우선 확인함",
            "- 한두 촬영 그룹이 대부분을 차지하고 그룹별 성능 편차가 크면 전체 mAP가 해당 환경에 좌우됨",
            "- 이 Test는 미지 촬영 환경에 대한 난이도 평가에는 유효하지만 LOCO 전체 평균 성능으로 해석하면 안 됨",
            "- 대표 성능 산출용 Test는 그룹별 균등 표본으로 별도 구성하는 것이 적절함",
            f"- 그룹별 원자료: `{GROUP_CSV}`",
        ]
    )
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"groups={len(output_rows)}")
    print(f"report={REPORT}")


if __name__ == "__main__":
    main()
