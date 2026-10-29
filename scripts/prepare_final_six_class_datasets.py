"""기존 검증 완료 데이터셋을 최종 6-class YOLO 형식으로 변환한다.

사용자가 확정한 최종 클래스는 ``AMR, cart, forklift, pallet, palletjack,
person``이다. 이 스크립트는 기존 7-class/8-class 실험 결과를 수정하지 않고
``data/processed/final_six_class``에 새 데이터셋 세 개를 만든다.

데이터셋별 입력과 차이는 다음과 같다.

* Addverb: 촬영 묶음 누수를 제거한 ``addverb_v2_grouped``의 manifest를
  그대로 사용한다. 기존 class 3 ladder 박스만 버리고 뒤쪽 ID를 당긴다.
* AI-Hub: CVAT에서 사람이 확정한 Seed v5의 고유 이미지 450장만 사용한다.
  반복 학습용 ``train.txt``에는 같은 이미지와 Addverb replay가 섞여 있으므로
  절대 입력으로 쓰지 않고 실제 ``images/<split>`` 폴더를 읽는다.
* LOCO: 사람 Missing Annotation 후보 1,566장을 제외하고 5초 구간별 대표본을
  만든 E4R 결과에서 LOCO 파일만 가져온다. forklift, pallet, palletjack만
  보존하고 stillage와 small_load_carrier는 최종 탐지 대상이 아니므로 버린다.

이미지는 다시 인코딩하거나 수정하지 않는다. 같은 NTFS 볼륨에서는 새 경로에
하드링크를 만들어 디스크 사용량을 줄이고, 지원되지 않는 환경에서만 독립 복사로
대체한다. 라벨은 항상 새 파일로 기록하므로 원본 annotation은 변경되지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import os
import shutil
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


FINAL_CLASSES = {
    0: "AMR",
    1: "cart",
    2: "forklift",
    3: "pallet",
    4: "palletjack",
    5: "person",
}

# Addverb와 AI-Hub 검수본은 같은 기존 7-class ID를 사용한다. ladder를 None으로
# 두면 해당 박스만 제거되고 이미지와 다른 객체 annotation은 그대로 유지된다.
SEVEN_TO_SIX = {0: 0, 1: 1, 2: 2, 3: None, 4: 3, 5: 4, 6: 5}

# E4R LOCO 보조셋은 8-class 통합 순서를 사용했다. LOCO가 실제로 제공하는
# forklift/pallet/palletjack만 공통 클래스로 옮기고 비대상 물류함은 제거한다.
LOCO_E4R_TO_SIX = {1: 2, 3: 3, 4: 4, 6: None, 7: None}

SOURCE_CLASS_NAMES = {
    "addverb": {
        0: "AMR", 1: "cart", 2: "forklift", 3: "ladder", 4: "pallet",
        5: "palletjack", 6: "person",
    },
    "aihub_reviewed": {
        0: "AMR", 1: "cart", 2: "forklift", 3: "ladder", 4: "pallet",
        5: "palletjack", 6: "person",
    },
    "loco_safe": {
        1: "forklift", 3: "pallet", 4: "palletjack", 6: "stillage",
        7: "small_load_carrier",
    },
}


@dataclass(frozen=True)
class SourceRecord:
    """변환 전 이미지와 대응 YOLO 라벨의 실제 경로를 보관한다."""

    dataset: str
    split: str
    image_path: Path
    label_path: Path


def parse_args() -> argparse.Namespace:
    """경로는 CLI로 바꿀 수 있게 해 다른 PC에서도 재현 가능하게 한다."""

    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="최종 6-class 데이터셋 생성")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--addverb", type=Path, default=Path("data/processed/addverb_v2_grouped")
    )
    parser.add_argument(
        "--aihub", type=Path, default=Path("data/processed/aihub_seed_v5")
    )
    parser.add_argument(
        "--loco",
        type=Path,
        default=Path("data/processed/e4r_clean_cart_excluded"),
    )
    parser.add_argument(
        "--taxonomy",
        type=Path,
        default=Path("configs/taxonomy_addverb_v2_no_ladder.yaml"),
    )
    parser.add_argument(
        "--output", type=Path, default=Path("data/processed/final_six_class")
    )
    parser.add_argument(
        "--report", type=Path, default=Path("reports/final_six_class_preparation.md")
    )
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    """상대경로는 프로젝트 루트 기준으로 해석한다."""

    return path.resolve() if path.is_absolute() else (root / path).resolve()


def label_path_from_image(image_path: Path) -> Path:
    """YOLO 표준 ``images`` 경로를 같은 위치의 ``labels`` 경로로 바꾼다."""

    parts = list(image_path.parts)
    positions = [index for index, part in enumerate(parts) if part == "images"]
    if not positions:
        raise ValueError(f"images 폴더를 찾지 못했습니다: {image_path}")
    parts[positions[-1]] = "labels"
    return Path(*parts).with_suffix(".txt")


def read_manifest(path: Path) -> list[Path]:
    """빈 행을 제외하고 실제 존재하는 절대 이미지 경로를 반환한다."""

    result = [Path(line.strip()).resolve() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    missing = [item for item in result if not item.is_file()]
    if missing:
        raise FileNotFoundError(f"manifest 이미지 누락: {missing[:3]}")
    if len(result) != len(set(result)):
        raise ValueError(f"manifest 내부 이미지 중복: {path}")
    return result


def collect_records(addverb: Path, aihub: Path, loco: Path) -> list[SourceRecord]:
    """세 데이터셋의 실제 split에서 변환할 고유 이미지·라벨을 수집한다."""

    records: list[SourceRecord] = []
    for split in ("train", "valid", "test"):
        for image in read_manifest(addverb / f"{split}.txt"):
            records.append(SourceRecord("addverb", split, image, label_path_from_image(image)))

    # Seed v5 train.txt는 반복 이미지와 Addverb replay를 포함하므로 사용하지 않는다.
    for split in ("train", "valid", "test"):
        for image in sorted((aihub / "images" / split).glob("*")):
            if image.is_file():
                records.append(SourceRecord("aihub_reviewed", split, image.resolve(), label_path_from_image(image.resolve())))

    loco_folders = {"train": "train", "valid": "loco_valid", "test": "loco_test"}
    for split, folder in loco_folders.items():
        images = sorted((loco / folder / "images").glob("*"))
        if split == "train":
            # E4R train에는 Addverb 2,884장과 LOCO 500장이 함께 있으므로 파일
            # 접두어로 LOCO만 분리한다. valid/test는 애초에 LOCO 전용 폴더다.
            images = [image for image in images if image.name.startswith("loco_")]
        for image in images:
            if image.is_file():
                records.append(SourceRecord("loco_safe", split, image.resolve(), label_path_from_image(image.resolve())))

    missing_labels = [record.label_path for record in records if not record.label_path.is_file()]
    if missing_labels:
        raise FileNotFoundError(f"대응 annotation 누락: {missing_labels[:3]}")

    # 동일 원본 경로가 서로 다른 split에 들어가면 이름만 바꿔도 데이터 누수가
    # 발생한다. 변환 전에 이를 차단한다.
    split_by_source: dict[Path, str] = {}
    for record in records:
        previous = split_by_source.setdefault(record.image_path, record.split)
        if previous != record.split:
            raise ValueError(
                f"동일 이미지 경로가 split에 중복되었습니다: {record.image_path} ({previous}, {record.split})"
            )
    return records


def parse_and_remap_label(
    record: SourceRecord, class_mapping: dict[int, int | None]
) -> tuple[list[str], Counter[int], Counter[int]]:
    """YOLO 좌표를 검증하고 최종 class ID로 변환한다.

    좌표는 normalized ``cx cy width height``이므로 0~1 범위를 벗어나면 변환을
    중단한다. 알 수 없는 class ID를 조용히 버리지 않고 오류로 처리해 잘못된
    데이터가 학습에 들어가는 것을 막는다.
    """

    converted: list[str] = []
    before: Counter[int] = Counter()
    after: Counter[int] = Counter()
    for line_number, line in enumerate(record.label_path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        values = line.split()
        if len(values) != 5:
            raise ValueError(f"YOLO 열 개수 오류: {record.label_path}:{line_number}: {line}")
        class_id = int(values[0])
        if class_id not in class_mapping:
            raise ValueError(f"예상하지 못한 class ID: {record.label_path}:{line_number}: {class_id}")
        coords = [float(value) for value in values[1:]]
        if any(not 0.0 <= value <= 1.0 for value in coords) or coords[2] <= 0 or coords[3] <= 0:
            raise ValueError(f"YOLO 좌표 범위 오류: {record.label_path}:{line_number}: {line}")
        before[class_id] += 1
        final_id = class_mapping[class_id]
        if final_id is None:
            continue
        converted.append(" ".join([str(final_id), *values[1:]]))
        after[final_id] += 1
    return converted, before, after


def link_or_copy_image(source: Path, target: Path) -> str:
    """가능하면 NTFS 하드링크를 만들고 실패할 때만 독립 복사한다."""

    try:
        os.link(source, target)
        return "hardlink"
    except OSError:
        shutil.copy2(source, target)
        return "copy"


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    """Excel에서도 한글이 깨지지 않도록 UTF-8 BOM을 포함해 저장한다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    addverb = resolve(root, args.addverb)
    aihub = resolve(root, args.aihub)
    loco = resolve(root, args.loco)
    output = resolve(root, args.output)
    report_path = resolve(root, args.report)
    if output.exists():
        raise FileExistsError(f"기존 결과를 덮어쓰지 않습니다: {output}")

    taxonomy = yaml.safe_load(resolve(root, args.taxonomy).read_text(encoding="utf-8"))
    configured = {int(key): str(value) for key, value in taxonomy["classes"].items()}
    if configured != FINAL_CLASSES:
        raise ValueError(f"최종 taxonomy가 예상과 다릅니다: {configured}")

    records = collect_records(addverb, aihub, loco)
    mappings = {
        "addverb": SEVEN_TO_SIX,
        "aihub_reviewed": SEVEN_TO_SIX,
        "loco_safe": LOCO_E4R_TO_SIX,
    }
    totals: dict[tuple[str, str], Counter[str]] = {}
    before_counts: dict[tuple[str, str, int], int] = Counter()
    after_counts: dict[tuple[str, str, int], int] = Counter()
    removed_counts: dict[tuple[str, str, int], int] = Counter()
    link_modes: Counter[str] = Counter()
    mapping_rows: list[dict[str, Any]] = []
    manifests: dict[tuple[str, str], list[Path]] = {}

    grouped: dict[tuple[str, str], list[SourceRecord]] = {}
    for record in records:
        grouped.setdefault((record.dataset, record.split), []).append(record)

    for (dataset, split), selected in sorted(grouped.items()):
        selected.sort(key=lambda item: str(item.image_path))
        stats: Counter[str] = Counter()
        manifest_paths: list[Path] = []
        for index, record in enumerate(selected, start=1):
            converted, before, after = parse_and_remap_label(record, mappings[dataset])
            suffix = record.image_path.suffix.lower()
            output_name = f"{index:06d}_{record.image_path.stem}{suffix}"
            image_target = output / dataset / "images" / split / output_name
            label_target = output / dataset / "labels" / split / f"{Path(output_name).stem}.txt"
            image_target.parent.mkdir(parents=True, exist_ok=True)
            label_target.parent.mkdir(parents=True, exist_ok=True)
            if image_target.exists() or label_target.exists():
                raise FileExistsError(f"출력 이름 충돌: {image_target}")
            link_modes[link_or_copy_image(record.image_path, image_target)] += 1
            label_target.write_text(
                "\n".join(converted) + ("\n" if converted else ""), encoding="utf-8"
            )
            manifest_paths.append(image_target.resolve())
            stats["images"] += 1
            stats["boxes_before"] += sum(before.values())
            stats["boxes_after"] += sum(after.values())
            stats["background_after"] += int(not converted)
            for class_id, count in before.items():
                before_counts[(dataset, split, class_id)] += count
                if mappings[dataset][class_id] is None:
                    removed_counts[(dataset, split, class_id)] += count
            for class_id, count in after.items():
                after_counts[(dataset, split, class_id)] += count
            mapping_rows.append(
                {
                    "dataset": dataset,
                    "split": split,
                    "source_image_path": str(record.image_path),
                    "source_label_path": str(record.label_path),
                    "output_image_path": str(image_target.resolve()),
                    "output_label_path": str(label_target.resolve()),
                    "boxes_before": sum(before.values()),
                    "boxes_after": sum(after.values()),
                }
            )
        totals[(dataset, split)] = stats
        manifests[(dataset, split)] = manifest_paths

    # 각 데이터셋을 독립적으로 바로 평가할 수 있도록 data.yaml과 절대경로
    # manifest를 만든다. 서로 다른 데이터셋의 평가셋을 임의로 합치지 않는다.
    for dataset in ("addverb", "aihub_reviewed", "loco_safe"):
        dataset_root = output / dataset
        for split in ("train", "valid", "test"):
            paths = manifests[(dataset, split)]
            (dataset_root / f"{split}.txt").write_text(
                "\n".join(str(path) for path in paths) + "\n", encoding="utf-8"
            )
        data_yaml = {
            "path": str(dataset_root.resolve()),
            "train": str((dataset_root / "train.txt").resolve()),
            "val": str((dataset_root / "valid.txt").resolve()),
            "test": str((dataset_root / "test.txt").resolve()),
            "nc": len(FINAL_CLASSES),
            "names": FINAL_CLASSES,
        }
        (dataset_root / "data.yaml").write_text(
            yaml.safe_dump(data_yaml, allow_unicode=True, sort_keys=False), encoding="utf-8"
        )

    dataset_rows: list[dict[str, Any]] = []
    for dataset in ("addverb", "aihub_reviewed", "loco_safe"):
        for split in ("train", "valid", "test"):
            stats = totals[(dataset, split)]
            dataset_rows.append(
                {
                    "dataset": dataset,
                    "split": split,
                    "image_count": stats["images"],
                    "bbox_before": stats["boxes_before"],
                    "bbox_after": stats["boxes_after"],
                    "removed_bbox": stats["boxes_before"] - stats["boxes_after"],
                    "background_images_after": stats["background_after"],
                }
            )
    write_csv(
        output / "dataset_statistics.csv",
        dataset_rows,
        ["dataset", "split", "image_count", "bbox_before", "bbox_after", "removed_bbox", "background_images_after"],
    )

    class_rows: list[dict[str, Any]] = []
    for dataset in ("addverb", "aihub_reviewed", "loco_safe"):
        for split in ("train", "valid", "test"):
            for class_id, class_name in FINAL_CLASSES.items():
                class_rows.append(
                    {
                        "dataset": dataset,
                        "split": split,
                        "class_id": class_id,
                        "class_name": class_name,
                        "bbox_count": after_counts[(dataset, split, class_id)],
                    }
                )
    write_csv(
        output / "class_statistics.csv",
        class_rows,
        ["dataset", "split", "class_id", "class_name", "bbox_count"],
    )

    removed_rows: list[dict[str, Any]] = []
    for (dataset, split, source_id), count in sorted(removed_counts.items()):
        removed_rows.append(
            {
                "dataset": dataset,
                "split": split,
                "source_class_id": source_id,
                "source_class_name": SOURCE_CLASS_NAMES[dataset][source_id],
                "removed_bbox": count,
            }
        )
    write_csv(
        output / "removed_class_statistics.csv",
        removed_rows,
        ["dataset", "split", "source_class_id", "source_class_name", "removed_bbox"],
    )
    write_csv(
        output / "source_mapping.csv",
        mapping_rows,
        ["dataset", "split", "source_image_path", "source_label_path", "output_image_path", "output_label_path", "boxes_before", "boxes_after"],
    )

    # 출력 label을 다시 읽어 0~5 이외의 ID가 남지 않았고 이미지와 1:1인지
    # 검증한다. 변환 루프와 별개로 재검사해 저장 단계 실수를 잡는다.
    for row in mapping_rows:
        image_path = Path(row["output_image_path"])
        label_path = Path(row["output_label_path"])
        if not image_path.is_file() or not label_path.is_file():
            raise FileNotFoundError(f"출력 이미지-label 누락: {image_path}, {label_path}")
        for line in label_path.read_text(encoding="utf-8").splitlines():
            class_id = int(line.split()[0])
            if class_id not in FINAL_CLASSES:
                raise ValueError(f"최종 class ID 범위 오류: {label_path}: {class_id}")

    report_lines = [
        "# 최종 6-class 데이터셋 변환 결과",
        "",
        "> 원본 및 기존 processed 데이터 수정 없음, 학습 미실행",
        "",
        "## 실제 변환 입력",
        "",
        "- Addverb: `data/processed/addverb_v2_grouped`의 기존 group-safe split",
        "- AI-Hub: `data/processed/aihub_seed_v5/images`의 사람 검수 확정본 450장",
        "- LOCO: `data/processed/e4r_clean_cart_excluded`의 person Missing Annotation 제외 대표본",
        "",
        "## 최종 클래스",
        "",
        "| ID | 클래스 |",
        "| ---: | --- |",
        *[f"| {class_id} | {name} |" for class_id, name in FINAL_CLASSES.items()],
        "",
        "## 데이터셋별 결과",
        "",
        "| 데이터셋 | split | 이미지 | 변환 전 bbox | 변환 후 bbox | 제외 bbox | 변환 후 background |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in dataset_rows:
        report_lines.append(
            f"| {row['dataset']} | {row['split']} | {row['image_count']:,} | "
            f"{row['bbox_before']:,} | {row['bbox_after']:,} | {row['removed_bbox']:,} | "
            f"{row['background_images_after']:,} |"
        )

    # split별 CSV는 세부 분석에 사용하고, 보고서에는 전체 class 합계를 한 번 더
    # 제시한다. 이렇게 해야 cart처럼 표본이 매우 적은 클래스를 즉시 확인할 수 있다.
    class_totals = Counter()
    for row in class_rows:
        class_totals[row["class_name"]] += row["bbox_count"]
    report_lines.extend(
        [
            "",
            "## 전체 클래스별 annotation 수",
            "",
            "| ID | 클래스 | bbox | 비율 |",
            "| ---: | --- | ---: | ---: |",
            *[
                f"| {class_id} | {class_name} | {class_totals[class_name]:,} | "
                f"{class_totals[class_name] / sum(class_totals.values()):.2%} |"
                for class_id, class_name in FINAL_CLASSES.items()
            ],
        ]
    )
    report_lines.extend(
        [
            "",
            "## 처리 원칙과 검증",
            "",
            "- Addverb ladder 박스만 제외하고 이미지와 기존 group split은 유지",
            "- AI-Hub는 CVAT 사람 검수 확정본 450장만 사용",
            "- LOCO는 person Missing Annotation 후보를 제외한 5초 대표본만 사용",
            "- LOCO stillage·small_load_carrier는 cart로 합치지 않고 background 처리",
            "- 모든 출력 이미지와 라벨 1:1 존재 및 class ID 0~5 확인",
            "- 동일 원본 경로의 split 간 중복 0건 확인",
            f"- 이미지 연결 방식: hardlink {link_modes['hardlink']:,}장, copy {link_modes['copy']:,}장",
            "- 하드링크 이미지는 원본과 바이트가 동일하며 스크립트는 이미지를 수정하지 않음",
            "",
            "## 남은 한계",
            "",
            "- Addverb cart 표본 부족 문제는 그대로 남음",
            "- AI-Hub validation/test 30장씩은 최종 성능 검증용으로 부족",
            "- LOCO는 person 미라벨 위험 때문에 안전 대표본만 사용하며 person 성능 평가는 하지 않음",
            "- 제외된 LOCO 이미지는 삭제하지 않으며 전체 5,593장은 별도 `loco_full_relabel_pool`에서 재검수 대상으로 보존",
            "- 데이터셋별 annotation 범위가 다르므로 Test 성능은 데이터셋별로 분리해 보고해야 함",
        ]
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    print(f"출력: {output}")
    print(f"총 이미지: {len(mapping_rows):,}")
    print(f"hardlink/copy: {link_modes['hardlink']:,}/{link_modes['copy']:,}")
    for dataset in ("addverb", "aihub_reviewed", "loco_safe"):
        counts = [totals[(dataset, split)]["images"] for split in ("train", "valid", "test")]
        print(f"{dataset} train/valid/test: {counts[0]:,}/{counts[1]:,}/{counts[2]:,}")
    print(f"보고서: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
