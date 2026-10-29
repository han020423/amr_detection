"""Addverb 전체 5-class 데이터에 AI-Hub Job 9~12 검수본을 추가한다.

이 실험의 목적은 자동 후보가 아니라 사람이 검수한 400장이 실제 성능을
개선하는지 확인하는 것이다. 따라서 CVAT에서 ``completed``로 확인한 Job 9~12의
프레임 0~399만 사용하고, 진행 중인 Job 13과 미검수 Job 14는 읽지 않는다.

기존 Addverb 전체 모델과 공정하게 비교하기 위해 기존 학습 manifest는 그대로
유지하고, 신규 AI-Hub Train 264장만 2회 추가한다. 신규 Validation 71장과 Test
65장은 학습에 절대 넣지 않는다. ``pallet`` 박스는 사용자가 확정한 5-class
정의에서 제외됐으므로 삭제하지만, pallet만 있던 이미지는 빈 라벨로 남겨
다른 대상 객체로 잘못 탐지하지 않도록 배경 표본으로 사용한다.

원본 이미지, CVAT export, 기존 processed 데이터는 모두 읽기만 한다. 신규
이미지는 hard link를 우선 사용하고 별도 processed 폴더에 5-class 라벨을 만든다.
"""

from __future__ import annotations

import argparse
import csv
import os
import random
import re
import shutil
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

import yaml


OLD_CLASSES = {
    0: "AMR",
    1: "cart",
    2: "forklift",
    3: "pallet",
    4: "palletjack",
    5: "person",
}
NEW_CLASSES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}
CLASS_REMAP = {0: 0, 1: 1, 2: 2, 4: 3, 5: 4}
EXPECTED_NEW_SPLITS = {"train": 264, "valid": 71, "test": 65}


def parse_args() -> argparse.Namespace:
    """재현 가능한 기본 경로를 제공하되 다른 export도 명시적으로 받을 수 있다."""

    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Addverb 전체 + AI-Hub 검수 400장 준비")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--base-data",
        type=Path,
        default=Path("data/processed/final_five_no_pallet_addverb_full/seed_v1"),
    )
    parser.add_argument(
        "--mapping",
        type=Path,
        default=Path(
            "data/processed/cvat_aihub_active_batch2_600/"
            "aihub_active_batch2_mapping_job9_12.csv"
        ),
    )
    parser.add_argument("--reviewed", type=Path, required=True)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/final_five_addverb_aihub400/seed_v2"),
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("reports/final_five_addverb_aihub400_preparation.md"),
    )
    parser.add_argument("--aihub-repeat", type=int, default=2)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    """CLI 상대경로를 프로젝트 루트 기준 절대경로로 고정한다."""

    return path.resolve() if path.is_absolute() else (root / path).resolve()


def read_csv(path: Path) -> list[dict[str, str]]:
    """Excel에서 다시 저장한 CSV도 읽도록 UTF-8 BOM을 허용한다."""

    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def read_manifest(path: Path) -> list[Path]:
    """manifest의 이미지와 대응 라벨이 실제로 존재하는지 확인한다."""

    images = [
        Path(line.strip()).resolve()
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    for image in images:
        if not image.is_file():
            raise FileNotFoundError(f"manifest 이미지 누락: {image}")
        if not label_path(image).is_file():
            raise FileNotFoundError(f"manifest 라벨 누락: {label_path(image)}")
    return images


def label_path(image: Path) -> Path:
    """경로의 마지막 images 폴더를 labels로 바꿔 YOLO 라벨을 찾는다."""

    parts = list(image.parts)
    try:
        index = len(parts) - 1 - parts[::-1].index("images")
    except ValueError as error:
        raise ValueError(f"images 폴더가 없는 이미지 경로입니다: {image}") from error
    parts[index] = "labels"
    return Path(*parts).with_suffix(".txt")


def export_layout(archive: zipfile.ZipFile) -> tuple[str, set[str]]:
    """CVAT Ultralytics export의 클래스 순서와 라벨 경로를 실제 파일로 검증한다."""

    names = set(archive.namelist())
    if "data.yaml" not in names:
        raise ValueError("Ultralytics YOLO Detection 1.0 export가 아닙니다.")
    data = yaml.safe_load(archive.read("data.yaml"))
    raw_names = data["names"]
    exported = (
        {index: str(name) for index, name in enumerate(raw_names)}
        if isinstance(raw_names, list)
        else {int(key): str(value) for key, value in raw_names.items()}
    )
    if exported != OLD_CLASSES:
        raise ValueError(f"CVAT export 클래스가 예상과 다릅니다: {exported}")
    return "labels/train/{stem}.txt", names


def remap_label(text: str, source: str) -> tuple[list[str], Counter[int]]:
    """6-class 검수 라벨에서 pallet만 제거하고 나머지 ID를 5-class로 옮긴다."""

    lines: list[str] = []
    removed: Counter[int] = Counter()
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        values = line.split()
        if len(values) != 5:
            raise ValueError(f"잘못된 YOLO 행: {source}:{line_number}: {line}")
        class_id = int(values[0])
        coords = [float(value) for value in values[1:]]
        if class_id not in OLD_CLASSES or not all(0.0 <= value <= 1.0 for value in coords):
            raise ValueError(f"YOLO 값 범위 오류: {source}:{line_number}: {line}")
        if coords[2] <= 0 or coords[3] <= 0:
            raise ValueError(f"폭/높이가 0인 bbox: {source}:{line_number}: {line}")
        if class_id == 3:
            removed[class_id] += 1
            continue
        lines.append(" ".join([str(CLASS_REMAP[class_id]), *values[1:]]))
    return lines, removed


def link_or_copy(source: Path, target: Path) -> str:
    """원본 보존을 위해 hard link를 우선하고 불가능할 때만 복사한다."""

    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, target)
        return "hardlink"
    except OSError:
        shutil.copy2(source, target)
        return "copy"


def image_key(path: Path) -> str | None:
    """파일명에서 AI-Hub 시퀀스와 frame 번호를 복원해 중복을 검증한다."""

    match = re.search(r"S_I_(\d+).*?frame_(\d+)", path.stem)
    return f"S_I_{match.group(1)}_frame_{int(match.group(2)):06d}" if match else None


def count_classes(images: list[Path]) -> Counter[int]:
    """반복 노출을 포함한 학습 manifest의 클래스별 bbox 수를 계산한다."""

    counts: Counter[int] = Counter()
    for image in images:
        for line in label_path(image).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            class_id = int(line.split()[0])
            if class_id not in NEW_CLASSES:
                raise ValueError(f"5-class 범위를 벗어난 ID: {label_path(image)}: {class_id}")
            counts[class_id] += 1
    return counts


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """데이터 계보를 Excel 호환 CSV로 기록한다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_yaml(path: Path, train: Path, valid: Path, test: Path) -> None:
    """Ultralytics가 절대 manifest 경로를 읽도록 data.yaml을 만든다."""

    config = {
        "path": str(path.parent.resolve()),
        "train": str(train.resolve()),
        "val": str(valid.resolve()),
        "test": str(test.resolve()),
        "nc": len(NEW_CLASSES),
        "names": NEW_CLASSES,
    }
    path.write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    base = resolve(root, args.base_data)
    mapping_path = resolve(root, args.mapping)
    reviewed_zip = resolve(root, args.reviewed)
    output = resolve(root, args.output)
    report_path = resolve(root, args.report)
    if output.exists():
        raise FileExistsError(f"기존 결과를 덮어쓰지 않습니다: {output}")

    base_paths = {
        split: read_manifest(base / f"{split}.txt")
        for split in ("train", "valid", "test")
    }
    mapping_rows = read_csv(mapping_path)
    if len(mapping_rows) != 400:
        raise ValueError(f"Job 9~12 mapping은 400장이어야 합니다: {len(mapping_rows)}")
    split_counts = Counter(row["assigned_split"] for row in mapping_rows)
    if dict(split_counts) != EXPECTED_NEW_SPLITS:
        raise ValueError(f"신규 split 수량이 예상과 다릅니다: {split_counts}")

    # CVAT 파일명 앞 여섯 자리는 Task frame의 1-based 순서다. Job 12까지는
    # 000001~000400이므로 진행 중인 Job 13 라벨이 export에 있어도 사용하지 않는다.
    frame_numbers = [int(Path(row["cvat_frame_name"]).stem[:6]) for row in mapping_rows]
    if frame_numbers != list(range(1, 401)):
        raise ValueError("mapping이 CVAT Job 9~12의 연속 400프레임이 아닙니다.")

    old_keys = {
        key
        for paths in base_paths.values()
        for path in paths
        if (key := image_key(path)) is not None
    }
    new_keys = {
        f"{row['sequence']}_frame_{int(row['frame_number']):06d}"
        for row in mapping_rows
    }
    if len(new_keys) != 400 or old_keys & new_keys:
        raise ValueError(
            f"기존/신규 AI-Hub 중복: 신규 고유 {len(new_keys)}, 교집합 {len(old_keys & new_keys)}"
        )

    output.mkdir(parents=True)
    new_paths: dict[str, list[Path]] = {"train": [], "valid": [], "test": []}
    records: list[dict[str, Any]] = []
    storage: Counter[str] = Counter()
    removed_pallet = 0
    empty_after_remap = 0
    with zipfile.ZipFile(reviewed_zip) as archive:
        label_template, archive_names = export_layout(archive)
        for row in mapping_rows:
            split = row["assigned_split"]
            source = Path(row["source_image_path"]).resolve()
            if not source.is_file():
                raise FileNotFoundError(f"AI-Hub 원본 이미지 누락: {source}")
            frame_name = row["cvat_frame_name"]
            stem = Path(frame_name).stem
            exported_name = label_template.format(stem=stem)
            text = (
                archive.read(exported_name).decode("utf-8")
                if exported_name in archive_names
                else ""
            )
            remapped, removed = remap_label(text, exported_name)
            removed_pallet += removed[3]
            empty_after_remap += int(not remapped)
            target_name = f"batch2_{frame_name}"
            image_target = output / "images" / split / target_name
            label_target = output / "labels" / split / f"{Path(target_name).stem}.txt"
            mode = link_or_copy(source, image_target)
            storage[mode] += 1
            label_target.parent.mkdir(parents=True, exist_ok=True)
            label_target.write_text(
                "\n".join(remapped) + ("\n" if remapped else ""), encoding="utf-8"
            )
            new_paths[split].append(image_target.resolve())
            records.append(
                {
                    "cvat_frame_name": frame_name,
                    "assigned_split": split,
                    "sequence": row["sequence"],
                    "frame_number": row["frame_number"],
                    "source_image_path": str(source),
                    "prepared_image_path": str(image_target.resolve()),
                    "prepared_label_path": str(label_target.resolve()),
                    "pallet_removed": removed[3],
                    "remaining_bbox": len(remapped),
                    "image_storage": mode,
                }
            )

    train_entries = base_paths["train"] + new_paths["train"] * args.aihub_repeat
    random.Random(args.seed).shuffle(train_entries)
    combined = {
        "train": train_entries,
        "valid": base_paths["valid"] + new_paths["valid"],
        "test": base_paths["test"] + new_paths["test"],
    }
    for split, paths in combined.items():
        (output / f"{split}.txt").write_text(
            "\n".join(map(str, paths)) + "\n", encoding="utf-8"
        )
    write_yaml(
        output / "data.yaml",
        output / "train.txt",
        output / "valid.txt",
        output / "test.txt",
    )
    # 이전 130장 Test를 별도 YAML로 남겨 최신 모델을 이전 결과와 동일 조건에서
    # 비교한다. 신규 65장은 expanded Test에서만 사용한다.
    write_yaml(
        output / "legacy_aihub_data.yaml",
        base / "train.txt",
        base / "valid.txt",
        base / "test.txt",
    )
    write_csv(output / "job9_12_reviewed_manifest.csv", records)

    train_counts = count_classes(train_entries)
    train_total = sum(train_counts.values())
    report = [
        "# Addverb 전체 + AI-Hub Job 9~12 검수본 데이터 준비",
        "",
        "> 자동 후보와 미검수 Job 13~14는 학습에 사용하지 않음",
        "",
        "## 데이터 구성",
        "",
        f"- 기존 학습 manifest: {len(base_paths['train']):,}개",
        f"- 신규 AI-Hub 검수 Train: {len(new_paths['train'])}장 × {args.aihub_repeat}회",
        f"- 최종 학습 manifest: {len(train_entries):,}개",
        f"- AI-Hub Validation: 기존 {len(base_paths['valid'])} + 신규 {len(new_paths['valid'])} = {len(combined['valid'])}장",
        f"- AI-Hub Test: 기존 {len(base_paths['test'])} + 신규 {len(new_paths['test'])} = {len(combined['test'])}장",
        f"- 신규 이미지 저장: hardlink {storage['hardlink']}, copy {storage['copy']}장",
        f"- 제거한 신규 pallet bbox: {removed_pallet:,}개",
        f"- pallet 제거 후 빈 라벨로 유지한 신규 이미지: {empty_after_remap:,}장",
        "- 기존/신규 원본 frame 중복: 0건",
        "",
        "## 학습 annotation 노출",
        "",
        "| 클래스 | bbox | 비율 |",
        "| --- | ---: | ---: |",
    ]
    for class_id, class_name in NEW_CLASSES.items():
        report.append(
            f"| {class_name} | {train_counts[class_id]:,} | {train_counts[class_id] / train_total:.2%} |"
        )
    report.extend(
        [
            "",
            "## 평가 원칙",
            "",
            "- 이전 AI-Hub 고정 Test 130장과 신규 포함 Test 195장을 둘 다 평가",
            "- Addverb Test 1,992장과 LOCO Test 423장은 이전 실험과 동일하게 유지",
            "- 신규 Validation/Test는 학습 manifest에 포함하지 않음",
            "- AI-Hub에는 AMR 양성이 없으므로 AMR은 Addverb Test로 판단",
        ]
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"train entries: {len(train_entries):,}")
    print(f"AI-Hub valid/test: {len(combined['valid'])}/{len(combined['test'])}")
    print(f"data: {output / 'data.yaml'}")
    print(f"legacy evaluation: {output / 'legacy_aihub_data.yaml'}")
    print(f"report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
