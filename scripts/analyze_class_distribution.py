"""현재 확보한 데이터셋의 클래스 분포와 split/subset 편중을 분석한다.

분석 대상은 실제 annotation이 존재하는 세 버전이다.

* LOCO 원본: COCO JSON에 등록된 이미지와 subset-1~5
* Addverb 원본: 원본 YOLO train/valid/test
* Addverb 정제본: 정확 중복 285장을 제외한 YOLO train/valid/test

LOCO 폴더의 JSON 미등록 이미지 496장은 어떤 클래스 annotation도 연결할 수 없으므로
클래스 분포 분모에서 제외하고 별도 주의사항으로 기록한다. 이 스크립트는 LOCO와
Addverb 전용이며 AI-Hub는 별도 Dataset Audit 보고서에서 집계한다. 원본과 정제본 annotation을 읽기만 하며
학습, class ID 변환, oversampling 같은 데이터 변경은 수행하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from audit_datasets import AuditError, IMAGE_EXTENSIONS, parse_data_yaml_names


YOLO_SPLITS = ("train", "valid", "test")
REPORT_START = "<!-- CLASS_DISTRIBUTION_START -->"
REPORT_END = "<!-- CLASS_DISTRIBUTION_END -->"


def parse_args() -> argparse.Namespace:
    """프로젝트 위치를 기준으로 분석 대상과 보고서 경로를 구성한다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="AMR 데이터셋 클래스 분포 분석")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument("--loco-root", type=Path)
    parser.add_argument("--addverb-raw-root", type=Path)
    parser.add_argument("--addverb-processed-root", type=Path)
    parser.add_argument("--reports-dir", type=Path)
    return parser.parse_args()


def resolve_paths(args: argparse.Namespace) -> dict[str, Path]:
    """하드코딩 없이 기본 경로 또는 CLI 인자를 절대 경로로 만든다."""

    project_root = args.project_root.expanduser().resolve()
    return {
        "project_root": project_root,
        "loco": (args.loco_root or project_root / "loco").expanduser().resolve(),
        "addverb_raw": (args.addverb_raw_root or project_root / "Warehouse_v1i").expanduser().resolve(),
        "addverb_processed": (
            args.addverb_processed_root or project_root / "data" / "processed" / "addverb_v1"
        ).expanduser().resolve(),
        "reports": (args.reports_dir or project_root / "reports").expanduser().resolve(),
    }


def empty_distribution(
    dataset_version: str,
    dataset_name: str,
    root: Path,
    class_names: dict[int, str],
) -> dict[str, Any]:
    """COCO와 YOLO 분석 결과가 공유하는 최소 자료구조를 만든다."""

    return {
        "dataset_version": dataset_version,
        "dataset": dataset_name,
        "root": root,
        "class_names": class_names,
        "partition_images": Counter(),
        "partition_bboxes": Counter(),
        "bbox_counts": Counter(),
        "image_ids_by_class": defaultdict(set),
        "partition_bbox_counts": Counter(),
        "partition_image_ids_by_class": defaultdict(set),
    }


def analyze_loco(root: Path) -> dict[str, Any]:
    """LOCO COCO JSON을 읽어 전체 및 subset별 클래스 분포를 센다.

    이미지 파일명은 서로 다른 촬영 폴더에서 겹칠 수 있으므로 고유 ``image_id``를
    이미지 집합 계산에 사용한다. JSON에 없는 물리 이미지는 class를 알 수 없어서
    여기서는 포함하지 않는다.
    """

    annotation_path = root / "loco-all-v1.json"
    if not annotation_path.is_file():
        raise AuditError(f"LOCO annotation이 없습니다: {annotation_path}")
    with annotation_path.open(encoding="utf-8") as stream:
        data = json.load(stream)
    class_names = {int(category["id"]): str(category["name"]) for category in data["categories"]}
    result = empty_distribution("loco_raw", "LOCO 원본", root, class_names)

    partition_by_image_id: dict[int, str] = {}
    for image_info in data["images"]:
        image_id = int(image_info["id"])
        path_text = str(image_info.get("path", "")).replace("\\", "/")
        partition = next((part for part in path_text.split("/") if part.startswith("subset-")), "unknown")
        partition_by_image_id[image_id] = partition
        result["partition_images"][partition] += 1

    for annotation in data["annotations"]:
        image_id = int(annotation["image_id"])
        class_id = int(annotation["category_id"])
        if image_id not in partition_by_image_id or class_id not in class_names:
            raise AuditError(f"LOCO annotation 연결 오류: annotation_id={annotation.get('id')}")
        partition = partition_by_image_id[image_id]
        result["bbox_counts"][class_id] += 1
        result["image_ids_by_class"][class_id].add(image_id)
        result["partition_bboxes"][partition] += 1
        result["partition_bbox_counts"][(partition, class_id)] += 1
        result["partition_image_ids_by_class"][(partition, class_id)].add(image_id)
    result["partitions"] = sorted(result["partition_images"], key=lambda value: int(value.split("-")[-1]))
    return result


def collect_yolo_images(root: Path, split: str) -> list[Path]:
    """YOLO split의 실제 이미지 파일을 확장자 기준으로 정렬한다."""

    image_dir = root / split / "images"
    if not image_dir.is_dir():
        raise AuditError(f"이미지 split 폴더가 없습니다: {image_dir}")
    return sorted(
        path for path in image_dir.iterdir() if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )


def analyze_yolo(root: Path, dataset_version: str, dataset_name: str) -> dict[str, Any]:
    """Addverb YOLO label을 읽어 전체와 split별 클래스 분포를 계산한다.

    같은 이미지에 같은 클래스 bbox가 여러 개 있어도 클래스 포함 이미지 수는 한 번만
    센다. bbox 비율은 전체 annotation의 학습 빈도를, 이미지 비율은 해당 클래스를 볼
    기회의 빈도를 보여주므로 두 값을 함께 기록한다.
    """

    yaml_files = sorted((*root.glob("*.yaml"), *root.glob("*.yml")))
    if len(yaml_files) != 1:
        raise AuditError(f"data.yaml을 하나로 결정할 수 없습니다: {root}")
    ordered_names = parse_data_yaml_names(yaml_files[0])
    class_names = dict(enumerate(ordered_names))
    result = empty_distribution(dataset_version, dataset_name, root, class_names)

    for split in YOLO_SPLITS:
        images = collect_yolo_images(root, split)
        result["partition_images"][split] = len(images)
        for image_path in images:
            label_path = root / split / "labels" / f"{image_path.stem}.txt"
            if not label_path.is_file():
                raise AuditError(f"이미지와 연결되는 label이 없습니다: {image_path}")
            classes_in_image = set()
            for line_number, raw_line in enumerate(label_path.read_text(encoding="utf-8-sig").splitlines(), start=1):
                if not raw_line.strip():
                    continue
                fields = raw_line.split()
                if len(fields) != 5:
                    raise AuditError(f"YOLO 필드가 5개가 아닙니다: {label_path}:{line_number}")
                try:
                    class_id = int(fields[0])
                except ValueError as error:
                    raise AuditError(f"class_id 해석 실패: {label_path}:{line_number}") from error
                if class_id not in class_names:
                    raise AuditError(f"정의되지 않은 class_id={class_id}: {label_path}:{line_number}")
                result["bbox_counts"][class_id] += 1
                result["partition_bboxes"][split] += 1
                result["partition_bbox_counts"][(split, class_id)] += 1
                classes_in_image.add(class_id)
            for class_id in classes_in_image:
                # 파일 절대 경로는 dataset 전체에서 고유하므로 image ID 역할로 사용한다.
                result["image_ids_by_class"][class_id].add(image_path)
                result["partition_image_ids_by_class"][(split, class_id)].add(image_path)
    result["partitions"] = list(YOLO_SPLITS)
    return result


def build_distribution_rows(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """전체와 partition별 분포를 동일한 CSV 열로 펼친다."""

    rows = []
    for result in results:
        for partition in ["total", *result["partitions"]]:
            if partition == "total":
                total_images = sum(result["partition_images"].values())
                total_bboxes = sum(result["bbox_counts"].values())
            else:
                total_images = result["partition_images"][partition]
                total_bboxes = result["partition_bboxes"][partition]
            for class_id, class_name in result["class_names"].items():
                if partition == "total":
                    bbox_count = result["bbox_counts"][class_id]
                    class_image_count = len(result["image_ids_by_class"][class_id])
                else:
                    bbox_count = result["partition_bbox_counts"][(partition, class_id)]
                    class_image_count = len(result["partition_image_ids_by_class"][(partition, class_id)])
                rows.append(
                    {
                        "dataset_version": result["dataset_version"],
                        "dataset": result["dataset"],
                        "source_root": str(result["root"]),
                        "partition": partition,
                        "class_id": class_id,
                        "class_name": class_name,
                        "bbox_count": bbox_count,
                        "bbox_share_pct": round(100 * bbox_count / total_bboxes, 4) if total_bboxes else 0,
                        "class_image_count": class_image_count,
                        "class_image_share_pct": round(100 * class_image_count / total_images, 4) if total_images else 0,
                        "bbox_per_positive_image": round(bbox_count / class_image_count, 4) if class_image_count else 0,
                        "partition_total_bboxes": total_bboxes,
                        "partition_total_images": total_images,
                    }
                )
    return rows


def build_summary_rows(results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """데이터셋 버전별 지배 클래스와 최대/최소 불균형을 요약한다."""

    rows = []
    for result in results:
        nonzero = [(class_id, count) for class_id, count in result["bbox_counts"].items() if count > 0]
        dominant_id, dominant_count = max(nonzero, key=lambda item: item[1])
        minority_id, minority_count = min(nonzero, key=lambda item: item[1])
        total_bboxes = sum(result["bbox_counts"].values())
        rows.append(
            {
                "dataset_version": result["dataset_version"],
                "dataset": result["dataset"],
                "annotated_image_count": sum(result["partition_images"].values()),
                "bbox_count": total_bboxes,
                "class_count": len(result["class_names"]),
                "dominant_class": result["class_names"][dominant_id],
                "dominant_bbox_count": dominant_count,
                "dominant_bbox_share_pct": round(100 * dominant_count / total_bboxes, 4),
                "minority_class": result["class_names"][minority_id],
                "minority_bbox_count": minority_count,
                "minority_bbox_share_pct": round(100 * minority_count / total_bboxes, 4),
                "max_min_bbox_ratio": round(dominant_count / minority_count, 4),
            }
        )
    return rows


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """CSV를 Excel에서도 한글이 깨지지 않는 UTF-8 BOM으로 저장한다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def render_distribution_chart(result: dict[str, Any], output_path: Path) -> None:
    """전체 bbox 비율을 비교하는 단순 수평 막대 그림을 만든다."""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    width = 1000
    row_height = 62
    top = 90
    height = top + row_height * len(result["class_names"]) + 50
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=16)
    title_font = ImageFont.load_default(size=22)
    draw.text((35, 25), f"{result['dataset_version']} - bbox class distribution", fill="#111827", font=title_font)
    total = sum(result["bbox_counts"].values())
    maximum = max(result["bbox_counts"].values())
    bar_left, bar_width = 260, 600
    ordered = sorted(result["class_names"], key=lambda class_id: result["bbox_counts"][class_id], reverse=True)
    for row_index, class_id in enumerate(ordered):
        name = result["class_names"][class_id]
        count = result["bbox_counts"][class_id]
        share = 100 * count / total if total else 0
        y = top + row_index * row_height
        draw.text((35, y + 10), f"[{class_id}] {name}", fill="#111827", font=font)
        draw.rounded_rectangle((bar_left, y + 6, bar_left + bar_width, y + 34), radius=5, fill="#e5e7eb")
        current_width = max(2, round(bar_width * count / maximum)) if count else 0
        draw.rounded_rectangle((bar_left, y + 6, bar_left + current_width, y + 34), radius=5, fill="#2563eb")
        draw.text((bar_left + bar_width + 18, y + 10), f"{count:,} ({share:.2f}%)", fill="#111827", font=font)
    image.save(output_path)


def markdown_table(headers: list[str], rows: list[list[Any]]) -> str:
    """분포 보고서의 표를 Markdown 문자열로 만든다."""

    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines.extend("| " + " | ".join(str(value) for value in row) + " |" for row in rows)
    return "\n".join(lines)


def build_report_section(
    results: list[dict[str, Any]],
    distribution_rows: list[dict[str, Any]],
    summary_rows: list[dict[str, Any]],
) -> str:
    """전체 및 partition별 수치와 해석을 포함한 보고서 절을 만든다."""

    sections = []
    for result in results:
        total_rows = [
            row
            for row in distribution_rows
            if row["dataset_version"] == result["dataset_version"] and row["partition"] == "total"
        ]
        total_rows.sort(key=lambda row: int(row["bbox_count"]), reverse=True)
        overall_table = markdown_table(
            ["ID", "클래스", "bbox", "bbox 비율", "포함 이미지", "이미지 비율", "양성 이미지당 bbox"],
            [
                [
                    row["class_id"],
                    row["class_name"],
                    f"{int(row['bbox_count']):,}",
                    f"{float(row['bbox_share_pct']):.2f}%",
                    f"{int(row['class_image_count']):,}",
                    f"{float(row['class_image_share_pct']):.2f}%",
                    f"{float(row['bbox_per_positive_image']):.2f}",
                ]
                for row in total_rows
            ],
        )
        class_ids = list(result["class_names"])
        partition_table = markdown_table(
            ["partition", *[result["class_names"][class_id] for class_id in class_ids], "전체 bbox"],
            [
                [
                    partition,
                    *[result["partition_bbox_counts"][(partition, class_id)] for class_id in class_ids],
                    result["partition_bboxes"][partition],
                ]
                for partition in result["partitions"]
            ],
        )
        summary = next(row for row in summary_rows if row["dataset_version"] == result["dataset_version"])
        sections.append(
            f"### {result['dataset']}\n\n"
            f"{overall_table}\n\n"
            f"최다 클래스는 `{summary['dominant_class']}` {summary['dominant_bbox_share_pct']:.2f}%, "
            f"최소 클래스는 `{summary['minority_class']}` {summary['minority_bbox_share_pct']:.2f}%이며 "
            f"bbox 최대/최소 비율은 {summary['max_min_bbox_ratio']:.2f}:1이다.\n\n"
            f"{partition_table}"
        )

    raw_summary = next(row for row in summary_rows if row["dataset_version"] == "addverb_raw")
    processed_summary = next(row for row in summary_rows if row["dataset_version"] == "addverb_processed")
    loco_result = next(result for result in results if result["dataset_version"] == "loco_raw")
    processed_result = next(result for result in results if result["dataset_version"] == "addverb_processed")
    loco_id_by_name = {name: class_id for class_id, name in loco_result["class_names"].items()}
    processed_id_by_name = {name: class_id for class_id, name in processed_result["class_names"].items()}
    processed_total = processed_summary["bbox_count"]
    removed_bbox = raw_summary["bbox_count"] - processed_total
    report = f"""{REPORT_START}
## 클래스 분포 분석

> 갱신 시각: {datetime.now().astimezone().isoformat(timespec='seconds')}  
> 대상: LOCO 원본, Addverb 원본, Addverb 정확 중복 제거 정제본  
> AI-Hub: 이 LOCO/Addverb 전용 분석에서는 제외하며 `aihub_audit_report.md`에서 별도 집계

{chr(10).join(sections)}

### 해석

- LOCO는 `pallet` 비중이 매우 높고 `forklift`가 매우 적어 Addverb와 함께 사용하지 않더라도 단독 학습 시 강한 불균형 대응이 필요하다.
- LOCO의 환경별 편차도 크다. `small_load_carrier`는 subset-4에 {loco_result['partition_bbox_counts'][('subset-4', loco_id_by_name['small_load_carrier'])]:,}개이고, `stillage`는 subset-5에 {loco_result['partition_bbox_counts'][('subset-5', loco_id_by_name['stillage'])]:,}개뿐이며, `forklift`는 subset-1에 {loco_result['partition_bbox_counts'][('subset-1', loco_id_by_name['forklift'])]:,}개뿐이다.
- Addverb는 pallet/forklift/person/palletjack 네 클래스가 비교적 비슷하지만 `cart`가 1% 미만으로 가장 부족하다.
- Addverb 정제본 test의 bbox는 `cart` {processed_result['partition_bbox_counts'][('test', processed_id_by_name['cart'])]:,}개, `ladder` {processed_result['partition_bbox_counts'][('test', processed_id_by_name['ladder'])]:,}개, `AMR` {processed_result['partition_bbox_counts'][('test', processed_id_by_name['AMR'])]:,}개뿐이다. 현재 test에서 이 클래스들의 AP/Recall은 표본 수가 작아 변동성이 클 수 있다.
- 정확 중복 제거로 Addverb bbox {removed_bbox:,}개가 제외됐지만 클래스별 비율은 거의 변하지 않았다. 정제본의 분포가 원본과 구조적으로 같다는 뜻이다.
- 클래스 포함 이미지 비율은 한 이미지에 여러 클래스가 함께 등장하므로 합계가 100%가 되지 않는다.
- 현재 Addverb 정제본은 원본 이름 `AMR`, `palletjack`과 원본 ID를 유지한다. taxonomy 승인 전이므로 `amr`, `pallet_jack` 변환은 아직 하지 않았다.
- 수치 분포만으로 일반화 가능성을 판단할 수 없다. 특히 `cart`가 여러 촬영 시퀀스와 환경에 분산되어 있는지 다음 split/유사 프레임 검사에서 확인해야 한다.
{REPORT_END}"""
    return report


def update_project_report(path: Path, section: str) -> None:
    """기존 프로젝트 보고서의 같은 marker 절을 교체하거나 끝에 추가한다."""

    if not path.is_file():
        raise AuditError(f"기존 project_report.md가 없습니다: {path}")
    text = path.read_text(encoding="utf-8")
    if REPORT_START in text and REPORT_END in text:
        before = text.split(REPORT_START, 1)[0].rstrip()
        after = text.split(REPORT_END, 1)[1].lstrip()
        updated = before + "\n\n" + section + "\n\n" + after
    else:
        updated = text.rstrip() + "\n\n" + section + "\n"
    path.write_text(updated, encoding="utf-8")


def main() -> int:
    """세 데이터 버전을 분석하고 CSV, 차트, Markdown 보고서를 갱신한다."""

    args = parse_args()
    paths = resolve_paths(args)
    results = [
        analyze_loco(paths["loco"]),
        analyze_yolo(paths["addverb_raw"], "addverb_raw", "Addverb 원본"),
        analyze_yolo(paths["addverb_processed"], "addverb_processed", "Addverb 정제본"),
    ]
    distribution_rows = build_distribution_rows(results)
    summary_rows = build_summary_rows(results)
    reports_dir = paths["reports"]
    write_csv(reports_dir / "class_distribution.csv", distribution_rows)
    write_csv(reports_dir / "class_distribution_summary.csv", summary_rows)
    chart_dir = reports_dir / "figures" / "class_distribution"
    for result in results:
        render_distribution_chart(result, chart_dir / f"{result['dataset_version']}_bbox.png")
    section = build_report_section(results, distribution_rows, summary_rows)
    (reports_dir / "class_distribution_report.md").write_text(
        "# 데이터셋 클래스 분포 보고서\n\n" + section + "\n",
        encoding="utf-8",
    )
    update_project_report(reports_dir / "project_report.md", section)

    print(f"분포 보고서: {reports_dir / 'class_distribution_report.md'}")
    for summary in summary_rows:
        print(
            f"{summary['dataset']}: images={summary['annotated_image_count']:,}, "
            f"bbox={summary['bbox_count']:,}, dominant={summary['dominant_class']} "
            f"({summary['dominant_bbox_share_pct']:.2f}%), minority={summary['minority_class']} "
            f"({summary['minority_bbox_share_pct']:.2f}%), ratio={summary['max_min_bbox_ratio']:.2f}:1"
        )
    print("원본/정제본 수정 및 학습은 수행하지 않았습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
