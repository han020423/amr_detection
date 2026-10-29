"""세 번째 검수 묶음을 추가해 AI-Hub Seed v3 학습 데이터를 만든다.

Seed v2의 150장은 촬영 시퀀스 기준으로 train/validation/test가 이미 고정되어
있다. 새로 검수한 batch2a 100장은 Seed v2의 train 시퀀스에서만 골랐으므로
모두 train에 추가하고, 기존 validation/test 60장은 그대로 복사한다. 이렇게 해야
Seed v2와 Seed v3의 차이가 평가 이미지 변경이 아니라 사람 검수 데이터 증가에서
왔는지 비교할 수 있다.

AI-Hub에는 여전히 AMR·ladder 양성이 없으므로 Addverb replay는 유지한다. 원본,
CVAT export, Seed v2는 수정하지 않고 ``data/processed/aihub_seed_v3``에 별도
결과를 만든다. 검수되지 않은 후보 라벨은 어떤 경우에도 학습에 넣지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import random
import re
import shutil
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

from prepare_aihub_seed_dataset import select_addverb_replay
from prepare_aihub_seed_v2 import parse_label_text, resolve, write_csv


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="AI-Hub 검수 250장 Seed v3 데이터 준비")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--seed-v2", type=Path, default=Path("data/processed/aihub_seed_v2")
    )
    parser.add_argument(
        "--reviewed", type=Path,
        default=Path("data/processed/cvat_exports/aihub_seed_batch2a_reviewed.zip"),
    )
    parser.add_argument(
        "--mapping", type=Path,
        default=Path("data/processed/cvat_aihub_seed_batch2a/aihub_review_mapping.csv"),
    )
    parser.add_argument(
        "--remaining-manifest", type=Path,
        default=Path("data/processed/aihub_seed_v2/next_batch_manifest.csv"),
    )
    parser.add_argument(
        "--addverb-train", type=Path,
        default=Path("data/processed/addverb_v2_grouped/train.txt"),
    )
    parser.add_argument(
        "--config", type=Path, default=Path("configs/taxonomy_addverb_v1.yaml")
    )
    parser.add_argument(
        "--output", type=Path, default=Path("data/processed/aihub_seed_v3")
    )
    parser.add_argument("--aihub-repeat", type=int, default=3)
    parser.add_argument("--replay-per-class", type=int, default=40)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def sequence_from_group(value: str) -> str:
    """CVAT mapping의 group에서 실제 ``S_I_###`` 시퀀스만 추출한다."""

    match = re.search(r"S_I_\d+", value)
    if not match:
        raise ValueError(f"AI-Hub 시퀀스를 찾지 못했습니다: {value}")
    return match.group(0)


def copy_existing_seed(seed_v2: Path, output: Path) -> dict[str, list[Path]]:
    """Seed v2의 확정 이미지·라벨만 복사하고 반복 manifest는 복사하지 않는다."""

    result: dict[str, list[Path]] = {"train": [], "valid": [], "test": []}
    for split in result:
        for source in sorted((seed_v2 / "images" / split).glob("*")):
            if not source.is_file():
                continue
            label_source = seed_v2 / "labels" / split / f"{source.stem}.txt"
            if not label_source.is_file():
                raise FileNotFoundError(f"Seed v2 label 누락: {label_source}")
            image_target = output / "images" / split / source.name
            label_target = output / "labels" / split / label_source.name
            image_target.parent.mkdir(parents=True, exist_ok=True)
            label_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, image_target)
            shutil.copy2(label_source, label_target)
            result[split].append(image_target.resolve())
    return result


def add_reviewed_batch(
    reviewed_zip: Path, mapping_path: Path, classes: dict[int, str],
    train_groups: set[str], output: Path, start_index: int
) -> tuple[list[Path], list[dict[str, Any]]]:
    """새 CVAT 정답 100장을 taxonomy 검증 후 train에만 추가한다.

    CVAT의 ``Ultralytics YOLO Detection 1.0``과 구형 ``YOLO 1.1``은 라벨
    수치 형식은 같지만 ZIP 내부 폴더명이 다르다. 사용자가 어느 형식으로
    내보내더라도 실제 ``data.yaml`` 또는 ``obj.names``에서 클래스 순서를 먼저
    확인하고, 검수 완료 라벨만 읽는다. 따라서 후보 라벨이 실수로 학습에 섞일
    가능성도 차단한다.
    """

    mapping_rows = read_csv(mapping_path)
    if len(mapping_rows) != 100:
        raise ValueError(f"새 검수 mapping은 100장이어야 합니다: {len(mapping_rows)}")
    prepared: list[Path] = []
    records: list[dict[str, Any]] = []
    with zipfile.ZipFile(reviewed_zip) as archive:
        names = set(archive.namelist())
        if "data.yaml" in names:
            exported = yaml.safe_load(archive.read("data.yaml"))
            raw_names = exported["names"]
            if isinstance(raw_names, list):
                exported_names = {
                    index: str(name) for index, name in enumerate(raw_names)
                }
            else:
                exported_names = {
                    int(key): str(value) for key, value in raw_names.items()
                }
            label_template = "labels/train/{stem}.txt"
        elif "obj.names" in names:
            exported_names = {
                index: name.strip()
                for index, name in enumerate(
                    archive.read("obj.names").decode("utf-8-sig").splitlines()
                )
                if name.strip()
            }
            label_template = "obj_train_data/{stem}.txt"
        else:
            raise ValueError("지원하는 CVAT YOLO export 구조를 찾지 못했습니다.")
        if exported_names != classes:
            raise ValueError(f"CVAT taxonomy 불일치: {exported_names} != {classes}")
        for offset, row in enumerate(mapping_rows, start=1):
            sequence = sequence_from_group(row["group"])
            if sequence not in train_groups:
                raise ValueError(
                    f"새 검수 이미지가 고정 validation/test 시퀀스에 속합니다: {sequence}"
                )
            source = Path(row["source_image_path"]).resolve()
            stem = Path(row["cvat_frame_name"]).stem
            label_name = label_template.format(stem=stem)
            label_text = archive.read(label_name).decode("utf-8") if label_name in names else ""
            lines = parse_label_text(label_text, len(classes))
            name = (
                f"{start_index + offset:06d}_{sequence}_{source.stem}"
                f"{source.suffix.lower()}"
            )
            image_target = output / "images" / "train" / name
            label_target = output / "labels" / "train" / f"{Path(name).stem}.txt"
            image_target.parent.mkdir(parents=True, exist_ok=True)
            label_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, image_target)
            label_target.write_text(
                "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8"
            )
            prepared.append(image_target.resolve())
            records.append({
                "cvat_frame_name": row["cvat_frame_name"],
                "sequence": sequence,
                "source_image_path": str(source),
                "prepared_image_path": str(image_target.resolve()),
                "prepared_label_path": str(label_target.resolve()),
                "bbox_count": len(lines),
            })
    return prepared, records


def count_classes(label_paths: list[Path], class_count: int) -> Counter[int]:
    """확정 YOLO txt에서 클래스별 bbox 수를 계산한다."""

    counts: Counter[int] = Counter()
    for path in label_paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            class_id = int(line.split()[0])
            if not 0 <= class_id < class_count:
                raise ValueError(f"class_id 범위 오류: {path}: {class_id}")
            counts[class_id] += 1
    return counts


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    seed_v2 = resolve(root, args.seed_v2)
    output = resolve(root, args.output)
    if output.exists():
        raise FileExistsError(f"기존 결과를 덮어쓰지 않습니다: {output}")
    config = yaml.safe_load(resolve(root, args.config).read_text(encoding="utf-8"))
    classes = {int(key): str(value) for key, value in config["classes"].items()}

    group_rows = read_csv(seed_v2 / "group_split.csv")
    train_groups = {row["sequence"] for row in group_rows if row["split"] == "train"}
    paths = copy_existing_seed(seed_v2, output)
    old_sources = {
        row["source_image_path"] for row in read_csv(seed_v2 / "reviewed_manifest.csv")
    }
    new_paths, new_records = add_reviewed_batch(
        resolve(root, args.reviewed), resolve(root, args.mapping), classes,
        train_groups, output, len(paths["train"]) + len(paths["valid"]) + len(paths["test"])
    )
    new_sources = {row["source_image_path"] for row in new_records}
    if old_sources & new_sources:
        raise ValueError("Seed v2와 새 검수 묶음에 중복 이미지가 있습니다.")
    paths["train"].extend(new_paths)

    replay = select_addverb_replay(
        resolve(root, args.addverb_train), len(classes),
        args.replay_per_class, args.seed
    )
    train_entries = paths["train"] * args.aihub_repeat + replay
    random.Random(args.seed).shuffle(train_entries)
    for split, selected in (
        ("train", train_entries), ("valid", paths["valid"]), ("test", paths["test"])
    ):
        (output / f"{split}.txt").write_text(
            "\n".join(str(path) for path in selected) + "\n", encoding="utf-8"
        )
    data_yaml = {
        "path": str(output),
        "train": str((output / "train.txt").resolve()),
        "val": str((output / "valid.txt").resolve()),
        "test": str((output / "test.txt").resolve()),
        "nc": len(classes),
        "names": classes,
    }
    (output / "data.yaml").write_text(
        yaml.safe_dump(data_yaml, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    shutil.copy2(seed_v2 / "group_split.csv", output / "group_split.csv")
    write_csv(
        output / "batch2a_reviewed_manifest.csv", new_records,
        ["cvat_frame_name", "sequence", "source_image_path", "prepared_image_path",
         "prepared_label_path", "bbox_count"]
    )

    # Seed v2가 고른 300장 중 방금 검수한 100장을 제외한다. 남은 200장에는
    # 기존 후보 txt를 재사용하지 않고 Seed v3로 다시 추론한다.
    remaining = [
        row for row in read_csv(resolve(root, args.remaining_manifest))
        if str(Path(row["image_path"]).resolve()) not in new_sources
    ]
    if len(remaining) != 200:
        raise ValueError(f"다음 미검수 후보는 200장이어야 합니다: {len(remaining)}")
    write_csv(
        output / "next_batch_manifest.csv", remaining,
        ["dataset", "group", "image_key", "image_path"]
    )

    statistics: list[dict[str, Any]] = []
    for split in ("train", "valid", "test"):
        label_paths = [
            output / "labels" / split / f"{path.stem}.txt" for path in paths[split]
        ]
        counts = count_classes(label_paths, len(classes))
        for class_id, class_name in classes.items():
            statistics.append({
                "split": split,
                "class_id": class_id,
                "class_name": class_name,
                "bbox_count": counts[class_id],
            })
    write_csv(
        output / "class_split_statistics.csv", statistics,
        ["split", "class_id", "class_name", "bbox_count"]
    )
    summary = [
        {"item": "aihub_train_unique", "count": len(paths["train"])},
        {"item": "aihub_valid_unique", "count": len(paths["valid"])},
        {"item": "aihub_test_unique", "count": len(paths["test"])},
        {"item": "aihub_repeat", "count": args.aihub_repeat},
        {"item": "addverb_replay_unique", "count": len(replay)},
        {"item": "combined_train_entries", "count": len(train_entries)},
        {"item": "next_batch_images", "count": len(remaining)},
    ]
    write_csv(output / "preparation_summary.csv", summary, ["item", "count"])
    print(
        f"AI-Hub train/valid/test: {len(paths['train'])}/"
        f"{len(paths['valid'])}/{len(paths['test'])}"
    )
    print(f"Addverb replay: {len(replay)}")
    print(f"통합 train manifest: {len(train_entries)}")
    print(f"다음 미검수 이미지: {len(remaining)}")
    print(f"완료: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
