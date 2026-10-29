"""AI-Hub 로봇 관점 주행 영상의 COCO JSON을 YOLO 형식으로 변환한다.

AI-Hub 수신본은 하나의 COCO JSON이 아니라 S_I_001~054 시퀀스마다 JSON이
따로 있다. 더 중요한 차이는 같은 category ID가 JSON마다 서로 다른 이름을 뜻할
수 있다는 점이다. 따라서 숫자 ID를 전역 클래스 번호로 간주하지 않고, 매 JSON의
``categories``에서 이름을 복원한 다음 프로젝트의 고정된 4개 클래스 번호로 바꾼다.

연속 프레임을 이미지 단위로 무작위 분할하면 거의 같은 장면이 학습과 평가에 함께
들어가 성능이 과대평가된다. 이 스크립트는 이전 Audit에서 정한 시퀀스 단위 분할을
그대로 적용한다.

* train: S_I_001~042
* valid: S_I_043~048
* test:  S_I_049~054 (AI-Hub 공식 Validation을 최종 Test로 보존)

원본이 프로젝트 외부 Downloads 폴더에 있어 샌드박스에서 하드링크를 만들 수 없다.
따라서 약 28.7 GB의 이미지를 프로젝트 내부에 독립 복사한다. 저장공간은 더 들지만
정제본을 잘못 다뤄도 원본 내용이 바뀌지 않는 방식이다. 원본 JSON과 이미지는 절대
수정하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
CLASS_NAMES = ["door", "fixed_object", "moving_object", "person"]
CLASS_ID = {name: index for index, name in enumerate(CLASS_NAMES)}


def parse_args() -> argparse.Namespace:
    """입력 원본과 독립 출력 폴더를 읽는다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="AI-Hub COCO를 시퀀스 분할 YOLO로 변환")
    parser.add_argument(
        "--source",
        type=Path,
        default=Path(r"C:\Users\RND-001\Downloads\121.로봇 관점 주행 영상 데이터"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=project_root / "data/processed/aihub_v1",
    )
    parser.add_argument("--reports", type=Path, default=project_root / "reports")
    return parser.parse_args()


def normalize_category(raw_name: str) -> str:
    """원본에서 실제 확인된 대소문자·공백·명백한 오타만 정규화한다."""

    name = " ".join(raw_name.strip().lower().split())
    if name == "movin object":
        name = "moving object"
    return name.replace(" ", "_")


def partition(path: Path) -> str:
    """경로의 공식 Training/Validation 구분을 반환한다."""

    if "1.Training" in path.parts:
        return "Training"
    if "2.Validation" in path.parts:
        return "Validation"
    raise ValueError(f"공식 partition을 찾을 수 없습니다: {path}")


def sequence(path: Path) -> str:
    """경로에서 S_I_### 시퀀스 이름을 찾는다."""

    found = next((part for part in path.parts if re.fullmatch(r"S_I_\d{3}", part)), None)
    if found is None:
        raise ValueError(f"시퀀스 이름을 찾을 수 없습니다: {path}")
    return found


def split_for(sequence_name: str) -> str:
    """서로 다른 주행 시퀀스가 split을 넘나들지 않게 고정 분할한다."""

    number = int(sequence_name.rsplit("_", 1)[1])
    if 1 <= number <= 42:
        return "train"
    if 43 <= number <= 48:
        return "valid"
    if 49 <= number <= 54:
        return "test"
    raise ValueError(f"예상하지 않은 시퀀스입니다: {sequence_name}")


def valid_bbox(bbox: Any, width: int, height: int) -> bool:
    """COCO xywh 박스가 양수이고 이미지 범위 안에 있는지 확인한다."""

    if not isinstance(bbox, list) or len(bbox) != 4:
        return False
    if not all(isinstance(value, (int, float)) for value in bbox):
        return False
    x, y, box_width, box_height = map(float, bbox)
    tolerance = 1e-6
    return (
        x >= -tolerance
        and y >= -tolerance
        and box_width > 0
        and box_height > 0
        and x + box_width <= width + tolerance
        and y + box_height <= height + tolerance
    )


def copy_image(source: Path, destination: Path) -> None:
    """프로젝트 내부에 독립 이미지 복사본을 만든다.

    원본과 출력 크기가 같은 기존 파일은 재실행 시 다시 복사하지 않는다. 크기가
    다르면 불완전한 이전 실행일 수 있으므로 조용히 덮어쓰지 않고 중단한다.
    """

    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if destination.stat().st_size == source.stat().st_size:
            return
        raise FileExistsError(f"크기가 다른 출력 파일이 이미 있습니다: {destination}")
    shutil.copy2(source, destination)


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """Excel에서 한글이 깨지지 않는 UTF-8 BOM CSV를 쓴다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0]) if rows else []
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    """실제 이미지와 JSON을 연결하고 YOLO 라벨·설정·통계를 생성한다."""

    args = parse_args()
    source = args.source.resolve()
    output = args.output.resolve()
    reports = args.reports.resolve()
    if not source.is_dir():
        raise FileNotFoundError(f"AI-Hub 원본 폴더가 없습니다: {source}")
    marker = output / ".generated_by_prepare_aihub_yolo"
    if output.exists() and not marker.is_file():
        raise FileExistsError(f"스크립트가 생성한 폴더인지 확인할 수 없습니다: {output}")
    output.mkdir(parents=True, exist_ok=True)
    marker.write_text("AI-Hub 원본을 수정하지 않는 YOLO 변환본\n", encoding="utf-8")

    json_files = sorted(source.rglob("*.json"))
    image_files = sorted(
        path for path in source.rglob("*") if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    )
    if len(json_files) != 54:
        raise ValueError(f"예상한 JSON 54개와 다릅니다: {len(json_files)}")

    # frame_000000.jpg 같은 이름은 모든 시퀀스에서 반복되므로 복합 key를 사용한다.
    images_by_key: dict[tuple[str, str, str], Path] = {}
    for image_path in image_files:
        key = (partition(image_path), sequence(image_path), image_path.name)
        if key in images_by_key:
            raise ValueError(f"같은 partition/sequence/name 이미지가 중복됩니다: {key}")
        images_by_key[key] = image_path

    split_images: Counter[str] = Counter()
    split_boxes: Counter[str] = Counter()
    split_empty: Counter[str] = Counter()
    split_classes: dict[str, Counter[str]] = defaultdict(Counter)
    sequence_rows: list[dict[str, Any]] = []
    invalid_rows: list[dict[str, Any]] = []
    linked_sources: set[Path] = set()

    for json_path in json_files:
        source_partition = partition(json_path)
        sequence_name = sequence(json_path)
        split = split_for(sequence_name)
        data = json.loads(json_path.read_text(encoding="utf-8-sig"))
        for required in ("images", "categories", "annotations"):
            if not isinstance(data.get(required), list):
                raise ValueError(f"{required}가 list가 아닙니다: {json_path}")

        local_category: dict[int, str] = {}
        for category in data["categories"]:
            category_id = category.get("id")
            name = normalize_category(str(category.get("name", "")))
            if not isinstance(category_id, int) or name not in CLASS_ID:
                raise ValueError(f"해석할 수 없는 category입니다: {json_path}: {category}")
            local_category[category_id] = name

        image_info = {item["id"]: item for item in data["images"]}
        boxes_by_image: dict[int, list[str]] = defaultdict(list)
        local_classes: Counter[str] = Counter()
        local_invalid = 0
        for annotation in data["annotations"]:
            image_id = annotation.get("image_id")
            category_id = annotation.get("category_id")
            if image_id not in image_info or category_id not in local_category:
                local_invalid += 1
                invalid_rows.append(
                    {
                        "json": str(json_path),
                        "sequence": sequence_name,
                        "annotation_id": annotation.get("id"),
                        "reason": "unknown image_id or category_id",
                        "bbox": annotation.get("bbox"),
                    }
                )
                continue
            info = image_info[image_id]
            width, height = int(info["width"]), int(info["height"])
            bbox = annotation.get("bbox")
            if not valid_bbox(bbox, width, height):
                local_invalid += 1
                invalid_rows.append(
                    {
                        "json": str(json_path),
                        "sequence": sequence_name,
                        "annotation_id": annotation.get("id"),
                        "reason": "invalid or out-of-image COCO bbox",
                        "bbox": bbox,
                    }
                )
                continue
            x, y, box_width, box_height = map(float, bbox)
            center_x = (x + box_width / 2.0) / width
            center_y = (y + box_height / 2.0) / height
            norm_width = box_width / width
            norm_height = box_height / height
            name = local_category[category_id]
            boxes_by_image[image_id].append(
                f"{CLASS_ID[name]} {center_x:.8f} {center_y:.8f} "
                f"{norm_width:.8f} {norm_height:.8f}"
            )
            local_classes[name] += 1

        for image_id, info in image_info.items():
            file_name = str(info["file_name"])
            source_image = images_by_key.get((source_partition, sequence_name, file_name))
            if source_image is None:
                raise FileNotFoundError(
                    f"JSON과 연결되는 이미지가 없습니다: {source_partition}/{sequence_name}/{file_name}"
                )
            destination_image = output / split / "images" / sequence_name / file_name
            destination_label = output / split / "labels" / sequence_name / f"{Path(file_name).stem}.txt"
            copy_image(source_image, destination_image)
            destination_label.parent.mkdir(parents=True, exist_ok=True)
            lines = boxes_by_image.get(image_id, [])
            destination_label.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
            linked_sources.add(source_image.resolve())
            split_images[split] += 1
            if not lines:
                split_empty[split] += 1

        local_box_count = sum(local_classes.values())
        split_boxes[split] += local_box_count
        split_classes[split].update(local_classes)
        sequence_rows.append(
            {
                "source_partition": source_partition,
                "sequence": sequence_name,
                "split": split,
                "images": len(image_info),
                "bboxes": local_box_count,
                "empty_images": len(image_info) - len(boxes_by_image),
                "invalid_bboxes_skipped": local_invalid,
                **{f"bbox_{name}": local_classes[name] for name in CLASS_NAMES},
            }
        )

    if len(linked_sources) != len(image_files):
        raise ValueError(
            f"원본 이미지 연결 수가 다릅니다: linked={len(linked_sources)}, physical={len(image_files)}"
        )
    expected_images = {"train": 25158, "valid": 3606, "test": 3656}
    if dict(split_images) != expected_images:
        raise ValueError(f"Audit의 split 이미지 수와 다릅니다: {dict(split_images)}")

    yaml_text = "\n".join(
        [
            "# AI-Hub 시퀀스 단위 분할. 원본을 수정하지 않는 독립 이미지 복사본입니다.",
            f"path: {output.as_posix()}",
            "train: train/images",
            "val: valid/images",
            "test: test/images",
            "nc: 4",
            "names:",
            *[f"  {index}: {name}" for index, name in enumerate(CLASS_NAMES)],
            "",
        ]
    )
    (output / "data.yaml").write_text(yaml_text, encoding="utf-8")
    write_csv(reports / "aihub_yolo_split_statistics.csv", sequence_rows)
    write_csv(reports / "aihub_yolo_invalid_bboxes.csv", invalid_rows)

    report_lines = [
        "# AI-Hub YOLO 변환 및 시퀀스 분할 결과",
        "",
        f"> 원본: `{source}`  ",
        f"> 변환본: `{output}`  ",
        "> 원본 이미지·JSON 수정 없음",
        "",
        "## 분할 통계",
        "",
        "| split | 시퀀스 | 이미지 | bbox | bbox 없는 이미지 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    sequence_count = Counter(row["split"] for row in sequence_rows)
    for split in ("train", "valid", "test"):
        report_lines.append(
            f"| {split} | {sequence_count[split]:,} | {split_images[split]:,} | "
            f"{split_boxes[split]:,} | {split_empty[split]:,} |"
        )
    report_lines.extend(
        [
            "",
            "## 클래스별 bbox",
            "",
            "| split | door | fixed_object | moving_object | person |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for split in ("train", "valid", "test"):
        values = split_classes[split]
        report_lines.append(
            f"| {split} | {values['door']:,} | {values['fixed_object']:,} | "
            f"{values['moving_object']:,} | {values['person']:,} |"
        )
    report_lines.extend(
        [
            "",
            f"- 범위를 벗어나거나 유효하지 않아 제외한 bbox: {len(invalid_rows):,}건",
            "- 각 JSON의 category ID를 해당 파일의 categories로 해석한 뒤 이름 기준으로 통합",
            "- 거의 같은 연속 프레임이 split 사이에 섞이지 않도록 시퀀스 단위 분할",
            "- fixed/moving object는 세부 물체가 섞인 AI-Hub 원본 의미를 그대로 유지",
            "",
        ]
    )
    (reports / "aihub_yolo_preparation_report.md").write_text(
        "\n".join(report_lines), encoding="utf-8"
    )
    print("\n".join(report_lines))


if __name__ == "__main__":
    main()
