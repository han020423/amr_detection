"""네 번째 검수 묶음을 합쳐 AI-Hub Seed v4 학습 데이터를 만든다.

Seed v3에는 사람이 검수한 AI-Hub 이미지 250장이 들어 있다. 이번에 CVAT에서
확정한 batch2b 100장을 추가하면 총 350장이 된다. 새 100장은 기존에 정한
학습 시퀀스에서만 골랐으므로 train에 추가하고, validation/test 각 30장은
Seed v2부터 사용한 고정 평가셋을 그대로 유지한다. 평가셋을 바꾸지 않아야
Seed v3와 Seed v4의 성능 차이를 데이터 증가 효과로 비교할 수 있기 때문이다.

AI-Hub에는 AMR·ladder 양성이 없고 palletjack도 매우 적다. 따라서 Addverb
replay 이미지를 계속 섞어 7개 클래스 출력이 AI-Hub의 pallet 중심 분포로
무너지는 것을 완화한다. 원본, Seed v3, CVAT 내보내기는 수정하지 않으며 모든
결과는 ``data/processed/aihub_seed_v4``에 새로 생성한다.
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
    """경로와 반복 횟수를 받되 기존 Seed v3 실험값을 기본값으로 사용한다."""

    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="AI-Hub 검수 350장 Seed v4 데이터 준비")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--seed-v3", type=Path, default=Path("data/processed/aihub_seed_v3")
    )
    parser.add_argument(
        "--seed-v2-manifest",
        type=Path,
        default=Path("data/processed/aihub_seed_v2/reviewed_manifest.csv"),
    )
    parser.add_argument(
        "--reviewed",
        type=Path,
        default=Path(
            "data/processed/cvat_aihub_seed_batch2b/"
            "aihub_seed_batch2b_reviewed_100.zip"
        ),
    )
    parser.add_argument(
        "--mapping",
        type=Path,
        default=Path("data/processed/cvat_aihub_seed_batch2b/aihub_review_mapping.csv"),
    )
    parser.add_argument(
        "--remaining-manifest",
        type=Path,
        default=Path("data/processed/aihub_seed_v3/next_batch_manifest.csv"),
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
        "--output", type=Path, default=Path("data/processed/aihub_seed_v4")
    )
    parser.add_argument("--aihub-repeat", type=int, default=3)
    parser.add_argument("--replay-per-class", type=int, default=40)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    seed_v3 = resolve(root, args.seed_v3)
    output = resolve(root, args.output)
    if output.exists():
        raise FileExistsError(f"기존 결과를 덮어쓰지 않습니다: {output}")

    config = yaml.safe_load(resolve(root, args.config).read_text(encoding="utf-8"))
    classes = {int(key): str(value) for key, value in config["classes"].items()}
    group_rows = read_csv(seed_v3 / "group_split.csv")
    train_groups = {row["sequence"] for row in group_rows if row["split"] == "train"}

    # 기존 250장의 이미지·라벨을 그대로 복사한 뒤 새 확정본만 뒤에 붙인다.
    paths = copy_existing_seed(seed_v3, output)
    new_paths, new_records = add_reviewed_batch(
        resolve(root, args.reviewed),
        resolve(root, args.mapping),
        classes,
        train_groups,
        output,
        len(paths["train"]) + len(paths["valid"]) + len(paths["test"]),
    )

    # 최초 150장과 batch2a 100장의 원본 경로를 합쳐 중복 학습을 방지한다.
    old_sources = {
        row["source_image_path"]
        for row in read_csv(resolve(root, args.seed_v2_manifest))
    }
    old_sources.update(
        row["source_image_path"]
        for row in read_csv(seed_v3 / "batch2a_reviewed_manifest.csv")
    )
    new_sources = {row["source_image_path"] for row in new_records}
    if old_sources & new_sources:
        raise ValueError("기존 Seed v3와 새 검수 묶음에 중복 이미지가 있습니다.")
    paths["train"].extend(new_paths)

    # AI-Hub 확정본을 반복 노출하고 Addverb replay를 섞어 도메인 적응과
    # 기존 7개 클래스 보존을 동시에 노린다.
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
    (output / "group_split.csv").write_bytes((seed_v3 / "group_split.csv").read_bytes())
    write_csv(
        output / "batch2b_reviewed_manifest.csv",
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

    # Seed v3가 남겨 둔 200장 중 이번 100장을 제거한다. 남은 100장의 후보는
    # 과거 예측을 재사용하지 않고 Seed v4로 다시 생성해야 한다.
    remaining = [
        row
        for row in read_csv(resolve(root, args.remaining_manifest))
        if str(Path(row["image_path"]).resolve()) not in new_sources
    ]
    if len(remaining) != 100:
        raise ValueError(f"다음 미검수 후보는 100장이어야 합니다: {len(remaining)}")
    write_csv(
        output / "next_batch_manifest.csv",
        remaining,
        ["dataset", "group", "image_key", "image_path"],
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
