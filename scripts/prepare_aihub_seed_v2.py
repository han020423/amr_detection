"""CVAT에서 확정한 AI-Hub 150장을 Seed v2 데이터셋으로 구성한다.

첫 50장과 다음 100장은 서로 다른 CVAT Task에서 검수했으므로, 각 export ZIP과
원본 대응표를 함께 읽어 하나의 정답 데이터로 합친다. 이미지가 연속 촬영된
AI-Hub의 특성상 프레임 단위 무작위 분할은 비슷한 장면을 학습과 평가에 동시에
넣을 수 있다. 따라서 ``S_I_###`` 촬영 시퀀스 전체를 train/validation/test 중
한 곳에만 배정한다.

AI-Hub 150장에는 AMR과 ladder가 없으므로 Addverb 학습 이미지를 train에만
소량 replay한다. 이는 없는 AI-Hub 클래스를 임의로 만드는 작업이 아니라 기존
7-class 의미를 잊지 않게 하는 장치다. 원본 이미지, CVAT ZIP, 기존 processed
데이터는 수정하지 않고 ``data/processed/aihub_seed_v2``에 새 결과만 생성한다.
"""

from __future__ import annotations

import argparse
import csv
import random
import re
import shutil
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml

from prepare_aihub_seed_dataset import select_addverb_replay


EXPORT_SPECS = (
    (
        Path("data/processed/cvat_exports/aihub_pilot_reviewed.zip"),
        Path("data/processed/cvat_relabel_quickcheck_v2/aihub_review_mapping.csv"),
    ),
    (
        Path("data/processed/cvat_exports/aihub_seed_batch1_reviewed.zip"),
        Path("data/processed/cvat_aihub_seed_batch1/aihub_review_mapping.csv"),
    ),
)
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp"}


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="AI-Hub 검수 150장 Seed v2 데이터 준비")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--config", type=Path, default=Path("configs/taxonomy_addverb_v1.yaml")
    )
    parser.add_argument(
        "--addverb-train", type=Path,
        default=Path("data/processed/addverb_v2_grouped/train.txt"),
    )
    parser.add_argument(
        "--aihub-root", type=Path, default=Path("data/processed/aihub_v1")
    )
    parser.add_argument(
        "--output", type=Path, default=Path("data/processed/aihub_seed_v2")
    )
    parser.add_argument("--validation-group-ratio", type=float, default=0.20)
    parser.add_argument("--test-group-ratio", type=float, default=0.20)
    parser.add_argument("--aihub-repeat", type=int, default=5)
    parser.add_argument("--replay-per-class", type=int, default=40)
    parser.add_argument("--next-batch", type=int, default=300)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    """상대경로를 실행 위치가 아닌 프로젝트 루트를 기준으로 해석한다."""

    return path.resolve() if path.is_absolute() else (root / path).resolve()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def sequence_name(row: dict[str, str]) -> str:
    """원본 split 접두어와 무관한 실제 촬영 시퀀스 이름을 반환한다."""

    match = re.search(r"S_I_\d+", row["group"])
    if not match:
        raise ValueError(f"AI-Hub 시퀀스 이름을 해석할 수 없습니다: {row['group']}")
    return match.group(0)


def parse_label_text(text: str, class_count: int) -> list[str]:
    """CVAT YOLO 라벨을 검증하고 정규화된 줄 목록으로 반환한다."""

    lines: list[str] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        values = line.split()
        if len(values) != 5:
            raise ValueError(f"YOLO 라벨 열 수가 5가 아닙니다: line {line_number}: {line}")
        class_id = int(values[0])
        coords = [float(value) for value in values[1:]]
        if not 0 <= class_id < class_count:
            raise ValueError(f"taxonomy 범위를 벗어난 class_id={class_id}")
        if not all(0.0 <= value <= 1.0 for value in coords):
            raise ValueError(f"정규화 좌표 범위를 벗어났습니다: {line}")
        lines.append(" ".join(values))
    return lines


def load_reviewed_rows(
    root: Path, classes: dict[int, str]
) -> list[dict[str, Any]]:
    """두 CVAT export를 원본 경로·시퀀스·확정 라벨과 함께 합친다."""

    combined: list[dict[str, Any]] = []
    seen_sources: set[str] = set()
    for export_value, mapping_value in EXPORT_SPECS:
        export_path = resolve(root, export_value)
        mapping_path = resolve(root, mapping_value)
        rows = read_csv(mapping_path)
        with zipfile.ZipFile(export_path) as archive:
            archive_names = set(archive.namelist())
            exported = yaml.safe_load(archive.read("data.yaml"))
            exported_names = {
                int(key): str(value) for key, value in exported["names"].items()
            }
            if exported_names != classes:
                raise ValueError(
                    f"CVAT taxonomy 불일치: {export_path}: {exported_names} != {classes}"
                )
            for row in rows:
                source = str(Path(row["source_image_path"]).resolve())
                if source in seen_sources:
                    raise ValueError(f"두 검수 묶음에 같은 이미지가 중복됐습니다: {source}")
                seen_sources.add(source)
                stem = Path(row["cvat_frame_name"]).stem
                label_name = f"labels/train/{stem}.txt"
                text = (
                    archive.read(label_name).decode("utf-8")
                    if label_name in archive_names else ""
                )
                combined.append({
                    **row,
                    "source_image_path": source,
                    "sequence": sequence_name(row),
                    "label_lines": parse_label_text(text, len(classes)),
                    "reviewed_export": str(export_path),
                })
    if len(combined) != 150:
        raise ValueError(f"예상한 검수본은 150장인데 {len(combined)}장입니다.")
    return combined


def row_class_counts(row: dict[str, Any]) -> Counter[int]:
    return Counter(int(line.split()[0]) for line in row["label_lines"])


def choose_group_split(
    rows: list[dict[str, Any]], class_count: int, valid_ratio: float,
    test_ratio: float, seed: int
) -> dict[str, str]:
    """시퀀스 누수를 막으면서 평가 split의 클래스 구성을 최대한 맞춘다.

    희소한 palletjack·person 등이 한 평가 split에서 완전히 사라질 수 있으므로
    고정 seed로 여러 시퀀스 조합을 탐색한다. 이는 이미지 자체를 임의 복제하거나
    라벨을 변경하는 과정이 아니며, 목표 이미지 수와 전체 클래스 비율에 가장
    가까운 결정론적 그룹 배치를 찾는 과정이다.
    """

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[row["sequence"]].append(row)
    groups = sorted(grouped)
    valid_groups_n = max(1, round(len(groups) * valid_ratio))
    test_groups_n = max(1, round(len(groups) * test_ratio))
    total_counts = Counter()
    for row in rows:
        total_counts.update(row_class_counts(row))
    present = [class_id for class_id in range(class_count) if total_counts[class_id]]
    target_valid_images = len(rows) * valid_ratio
    target_test_images = len(rows) * test_ratio

    group_images = {group: len(grouped[group]) for group in groups}
    group_classes = {
        group: sum((row_class_counts(row) for row in grouped[group]), Counter())
        for group in groups
    }
    rng = random.Random(seed)
    best_score = float("inf")
    best: dict[str, str] | None = None
    for _ in range(30000):
        shuffled = list(groups)
        rng.shuffle(shuffled)
        valid = set(shuffled[:valid_groups_n])
        test = set(shuffled[valid_groups_n:valid_groups_n + test_groups_n])
        train = set(shuffled) - valid - test

        split_groups = {"train": train, "valid": valid, "test": test}
        score = 0.0
        for split, target_images in (
            ("valid", target_valid_images), ("test", target_test_images)
        ):
            image_count = sum(group_images[group] for group in split_groups[split])
            counts = sum(
                (group_classes[group] for group in split_groups[split]), Counter()
            )
            score += abs(image_count - target_images) * 4.0
            for class_id in present:
                # 평가 split에서 클래스가 사라지는 배치는 큰 벌점을 준다.
                if counts[class_id] == 0:
                    score += 10000.0
                expected = total_counts[class_id] * (image_count / len(rows))
                score += abs(counts[class_id] - expected) / max(1.0, expected)
        train_counts = sum((group_classes[group] for group in train), Counter())
        for class_id in present:
            if train_counts[class_id] == 0:
                score += 20000.0
        if score < best_score:
            best_score = score
            best = {
                group: split
                for split, selected in split_groups.items()
                for group in selected
            }
    if best is None:
        raise RuntimeError("시퀀스 단위 split을 구성하지 못했습니다.")
    return best


def write_reviewed_dataset(
    rows: list[dict[str, Any]], split_by_group: dict[str, str], output: Path
) -> dict[str, list[Path]]:
    """검수 이미지와 정답 라벨을 새 processed 폴더로 복사한다."""

    images_by_split: dict[str, list[Path]] = defaultdict(list)
    for index, row in enumerate(rows, start=1):
        split = split_by_group[row["sequence"]]
        source = Path(row["source_image_path"])
        name = f"{index:06d}_{row['sequence']}_{source.stem}{source.suffix.lower()}"
        image_target = output / "images" / split / name
        label_target = output / "labels" / split / f"{Path(name).stem}.txt"
        image_target.parent.mkdir(parents=True, exist_ok=True)
        label_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, image_target)
        lines = row["label_lines"]
        label_target.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        images_by_split[split].append(image_target.resolve())
        row["assigned_split"] = split
        row["prepared_image_path"] = str(image_target.resolve())
        row["prepared_label_path"] = str(label_target.resolve())
    return images_by_split


def frame_number(path: Path) -> int:
    match = re.search(r"frame_(\d+)", path.stem)
    return int(match.group(1)) if match else 0


def select_next_batch(
    aihub_root: Path, train_groups: set[str], reviewed_sources: set[str],
    count: int, seed: int
) -> list[dict[str, str]]:
    """학습 시퀀스에서 시간적으로 넓게 퍼진 다음 검수 프레임을 고른다.

    평가 시퀀스의 프레임은 향후에도 학습 후보로 뽑지 않는다. 각 시퀀스에서는
    이미 검수한 프레임과 새로 고른 프레임에서 가장 멀리 떨어진 이미지를 차례로
    선택해, 인접한 거의 동일 장면만 반복 라벨링하는 시간 낭비를 줄인다.
    """

    candidates: dict[str, list[Path]] = {}
    selected_numbers: dict[str, list[int]] = defaultdict(list)
    for sequence in sorted(train_groups):
        found = [
            path.resolve() for path in aihub_root.glob(f"*/images/{sequence}/*")
            if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
            and str(path.resolve()) not in reviewed_sources
        ]
        if found:
            candidates[sequence] = sorted(found, key=frame_number)
    for source in reviewed_sources:
        path = Path(source)
        if path.parent.name in train_groups:
            selected_numbers[path.parent.name].append(frame_number(path))

    rng = random.Random(seed + 100)
    group_order = sorted(candidates)
    rng.shuffle(group_order)
    selected: list[dict[str, str]] = []
    while len(selected) < count:
        added = False
        for sequence in group_order:
            available = candidates[sequence]
            if not available:
                continue
            anchors = selected_numbers[sequence]
            if anchors:
                choice = max(
                    available,
                    key=lambda path: (
                        min(abs(frame_number(path) - value) for value in anchors),
                        -frame_number(path),
                    ),
                )
            else:
                choice = available[len(available) // 2]
            available.remove(choice)
            number = frame_number(choice)
            selected_numbers[sequence].append(number)
            selected.append({
                "dataset": "aihub",
                "group": sequence,
                "image_key": f"{sequence}_{choice.stem}",
                "image_path": str(choice),
            })
            added = True
            if len(selected) >= count:
                break
        if not added:
            break
    return selected


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    output = resolve(root, args.output)
    if output.exists():
        raise FileExistsError(f"기존 결과를 덮어쓰지 않습니다: {output}")
    config = yaml.safe_load(resolve(root, args.config).read_text(encoding="utf-8"))
    classes = {int(key): str(value) for key, value in config["classes"].items()}
    rows = load_reviewed_rows(root, classes)
    split_by_group = choose_group_split(
        rows, len(classes), args.validation_group_ratio,
        args.test_group_ratio, args.seed
    )
    images_by_split = write_reviewed_dataset(rows, split_by_group, output)

    replay = select_addverb_replay(
        resolve(root, args.addverb_train), len(classes),
        args.replay_per_class, args.seed
    )
    combined_train = images_by_split["train"] * args.aihub_repeat + replay
    random.Random(args.seed).shuffle(combined_train)
    for split, paths in (
        ("train", combined_train),
        ("valid", images_by_split["valid"]),
        ("test", images_by_split["test"]),
    ):
        (output / f"{split}.txt").write_text(
            "\n".join(str(path) for path in paths) + "\n", encoding="utf-8"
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

    manifest_fields = [
        "cvat_frame_name", "sequence", "source_image_path", "assigned_split",
        "prepared_image_path", "prepared_label_path", "reviewed_export",
    ]
    write_csv(output / "reviewed_manifest.csv", rows, manifest_fields)
    group_rows = [
        {"sequence": group, "split": split}
        for group, split in sorted(split_by_group.items())
    ]
    write_csv(output / "group_split.csv", group_rows, ["sequence", "split"])

    class_rows: list[dict[str, Any]] = []
    for split in ("train", "valid", "test"):
        split_rows = [row for row in rows if row["assigned_split"] == split]
        counts = sum((row_class_counts(row) for row in split_rows), Counter())
        for class_id, class_name in classes.items():
            class_rows.append({
                "split": split,
                "class_id": class_id,
                "class_name": class_name,
                "bbox_count": counts[class_id],
                "image_count": sum(
                    class_id in row_class_counts(row) for row in split_rows
                ),
            })
    write_csv(
        output / "class_split_statistics.csv", class_rows,
        ["split", "class_id", "class_name", "bbox_count", "image_count"]
    )

    reviewed_sources = {row["source_image_path"] for row in rows}
    train_groups = {
        group for group, split in split_by_group.items() if split == "train"
    }
    next_rows = select_next_batch(
        resolve(root, args.aihub_root), train_groups, reviewed_sources,
        args.next_batch, args.seed
    )
    write_csv(
        output / "next_batch_manifest.csv", next_rows,
        ["dataset", "group", "image_key", "image_path"]
    )
    summary_rows = [
        {"item": f"aihub_{split}_images", "count": len(images_by_split[split])}
        for split in ("train", "valid", "test")
    ] + [
        {"item": "aihub_train_groups", "count": len(train_groups)},
        {"item": "addverb_replay_images", "count": len(replay)},
        {"item": "combined_train_entries", "count": len(combined_train)},
        {"item": "next_batch_images", "count": len(next_rows)},
    ]
    write_csv(output / "preparation_summary.csv", summary_rows, ["item", "count"])

    print(
        "AI-Hub train/valid/test: "
        f"{len(images_by_split['train'])}/{len(images_by_split['valid'])}/"
        f"{len(images_by_split['test'])}"
    )
    print(f"Addverb replay: {len(replay)}")
    print(f"통합 train manifest: {len(combined_train)}")
    print(f"다음 검수 후보: {len(next_rows)}")
    print(f"완료: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
