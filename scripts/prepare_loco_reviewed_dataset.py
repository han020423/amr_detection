"""검수 완료 LOCO CVAT annotation으로 5-class 정제본과 통합 학습 설정을 만든다.

처리 원칙
---------
* LOCO 원본 이미지와 ``loco-all-v1.json``은 읽기만 한다.
* CVAT 검수 결과도 수정하지 않고, 별도의 processed 데이터에 YOLO label을 쓴다.
* 최종 클래스는 ``AMR, cart, forklift, palletjack, person`` 다섯 개다.
* LOCO 원본의 ``pallet``은 최종 탐지 대상이 아니므로 label로 복원하지 않는다.
* 좌표 감사에서 명확히 확인된 지게차 1건만 ``palletjack``에서 ``forklift``로
  교정한다. 교정 근거와 shape ID를 보고서에 남겨 재현 가능하게 한다.
* 기존 통합 학습에 들어 있던 미재검수 LOCO 500장은 전부 제거하고, 이번에 사람이
  검수한 LOCO train 858장으로 교체한다. LOCO valid/test는 학습에 넣지 않는다.
"""

from __future__ import annotations

import csv
import json
import os
import shutil
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CVAT_EXPORT = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "cvat_exports"
    / "loco_person_cart_reviewed_raw.json"
)
MAPPING_ROOT = PROJECT_ROOT / "data" / "processed" / "cvat_loco_person_cart_v1"
LOCO_OUTPUT = (
    PROJECT_ROOT / "data" / "processed" / "final_five_class" / "loco_reviewed_v1"
)
BASE_DATASET = (
    PROJECT_ROOT / "data" / "processed" / "final_five_addverb_aihub400" / "seed_v2"
)
COMBINED_OUTPUT = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "final_five_addverb_aihub400_loco_reviewed"
    / "seed_v3"
)
REPORT_PATH = PROJECT_ROOT / "reports" / "loco_reviewed_dataset_v1.md"
STATISTICS_PATH = PROJECT_ROOT / "reports" / "loco_reviewed_class_statistics.csv"

CLASSES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}
CLASS_TO_ID = {name: class_id for class_id, name in CLASSES.items()}
TASK_TO_MAPPING = {
    5: "loco_person_cart_batch01_mapping.csv",
    6: "loco_person_cart_batch02_mapping.csv",
    7: "loco_person_cart_batch03_mapping.csv",
}

# 이 박스는 감사용 overlay에서 팔레트 운반차가 아니라 지게차로 명확히 보였다.
# 자동 규칙으로 여러 박스를 바꾸지 않고, 사람이 확인한 shape만 좁게 교정한다.
CLASS_CORRECTIONS = {
    10532: {
        "from": "palletjack",
        "to": "forklift",
        "reason": "시각 확인 결과 전동 지게차 본체와 포크를 포함한 박스",
    }
}


def read_csv(path: Path) -> list[dict[str, str]]:
    """Excel 호환 BOM이 있는 mapping CSV도 안전하게 읽는다."""

    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def label_path(image: Path) -> Path:
    """manifest 이미지 경로에서 대응하는 YOLO label 경로를 구한다."""

    parts = list(image.parts)
    try:
        index = len(parts) - 1 - parts[::-1].index("images")
    except ValueError as error:
        raise ValueError(f"images 폴더가 없는 경로: {image}") from error
    parts[index] = "labels"
    return Path(*parts).with_suffix(".txt")


def link_or_copy(source: Path, target: Path) -> str:
    """원본을 보존하면서 저장 공간을 아끼기 위해 hard link를 우선한다."""

    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, target)
        return "hardlink"
    except OSError:
        shutil.copy2(source, target)
        return "copy"


def read_manifest(path: Path) -> list[Path]:
    """빈 줄을 제외한 절대 이미지 경로 목록을 읽고 파일 존재를 확인한다."""

    result = [
        Path(line.strip()).resolve()
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    for image in result:
        if not image.is_file() or not label_path(image).is_file():
            raise FileNotFoundError(f"이미지 또는 label 누락: {image}")
    return result


def write_manifest(path: Path, images: list[Path]) -> None:
    """Ultralytics가 다른 작업 위치에서도 읽을 수 있도록 절대경로를 쓴다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(map(str, images)) + "\n", encoding="utf-8")


def write_data_yaml(path: Path, train: Path, valid: Path, test: Path) -> None:
    """최종 5-class 순서를 명시한 Ultralytics 설정을 생성한다."""

    payload = {
        "path": str(path.parent.resolve()),
        "train": str(train.resolve()),
        "val": str(valid.resolve()),
        "test": str(test.resolve()),
        "nc": len(CLASSES),
        "names": CLASSES,
    }
    path.write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )


def yolo_line(class_id: int, points: list[float], width: int, height: int) -> str:
    """CVAT의 모서리 좌표를 정규화된 YOLO 중심 좌표로 변환한다."""

    x1, y1, x2, y2 = map(float, points[:4])
    x1, x2 = sorted((max(0.0, min(x1, width)), max(0.0, min(x2, width))))
    y1, y2 = sorted((max(0.0, min(y1, height)), max(0.0, min(y2, height))))
    if x2 <= x1 or y2 <= y1:
        raise ValueError(f"면적이 없는 bbox: {points}, image={width}x{height}")
    center_x = (x1 + x2) / 2 / width
    center_y = (y1 + y2) / 2 / height
    box_width = (x2 - x1) / width
    box_height = (y2 - y1) / height
    return (
        f"{class_id} {center_x:.8f} {center_y:.8f} "
        f"{box_width:.8f} {box_height:.8f}"
    )


def build_loco_dataset() -> dict[str, Any]:
    """CVAT snapshot을 split별 이미지와 YOLO label로 변환한다."""

    if LOCO_OUTPUT.exists():
        raise FileExistsError(f"기존 정제본을 덮어쓰지 않습니다: {LOCO_OUTPUT}")
    with CVAT_EXPORT.open(encoding="utf-8") as stream:
        exported = json.load(stream)

    output_images: dict[str, list[Path]] = defaultdict(list)
    class_counts: Counter[tuple[str, int]] = Counter()
    empty_counts: Counter[str] = Counter()
    storage: Counter[str] = Counter()
    manifest_rows: list[dict[str, Any]] = []
    corrected: list[dict[str, Any]] = []
    seen_sources: set[Path] = set()
    groups_by_split: dict[str, set[str]] = defaultdict(set)

    for task in exported["tasks"]:
        task_id = int(task["task_id"])
        mapping_rows = read_csv(MAPPING_ROOT / TASK_TO_MAPPING[task_id])
        mapping = {row["cvat_frame_name"]: row for row in mapping_rows}
        labels = {int(item["id"]): item["name"] for item in task["labels"]}
        if set(labels.values()) != set(CLASSES.values()):
            raise ValueError(f"Task {task_id} 클래스가 최종 5-class와 다름: {labels}")

        shapes_by_frame: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for shape in task["shapes"]:
            if shape["type"] != "rectangle" or float(shape.get("rotation", 0)) != 0.0:
                raise ValueError(f"지원하지 않는 CVAT shape: {shape}")
            shapes_by_frame[int(shape["frame"])].append(shape)

        if len(task["frames"]) != len(mapping):
            raise ValueError(
                f"Task {task_id} frame/mapping 수 불일치: "
                f"{len(task['frames'])} != {len(mapping)}"
            )

        for frame_index, frame in enumerate(task["frames"]):
            frame_name = frame["name"]
            row = mapping[frame_name]
            split = row["split"]
            source = Path(row["source_image_path"]).resolve()
            if source in seen_sources:
                raise ValueError(f"검수본에 같은 원본 이미지 중복: {source}")
            if not source.is_file():
                raise FileNotFoundError(f"LOCO 원본 이미지 누락: {source}")
            seen_sources.add(source)
            groups_by_split[split].add(row["group"])

            # 배치마다 CVAT 파일 번호가 다시 시작하므로 task ID를 붙여 충돌을 막는다.
            output_name = f"task{task_id:02d}_{frame_name}"
            image_target = LOCO_OUTPUT / "images" / split / output_name
            label_target = (
                LOCO_OUTPUT / "labels" / split / f"{Path(output_name).stem}.txt"
            )
            storage[link_or_copy(source, image_target)] += 1

            label_lines: list[str] = []
            frame_counts: Counter[str] = Counter()
            for shape in shapes_by_frame.get(frame_index, []):
                label_name = labels[int(shape["label_id"])]
                correction = CLASS_CORRECTIONS.get(int(shape["id"]))
                if correction:
                    if label_name != correction["from"]:
                        raise ValueError(
                            f"교정 shape의 기존 class가 예상과 다름: {shape['id']} {label_name}"
                        )
                    corrected.append(
                        {
                            "shape_id": shape["id"],
                            "frame": frame_name,
                            "from": label_name,
                            "to": correction["to"],
                            "reason": correction["reason"],
                        }
                    )
                    label_name = correction["to"]
                class_id = CLASS_TO_ID[label_name]
                label_lines.append(
                    yolo_line(
                        class_id,
                        shape["points"],
                        int(frame["width"]),
                        int(frame["height"]),
                    )
                )
                class_counts[(split, class_id)] += 1
                frame_counts[label_name] += 1

            label_target.parent.mkdir(parents=True, exist_ok=True)
            label_target.write_text(
                "\n".join(label_lines) + ("\n" if label_lines else ""),
                encoding="utf-8",
            )
            if not label_lines:
                empty_counts[split] += 1
            output_images[split].append(image_target.resolve())
            manifest_rows.append(
                {
                    "task_id": task_id,
                    "split": split,
                    "group": row["group"],
                    "cvat_frame_name": frame_name,
                    "source_image_path": str(source),
                    "output_image_path": str(image_target.resolve()),
                    "output_label_path": str(label_target.resolve()),
                    "annotation_count": len(label_lines),
                    "class_counts": json.dumps(frame_counts, ensure_ascii=False),
                }
            )

    if len(corrected) != len(CLASS_CORRECTIONS):
        raise ValueError(f"예정한 class 교정이 모두 적용되지 않음: {corrected}")
    if set(output_images) != {"train", "valid", "test"}:
        raise ValueError(f"split 누락: {set(output_images)}")
    # 동일 촬영 group이 서로 다른 split으로 넘어가면 연속 장면 누출이 생긴다.
    for left, right in (("train", "valid"), ("train", "test"), ("valid", "test")):
        overlap = groups_by_split[left] & groups_by_split[right]
        if overlap:
            raise ValueError(f"split 간 촬영 group 중복({left}/{right}): {sorted(overlap)}")

    for split, images in output_images.items():
        write_manifest(LOCO_OUTPUT / f"{split}.txt", images)
    write_data_yaml(
        LOCO_OUTPUT / "data.yaml",
        LOCO_OUTPUT / "train.txt",
        LOCO_OUTPUT / "valid.txt",
        LOCO_OUTPUT / "test.txt",
    )
    with (LOCO_OUTPUT / "manifest.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=list(manifest_rows[0]))
        writer.writeheader()
        writer.writerows(manifest_rows)

    return {
        "images": {split: len(images) for split, images in output_images.items()},
        "class_counts": class_counts,
        "empty_counts": empty_counts,
        "storage": storage,
        "corrected": corrected,
        "train_images": output_images["train"],
    }


def build_combined_dataset(loco_train: list[Path]) -> dict[str, Any]:
    """기존 학습에서 LOCO 500장을 빼고 검수 LOCO train 858장을 넣는다."""

    if COMBINED_OUTPUT.exists():
        raise FileExistsError(f"기존 통합 설정을 덮어쓰지 않습니다: {COMBINED_OUTPUT}")
    config = yaml.safe_load((BASE_DATASET / "data.yaml").read_text(encoding="utf-8"))
    names = {int(key): str(value) for key, value in config["names"].items()}
    if names != CLASSES:
        raise ValueError(f"기존 데이터의 class 순서가 다름: {names}")

    train = read_manifest(Path(config["train"]))
    valid = read_manifest(Path(config["val"]))
    test = read_manifest(Path(config["test"]))
    # 기존 LOCO safe 출력명은 원본 이름의 ``_loco_`` 표식을 보존한다.
    old_loco = [image for image in train if "_loco_" in image.name.casefold()]
    if len(old_loco) != 500:
        raise ValueError(f"제거 대상 기존 LOCO가 예상 500장과 다름: {len(old_loco)}")
    old_loco_set = set(old_loco)
    combined_train = [image for image in train if image not in old_loco_set] + loco_train

    COMBINED_OUTPUT.mkdir(parents=True)
    write_manifest(COMBINED_OUTPUT / "train.txt", combined_train)
    write_manifest(COMBINED_OUTPUT / "valid.txt", valid)
    write_manifest(COMBINED_OUTPUT / "test.txt", test)
    write_data_yaml(
        COMBINED_OUTPUT / "data.yaml",
        COMBINED_OUTPUT / "train.txt",
        COMBINED_OUTPUT / "valid.txt",
        COMBINED_OUTPUT / "test.txt",
    )

    # 기존 LOCO 500장을 모두 제거했기 때문에 reviewed valid/test가 학습에 섞일
    # 가능성은 없으며, 검수 LOCO에서는 train만 명시적으로 추가했다.
    return {
        "base_train": len(train),
        "removed_old_loco": len(old_loco),
        "added_reviewed_loco": len(loco_train),
        "combined_train": len(combined_train),
        "valid": len(valid),
        "test": len(test),
    }


def write_reports(loco: dict[str, Any], combined: dict[str, Any]) -> None:
    """클래스 통계 CSV와 사람이 읽을 수 있는 처리 보고서를 작성한다."""

    statistic_rows: list[dict[str, Any]] = []
    for split in ("train", "valid", "test"):
        total = sum(loco["class_counts"][(split, class_id)] for class_id in CLASSES)
        for class_id, class_name in CLASSES.items():
            count = loco["class_counts"][(split, class_id)]
            statistic_rows.append(
                {
                    "dataset": "loco_reviewed_v1",
                    "split": split,
                    "class_id": class_id,
                    "class_name": class_name,
                    "annotation_count": count,
                    "annotation_ratio": round(count / total, 6) if total else 0.0,
                }
            )
    with STATISTICS_PATH.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(statistic_rows[0]))
        writer.writeheader()
        writer.writerows(statistic_rows)

    report = [
        "# LOCO 수동 검수 정제본 v1",
        "",
        "## Pallet/Palletjack 확인 결과",
        "",
        "- CVAT 최종 palletjack 836개 중 LOCO 원본 pallet_truck과 직접 일치: 833개",
        "- 원본 큰 박스와 달라 직접 확인한 실제 palletjack: 2개",
        "- 일반 pallet을 palletjack으로 잘못 남긴 박스: 0개",
        "- 지게차를 palletjack으로 잘못 지정한 박스: 1개(shape 10532)",
        "- 위 1개는 CVAT/원본을 수정하지 않고 정제본에서 forklift로 교정",
        "",
        "## LOCO 정제본 구성",
        "",
        "| split | 이미지 | 빈 라벨 | AMR | cart | forklift | palletjack | person |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for split in ("train", "valid", "test"):
        values = [loco["class_counts"][(split, class_id)] for class_id in CLASSES]
        report.append(
            f"| {split} | {loco['images'][split]:,} | {loco['empty_counts'][split]:,} | "
            + " | ".join(f"{value:,}" for value in values)
            + " |"
        )
    report.extend(
        [
            "",
            "- 같은 촬영 group의 split 간 중복: 0건",
            f"- 이미지 저장: hardlink {loco['storage']['hardlink']:,}장, copy {loco['storage']['copy']:,}장",
            "- 원본 LOCO 이미지 및 annotation 수정: 없음",
            "",
            "## 다음 학습용 통합 구성",
            "",
            f"- 기존 Train: {combined['base_train']:,}개 항목",
            f"- 기존 미재검수 LOCO 제거: {combined['removed_old_loco']:,}장",
            f"- 신규 검수 LOCO Train 추가: {combined['added_reviewed_loco']:,}장",
            f"- 최종 Train: {combined['combined_train']:,}개 항목",
            f"- 모델 선택용 기존 Validation 유지: {combined['valid']:,}장",
            f"- 고정 Test 유지: {combined['test']:,}장",
            "- LOCO Validation 207장과 Test 230장은 학습에서 제외하고 별도 평가에만 사용",
            "",
            "## 생성 위치",
            "",
            f"- LOCO 정제본: `{LOCO_OUTPUT}`",
            f"- 통합 학습 설정: `{COMBINED_OUTPUT / 'data.yaml'}`",
            f"- 클래스 통계: `{STATISTICS_PATH}`",
        ]
    )
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(report) + "\n", encoding="utf-8")


def main() -> int:
    """정제본, 통합 manifest, 통계 보고서를 순서대로 생성한다."""

    loco = build_loco_dataset()
    combined = build_combined_dataset(loco["train_images"])
    write_reports(loco, combined)
    print(json.dumps(combined, ensure_ascii=False, indent=2))
    print(f"loco_data={LOCO_OUTPUT / 'data.yaml'}")
    print(f"combined_data={COMBINED_OUTPUT / 'data.yaml'}")
    print(f"report={REPORT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
