"""변환된 Isaac Sim YOLO shard를 파일명 충돌 없이 하나로 합친다."""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

import yaml


class MergeError(RuntimeError):
    """불완전하거나 서로 다른 shard의 병합을 막기 위한 오류."""


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Isaac Sim YOLO shard 병합")
    parser.add_argument("--inputs", type=Path, nargs="+", required=True)
    parser.add_argument(
        "--output", type=Path, default=root / "data/processed/isaac_sdg_v1"
    )
    return parser.parse_args()


def link_or_copy(source: Path, target: Path) -> str:
    try:
        os.link(source, target)
        return "hardlink"
    except OSError:
        shutil.copy2(source, target)
        return "copy"


def load_names(dataset: Path) -> dict[int, str]:
    config_path = dataset / "data.yaml"
    if not config_path.is_file():
        raise MergeError(f"data.yaml이 없습니다: {dataset}")
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    raw_names = config.get("names")
    if isinstance(raw_names, list):
        return {index: str(name) for index, name in enumerate(raw_names)}
    if isinstance(raw_names, dict):
        return {int(index): str(name) for index, name in raw_names.items()}
    raise MergeError(f"names 형식을 읽을 수 없습니다: {config_path}")


def merge(inputs: list[Path], output: Path) -> dict[str, Any]:
    datasets = [path.resolve() for path in inputs]
    output = output.resolve()
    if output.exists():
        raise FileExistsError(f"기존 결과를 덮어쓰지 않습니다: {output}")
    if not datasets:
        raise MergeError("입력 shard가 없습니다.")

    names = load_names(datasets[0])
    for dataset in datasets[1:]:
        if load_names(dataset) != names:
            raise MergeError(f"class names가 다른 shard입니다: {dataset}")

    candidates: list[tuple[int, str, Path, Path]] = []
    for shard_index, dataset in enumerate(datasets):
        for split in ("train", "audit"):
            image_dir = dataset / "images" / split
            label_dir = dataset / "labels" / split
            if not image_dir.is_dir() or not label_dir.is_dir():
                raise MergeError(f"YOLO split 폴더가 없습니다: {dataset}, {split}")
            for image_path in sorted(image_dir.iterdir()):
                if image_path.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
                    continue
                label_path = label_dir / f"{image_path.stem}.txt"
                if not label_path.is_file():
                    raise MergeError(f"라벨이 없습니다: {label_path}")
                candidates.append((shard_index, split, image_path, label_path))
    if not candidates:
        raise MergeError("병합할 이미지가 없습니다.")

    for split in ("train", "audit"):
        (output / "images" / split).mkdir(parents=True)
        (output / "labels" / split).mkdir(parents=True)

    class_counts: Counter[str] = Counter()
    split_counts: Counter[str] = Counter()
    rows: list[dict[str, Any]] = []
    for shard_index, split, image_path, label_path in candidates:
        target_stem = f"shard{shard_index:02d}_{image_path.stem}"
        target_image = output / "images" / split / f"{target_stem}{image_path.suffix.lower()}"
        target_label = output / "labels" / split / f"{target_stem}.txt"
        image_mode = link_or_copy(image_path, target_image)
        label_mode = link_or_copy(label_path, target_label)
        split_counts[split] += 1
        for line_number, line in enumerate(
            label_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if not line.strip():
                continue
            fields = line.split()
            if len(fields) != 5:
                raise MergeError(f"YOLO 라벨 형식 오류: {label_path}:{line_number}")
            class_id = int(fields[0])
            if class_id not in names:
                raise MergeError(f"class ID 오류: {label_path}:{line_number}")
            class_counts[names[class_id]] += 1
        rows.append(
            {
                "shard": shard_index,
                "split": split,
                "source_image": str(image_path),
                "source_label": str(label_path),
                "image": str(target_image),
                "label": str(target_label),
                "image_mode": image_mode,
                "label_mode": label_mode,
            }
        )

    data_yaml = {
        "path": str(output),
        "train": "images/train",
        "val": "images/audit",
        "names": names,
    }
    (output / "data.yaml").write_text(
        yaml.safe_dump(data_yaml, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    with (output / "manifest.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = {
        "sources": [str(path) for path in datasets],
        "images": dict(split_counts),
        "class_bbox_counts": dict(class_counts),
    }
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


def main() -> int:
    args = parse_args()
    print(json.dumps(merge(args.inputs, args.output), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
