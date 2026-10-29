"""검수 결과를 반영한 LOCO 전체 Train 확장본을 만든다.

구성 원칙
---------
1. 이전에 사람이 검수한 858장 Train과 207/230장 Validation/Test는 그대로 유지한다.
2. 이번 CVAT 검수 1,243장은 저장된 최종 rectangle만 정답으로 사용한다.
3. 감사 표본에서 100% 유지된 고신뢰 후보의 남은 60장은 자동 라벨로 사용한다.
4. 후보 없음 감사 150장에서 cart/person 미탐이 0건이었으므로 남은 1,801장은
   cart/person 음성 데이터로 사용하되 기존 LOCO의 forklift/palletjack annotation은
   후보 label 파일에 보존된 값 그대로 유지한다.
5. 자동 annotation은 Validation/Test 정답에 절대 사용하지 않는다.

원본 LOCO와 기존 정제본은 읽기만 한다. 출력 이미지는 가능하면 hard link로 만들어
디스크 중복을 줄이고, 파일시스템이 지원하지 않을 때만 복사한다.
"""

from __future__ import annotations

import csv
import json
import os
import shutil
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OLD_DATASET = ROOT / "data" / "processed" / "final_five_class" / "loco_reviewed_v1"
CANDIDATE_DIR = ROOT / "data" / "processed" / "loco_cart_person_candidates_v2"
PACKAGE_DIR = ROOT / "data" / "processed" / "cvat_loco_cart_person_v2"
REVIEW_JSON = (
    ROOT
    / "data"
    / "processed"
    / "cvat_exports"
    / "loco_cart_person_v2_reviewed_raw.json"
)
OUTPUT = ROOT / "data" / "processed" / "final_five_class" / "loco_full_train_v2"
REPORT = ROOT / "reports" / "loco_full_train_v2.md"
STATS_CSV = ROOT / "reports" / "loco_full_train_v2_class_statistics.csv"

CLASS_NAMES = ("AMR", "cart", "forklift", "palletjack", "person")
TASK_TO_BATCH = {8: 1, 9: 2, 10: 3}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def link_or_copy(source: Path, destination: Path) -> None:
    """동일 볼륨에서는 hard link, 불가능한 환경에서는 일반 복사를 사용한다."""

    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        return
    try:
        os.link(source, destination)
    except OSError:
        shutil.copy2(source, destination)


def write_label(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(lines)
    path.write_text(text + ("\n" if text else ""), encoding="utf-8")


def count_label_lines(path: Path) -> Counter[str]:
    counts: Counter[str] = Counter()
    if not path.is_file():
        return counts
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) >= 5:
            counts[CLASS_NAMES[int(parts[0])]] += 1
    return counts


def reviewed_v2_labels() -> tuple[dict[str, list[str]], dict[str, dict[str, str]]]:
    """CVAT 픽셀 좌표를 최종 5-class YOLO 좌표로 변환한다."""

    raw = json.loads(REVIEW_JSON.read_text(encoding="utf-8"))
    labels_by_source: dict[str, list[str]] = {}
    mapping_by_source: dict[str, dict[str, str]] = {}

    for task in raw["tasks"]:
        task_id = int(task["task_id"])
        batch = TASK_TO_BATCH[task_id]
        mapping_rows = read_csv(
            PACKAGE_DIR / f"loco_person_cart_batch{batch:02d}_mapping.csv"
        )
        mapping_by_frame = {row["cvat_frame_name"]: row for row in mapping_rows}
        label_names = {int(row["id"]): row["name"] for row in task["labels"]}
        shapes_by_frame: dict[int, list[dict]] = defaultdict(list)
        for shape in task["shapes"]:
            if shape.get("type") == "rectangle" and not shape.get("outside"):
                shapes_by_frame[int(shape["frame"])].append(shape)

        for frame_index, frame in enumerate(task["frames"]):
            mapping = mapping_by_frame[frame["name"]]
            source_key = str(Path(mapping["source_image_path"]).resolve()).casefold()
            width, height = float(frame["width"]), float(frame["height"])
            lines: list[str] = []
            for shape in shapes_by_frame.get(frame_index, []):
                class_name = label_names[int(shape["label_id"])]
                class_id = CLASS_NAMES.index(class_name)
                x1, y1, x2, y2 = map(float, shape["points"][:4])
                x1, x2 = sorted((max(0.0, x1), min(width, x2)))
                y1, y2 = sorted((max(0.0, y1), min(height, y2)))
                if x2 <= x1 or y2 <= y1:
                    continue
                cx = ((x1 + x2) / 2) / width
                cy = ((y1 + y2) / 2) / height
                box_width = (x2 - x1) / width
                box_height = (y2 - y1) / height
                lines.append(
                    f"{class_id} {cx:.8f} {cy:.8f} {box_width:.8f} {box_height:.8f}"
                )
            if source_key in labels_by_source:
                raise ValueError(f"검수 이미지 중복: {mapping['source_image_path']}")
            labels_by_source[source_key] = lines
            mapping_by_source[source_key] = mapping

    if len(labels_by_source) != 1_243:
        raise ValueError(f"v2 검수 결과 수 불일치: {len(labels_by_source)}")
    return labels_by_source, mapping_by_source


def main() -> None:
    reviewed_labels, reviewed_mappings = reviewed_v2_labels()
    candidate_rows = read_csv(CANDIDATE_DIR / "manifest.csv")
    old_rows = read_csv(OLD_DATASET / "manifest.csv")
    records: list[dict[str, object]] = []
    split_paths: dict[str, list[Path]] = defaultdict(list)
    source_counts: Counter[str] = Counter()

    # 기존 사람 검수 세트는 평가 기준을 바꾸지 않기 위해 파일과 split을 그대로 복제한다.
    for index, row in enumerate(old_rows, start=1):
        split = row["split"]
        source_image = Path(row["output_image_path"])
        source_label = Path(row["output_label_path"])
        extension = source_image.suffix.lower()
        name = f"seed_{index:06d}{extension}"
        output_image = OUTPUT / "images" / split / name
        output_label = OUTPUT / "labels" / split / f"seed_{index:06d}.txt"
        link_or_copy(source_image, output_image)
        link_or_copy(source_label, output_label)
        split_paths[split].append(output_image.resolve())
        source_counts["human_review_v1"] += 1
        records.append(
            {
                "split": split,
                "label_source": "human_review_v1",
                "source_image_path": row["source_image_path"],
                "output_image_path": str(output_image.resolve()),
                "output_label_path": str(output_label.resolve()),
                "group": row["group"],
            }
        )

    train_candidates = [row for row in candidate_rows if row["split"] == "train"]
    if len(train_candidates) != 3_104:
        raise ValueError(f"신규 Train 후보 수 불일치: {len(train_candidates)}")

    for row in train_candidates:
        source_image = Path(row["source_image_path"])
        source_key = str(source_image.resolve()).casefold()
        sequence = int(row["sequence"])
        tier = row["review_tier"]
        if source_key in reviewed_labels:
            label_lines = reviewed_labels[source_key]
            label_source = "human_review_v2"
        elif tier == "auto_accept":
            label_lines = Path(row["candidate_label_path"]).read_text(
                encoding="utf-8"
            ).splitlines()
            label_source = "audited_auto_accept"
        elif tier == "none":
            label_lines = Path(row["candidate_label_path"]).read_text(
                encoding="utf-8"
            ).splitlines()
            label_source = "audited_candidate_empty"
        else:
            raise ValueError(
                f"수동 후보가 검수 결과에 없음: sequence={sequence}, tier={tier}"
            )

        extension = source_image.suffix.lower()
        output_image = OUTPUT / "images" / "train" / f"v2_{sequence:06d}{extension}"
        output_label = OUTPUT / "labels" / "train" / f"v2_{sequence:06d}.txt"
        link_or_copy(source_image, output_image)
        write_label(output_label, label_lines)
        split_paths["train"].append(output_image.resolve())
        source_counts[label_source] += 1
        records.append(
            {
                "split": "train",
                "label_source": label_source,
                "source_image_path": str(source_image.resolve()),
                "output_image_path": str(output_image.resolve()),
                "output_label_path": str(output_label.resolve()),
                "group": row["group"],
            }
        )

    expected_splits = {"train": 3_962, "valid": 207, "test": 230}
    for split, expected in expected_splits.items():
        actual = len(split_paths[split])
        if actual != expected:
            raise ValueError(f"{split} 이미지 수 불일치: 예상 {expected}, 실제 {actual}")
        (OUTPUT / f"{split}.txt").write_text(
            "\n".join(map(str, split_paths[split])) + "\n", encoding="utf-8"
        )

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

    with (OUTPUT / "manifest.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)

    statistics: list[dict[str, object]] = []
    for split in ("train", "valid", "test"):
        counts: Counter[str] = Counter()
        images_with_labels = 0
        for image_path in split_paths[split]:
            label_path = Path(str(image_path).replace("\\images\\", "\\labels\\")).with_suffix(
                ".txt"
            )
            current = count_label_lines(label_path)
            counts.update(current)
            images_with_labels += int(sum(current.values()) > 0)
        for class_name in CLASS_NAMES:
            statistics.append(
                {
                    "split": split,
                    "class": class_name,
                    "annotations": counts[class_name],
                    "images": len(split_paths[split]),
                    "images_with_any_annotation": images_with_labels,
                }
            )

    with STATS_CSV.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(statistics[0]))
        writer.writeheader()
        writer.writerows(statistics)

    train_stats = {row["class"]: row["annotations"] for row in statistics if row["split"] == "train"}
    report_lines = [
        "# LOCO 전체 Train 확장본 v2",
        "",
        "## 구성",
        "",
        f"- Train: {len(split_paths['train']):,}장",
        f"- Validation: {len(split_paths['valid']):,}장",
        f"- Test: {len(split_paths['test']):,}장",
        f"- 이전 수동 검수: {source_counts['human_review_v1']:,}장",
        f"- 신규 수동 검수: {source_counts['human_review_v2']:,}장",
        f"- 감사 통과 고신뢰 자동 라벨: {source_counts['audited_auto_accept']:,}장",
        f"- 감사 통과 후보 없음 이미지: {source_counts['audited_candidate_empty']:,}장",
        "",
        "## Train 클래스별 annotation",
        "",
        "| 클래스 | 수량 |",
        "| --- | ---: |",
        *[f"| {name} | {int(train_stats[name]):,} |" for name in CLASS_NAMES],
        "",
        "- Validation/Test는 이전 사람 검수본을 그대로 유지함",
        "- 자동 라벨은 Train에만 포함함",
        "- 원본 LOCO 데이터는 수정하지 않음",
        f"- data.yaml: `{OUTPUT / 'data.yaml'}`",
        f"- 통계 CSV: `{STATS_CSV}`",
    ]
    REPORT.write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    print(f"train={len(split_paths['train'])}")
    print(f"valid={len(split_paths['valid'])}")
    print(f"test={len(split_paths['test'])}")
    print(f"sources={dict(source_counts)}")
    print(f"output={OUTPUT}")


if __name__ == "__main__":
    main()
