"""CVAT로 확정한 AI-Hub 50장을 domain-adaptation seed 데이터로 만든다.

검수본은 촬영 시퀀스 단위로 train/validation을 나눈다. 같은 시퀀스의 유사
프레임이 양쪽에 들어가 validation이 부풀려지는 것을 막기 위해서다. Addverb
YOLO가 AMR·ladder처럼 이번 50장에 없는 클래스 의미를 잊지 않도록 Addverb의
기존 train에서 클래스별 소량의 replay 이미지도 train에만 추가한다.

원본, CVAT export, Addverb processed 데이터는 읽기만 한다. 출력은 별도
``data/processed/aihub_seed_v1``에 복사하고, 학습에 쓰지 않은 다음 100장 목록도
별도 CSV로 저장한다.
"""

from __future__ import annotations

import argparse
import csv
import random
import shutil
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="AI-Hub 검수 50장 seed 데이터 준비")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--reviewed", type=Path,
        default=Path("data/processed/cvat_exports/aihub_pilot_reviewed.zip"),
    )
    parser.add_argument(
        "--mapping", type=Path,
        default=Path("data/processed/cvat_relabel_quickcheck_v2/aihub_review_mapping.csv"),
    )
    parser.add_argument(
        "--pilot-manifest", type=Path,
        default=Path("data/processed/addverb_relabel_candidates_pilot_v2/review_manifest.csv"),
    )
    parser.add_argument(
        "--addverb-train", type=Path,
        default=Path("data/processed/addverb_v2_grouped/train.txt"),
    )
    parser.add_argument(
        "--config", type=Path, default=Path("configs/taxonomy_addverb_v1.yaml")
    )
    parser.add_argument(
        "--output", type=Path, default=Path("data/processed/aihub_seed_v1")
    )
    parser.add_argument("--valid-target", type=int, default=10)
    parser.add_argument("--aihub-repeat", type=int, default=5)
    parser.add_argument("--replay-per-class", type=int, default=40)
    parser.add_argument("--next-batch", type=int, default=100)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def yolo_label_path(image_path: Path) -> Path:
    """Ultralytics 표준 images/labels 대응으로 Addverb label을 찾는다."""

    parts = list(image_path.parts)
    indices = [index for index, part in enumerate(parts) if part == "images"]
    if not indices:
        raise ValueError(f"images 폴더가 없는 경로입니다: {image_path}")
    parts[indices[-1]] = "labels"
    return Path(*parts).with_suffix(".txt")


def class_ids_in_label(path: Path) -> set[int]:
    if not path.is_file():
        return set()
    class_ids: set[int] = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        values = line.split()
        if values:
            class_ids.add(int(values[0]))
    return class_ids


def choose_validation_groups(
    rows: list[dict[str, str]], target: int, seed: int
) -> set[str]:
    """고정 seed로 시퀀스를 섞고 목표 장수에 가까운 validation group을 고른다."""

    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        grouped[row["group"]].append(row)
    groups = sorted(grouped)
    random.Random(seed).shuffle(groups)
    chosen: set[str] = set()
    count = 0
    for group in groups:
        if count >= target:
            break
        chosen.add(group)
        count += len(grouped[group])
    if not chosen or len(chosen) == len(groups):
        raise ValueError("시퀀스 단위 train/validation 분할을 만들 수 없습니다.")
    return chosen


def select_addverb_replay(
    manifest: Path, class_count: int, per_class: int, seed: int
) -> list[Path]:
    """각 클래스가 포함된 Addverb 이미지를 균형 있게 소량 선택한다.

    한 이미지에 여러 클래스가 있으면 여러 quota를 동시에 채울 수 있다. 동일
    경로는 한 번만 넣어 replay가 Addverb 쪽으로 지나치게 커지지 않게 한다.
    """

    paths = [Path(line.strip()) for line in manifest.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    paths = list(dict.fromkeys(paths))
    rng = random.Random(seed)
    rng.shuffle(paths)
    by_class: dict[int, list[Path]] = defaultdict(list)
    labels_by_path: dict[Path, set[int]] = {}
    for image_path in paths:
        label_path = yolo_label_path(image_path)
        class_ids = class_ids_in_label(label_path)
        labels_by_path[image_path] = class_ids
        for class_id in class_ids:
            if 0 <= class_id < class_count:
                by_class[class_id].append(image_path)

    selected: list[Path] = []
    selected_set: set[Path] = set()
    covered = [0] * class_count
    for class_id in range(class_count):
        for image_path in by_class[class_id]:
            if covered[class_id] >= per_class:
                break
            if image_path not in selected_set:
                selected.append(image_path)
                selected_set.add(image_path)
                for present_id in labels_by_path[image_path]:
                    if 0 <= present_id < class_count:
                        covered[present_id] += 1
    missing = [class_id for class_id, count in enumerate(covered) if count < per_class]
    if missing:
        print(f"주의: Addverb replay quota 미달 class IDs={missing}, coverage={covered}")
    return selected


def choose_next_batch(
    pilot_rows: list[dict[str, str]],
    reviewed_paths: set[str],
    reviewed_groups: set[str],
    count: int,
    seed: int,
) -> list[dict[str, str]]:
    """검수 seed와 다른 시퀀스를 우선해 다음 active-learning 이미지를 고른다."""

    remaining = [
        row for row in pilot_rows
        if row["dataset"] == "aihub" and str(Path(row["image_path"])) not in reviewed_paths
    ]
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in remaining:
        grouped[row["group"]].append(row)
    rng = random.Random(seed + 1)
    group_names = sorted(grouped, key=lambda group: (group in reviewed_groups, group))
    unseen = [group for group in group_names if group not in reviewed_groups]
    seen = [group for group in group_names if group in reviewed_groups]
    rng.shuffle(unseen)
    rng.shuffle(seen)
    group_names = unseen + seen
    for group in group_names:
        rng.shuffle(grouped[group])

    selected: list[dict[str, str]] = []
    # 먼저 seed에 전혀 없던 시퀀스 안에서 round-robin으로 목표 수량을 채운다.
    # 부족한 경우에만 이미 본 시퀀스의 다른 프레임을 사용한다.
    for tier in (unseen, seen):
        position = 0
        while len(selected) < count:
            added = False
            for group in tier:
                if position < len(grouped[group]):
                    selected.append(grouped[group][position])
                    added = True
                    if len(selected) >= count:
                        break
            if not added:
                break
            position += 1
        if len(selected) >= count:
            break
    return selected


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    reviewed_zip = resolve(root, args.reviewed)
    mapping_path = resolve(root, args.mapping)
    pilot_manifest = resolve(root, args.pilot_manifest)
    addverb_train = resolve(root, args.addverb_train)
    config_path = resolve(root, args.config)
    output = resolve(root, args.output)
    if output.exists():
        raise FileExistsError(
            f"seed 출력이 이미 있습니다: {output}\n기존 결과를 덮어쓰지 않습니다."
        )

    config: dict[str, Any] = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    classes = {int(key): str(value) for key, value in config["classes"].items()}
    mapping_rows = read_csv(mapping_path)
    validation_groups = choose_validation_groups(mapping_rows, args.valid_target, args.seed)

    archive_names: set[str]
    with zipfile.ZipFile(reviewed_zip) as archive:
        archive_names = set(archive.namelist())
        exported = yaml.safe_load(archive.read("data.yaml"))
        exported_names = {int(key): str(value) for key, value in exported["names"].items()}
        if exported_names != classes:
            raise ValueError(f"CVAT 클래스 순서가 다릅니다: {exported_names} != {classes}")

        train_images: list[Path] = []
        valid_images: list[Path] = []
        for row in mapping_rows:
            split = "valid" if row["group"] in validation_groups else "train"
            image_source = Path(row["source_image_path"])
            frame_name = row["cvat_frame_name"]
            image_target = output / "images" / split / frame_name
            label_target = output / "labels" / split / f"{Path(frame_name).stem}.txt"
            image_target.parent.mkdir(parents=True, exist_ok=True)
            label_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(image_source, image_target)
            label_name = f"labels/train/{Path(frame_name).stem}.txt"
            label_text = archive.read(label_name).decode("utf-8") if label_name in archive_names else ""
            label_target.write_text(label_text, encoding="utf-8")
            (valid_images if split == "valid" else train_images).append(image_target.resolve())

    replay_images = select_addverb_replay(
        addverb_train, len(classes), args.replay_per_class, args.seed
    )
    # AI-Hub seed를 여러 번 노출하되 Addverb replay도 함께 학습해 기존 희소 클래스
    # head가 사라지는 것을 막는다. 실제 파일은 한 번만 복사하고 manifest만 반복한다.
    combined_train = train_images * args.aihub_repeat + replay_images
    random.Random(args.seed).shuffle(combined_train)
    (output / "train.txt").write_text(
        "\n".join(str(path) for path in combined_train) + "\n", encoding="utf-8"
    )
    (output / "valid.txt").write_text(
        "\n".join(str(path) for path in valid_images) + "\n", encoding="utf-8"
    )
    data_yaml = {
        "path": str(output),
        "train": str((output / "train.txt").resolve()),
        "val": str((output / "valid.txt").resolve()),
        "nc": len(classes),
        "names": classes,
    }
    (output / "data.yaml").write_text(
        yaml.safe_dump(data_yaml, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )

    pilot_rows = read_csv(pilot_manifest)
    reviewed_paths = {str(Path(row["source_image_path"])) for row in mapping_rows}
    reviewed_groups = {row["group"] for row in mapping_rows}
    next_rows = choose_next_batch(
        pilot_rows, reviewed_paths, reviewed_groups, args.next_batch, args.seed
    )
    next_manifest = output / "next_batch_manifest.csv"
    with next_manifest.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(next_rows[0]))
        writer.writeheader()
        writer.writerows(next_rows)

    summary_rows = [
        {"item": "aihub_train_unique", "count": len(train_images)},
        {"item": "aihub_valid_unique", "count": len(valid_images)},
        {"item": "aihub_train_repeat", "count": args.aihub_repeat},
        {"item": "addverb_replay_unique", "count": len(replay_images)},
        {"item": "combined_train_entries", "count": len(combined_train)},
        {"item": "next_batch_images", "count": len(next_rows)},
        {"item": "next_batch_unseen_groups", "count": len({r['group'] for r in next_rows} - reviewed_groups)},
    ]
    with (output / "preparation_summary.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=("item", "count"))
        writer.writeheader()
        writer.writerows(summary_rows)

    print(f"AI-Hub train/valid: {len(train_images)}/{len(valid_images)}")
    print(f"Addverb replay: {len(replay_images)}")
    print(f"통합 train manifest: {len(combined_train)}")
    print(f"다음 검수 후보: {len(next_rows)}")
    print(f"완료: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
