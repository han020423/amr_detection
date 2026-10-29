"""AI-Hub 신규 검수 600장을 병합해 최종 6-class Seed v2 데이터를 만든다.

이번 입력은 자동 후보가 아니라 CVAT에서 사람이 검수해 export한 정답이다. 기존
AI-Hub 450장과 신규 600장의 촬영 시퀀스 split이 같은지 먼저 검증하고, 신규
이미지는 원본을 수정하지 않은 채 processed 폴더에 hard link로 연결한다. hard
link를 지원하지 않는 파일시스템에서만 복사로 대체한다.

생성 결과는 두 부분이다.

* ``aihub_reviewed_v2``: AI-Hub 확정 1,050장의 train/val/test 평가 데이터
* ``seed_v2``: AI-Hub Train을 2회 노출하고 Addverb·LOCO replay를 섞은 학습 manifest

후보 label은 절대 사용하지 않고 CVAT export만 label로 사용한다. 기존 Seed v1
데이터, 원본 이미지, 이전 가중치는 모두 읽기만 한다.
"""

from __future__ import annotations

import argparse
import csv
import os
import random
import shutil
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

import yaml


CLASSES = {
    0: "AMR",
    1: "cart",
    2: "forklift",
    3: "pallet",
    4: "palletjack",
    5: "person",
}
EXPECTED_NEW_SPLITS = {"train": 400, "valid": 100, "test": 100}


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="최종 6-class Seed v2 데이터 준비")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--reviewed",
        type=Path,
        default=Path("data/processed/cvat_exports/aihub_active_batch1_reviewed_600.zip"),
    )
    parser.add_argument(
        "--mapping",
        type=Path,
        default=Path(
            "data/processed/cvat_aihub_active_batch1_600/"
            "aihub_active_batch1_mapping.csv"
        ),
    )
    parser.add_argument(
        "--old-aihub",
        type=Path,
        default=Path("data/processed/final_six_class/aihub_reviewed"),
    )
    parser.add_argument(
        "--source-mapping",
        type=Path,
        default=Path("data/processed/final_six_class/source_mapping.csv"),
    )
    parser.add_argument(
        "--old-seed-train",
        type=Path,
        default=Path("data/processed/final_six_class/seed_v1/train.txt"),
    )
    parser.add_argument(
        "--loco-train",
        type=Path,
        default=Path("data/processed/final_six_class/loco_safe/train.txt"),
    )
    parser.add_argument(
        "--aihub-output",
        type=Path,
        default=Path("data/processed/final_six_class/aihub_reviewed_v2"),
    )
    parser.add_argument(
        "--seed-output",
        type=Path,
        default=Path("data/processed/final_six_class/seed_v2"),
    )
    parser.add_argument(
        "--report", type=Path, default=Path("reports/final_six_seed_v2_preparation.md")
    )
    parser.add_argument("--aihub-repeat", type=int, default=2)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    """CLI 상대경로를 프로젝트 루트 기준 절대경로로 변환한다."""

    return path.resolve() if path.is_absolute() else (root / path).resolve()


def read_csv(path: Path) -> list[dict[str, str]]:
    """Excel 저장 CSV도 읽을 수 있도록 UTF-8 BOM을 허용한다."""

    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """레코드의 첫 행을 기준으로 사람이 확인 가능한 CSV를 저장한다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise ValueError(f"빈 CSV를 만들 수 없습니다: {path}")
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def read_manifest(path: Path) -> list[Path]:
    """manifest 경로와 연결된 YOLO label이 모두 존재하는지 확인한다."""

    images = [
        Path(line.strip()).resolve()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    for image in images:
        if not image.is_file():
            raise FileNotFoundError(f"manifest 이미지 누락: {image}")
        if not label_path(image).is_file():
            raise FileNotFoundError(f"manifest label 누락: {label_path(image)}")
    return images


def label_path(image_path: Path) -> Path:
    """가장 뒤쪽 ``images`` 폴더만 ``labels``로 바꿔 YOLO label을 찾는다."""

    parts = list(image_path.parts)
    try:
        index = len(parts) - 1 - parts[::-1].index("images")
    except ValueError as error:
        raise ValueError(f"images 폴더가 없는 경로입니다: {image_path}") from error
    parts[index] = "labels"
    return Path(*parts).with_suffix(".txt")


def sequence_name(path: Path) -> str:
    """파일명 안의 실제 AI-Hub ``S_I_NNN`` 시퀀스를 복원한다."""

    parts = path.stem.split("_")
    for index in range(len(parts) - 2):
        if parts[index] == "S" and parts[index + 1] == "I" and parts[index + 2].isdigit():
            return f"S_I_{parts[index + 2]}"
    raise ValueError(f"AI-Hub 시퀀스를 찾지 못했습니다: {path.name}")


def validate_label(text: str, source: str) -> list[str]:
    """CVAT YOLO bbox의 class ID와 normalized 좌표를 실제 값으로 검증한다."""

    valid: list[str] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        values = line.split()
        if len(values) != 5:
            raise ValueError(f"잘못된 YOLO 행: {source}:{line_number}: {line}")
        class_id = int(values[0])
        coords = [float(value) for value in values[1:]]
        if class_id not in CLASSES or not all(0.0 <= value <= 1.0 for value in coords):
            raise ValueError(f"YOLO 값 범위 오류: {source}:{line_number}: {line}")
        if coords[2] <= 0 or coords[3] <= 0:
            raise ValueError(f"폭/높이가 0인 bbox: {source}:{line_number}: {line}")
        valid.append(" ".join(values))
    return valid


def export_layout(
    archive: zipfile.ZipFile,
) -> tuple[str, dict[int, str], set[str]]:
    """CVAT export 형식과 실제 class 순서를 파일 내용으로 판정한다."""

    names = set(archive.namelist())
    if "data.yaml" in names:
        data = yaml.safe_load(archive.read("data.yaml"))
        raw = data["names"]
        exported = (
            {index: str(name) for index, name in enumerate(raw)}
            if isinstance(raw, list)
            else {int(key): str(value) for key, value in raw.items()}
        )
        template = "labels/train/{stem}.txt"
    elif "obj.names" in names:
        exported = {
            index: name.strip()
            for index, name in enumerate(
                archive.read("obj.names").decode("utf-8-sig").splitlines()
            )
            if name.strip()
        }
        template = "obj_train_data/{stem}.txt"
    else:
        raise ValueError("지원하는 CVAT YOLO export 구조가 아닙니다.")
    return template, exported, names


def link_or_copy(source: Path, target: Path) -> str:
    """원본을 수정하지 않는 hard link를 우선하고 불가능할 때만 복사한다."""

    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, target)
        return "hardlink"
    except OSError:
        shutil.copy2(source, target)
        return "copy"


def count_classes(images: list[Path]) -> Counter[int]:
    """manifest 반복 노출까지 포함해 class별 학습 bbox 수를 계산한다."""

    counts: Counter[int] = Counter()
    for image in images:
        for line in label_path(image).read_text(encoding="utf-8").splitlines():
            if line.strip():
                class_id = int(line.split()[0])
                if class_id not in CLASSES:
                    raise ValueError(f"class ID 오류: {label_path(image)}: {class_id}")
                counts[class_id] += 1
    return counts


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    reviewed_zip = resolve(root, args.reviewed)
    mapping_path = resolve(root, args.mapping)
    old_aihub = resolve(root, args.old_aihub)
    aihub_output = resolve(root, args.aihub_output)
    seed_output = resolve(root, args.seed_output)
    report_path = resolve(root, args.report)
    if aihub_output.exists() or seed_output.exists():
        raise FileExistsError(
            f"기존 결과를 덮어쓰지 않습니다: {aihub_output}, {seed_output}"
        )

    old_paths = {
        split: read_manifest(old_aihub / f"{split}.txt")
        for split in ("train", "valid", "test")
    }
    mapping_rows = read_csv(mapping_path)
    if len(mapping_rows) != 600:
        raise ValueError(f"신규 검수 mapping은 600장이어야 합니다: {len(mapping_rows)}")
    new_split_counts = Counter(row["assigned_split"] for row in mapping_rows)
    if dict(new_split_counts) != EXPECTED_NEW_SPLITS:
        raise ValueError(f"신규 split 수량이 예상과 다릅니다: {new_split_counts}")

    # 기존 출력 이미지와 원본 경로의 관계는 앞 단계 mapping에 기록되어 있다.
    # 이를 이용해 신규 600장이 기존 450장과 원본 기준으로도 겹치지 않는지 확인한다.
    old_output_set = {
        path.resolve() for paths in old_paths.values() for path in paths
    }
    old_sources = {
        Path(row["source_image_path"]).resolve()
        for row in read_csv(resolve(root, args.source_mapping))
        if row["dataset"] == "aihub_reviewed"
        and Path(row["output_image_path"]).resolve() in old_output_set
    }
    new_sources = {Path(row["source_image_path"]).resolve() for row in mapping_rows}
    if len(new_sources) != 600 or old_sources & new_sources:
        raise ValueError(
            f"기존/신규 AI-Hub 원본 중복: 신규 고유 {len(new_sources)}, "
            f"교집합 {len(old_sources & new_sources)}"
        )

    new_paths: dict[str, list[Path]] = {"train": [], "valid": [], "test": []}
    records: list[dict[str, Any]] = []
    link_modes: Counter[str] = Counter()
    with zipfile.ZipFile(reviewed_zip) as archive:
        template, exported_classes, archive_names = export_layout(archive)
        if exported_classes != CLASSES:
            raise ValueError(
                f"CVAT export taxonomy가 최종 6-class와 다릅니다: {exported_classes}"
            )
        for row in mapping_rows:
            split = row["assigned_split"]
            source = Path(row["source_image_path"]).resolve()
            if not source.is_file():
                raise FileNotFoundError(f"AI-Hub 원본 이미지 누락: {source}")
            frame_name = row["cvat_frame_name"]
            stem = Path(frame_name).stem
            label_name = template.format(stem=stem)
            label_text = (
                archive.read(label_name).decode("utf-8")
                if label_name in archive_names
                else ""
            )
            lines = validate_label(label_text, label_name)
            image_target = aihub_output / "images" / split / frame_name
            label_target = aihub_output / "labels" / split / f"{stem}.txt"
            link_mode = link_or_copy(source, image_target)
            link_modes[link_mode] += 1
            label_target.parent.mkdir(parents=True, exist_ok=True)
            label_target.write_text(
                "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8"
            )
            new_paths[split].append(image_target.resolve())
            records.append(
                {
                    "cvat_frame_name": frame_name,
                    "assigned_split": split,
                    "sequence": row["sequence"],
                    "source_image_path": str(source),
                    "prepared_image_path": str(image_target.resolve()),
                    "prepared_label_path": str(label_target.resolve()),
                    "bbox_count": len(lines),
                    "image_storage": link_mode,
                }
            )

    combined = {
        split: old_paths[split] + new_paths[split]
        for split in ("train", "valid", "test")
    }
    # 경로뿐 아니라 촬영 시퀀스도 split 사이에 겹치지 않아야 연속 프레임 누수가 없다.
    sequence_sets = {
        split: {sequence_name(path) for path in paths}
        for split, paths in combined.items()
    }
    if (
        sequence_sets["train"] & sequence_sets["valid"]
        or sequence_sets["train"] & sequence_sets["test"]
        or sequence_sets["valid"] & sequence_sets["test"]
    ):
        raise ValueError("AI-Hub 촬영 시퀀스가 split 사이에 겹칩니다.")

    aihub_output.mkdir(parents=True, exist_ok=True)
    for split, paths in combined.items():
        (aihub_output / f"{split}.txt").write_text(
            "\n".join(map(str, paths)) + "\n", encoding="utf-8"
        )
    aihub_yaml = {
        "path": str(aihub_output),
        "train": str((aihub_output / "train.txt").resolve()),
        "val": str((aihub_output / "valid.txt").resolve()),
        "test": str((aihub_output / "test.txt").resolve()),
        "nc": len(CLASSES),
        "names": CLASSES,
    }
    (aihub_output / "data.yaml").write_text(
        yaml.safe_dump(aihub_yaml, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    write_csv(aihub_output / "active_batch1_reviewed_manifest.csv", records)

    # Seed v1에서 사용한 Addverb replay를 실제 경로로 구분해 그대로 유지한다.
    # LOCO도 기존 안전 Train 500장을 재사용하고 신규 검수본만 AI-Hub에 추가한다.
    old_seed_entries = read_manifest(resolve(root, args.old_seed_train))
    addverb_replay = list(
        dict.fromkeys(
            path for path in old_seed_entries
            if "addverb" in {part.casefold() for part in path.parts}
        )
    )
    loco_replay = read_manifest(resolve(root, args.loco_train))
    if len(addverb_replay) != 138 or len(loco_replay) != 500:
        raise ValueError(
            f"replay 구성 오류: Addverb {len(addverb_replay)}, LOCO {len(loco_replay)}"
        )
    train_entries = combined["train"] * args.aihub_repeat + addverb_replay + loco_replay
    random.Random(args.seed).shuffle(train_entries)
    seed_output.mkdir(parents=True)
    for split, paths in (
        ("train", train_entries),
        ("valid", combined["valid"]),
        ("test", combined["test"]),
    ):
        (seed_output / f"{split}.txt").write_text(
            "\n".join(map(str, paths)) + "\n", encoding="utf-8"
        )
    seed_yaml = {
        "path": str(seed_output),
        "train": str((seed_output / "train.txt").resolve()),
        "val": str((seed_output / "valid.txt").resolve()),
        "test": str((seed_output / "test.txt").resolve()),
        "nc": len(CLASSES),
        "names": CLASSES,
    }
    (seed_output / "data.yaml").write_text(
        yaml.safe_dump(seed_yaml, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )

    split_rows: list[dict[str, Any]] = []
    for split, paths in combined.items():
        counts = count_classes(paths)
        for class_id, class_name in CLASSES.items():
            split_rows.append(
                {
                    "split": split,
                    "class_id": class_id,
                    "class_name": class_name,
                    "bbox_count": counts[class_id],
                }
            )
    write_csv(aihub_output / "class_split_statistics.csv", split_rows)
    train_counts = count_classes(train_entries)
    train_total = sum(train_counts.values())
    report_lines = [
        "# 최종 6-class Seed v2 데이터 준비",
        "",
        "> AI-Hub 검수 1,050장 기반, 자동 후보 미사용",
        "",
        "## AI-Hub 확정 데이터",
        "",
        f"- 기존/신규/전체: 450/600/{sum(map(len, combined.values())):,}장",
        f"- Train/Validation/Test: {len(combined['train'])}/{len(combined['valid'])}/{len(combined['test'])}장",
        "- 촬영 시퀀스: Train 32, Validation 11, Test 11개",
        "- split 사이 이미지 및 촬영 시퀀스 중복: 0건",
        f"- 신규 이미지 저장: hardlink {link_modes['hardlink']}, copy {link_modes['copy']}장",
        "",
        "## Seed v2 학습 구성",
        "",
        f"- AI-Hub Train {len(combined['train'])}장 × {args.aihub_repeat}회",
        f"- Addverb replay {len(addverb_replay)}장, LOCO replay {len(loco_replay)}장",
        f"- 전체 학습 항목 {len(train_entries):,}개, 고유 이미지 {len(set(train_entries)):,}장",
        f"- Validation/Test {len(combined['valid'])}/{len(combined['test'])}장",
        "",
        "## 학습 노출 기준 annotation",
        "",
        "| 클래스 | bbox | 비율 |",
        "| --- | ---: | ---: |",
    ]
    for class_id, class_name in CLASSES.items():
        report_lines.append(
            f"| {class_name} | {train_counts[class_id]:,} | "
            f"{train_counts[class_id] / train_total:.2%} |"
        )
    report_lines.extend(
        [
            "",
            "## 주의",
            "",
            "- 신규 600장은 active-learning으로 선별된 표본이라 전체 AI-Hub 분포의 무작위 표본이 아님",
            "- AI-Hub validation/test에는 AMR 양성이 없어 AMR은 Addverb 평가로만 확인",
            "- Test는 학습과 early stopping에 사용하지 않음",
        ]
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    print(f"AI-Hub train/val/test: {len(combined['train'])}/{len(combined['valid'])}/{len(combined['test'])}")
    print(f"Seed v2 train entries: {len(train_entries):,}")
    print(f"AI-Hub data: {aihub_output / 'data.yaml'}")
    print(f"Seed data: {seed_output / 'data.yaml'}")
    print(f"Report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
