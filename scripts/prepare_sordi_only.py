"""SORDI Industrial Scene 01을 4-class YOLO 데이터셋으로 변환한다.

ZIP 내부의 46,268장 전체를 사용한다. 실제 annotation이 존재하는 요청 클래스
``dolly``, ``jack``, ``electrical_jack``, ``forklift``만 보존하고 나머지 물체는
현재 detector의 비대상(background)으로 취급한다.

연속 렌더가 train/test에 섞이는 위험을 줄이기 위해 같은 DR 폴더에서 연속 번호
100개를 한 group으로 묶은 뒤 group 단위 80/10/10 hash split을 적용한다.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

import yaml
from PIL import Image


CLASSES = {0: "dolly", 1: "jack", 2: "electrical_jack", 3: "forklift"}
CLASS_TO_ID = {name: class_id for class_id, name in CLASSES.items()}
SPLITS = ("train", "val", "test")


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="SORDI 4-class YOLO 변환")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--archive",
        type=Path,
        default=Path("data/raw/sordi/industrial-scene-01-dataset.zip"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/sordi_four_class"),
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--group-size", type=int, default=100)
    return parser.parse_args()


def resolve(root: Path, value: Path) -> Path:
    return value.resolve() if value.is_absolute() else (root / value).resolve()


def group_id(dataset: str, stem: str, group_size: int) -> str:
    match = re.match(r"^(\d+)", stem)
    if match:
        return f"{dataset}:{int(match.group(1)) // group_size:06d}"
    digest = hashlib.sha256(stem.encode("utf-8")).hexdigest()[:8]
    return f"{dataset}:name-{digest}"


def assign_split(group: str, seed: int) -> str:
    value = int.from_bytes(
        hashlib.sha256(f"{seed}:{group}".encode("utf-8")).digest()[:8], "big"
    ) % 10
    if value == 0:
        return "val"
    if value == 1:
        return "test"
    return "train"


def convert_boxes(
    raw_boxes: list[dict[str, Any]], width: int, height: int, source: str
) -> tuple[list[str], Counter[int]]:
    lines: list[str] = []
    counts: Counter[int] = Counter()
    for box in raw_boxes:
        name = str(box.get("ObjectClassName", ""))
        if name not in CLASS_TO_ID:
            continue
        left = max(0.0, min(float(width), float(box["Left"])))
        top = max(0.0, min(float(height), float(box["Top"])))
        right = max(0.0, min(float(width), float(box["Right"])))
        bottom = max(0.0, min(float(height), float(box["Bottom"])))
        if right <= left or bottom <= top:
            raise ValueError(f"잘못된 bbox: {source}: {box}")
        class_id = CLASS_TO_ID[name]
        center_x = ((left + right) / 2.0) / width
        center_y = ((top + bottom) / 2.0) / height
        box_width = (right - left) / width
        box_height = (bottom - top) / height
        values = (center_x, center_y, box_width, box_height)
        if not all(0.0 <= value <= 1.0 for value in values):
            raise ValueError(f"정규화 bbox 범위 오류: {source}: {box}")
        lines.append(
            f"{class_id} {center_x:.8f} {center_y:.8f} "
            f"{box_width:.8f} {box_height:.8f}"
        )
        counts[class_id] += 1
    return lines, counts


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def write_yaml(path: Path, train: Path, val: Path, test: Path) -> None:
    data = {
        "path": str(path.parent.resolve()),
        "train": str(train.resolve()),
        "val": str(val.resolve()),
        "test": str(test.resolve()),
        "names": CLASSES,
    }
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )


def main() -> int:
    args = parse_args()
    if args.group_size <= 0:
        raise ValueError("group-size는 양수여야 합니다")
    root = args.project_root.resolve()
    archive_path = resolve(root, args.archive)
    output = resolve(root, args.output)
    image_root = output / "images"
    label_root = output / "labels"
    output.mkdir(parents=True, exist_ok=True)

    manifests: dict[str, list[Path]] = {split: [] for split in SPLITS}
    manifests_by_dr: dict[tuple[str, str], list[Path]] = {
        (split, dataset): []
        for split in SPLITS
        for dataset in ("DR-1", "DR-2")
    }
    image_counts: Counter[tuple[str, str]] = Counter()
    box_counts: Counter[tuple[str, int]] = Counter()
    empty_counts: Counter[str] = Counter()
    group_splits: dict[str, str] = {}
    rows: list[dict[str, Any]] = []

    with zipfile.ZipFile(archive_path) as archive:
        members = set(archive.namelist())
        labels = sorted(
            member
            for member in members
            if "/labels/json/" in member and member.endswith(".json")
        )
        if len(labels) != 46_268:
            raise ValueError(f"예상과 다른 SORDI label 수: {len(labels):,}")

        for index, label_member in enumerate(labels, start=1):
            dataset, _, _, filename = Path(label_member).parts
            stem = Path(filename).stem
            image_member = f"{dataset}/images/{stem}.jpg"
            if image_member not in members:
                raise FileNotFoundError(f"대응 이미지 누락: {label_member}")
            group = group_id(dataset, stem, args.group_size)
            split = assign_split(group, args.seed)
            previous = group_splits.setdefault(group, split)
            if previous != split:
                raise RuntimeError(f"group split 불일치: {group}")

            image_bytes = archive.read(image_member)
            with Image.open(io.BytesIO(image_bytes)) as image:
                width, height = image.size
            raw_boxes = json.loads(archive.read(label_member))
            lines, counts = convert_boxes(raw_boxes, width, height, label_member)

            output_image = image_root / dataset / f"{stem}.jpg"
            output_label = label_root / dataset / f"{stem}.txt"
            output_image.parent.mkdir(parents=True, exist_ok=True)
            output_label.parent.mkdir(parents=True, exist_ok=True)
            if not output_image.is_file() or output_image.stat().st_size != len(image_bytes):
                output_image.write_bytes(image_bytes)
            output_label.write_text(
                "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8"
            )

            manifests[split].append(output_image.resolve())
            manifests_by_dr[(split, dataset)].append(output_image.resolve())
            image_counts[(split, dataset)] += 1
            if not lines:
                empty_counts[split] += 1
            for class_id, count in counts.items():
                box_counts[(split, class_id)] += count
            rows.append(
                {
                    "dataset": dataset,
                    "stem": stem,
                    "group_id": group,
                    "split": split,
                    "width": width,
                    "height": height,
                    "target_bbox_count": sum(counts.values()),
                    **{f"bbox_{CLASSES[cid]}": counts[cid] for cid in CLASSES},
                    "image": str(output_image.resolve()),
                    "label": str(output_label.resolve()),
                }
            )
            if index % 2_000 == 0 or index == len(labels):
                print(f"변환 {index:,}/{len(labels):,}", flush=True)

    for split, paths in manifests.items():
        (output / f"{split}.txt").write_text(
            "\n".join(str(path) for path in paths) + "\n", encoding="utf-8"
        )
    for (split, dataset), paths in manifests_by_dr.items():
        (output / f"{split}_{dataset.lower()}.txt").write_text(
            "\n".join(str(path) for path in paths) + ("\n" if paths else ""),
            encoding="utf-8",
        )

    write_yaml(
        output / "data.yaml",
        output / "train.txt",
        output / "val.txt",
        output / "test.txt",
    )
    for dataset in ("DR-1", "DR-2"):
        write_yaml(
            output / f"data_{dataset.lower()}.yaml",
            output / f"train_{dataset.lower()}.txt",
            output / f"val_{dataset.lower()}.txt",
            output / f"test_{dataset.lower()}.txt",
        )
    write_csv(output / "manifest.csv", rows)

    summary = {
        "source_archive": str(archive_path),
        "classes": CLASSES,
        "seed": args.seed,
        "group_size": args.group_size,
        "split_method": "sha256(seed:DR:floor(leading_frame_number/group_size)); 80/10/10",
        "images": {
            split: {
                "total": len(manifests[split]),
                "DR-1": image_counts[(split, "DR-1")],
                "DR-2": image_counts[(split, "DR-2")],
                "empty_target_labels": empty_counts[split],
            }
            for split in SPLITS
        },
        "boxes": {
            split: {CLASSES[cid]: box_counts[(split, cid)] for cid in CLASSES}
            for split in SPLITS
        },
        "groups": {
            split: sum(value == split for value in group_splits.values())
            for split in SPLITS
        },
    }
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"output: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
