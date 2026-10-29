"""다섯 번째 검수 묶음을 합쳐 AI-Hub Seed v5 학습 데이터를 만든다.

Seed v4에는 사람이 검수한 AI-Hub 이미지 350장이 들어 있다. 마지막으로 남은
batch2c 100장을 추가하면 train 390장, 고정 validation/test 각 30장으로 총
450장의 확정 라벨이 된다. 새 100장은 처음부터 train 시퀀스에서만 선별했으므로
validation/test를 바꾸지 않는다. 이렇게 해야 Seed v4와 v5의 성능 차이를 새
검수 데이터의 효과로 비교할 수 있다.

AI-Hub 검수본에는 여전히 AMR·ladder 양성이 없고 palletjack도 매우 적으므로
Addverb replay를 유지한다. 원본, Seed v4, CVAT export는 읽기만 하며 결과는
``data/processed/aihub_seed_v5``에 새로 만든다. 자동 후보는 사용하지 않고
CVAT에서 사람이 저장한 최종 라벨만 학습에 포함한다.
"""

from __future__ import annotations

import argparse
import random
from pathlib import Path

import yaml

from prepare_aihub_seed_dataset import select_addverb_replay
from prepare_aihub_seed_v2 import resolve, write_csv
from prepare_aihub_seed_v3 import (
    add_reviewed_batch,
    copy_existing_seed,
    count_classes,
    read_csv,
)


def parse_args() -> argparse.Namespace:
    """이전 Seed 실험과 같은 반복·replay 설정을 기본값으로 제공한다."""

    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="AI-Hub 검수 450장 Seed v5 데이터 준비")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--seed-v4", type=Path, default=Path("data/processed/aihub_seed_v4")
    )
    parser.add_argument(
        "--reviewed",
        type=Path,
        default=Path(
            "data/processed/cvat_aihub_seed_batch2c/"
            "aihub_seed_batch2c_reviewed_yolo11.zip"
        ),
    )
    parser.add_argument(
        "--mapping",
        type=Path,
        default=Path("data/processed/cvat_aihub_seed_batch2c/aihub_review_mapping.csv"),
    )
    parser.add_argument(
        "--addverb-train",
        type=Path,
        default=Path("data/processed/addverb_v2_grouped/train.txt"),
    )
    parser.add_argument(
        "--config", type=Path, default=Path("configs/taxonomy_addverb_v1.yaml")
    )
    parser.add_argument(
        "--output", type=Path, default=Path("data/processed/aihub_seed_v5")
    )
    parser.add_argument("--aihub-repeat", type=int, default=3)
    parser.add_argument("--replay-per-class", type=int, default=40)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    seed_v4 = resolve(root, args.seed_v4)
    output = resolve(root, args.output)
    if output.exists():
        raise FileExistsError(f"기존 결과를 덮어쓰지 않습니다: {output}")

    config = yaml.safe_load(resolve(root, args.config).read_text(encoding="utf-8"))
    classes = {int(key): str(value) for key, value in config["classes"].items()}
    group_rows = read_csv(seed_v4 / "group_split.csv")
    train_groups = {row["sequence"] for row in group_rows if row["split"] == "train"}

    # Seed v4의 확정 이미지·라벨을 복사한 뒤 마지막 100장만 뒤에 붙인다.
    paths = copy_existing_seed(seed_v4, output)
    new_paths, new_records = add_reviewed_batch(
        resolve(root, args.reviewed),
        resolve(root, args.mapping),
        classes,
        train_groups,
        output,
        len(paths["train"]) + len(paths["valid"]) + len(paths["test"]),
    )

    # Seed v4에 이미 들어간 원본 경로와 교집합이 없어야 같은 장면이 중복 학습되지
    # 않는다. 기존 manifest는 최초 150장, batch2a, batch2b 세 묶음으로 나뉜다.
    old_manifest_paths = [
        seed_v4.parent / "aihub_seed_v2" / "reviewed_manifest.csv",
        seed_v4.parent / "aihub_seed_v3" / "batch2a_reviewed_manifest.csv",
        seed_v4 / "batch2b_reviewed_manifest.csv",
    ]
    old_sources = {
        row["source_image_path"]
        for manifest in old_manifest_paths
        for row in read_csv(manifest)
    }
    new_sources = {row["source_image_path"] for row in new_records}
    if old_sources & new_sources:
        raise ValueError("기존 Seed v4와 새 검수 묶음에 중복 이미지가 있습니다.")
    paths["train"].extend(new_paths)

    # AI-Hub를 3회 반복하고 Addverb 희소 클래스 replay를 섞는 조건을 그대로
    # 유지해, Seed v4와의 비교에서 학습 데이터 수 외의 변수를 줄인다.
    replay = select_addverb_replay(
        resolve(root, args.addverb_train),
        len(classes),
        args.replay_per_class,
        args.seed,
    )
    train_entries = paths["train"] * args.aihub_repeat + replay
    random.Random(args.seed).shuffle(train_entries)
    for split, selected in (
        ("train", train_entries),
        ("valid", paths["valid"]),
        ("test", paths["test"]),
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
    (output / "group_split.csv").write_bytes((seed_v4 / "group_split.csv").read_bytes())
    write_csv(
        output / "batch2c_reviewed_manifest.csv",
        new_records,
        [
            "cvat_frame_name",
            "sequence",
            "source_image_path",
            "prepared_image_path",
            "prepared_label_path",
            "bbox_count",
        ],
    )

    statistics = []
    for split in ("train", "valid", "test"):
        label_paths = [
            output / "labels" / split / f"{path.stem}.txt" for path in paths[split]
        ]
        counts = count_classes(label_paths, len(classes))
        for class_id, class_name in classes.items():
            statistics.append(
                {
                    "split": split,
                    "class_id": class_id,
                    "class_name": class_name,
                    "bbox_count": counts[class_id],
                }
            )
    write_csv(
        output / "class_split_statistics.csv",
        statistics,
        ["split", "class_id", "class_name", "bbox_count"],
    )
    summary = [
        {"item": "aihub_train_unique", "count": len(paths["train"])},
        {"item": "aihub_valid_unique", "count": len(paths["valid"])},
        {"item": "aihub_test_unique", "count": len(paths["test"])},
        {"item": "aihub_repeat", "count": args.aihub_repeat},
        {"item": "addverb_replay_unique", "count": len(replay)},
        {"item": "combined_train_entries", "count": len(train_entries)},
        {"item": "reviewed_total", "count": sum(len(paths[s]) for s in paths)},
        {"item": "remaining_selected_batch_images", "count": 0},
    ]
    write_csv(output / "preparation_summary.csv", summary, ["item", "count"])

    print(
        f"AI-Hub train/valid/test: {len(paths['train'])}/"
        f"{len(paths['valid'])}/{len(paths['test'])}"
    )
    print(f"Addverb replay: {len(replay)}")
    print(f"통합 train manifest: {len(train_entries)}")
    print("현재 선정한 300장 후보 중 남은 미검수 이미지: 0")
    print(f"완료: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
