"""LOCO cart/person 촬영 그룹 균형 평가 데이터셋을 만든다.

기존 Test는 230장 중 175장이 두 촬영 그룹에 몰려 있고 작은 객체 비율도
Validation보다 높았다. 라벨 오류와 평가 난이도 편중을 구분하기 위해 다음 원칙으로
새 데이터셋을 만든다.

* Train 3,962장은 그대로 유지해 학습 데이터 변화와 split 효과를 섞지 않는다.
* Validation/Test는 사람이 검수한 기존 평가 이미지만 사용한다.
* 큰 촬영 그룹은 시간 순서 전체에 걸쳐 균등 간격으로 줄이고 작은 그룹은 모두 쓴다.
* 모델 예측값이나 성능은 선별에 사용하지 않아 쉬운 이미지만 고르는 누출을 막는다.
* Validation은 그룹당 최대 24장, Test는 그룹당 최대 25장으로 제한한다.

원본과 기존 정제본은 수정하지 않고 hard link 기반 파생 데이터셋만 생성한다.
"""

from __future__ import annotations

import csv
import json
import os
import shutil
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "processed" / "final_five_class" / "loco_full_train_v2"
OUTPUT = ROOT / "data" / "processed" / "final_five_class" / "loco_balanced_eval_v3"
REPORT = ROOT / "reports" / "loco_balanced_eval_v3.md"
GROUP_CSV = ROOT / "reports" / "loco_balanced_eval_v3_groups.csv"

CLASS_NAMES = ("AMR", "cart", "forklift", "palletjack", "person")
CAPS = {"valid": 24, "test": 25}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def link_or_copy(source: Path, destination: Path) -> str:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        return "existing"
    try:
        os.link(source, destination)
        return "hardlink"
    except OSError:
        shutil.copy2(source, destination)
        return "copy"


def label_path(image: Path) -> Path:
    parts = list(image.parts)
    index = len(parts) - 1 - parts[::-1].index("images")
    parts[index] = "labels"
    return Path(*parts).with_suffix(".txt")


def evenly_spaced(rows: list[dict[str, str]], limit: int) -> list[dict[str, str]]:
    """예측값을 보지 않고 촬영 순서 전체에서 일정 간격으로 고른다."""

    ordered = sorted(rows, key=lambda row: row["source_image_path"])
    if len(ordered) <= limit:
        return ordered
    if limit == 1:
        return [ordered[len(ordered) // 2]]
    indexes = [round(index * (len(ordered) - 1) / (limit - 1)) for index in range(limit)]
    if len(set(indexes)) != limit:
        raise AssertionError("균등 간격 선별 index가 중복됐습니다.")
    return [ordered[index] for index in indexes]


def count_classes(path: Path) -> Counter[str]:
    counts: Counter[str] = Counter()
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) != 5:
            raise ValueError(f"YOLO label 형식 오류: {path}: {line}")
        counts[CLASS_NAMES[int(parts[0])]] += 1
    return counts


def main() -> None:
    source_rows = read_csv(SOURCE / "manifest.csv")
    selected: dict[str, list[dict[str, str]]] = {
        "train": [row for row in source_rows if row["split"] == "train"]
    }
    group_rows: list[dict[str, object]] = []

    for split in ("valid", "test"):
        grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
        for row in source_rows:
            if row["split"] == split:
                grouped[row["group"]].append(row)
        chosen: list[dict[str, str]] = []
        for group, rows in sorted(grouped.items()):
            current = evenly_spaced(rows, CAPS[split])
            chosen.extend(current)
            group_rows.append(
                {
                    "split": split,
                    "group": group,
                    "original_images": len(rows),
                    "selected_images": len(current),
                    "selection": "all" if len(rows) <= CAPS[split] else "evenly_spaced",
                }
            )
        selected[split] = chosen

    expected = {"train": 3_962, "valid": 133, "test": 105}
    manifests: list[dict[str, object]] = []
    storage: Counter[str] = Counter()
    class_counts: dict[str, Counter[str]] = defaultdict(Counter)
    empty_counts: Counter[str] = Counter()

    for split in ("train", "valid", "test"):
        output_images: list[Path] = []
        for index, row in enumerate(selected[split], start=1):
            source_image = Path(row["output_image_path"])
            source_label = Path(row["output_label_path"])
            extension = source_image.suffix.lower()
            name = f"{split}_{index:06d}{extension}"
            destination_image = OUTPUT / "images" / split / name
            destination_label = OUTPUT / "labels" / split / f"{Path(name).stem}.txt"
            storage[link_or_copy(source_image, destination_image)] += 1
            storage[link_or_copy(source_label, destination_label)] += 1
            counts = count_classes(source_label)
            class_counts[split].update(counts)
            empty_counts[split] += int(not counts)
            output_images.append(destination_image.resolve())
            manifests.append(
                {
                    "split": split,
                    "group": row["group"],
                    "source_image_path": row["source_image_path"],
                    "source_label_kind": row["label_source"],
                    "output_image_path": str(destination_image.resolve()),
                    "output_label_path": str(destination_label.resolve()),
                    "class_counts": json.dumps(counts, ensure_ascii=False),
                }
            )
        if len(output_images) != expected[split]:
            raise ValueError(
                f"{split} 이미지 수 불일치: 예상 {expected[split]}, 실제 {len(output_images)}"
            )
        (OUTPUT / f"{split}.txt").write_text(
            "\n".join(map(str, output_images)) + "\n", encoding="utf-8"
        )

    # 촬영 그룹은 split 간 겹치지 않아야 연속 프레임 누출을 막을 수 있다.
    groups_by_split = {
        split: {row["group"] for row in manifests if row["split"] == split}
        for split in ("train", "valid", "test")
    }
    for left, right in (("train", "valid"), ("train", "test"), ("valid", "test")):
        overlap = groups_by_split[left] & groups_by_split[right]
        if overlap:
            raise ValueError(f"split 간 촬영 그룹 중복 {left}/{right}: {sorted(overlap)}")

    data_yaml = [
        f"path: {OUTPUT.resolve()}",
        f"train: {(OUTPUT / 'train.txt').resolve()}",
        f"val: {(OUTPUT / 'valid.txt').resolve()}",
        f"test: {(OUTPUT / 'test.txt').resolve()}",
        "nc: 5",
        "names:",
        *[f"  {index}: {name}" for index, name in enumerate(CLASS_NAMES)],
    ]
    (OUTPUT / "data.yaml").write_text("\n".join(data_yaml) + "\n", encoding="utf-8")
    with (OUTPUT / "manifest.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(manifests[0]))
        writer.writeheader()
        writer.writerows(manifests)
    with GROUP_CSV.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(group_rows[0]))
        writer.writeheader()
        writer.writerows(group_rows)

    lines = [
        "# LOCO 촬영 그룹 균형 평가 데이터셋 v3",
        "",
        "## 구성",
        "",
        "| split | 이미지 | 촬영 그룹 | 빈 라벨 | cart | person |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for split in ("train", "valid", "test"):
        lines.append(
            f"| {split} | {expected[split]:,} | {len(groups_by_split[split])} | "
            f"{empty_counts[split]:,} | {class_counts[split]['cart']:,} | "
            f"{class_counts[split]['person']:,} |"
        )
    lines.extend(
        [
            "",
            "- Train은 v2와 동일한 3,962장",
            "- Validation/Test는 수동검수 annotation만 사용",
            "- 모델 예측값을 보지 않고 촬영 순서 기준 균등 간격 선별",
            "- split 간 촬영 그룹 중복 0건",
            "- 원본 및 기존 정제본 수정 없음",
            f"- data.yaml: `{OUTPUT / 'data.yaml'}`",
            f"- 그룹 선별표: `{GROUP_CSV}`",
        ]
    )
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"counts={expected}")
    print(f"storage={dict(storage)}")
    print(f"report={REPORT}")


if __name__ == "__main__":
    main()
