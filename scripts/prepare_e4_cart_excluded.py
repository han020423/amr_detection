"""E3 선별 통합본에서 ``cart``만 제외한 E4 데이터셋을 준비한다.

E3 ``selected_1000``은 Addverb 7개 클래스와 LOCO의 ``stillage``,
``small_load_carrier``를 합친 9-class 데이터셋이다. 이번 실험에서는 현장 요구가
불명확하고 표본이 적은 Addverb ``cart``만 제거하고 나머지 8개 클래스는 유지한다.

객체 탐지에서 annotation을 삭제한 객체는 배경으로 학습된다. 이는 cart를 최종
탐지 대상에서 제외한다는 이번 결정과 일치한다. 반면 LOCO의 두 전용 클래스까지
삭제하면 해당 객체가 대량으로 배경 처리되므로, 요청 범위를 넘어 임의로 제거하지
않는다.

E3 학습 manifest에는 cart 불균형 보정을 위한 동일 이미지 반복 항목이 있다.
cart를 제거한 뒤에도 이를 유지하면 같은 cart 배경을 과도하게 반복하게 되므로
경로가 같은 항목은 한 번만 남긴다. validation/test의 촬영 구간 분리는 그대로
보존하며, 원본 이미지와 label은 절대 수정하지 않는다.

새 데이터셋의 이미지는 저장 공간을 아끼기 위해 Windows hard link로 연결하고,
변환 label만 새로 작성한다. hard link를 만들 수 없는 파일시스템에서는 복사본을
사용한다. 어떤 경우에도 원본 파일 내용에는 쓰지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import os
import shutil
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable

import yaml


SOURCE_CLASSES = [
    "AMR",
    "cart",
    "forklift",
    "ladder",
    "pallet",
    "palletjack",
    "person",
    "stillage",
    "small_load_carrier",
]
TARGET_CLASSES = [name for name in SOURCE_CLASSES if name != "cart"]
CART_ID = SOURCE_CLASSES.index("cart")


@dataclass
class SplitStatistics:
    """한 split에서 cart 제거 전후를 설명하는 집계값."""

    source_entries: int = 0
    unique_images: int = 0
    repeated_entries_removed: int = 0
    cart_images: int = 0
    cart_only_images: int = 0
    cart_with_other_classes: int = 0
    cart_boxes_removed: int = 0
    remaining_boxes: int = 0
    hard_links: int = 0
    copied_images: int = 0


def parse_args() -> argparse.Namespace:
    """입출력 경로를 프로젝트 내부의 실제 E3 산출물에 맞춰 정의한다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="cart 제외 E4 데이터셋 준비")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument(
        "--output-root",
        type=Path,
        default=project_root / "data/processed/e4_cart_excluded",
    )
    return parser.parse_args()


def read_manifest(path: Path) -> list[Path]:
    """YOLO 이미지 manifest를 읽고 빈 줄을 제외한 실제 경로를 반환한다."""

    if not path.is_file():
        raise FileNotFoundError(f"manifest가 없습니다: {path}")
    rows = [Path(line.strip()) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    missing = [row for row in rows if not row.is_file()]
    if missing:
        raise FileNotFoundError(f"manifest 이미지가 없습니다: {missing[0]}")
    return rows


def unique_paths(paths: Iterable[Path]) -> list[Path]:
    """대소문자를 구분하지 않는 Windows 경로 기준으로 최초 항목만 보존한다."""

    seen: set[str] = set()
    result: list[Path] = []
    for path in paths:
        key = os.path.normcase(str(path.resolve()))
        if key not in seen:
            seen.add(key)
            result.append(path.resolve())
    return result


def label_path_for_image(image_path: Path) -> Path:
    """Ultralytics 규칙대로 ``images``와 나란한 ``labels`` 경로를 찾는다."""

    if image_path.parent.name.lower() != "images":
        raise ValueError(f"images/labels 구조가 아닌 이미지입니다: {image_path}")
    return image_path.parent.parent / "labels" / f"{image_path.stem}.txt"


def transform_label(label_path: Path) -> tuple[list[str], Counter[int], int]:
    """cart 행을 제거하고 뒤쪽 class ID를 한 칸 당긴다.

    bbox 좌표는 기존 Audit과 학습에서 검증된 값을 그대로 보존한다. 클래스 ID만
    실제 이름 배열을 통해 다시 결정해 숫자 순서를 추측하지 않는다.
    """

    if not label_path.is_file():
        raise FileNotFoundError(f"이미지와 대응하는 label이 없습니다: {label_path}")
    output: list[str] = []
    source_counts: Counter[int] = Counter()
    removed = 0
    for line_number, raw_line in enumerate(label_path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        parts = stripped.split()
        if len(parts) != 5:
            raise ValueError(f"YOLO label 열 수 오류: {label_path}:{line_number}")
        class_id = int(parts[0])
        if class_id < 0 or class_id >= len(SOURCE_CLASSES):
            raise ValueError(f"class ID 범위 오류: {label_path}:{line_number} -> {class_id}")
        coordinates = [float(value) for value in parts[1:]]
        if any(value < 0.0 or value > 1.0 for value in coordinates) or coordinates[2] <= 0 or coordinates[3] <= 0:
            raise ValueError(f"bbox 좌표 범위 오류: {label_path}:{line_number}")
        source_counts[class_id] += 1
        if class_id == CART_ID:
            removed += 1
            continue
        class_name = SOURCE_CLASSES[class_id]
        target_id = TARGET_CLASSES.index(class_name)
        output.append(" ".join([str(target_id), *parts[1:]]))
    return output, source_counts, removed


def link_or_copy(source: Path, destination: Path) -> str:
    """원본에 쓰지 않는 hard link를 우선 만들고 불가능하면 파일을 복사한다."""

    if destination.exists():
        if destination.stat().st_size != source.stat().st_size:
            raise FileExistsError(f"기존 출력 이미지 크기가 원본과 다릅니다: {destination}")
        return "existing"
    try:
        os.link(source, destination)
        return "hard_link"
    except OSError:
        shutil.copy2(source, destination)
        return "copy"


def prepare_split(split: str, source_paths: list[Path], output_root: Path) -> SplitStatistics:
    """한 split의 이미지 연결, label 변환과 manifest 작성을 수행한다."""

    statistics = SplitStatistics(source_entries=len(source_paths))
    paths = unique_paths(source_paths)
    statistics.unique_images = len(paths)
    statistics.repeated_entries_removed = len(source_paths) - len(paths)

    image_dir = output_root / split / "images"
    label_dir = output_root / split / "labels"
    image_dir.mkdir(parents=True, exist_ok=True)
    label_dir.mkdir(parents=True, exist_ok=True)

    manifest_rows: list[str] = []
    used_names: dict[str, Path] = {}
    for index, source_image in enumerate(paths, start=1):
        # Addverb와 LOCO가 우연히 같은 파일명을 가지면 잘못된 label이 연결될 수
        # 있으므로 조용히 덮어쓰지 않고 즉시 중단한다.
        name_key = source_image.name.lower()
        previous = used_names.get(name_key)
        if previous is not None and previous != source_image:
            raise ValueError(f"출력 파일명 충돌: {previous} / {source_image}")
        used_names[name_key] = source_image

        output_image = image_dir / source_image.name
        output_label = label_dir / f"{source_image.stem}.txt"
        lines, source_counts, removed = transform_label(label_path_for_image(source_image))

        if removed:
            statistics.cart_images += 1
            statistics.cart_boxes_removed += removed
            if sum(source_counts.values()) == removed:
                statistics.cart_only_images += 1
            else:
                statistics.cart_with_other_classes += 1
        statistics.remaining_boxes += len(lines)

        method = link_or_copy(source_image, output_image)
        if method == "hard_link":
            statistics.hard_links += 1
        elif method == "copy":
            statistics.copied_images += 1
        output_label.write_text(("\n".join(lines) + "\n") if lines else "", encoding="utf-8")
        manifest_rows.append(str(output_image.resolve()))

        if index % 2000 == 0 or index == len(paths):
            print(f"[E4 준비] {split}: {index:,}/{len(paths):,}장", flush=True)

    (output_root / f"{split}.txt").write_text("\n".join(manifest_rows) + "\n", encoding="utf-8")
    return statistics


def write_report(path: Path, statistics: dict[str, SplitStatistics], output_root: Path) -> None:
    """cart 제거와 manifest 중복 제거 근거를 사람이 읽을 수 있게 기록한다."""

    lines = [
        "# E4 cart 제외 데이터 준비 결과",
        "",
        f"> 생성 시각: {datetime.now().astimezone().isoformat(timespec='seconds')}  ",
        "> 기준: E3 selected_1000의 촬영 구간 분리 유지",
        "",
        "## 클래스 구성",
        "",
        f"- 제외: `cart`",
        f"- 유지({len(TARGET_CLASSES)}개): {', '.join(TARGET_CLASSES)}",
        "- LOCO `stillage`, `small_load_carrier`는 요청 범위가 아니므로 유지",
        "",
        "## split별 변환 결과",
        "",
        "| split | 원본 manifest 항목 | 고유 이미지 | 반복 제거 | cart 이미지 | cart-only | cart+다른 클래스 | 제거 bbox | 남은 bbox |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for split in ("train", "valid", "test"):
        row = statistics[split]
        lines.append(
            f"| {split} | {row.source_entries} | {row.unique_images} | "
            f"{row.repeated_entries_removed} | {row.cart_images} | {row.cart_only_images} | "
            f"{row.cart_with_other_classes} | {row.cart_boxes_removed} | {row.remaining_boxes} |"
        )
    lines.extend(
        [
            "",
            "## 처리 원칙",
            "",
            "- cart와 함께 나온 이미지는 유지하고 cart 행만 제거",
            "- cart-only 이미지는 의도적인 배경(negative) 이미지로 유지",
            "- E2B의 cart oversampling으로 생긴 동일 경로 반복은 train에서 제거",
            "- validation/test 촬영 group과 이미지 구성은 바꾸지 않음",
            "- 원본 및 기존 processed 데이터는 수정하지 않음",
            f"- 새 데이터셋: `{output_root.resolve()}`",
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_statistics_csv(path: Path, statistics: dict[str, SplitStatistics]) -> None:
    """후속 비교에서 재사용할 split 통계를 CSV로 저장한다."""

    fieldnames = ["split", *SplitStatistics.__dataclass_fields__.keys()]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)
        writer.writeheader()
        for split, row in statistics.items():
            writer.writerow({"split": split, **row.__dict__})


def main() -> None:
    """E3 manifest를 읽어 독립적인 8-class E4 데이터셋을 만든다."""

    args = parse_args()
    project_root = args.project_root.resolve()
    output_root = args.output_root.resolve()
    e3_root = project_root / "data/processed/e3_experiments"

    source_manifests = {
        "train": e3_root / "manifests/selected_1000_train.txt",
        "valid": project_root / "data/processed/addverb_v2_grouped/valid.txt",
        "test": project_root / "data/processed/addverb_v2_grouped/test.txt",
    }
    statistics = {
        split: prepare_split(split, read_manifest(path), output_root)
        for split, path in source_manifests.items()
    }

    config = {
        "path": str(output_root),
        "train": str((output_root / "train.txt").resolve()),
        "val": str((output_root / "valid.txt").resolve()),
        "test": str((output_root / "test.txt").resolve()),
        "nc": len(TARGET_CLASSES),
        "names": TARGET_CLASSES,
    }
    (output_root / "data.yaml").write_text(
        "# E4: E3 selected_1000에서 cart만 제외한 8-class 데이터셋\n"
        + yaml.safe_dump(config, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    reports = project_root / "reports"
    write_statistics_csv(reports / "e4_cart_excluded_statistics.csv", statistics)
    write_report(reports / "e4_cart_excluded_preparation.md", statistics, output_root)
    print(f"[E4 준비 완료] {output_root}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"[E4 준비 오류] {error}", file=sys.stderr, flush=True)
        raise
