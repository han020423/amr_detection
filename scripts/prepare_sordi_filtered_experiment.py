"""SORDI 합성 데이터에서 필요한 운반장비만 골라 기존 5-class 학습셋에 추가한다.

SORDI는 119개 클래스를 제공하지만 현재 프로젝트가 사용하는 최종 5-class 중
직접 대응되는 것은 cart, forklift, palletjack뿐이다. 따라서 아래처럼 의미가
명확한 원본 클래스만 변환한다.

* dolly / trolley / tugger_cart -> cart
* forklift -> forklift
* jack / electrical_jack -> palletjack

사람과 AMR은 SORDI에 없으므로 생성하거나 추정하지 않는다. 또한 합성 이미지
46,268장을 전부 넣으면 기존 실사 학습셋보다 합성 도메인이 커져 성능 비교가
왜곡될 수 있다. 각 공통 클래스가 등장하는 이미지를 같은 수만큼 무작위 선별해
합성 데이터의 비중을 제한한다. 기존 Validation/Test는 한 장도 바꾸지 않는다.

원본 ZIP과 기존 processed 데이터는 읽기만 하며, 변환 이미지와 YOLO 라벨은
별도의 ``data/processed`` 하위 폴더에 생성한다.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import random
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from PIL import Image


FINAL_CLASSES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}
SOURCE_TO_TARGET = {
    "dolly": 1,
    "trolley": 1,
    "tugger_cart": 1,
    "forklift": 2,
    "jack": 3,
    "electrical_jack": 3,
}


@dataclass(frozen=True)
class Candidate:
    """ZIP 내부 이미지 한 장과 그 안의 사용 가능한 원본 bbox를 묶는다."""

    dataset: str
    stem: str
    image_member: str
    label_member: str
    boxes: tuple[dict[str, Any], ...]

    @property
    def target_ids(self) -> set[int]:
        """한 이미지에 등장하는 변환 후 공통 클래스 ID 집합을 반환한다."""

        return {SOURCE_TO_TARGET[str(box["ObjectClassName"])] for box in self.boxes}


def parse_args() -> argparse.Namespace:
    """프로젝트 기본 경로와 합성 이미지의 클래스별 상한을 정의한다."""

    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="SORDI 운반장비 subset + 기존 5-class")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--sordi-zip",
        type=Path,
        default=Path("data/raw/sordi/industrial-scene-01-dataset.zip"),
    )
    parser.add_argument(
        "--base-data",
        type=Path,
        default=Path("data/processed/final_five_addverb_aihub400/seed_v2"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/final_five_sordi_filtered/seed_v1"),
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("reports/final_five_sordi_filtered_preparation.md"),
    )
    parser.add_argument(
        "--images-per-target",
        type=int,
        default=1000,
        help="cart/forklift/palletjack 각각에서 뽑을 최대 이미지 수",
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--audit-only",
        action="store_true",
        help="ZIP 전체 후보 통계만 출력하고 파일을 생성하지 않음",
    )
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    """CLI 상대경로를 프로젝트 루트 기준 절대경로로 고정한다."""

    return path.resolve() if path.is_absolute() else (root / path).resolve()


def label_path(image: Path) -> Path:
    """YOLO 이미지 경로의 마지막 images 폴더를 labels로 바꾼다."""

    parts = list(image.parts)
    try:
        index = len(parts) - 1 - parts[::-1].index("images")
    except ValueError as error:
        raise ValueError(f"images 폴더가 없는 경로입니다: {image}") from error
    parts[index] = "labels"
    return Path(*parts).with_suffix(".txt")


def read_manifest(path: Path) -> list[Path]:
    """기존 split manifest의 이미지와 라벨 존재 여부를 함께 검증한다."""

    images = [
        Path(line.strip()).resolve()
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    for image in images:
        if not image.is_file() or not label_path(image).is_file():
            raise FileNotFoundError(f"기존 이미지 또는 라벨 누락: {image}")
    return images


def scan_candidates(archive: zipfile.ZipFile) -> list[Candidate]:
    """46,268개 JSON을 읽고 지정한 여섯 원본 클래스가 있는 이미지만 찾는다.

    SORDI는 ``DR-x/labels/json/<id>.json``과
    ``DR-x/images/<id>.jpg``가 한 쌍이다. 웹 설명이 아니라 실제 ZIP member와
    JSON의 ``ObjectClassName``을 기준으로 연결한다.
    """

    names = set(archive.namelist())
    candidates: list[Candidate] = []
    for label_member in sorted(name for name in names if "/labels/json/" in name):
        parts = Path(label_member).parts
        if len(parts) != 4 or parts[1:3] != ("labels", "json"):
            continue
        dataset = parts[0]
        stem = Path(parts[3]).stem
        image_member = f"{dataset}/images/{stem}.jpg"
        if image_member not in names:
            raise FileNotFoundError(f"annotation 대응 이미지 누락: {label_member}")
        raw_boxes = json.loads(archive.read(label_member))
        boxes = tuple(
            box
            for box in raw_boxes
            if str(box.get("ObjectClassName")) in SOURCE_TO_TARGET
        )
        if boxes:
            candidates.append(
                Candidate(dataset, stem, image_member, label_member, boxes)
            )
    return candidates


def summarize(candidates: list[Candidate]) -> tuple[Counter[str], Counter[str]]:
    """원본 클래스별 bbox 수와 해당 클래스가 등장하는 이미지 수를 센다."""

    box_counts: Counter[str] = Counter()
    image_counts: Counter[str] = Counter()
    for candidate in candidates:
        source_classes = [str(box["ObjectClassName"]) for box in candidate.boxes]
        box_counts.update(source_classes)
        image_counts.update(set(source_classes))
    return box_counts, image_counts


def balanced_selection(
    candidates: list[Candidate], images_per_target: int, seed: int
) -> list[Candidate]:
    """공통 클래스마다 동일한 이미지 상한을 적용해 합성 편향을 제한한다.

    한 이미지에 여러 공통 클래스가 있으면 한 번만 저장하면서 각 클래스 quota에
    동시에 기여한다. seed로 순서를 고정해 같은 명령이 항상 같은 subset을 만든다.
    """

    rng = random.Random(seed)
    by_target: dict[int, list[Candidate]] = defaultdict(list)
    for candidate in candidates:
        for target_id in candidate.target_ids:
            by_target[target_id].append(candidate)
    for values in by_target.values():
        rng.shuffle(values)

    selected: dict[tuple[str, str], Candidate] = {}
    target_image_counts: Counter[int] = Counter()
    # 후보가 적은 클래스부터 채우면 희소 클래스가 다른 클래스 선택에 밀리지 않는다.
    for target_id in sorted(by_target, key=lambda key: len(by_target[key])):
        for candidate in by_target[target_id]:
            if target_image_counts[target_id] >= images_per_target:
                break
            key = (candidate.dataset, candidate.stem)
            if key not in selected:
                selected[key] = candidate
                for present_id in candidate.target_ids:
                    target_image_counts[present_id] += 1
    values = list(selected.values())
    rng.shuffle(values)
    return values


def convert_boxes(candidate: Candidate, width: int, height: int) -> tuple[list[str], Counter[int]]:
    """SORDI pixel 좌표 ``left/top/right/bottom``을 YOLO 정규화 좌표로 바꾼다.

    이미지 경계를 넘어간 좌표는 경계로 자르고, 잘못된 폭·높이는 즉시 실패시킨다.
    검증 없이 조용히 버리면 annotation 수가 달라져 실험 재현이 어려워지기 때문이다.
    """

    lines: list[str] = []
    counts: Counter[int] = Counter()
    for box in candidate.boxes:
        left = max(0.0, min(float(width), float(box["Left"])))
        top = max(0.0, min(float(height), float(box["Top"])))
        right = max(0.0, min(float(width), float(box["Right"])))
        bottom = max(0.0, min(float(height), float(box["Bottom"])))
        if right <= left or bottom <= top:
            raise ValueError(f"잘못된 bbox: {candidate.label_member}: {box}")
        target_id = SOURCE_TO_TARGET[str(box["ObjectClassName"])]
        center_x = ((left + right) / 2.0) / width
        center_y = ((top + bottom) / 2.0) / height
        box_width = (right - left) / width
        box_height = (bottom - top) / height
        lines.append(
            f"{target_id} {center_x:.8f} {center_y:.8f} {box_width:.8f} {box_height:.8f}"
        )
        counts[target_id] += 1
    return lines, counts


def count_existing_boxes(images: list[Path]) -> Counter[int]:
    """반복 노출을 포함한 기존 학습 manifest의 클래스별 bbox를 센다."""

    counts: Counter[int] = Counter()
    for image in images:
        for line in label_path(image).read_text(encoding="utf-8").splitlines():
            if line.strip():
                class_id = int(line.split()[0])
                if class_id not in FINAL_CLASSES:
                    raise ValueError(f"5-class 범위 밖의 ID: {label_path(image)}")
                counts[class_id] += 1
    return counts


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """UTF-8 BOM을 포함한 CSV로 저장해 Excel에서도 한글이 깨지지 않게 한다."""

    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    archive_path = resolve(root, args.sordi_zip)
    base = resolve(root, args.base_data)
    output = resolve(root, args.output)
    report_path = resolve(root, args.report)
    if not archive_path.is_file():
        raise FileNotFoundError(f"SORDI ZIP 누락: {archive_path}")

    with zipfile.ZipFile(archive_path) as archive:
        candidates = scan_candidates(archive)
        box_counts, image_counts = summarize(candidates)
        print(f"candidate images: {len(candidates):,}")
        for source_name in SOURCE_TO_TARGET:
            print(
                f"{source_name}: images={image_counts[source_name]:,}, "
                f"boxes={box_counts[source_name]:,}"
            )
        if args.audit_only:
            return 0
        if output.exists():
            raise FileExistsError(f"기존 결과를 덮어쓰지 않습니다: {output}")

        base_splits = {
            split: read_manifest(base / f"{split}.txt")
            for split in ("train", "valid", "test")
        }
        selected = balanced_selection(candidates, args.images_per_target, args.seed)
        output.mkdir(parents=True)
        image_dir = output / "images/sordi_train"
        label_dir = output / "labels/sordi_train"
        image_dir.mkdir(parents=True)
        label_dir.mkdir(parents=True)

        sordi_images: list[Path] = []
        converted_counts: Counter[int] = Counter()
        selected_target_images: Counter[int] = Counter()
        records: list[dict[str, Any]] = []
        for candidate in selected:
            image_bytes = archive.read(candidate.image_member)
            with Image.open(io.BytesIO(image_bytes)) as image:
                width, height = image.size
                image.verify()
            lines, counts = convert_boxes(candidate, width, height)
            converted_counts.update(counts)
            selected_target_images.update(candidate.target_ids)
            filename = f"sordi_{candidate.dataset.lower()}_{candidate.stem}.jpg"
            image_path = image_dir / filename
            label_file = label_dir / f"{Path(filename).stem}.txt"
            image_path.write_bytes(image_bytes)
            label_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
            sordi_images.append(image_path.resolve())
            records.append(
                {
                    "dataset": candidate.dataset,
                    "source_image": candidate.image_member,
                    "prepared_image": str(image_path.resolve()),
                    "cart_bbox": counts[1],
                    "forklift_bbox": counts[2],
                    "palletjack_bbox": counts[3],
                }
            )

    train = base_splits["train"] + sordi_images
    random.Random(args.seed).shuffle(train)
    combined = {
        "train": train,
        "valid": base_splits["valid"],
        "test": base_splits["test"],
    }
    for split, images in combined.items():
        (output / f"{split}.txt").write_text(
            "\n".join(map(str, images)) + "\n", encoding="utf-8"
        )
    config = {
        "path": str(output.resolve()),
        "train": str((output / "train.txt").resolve()),
        "val": str((output / "valid.txt").resolve()),
        "test": str((output / "test.txt").resolve()),
        "nc": len(FINAL_CLASSES),
        "names": FINAL_CLASSES,
    }
    (output / "data.yaml").write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    write_csv(output / "sordi_selected_manifest.csv", records)

    existing_counts = count_existing_boxes(base_splits["train"])
    total_counts = existing_counts + converted_counts
    total_boxes = sum(total_counts.values())
    report = [
        "# SORDI 합성 운반장비 통합 데이터 준비",
        "",
        "## 변환 기준",
        "",
        "- `dolly`, `trolley`, `tugger_cart` → `cart`",
        "- `forklift` → `forklift`",
        "- `jack`, `electrical_jack` → `palletjack`",
        "- 사람과 AMR은 SORDI에 없으므로 생성하지 않음",
        "- SORDI의 나머지 113개 클래스는 annotation으로 사용하지 않음",
        "",
        "## 데이터 구성",
        "",
        f"- SORDI 전체 후보 이미지: {len(candidates):,}장",
        f"- 클래스별 최대 선별 수: {args.images_per_target:,}장",
        f"- 실제 선별된 고유 합성 이미지: {len(sordi_images):,}장",
        f"- 기존 학습 manifest: {len(base_splits['train']):,}개",
        f"- 통합 학습 manifest: {len(train):,}개",
        f"- Validation/Test: 기존 {len(base_splits['valid']):,}/{len(base_splits['test']):,}장 그대로 유지",
        "",
        "## 선별 합성 데이터",
        "",
        "| 공통 클래스 | 이미지 | bbox |",
        "| --- | ---: | ---: |",
    ]
    for class_id in (1, 2, 3):
        report.append(
            f"| {FINAL_CLASSES[class_id]} | {selected_target_images[class_id]:,} | "
            f"{converted_counts[class_id]:,} |"
        )
    report.extend(
        [
            "",
            "## 통합 학습 annotation 노출",
            "",
            "| 클래스 | 기존 bbox | SORDI 추가 | 통합 bbox | 비율 |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for class_id, class_name in FINAL_CLASSES.items():
        report.append(
            f"| {class_name} | {existing_counts[class_id]:,} | {converted_counts[class_id]:,} | "
            f"{total_counts[class_id]:,} | {total_counts[class_id] / total_boxes:.2%} |"
        )
    report.extend(
        [
            "",
            "## 평가 원칙",
            "",
            "- 합성 이미지는 Train에만 추가",
            "- AI-Hub Validation/Test와 Addverb·LOCO Test는 직전 모델과 동일하게 유지",
            "- 직전 모델을 초기 weight로 사용해 합성 데이터 추가 효과만 비교",
        ]
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"selected images: {len(sordi_images):,}")
    print(f"data: {output / 'data.yaml'}")
    print(f"report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
