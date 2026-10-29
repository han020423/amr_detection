"""E4를 다시 구성해 시각적 반복과 평가 누출을 줄인 cart 제외 데이터셋을 만든다.

기존 E4는 정확히 같은 파일과 manifest 중복은 제거했지만, Addverb 배포본에 이미
포함된 Roboflow 변형 이미지까지 제거하지는 않았다. 실제 파일명에서
``<원본 이름>.rf.<hash>`` 앞부분이 같은 경우가 많고, 같은 촬영 프레임에서 밝기나
색상만 달리한 이미지가 최대 여러 장 존재한다. 이 상태에서는 이미지 수가 실제
장면 다양성보다 크게 보이고 같은 장면이 학습과 평가에서 지나치게 반복된다.

이 스크립트는 원본이나 기존 processed 데이터를 수정하지 않고 다음 정제본을 만든다.

1. Addverb의 같은 source key 변형본을 한 그룹으로 묶고 대표 이미지 한 장만 선택한다.
2. 대표본은 그룹의 perceptual hash와 밝기·채도 중앙값에 가까운 이미지로 고른다.
   원래의 무증강 파일을 식별할 메타데이터가 없으므로 단순히 첫 파일을 고르는 것보다
   극단적으로 어둡거나 색이 변한 파일을 피하기 위한 보수적인 선택이다.
3. timestamp 영상은 60초 촬영 블록과 20초 guard 구간으로 나눈 뒤 블록 전체를
   train/valid/test 중 하나에만 배정한다. 2초 guard를 사용한 이전 분할보다 인접
   장면 누출을 줄이되, 희소 클래스가 validation/test에서 사라지지 않게 최적화한다.
4. LOCO는 인공 증강본이 아니라 연속 촬영 프레임이므로 source key로 삭제하지 않는다.
   대신 촬영 세션·카메라 그룹을 split 사이에 섞지 않고 5초 구간당 대표 프레임을
   우선한다. person 라벨이 없는 문제 때문에 기존 사람 후보 검사에서 검출된 이미지는
   통합 데이터에서 제외한다.
5. cart annotation 행만 제거한다. cart-only 이미지는 다른 장애물의 오검출을 줄이는
   음성 이미지로 유지한다.

통합 ``data.yaml``의 validation/test는 Addverb만 사용한다. LOCO에는 person 등 공통
taxonomy 일부가 라벨링되지 않았으므로 섞어서 하나의 mAP를 계산하면 정상 예측이
False Positive로 처리될 수 있기 때문이다. LOCO 5개 클래스는 별도
``loco_eval.yaml``과 manifest로 평가한다.

출력 이미지는 원본과 파일 내용을 공유하는 hardlink가 아니라 복사본으로 만든다.
따라서 이후 출력 폴더를 편집해도 원본 이미지가 변경되지 않는다. 이 스크립트는
데이터 준비와 검증만 수행하며 학습을 시작하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import re
import shutil
import statistics
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import yaml
from PIL import Image, ImageStat


SOURCE_CLASSES = ["AMR", "cart", "forklift", "ladder", "pallet", "palletjack", "person"]
TARGET_CLASSES = [
    "AMR",
    "forklift",
    "ladder",
    "pallet",
    "palletjack",
    "person",
    "stillage",
    "small_load_carrier",
]
ADDVERB_ID_MAP = {0: 0, 2: 1, 3: 2, 4: 3, 5: 4, 6: 5}
LOCO_NAME_MAP = {
    "forklift": "forklift",
    "pallet": "pallet",
    "pallet_truck": "palletjack",
    "stillage": "stillage",
    "small_load_carrier": "small_load_carrier",
}
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
MAIN_SPLITS = ("train", "valid", "test")
REPORT_START = "<!-- E4R_CLEAN_DATASET_START -->"
REPORT_END = "<!-- E4R_CLEAN_DATASET_END -->"


class PreparationError(RuntimeError):
    """입력 구조나 annotation 정합성이 깨졌을 때 부분 결과 생성을 막는다."""


@dataclass(frozen=True)
class ImageDescriptor:
    """색·밝기 변형 중 중앙에 가까운 대표본을 고르기 위한 작은 영상 특징이다."""

    ahash: int
    dhash: int
    brightness: float
    saturation: float
    contrast: float


@dataclass
class AddverbRecord:
    """Addverb 이미지 한 장과 실제 YOLO label 및 파일명 계보를 보관한다."""

    image_path: Path
    label_path: Path
    original_split: str
    source_key: str
    family: str
    sequence_value: int | None
    label_rows: tuple[tuple[int, float, float, float, float], ...]
    descriptor: ImageDescriptor | None = None
    cluster_id: str = ""
    representative_path: Path | None = None
    status: str = ""
    new_split: str = ""
    group_id: str = ""

    @property
    def target_counts(self) -> Counter[int]:
        """cart를 제외하고 E4R class ID로 변환한 bbox 수를 반환한다."""

        return Counter(ADDVERB_ID_MAP[row[0]] for row in self.label_rows if row[0] in ADDVERB_ID_MAP)


@dataclass(frozen=True)
class LocoBox:
    """LOCO COCO JSON에서 읽은 픽셀 단위 xywh bbox다."""

    class_name: str
    x: float
    y: float
    width: float
    height: float


@dataclass(frozen=True)
class LocoRecord:
    """LOCO 이미지와 촬영 group, annotation을 연결한 레코드다."""

    image_id: int
    image_path: Path
    json_path: str
    width: int
    height: int
    group_id: str
    timestamp_seconds: float | None
    boxes: tuple[LocoBox, ...]

    @property
    def class_counts(self) -> Counter[str]:
        return Counter(box.class_name for box in self.boxes)


def parse_args() -> argparse.Namespace:
    """입력·출력 위치와 재현 가능한 정제 기준을 CLI 인자로 정의한다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="E4R cart 제외 clean dataset 생성")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument("--addverb-root", type=Path)
    parser.add_argument("--loco-root", type=Path)
    parser.add_argument("--output-root", type=Path)
    parser.add_argument("--reports-dir", type=Path)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--time-block-seconds", type=int, default=60)
    parser.add_argument("--time-guard-seconds", type=int, default=20)
    parser.add_argument("--loco-time-bin-seconds", type=float, default=5.0)
    # Addverb가 source-level 정제로 약 3천 장까지 줄어든 뒤에도 LOCO를 1천 장 넣으면
    # 한 화면에 bbox가 많은 LOCO pallet이 다시 학습을 압도한다. 이전 E3의 이미지
    # 비율을 그대로 복사하지 않고 500장으로 낮춰 두 데이터 출처의 영향력을 맞춘다.
    parser.add_argument("--loco-train-images", type=int, default=500)
    parser.add_argument("--assignment-trials", type=int, default=100000)
    return parser.parse_args()


def resolve_paths(args: argparse.Namespace) -> dict[str, Path]:
    """기본 경로를 결정하고 출력이 입력을 덮어쓰지 않는지 검사한다."""

    root = args.project_root.resolve()
    paths = {
        "project_root": root,
        "addverb_root": (args.addverb_root or root / "data/processed/addverb_v1").resolve(),
        "loco_root": (args.loco_root or root / "loco").resolve(),
        "output_root": (args.output_root or root / "data/processed/e4r_clean_cart_excluded").resolve(),
        "reports_dir": (args.reports_dir or root / "reports").resolve(),
    }
    if paths["output_root"] in {paths["addverb_root"], paths["loco_root"]}:
        raise PreparationError("출력 폴더가 입력 원본과 같아 덮어쓸 수 있습니다.")
    return paths


def read_yolo_rows(label_path: Path) -> tuple[tuple[int, float, float, float, float], ...]:
    """실제 Addverb YOLO label을 읽고 class ID와 정규화 좌표를 엄격히 검증한다."""

    rows = []
    for line_number, line in enumerate(label_path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        if not line.strip():
            continue
        fields = line.split()
        if len(fields) != 5:
            raise PreparationError(f"YOLO 필드가 5개가 아닙니다: {label_path}:{line_number}")
        try:
            class_id = int(fields[0])
            x, y, width, height = (float(value) for value in fields[1:])
        except ValueError as error:
            raise PreparationError(f"YOLO 숫자 해석 실패: {label_path}:{line_number}") from error
        if not 0 <= class_id < len(SOURCE_CLASSES):
            raise PreparationError(f"Addverb class ID 범위 오류: {label_path}:{line_number}")
        if not all(math.isfinite(value) for value in (x, y, width, height)):
            raise PreparationError(f"유한하지 않은 bbox 값: {label_path}:{line_number}")
        if not (0 <= x <= 1 and 0 <= y <= 1 and 0 < width <= 1 and 0 < height <= 1):
            raise PreparationError(f"정규화 bbox 범위 오류: {label_path}:{line_number}")
        rows.append((class_id, x, y, width, height))
    return tuple(rows)


def source_frame_key(image_path: Path) -> str:
    """Roboflow가 파일명 끝에 붙인 ``.rf.<hash>``만 제거한다."""

    return re.sub(r"\.rf\.[0-9a-f]+$", "", image_path.stem, flags=re.IGNORECASE)


def classify_source_key(key: str) -> tuple[str, int | None]:
    """실제 Addverb 파일명에서 확인된 timestamp/frame 계보만 해석한다."""

    timestamp = re.fullmatch(r"(\d{15,20})_camera\d+_png_jpg", key, flags=re.IGNORECASE)
    if timestamp:
        return "timestamp", int(timestamp.group(1))
    patterns = (
        ("frame", r"frame_(\d+)_jpg"),
        ("pframe_us", r"pframe_(\d+)_jpg"),
        ("pframe", r"pframe(\d+)_jpg"),
        ("fframe", r"fframe_(\d+)_jpg"),
    )
    for family, pattern in patterns:
        match = re.fullmatch(pattern, key, flags=re.IGNORECASE)
        if match:
            return family, int(match.group(1))
    if re.fullmatch(r"\d+_jpg", key):
        return "numeric_ambiguous", None
    return "other_ambiguous", None


def collect_addverb(root: Path) -> list[AddverbRecord]:
    """세 원래 split을 모두 읽어 source key가 같은 변형본을 다시 연결한다.

    기존 train/valid/test 위치는 Roboflow 배포 시점의 위치일 뿐 새 split 결정에는
    사용하지 않는다. 같은 원본 변형이 서로 다른 원래 split에 있더라도 먼저 하나의
    그룹으로 묶어야 새 평가셋 누출을 막을 수 있다.
    """

    yaml_files = sorted((*root.glob("*.yaml"), *root.glob("*.yml")))
    if len(yaml_files) != 1:
        raise PreparationError(f"Addverb data.yaml을 하나로 결정할 수 없습니다: {root}")
    config = yaml.safe_load(yaml_files[0].read_text(encoding="utf-8-sig"))
    names = config.get("names")
    if isinstance(names, dict):
        names = [names[index] for index in sorted(names)]
    if list(names or []) != SOURCE_CLASSES:
        raise PreparationError(f"실제 Addverb 클래스 순서가 다릅니다: {names}")

    records = []
    seen_paths: set[Path] = set()
    for split in MAIN_SPLITS:
        image_dir, label_dir = root / split / "images", root / split / "labels"
        if not image_dir.is_dir() or not label_dir.is_dir():
            raise PreparationError(f"Addverb split 구조가 없습니다: {split}")
        for image_path in sorted(image_dir.iterdir()):
            if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            image_path = image_path.resolve()
            if image_path in seen_paths:
                raise PreparationError(f"같은 Addverb 경로가 중복되었습니다: {image_path}")
            seen_paths.add(image_path)
            label_path = (label_dir / f"{image_path.stem}.txt").resolve()
            if not label_path.is_file():
                raise PreparationError(f"Addverb 이미지에 label이 없습니다: {image_path}")
            key = source_frame_key(image_path)
            family, sequence_value = classify_source_key(key)
            records.append(
                AddverbRecord(
                    image_path=image_path,
                    label_path=label_path,
                    original_split=split,
                    source_key=key,
                    family=family,
                    sequence_value=sequence_value,
                    label_rows=read_yolo_rows(label_path),
                )
            )
    if not records:
        raise PreparationError("Addverb 이미지를 찾지 못했습니다.")
    return records


def bits_from_comparison(values: list[bool]) -> int:
    """작은 bool 배열을 비교 가능한 정수 perceptual hash로 바꾼다."""

    result = 0
    for value in values:
        result = (result << 1) | int(value)
    return result


def describe_image(path: Path) -> ImageDescriptor:
    """밝기 변화에 강한 aHash/dHash와 색·명암 통계를 계산한다.

    원본 해상도의 픽셀을 모두 비교하면 JPEG 재압축이나 밝기 조절도 완전히 다른
    이미지로 보인다. 작은 grayscale hash는 이런 변화에 비교적 강하며, 밝기·채도
    중앙값은 과도하게 어둡거나 착색된 변형을 대표본으로 고르는 일을 줄인다.
    """

    try:
        with Image.open(path) as image:
            rgb = image.convert("RGB")
            gray = rgb.convert("L")
            small = list(gray.resize((8, 8), Image.Resampling.LANCZOS).get_flattened_data())
            mean = sum(small) / len(small)
            ahash = bits_from_comparison([value >= mean for value in small])
            horizontal = list(gray.resize((9, 8), Image.Resampling.LANCZOS).get_flattened_data())
            dhash_bits = []
            for row in range(8):
                start = row * 9
                dhash_bits.extend(horizontal[start + column] > horizontal[start + column + 1] for column in range(8))
            dhash = bits_from_comparison(dhash_bits)
            gray_stat = ImageStat.Stat(gray.resize((64, 64), Image.Resampling.BILINEAR))
            saturation = ImageStat.Stat(rgb.resize((64, 64), Image.Resampling.BILINEAR).convert("HSV")).mean[1]
            return ImageDescriptor(
                ahash=ahash,
                dhash=dhash,
                brightness=float(gray_stat.mean[0]),
                saturation=float(saturation),
                contrast=float(gray_stat.stddev[0]),
            )
    except Exception as error:
        raise PreparationError(f"대표본 분석용 이미지를 읽지 못했습니다: {path}") from error


def hamming(left: int, right: int) -> int:
    """두 64-bit perceptual hash가 다른 bit 수를 반환한다."""

    return (left ^ right).bit_count()


def descriptor_distance(left: ImageDescriptor, right: ImageDescriptor) -> float:
    """형태 차이를 중심으로 밝기·채도 차이를 보조 반영한다."""

    visual = min(hamming(left.ahash, right.ahash), hamming(left.dhash, right.dhash))
    return visual + abs(left.brightness - right.brightness) / 24 + abs(left.saturation - right.saturation) / 32


def choose_representative(records: list[AddverbRecord]) -> AddverbRecord:
    """변형 그룹의 시각적 medoid를 대표본으로 선택한다.

    무증강 원본 표시가 없으므로 '원본'을 추측하지 않는다. 대신 다른 변형들과 평균
    거리가 가장 작고 그룹의 밝기·채도·명암 중앙에 가까운 실제 파일을 선택한다.
    선택한 이미지의 own label을 함께 사용하므로 crop/flip 변형이 있어도 bbox와
    이미지가 어긋나지 않는다.
    """

    for record in records:
        if record.descriptor is None:
            record.descriptor = describe_image(record.image_path)
    brightness_median = statistics.median(record.descriptor.brightness for record in records if record.descriptor)
    saturation_median = statistics.median(record.descriptor.saturation for record in records if record.descriptor)
    contrast_median = statistics.median(record.descriptor.contrast for record in records if record.descriptor)

    def score(record: AddverbRecord) -> tuple[float, str]:
        assert record.descriptor is not None
        pair_distance = sum(
            descriptor_distance(record.descriptor, other.descriptor)
            for other in records
            if other is not record and other.descriptor is not None
        ) / max(len(records) - 1, 1)
        center_distance = (
            abs(record.descriptor.brightness - brightness_median) / 16
            + abs(record.descriptor.saturation - saturation_median) / 24
            + abs(record.descriptor.contrast - contrast_median) / 24
        )
        extreme_penalty = 4.0 if not 32 <= record.descriptor.brightness <= 224 else 0.0
        return pair_distance + center_distance + extreme_penalty, str(record.image_path).casefold()

    return min(records, key=score)


def ambiguous_clusters(records: list[AddverbRecord]) -> list[list[AddverbRecord]]:
    """숫자 파일명 충돌 그룹 안에서 시각적으로 가까운 파일만 같은 변형으로 묶는다.

    ``0_jpg``처럼 숫자 이름은 서로 다른 영상에서 재사용된 사례가 있어 이름만으로
    합치면 안 된다. 같은 이름 안에서도 aHash 또는 dHash 거리가 8 이하이고 bbox
    클래스 구성이 같은 경우만 연결한다. 확신할 수 없는 파일은 독립 원본으로 남겨
    과도한 삭제보다 보존을 우선한다.
    """

    if len(records) == 1:
        return [records]
    for record in records:
        if record.descriptor is None:
            record.descriptor = describe_image(record.image_path)
    parents = list(range(len(records)))

    def find(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parents[right_root] = left_root

    for left in range(len(records)):
        for right in range(left + 1, len(records)):
            left_record, right_record = records[left], records[right]
            assert left_record.descriptor and right_record.descriptor
            same_classes = Counter(row[0] for row in left_record.label_rows) == Counter(
                row[0] for row in right_record.label_rows
            )
            visual_distance = min(
                hamming(left_record.descriptor.ahash, right_record.descriptor.ahash),
                hamming(left_record.descriptor.dhash, right_record.descriptor.dhash),
            )
            if same_classes and visual_distance <= 8:
                union(left, right)
    grouped: dict[int, list[AddverbRecord]] = defaultdict(list)
    for index, record in enumerate(records):
        grouped[find(index)].append(record)
    return [sorted(group, key=lambda row: str(row.image_path)) for _, group in sorted(grouped.items())]


def select_addverb_representatives(records: list[AddverbRecord]) -> list[AddverbRecord]:
    """신뢰 가능한 source key 및 보수적인 ambiguous cluster마다 대표본을 하나 고른다."""

    by_key: dict[str, list[AddverbRecord]] = defaultdict(list)
    for record in records:
        by_key[record.source_key].append(record)

    selected = []
    completed = 0
    for source_key in sorted(by_key):
        key_records = by_key[source_key]
        family = key_records[0].family
        clusters = ambiguous_clusters(key_records) if family in {"numeric_ambiguous", "other_ambiguous"} else [key_records]
        for cluster_number, cluster in enumerate(clusters, start=1):
            representative = choose_representative(cluster)
            cluster_id = source_key if len(clusters) == 1 else f"{source_key}#visual_{cluster_number:02d}"
            for record in cluster:
                record.cluster_id = cluster_id
                record.representative_path = representative.image_path
                record.status = "selected_representative" if record is representative else "excluded_source_variant"
            selected.append(representative)
        completed += len(key_records)
        if completed // 2500 != (completed - len(key_records)) // 2500:
            print(f"[E4R] Addverb 대표본 분석 {completed:,}/{len(records):,}장", flush=True)
    return selected


def optimize_timestamp_split(
    representatives: list[AddverbRecord], block_seconds: int, guard_seconds: int, seed: int, trials: int
) -> list[AddverbRecord]:
    """60초 촬영 블록 전체를 70/15/15에 가깝게 분리하고 guard 이미지는 제외한다."""

    if block_seconds <= 0 or guard_seconds < 0:
        raise ValueError("시간 block은 양수이고 guard는 0 이상이어야 합니다.")
    timestamp_records = [record for record in representatives if record.family == "timestamp"]
    if not timestamp_records:
        raise PreparationError("Addverb timestamp 이미지를 찾지 못했습니다.")
    anchor = min(record.sequence_value for record in timestamp_records if record.sequence_value is not None)
    keep_ns = block_seconds * 1_000_000_000
    cycle_ns = (block_seconds + guard_seconds) * 1_000_000_000
    blocks: dict[str, list[AddverbRecord]] = defaultdict(list)

    for record in representatives:
        if record.family != "timestamp":
            record.new_split = "train"
            record.group_id = f"{record.family}_train_only"
            continue
        assert record.sequence_value is not None
        block_number, position = divmod(record.sequence_value - anchor, cycle_ns)
        if position >= keep_ns:
            record.status = "excluded_time_guard"
            record.new_split = "excluded"
            record.group_id = f"timestamp_guard_{block_number:04d}"
            continue
        record.group_id = f"timestamp_block_{block_number:04d}"
        blocks[record.group_id].append(record)

    block_names = sorted(blocks)
    # 촬영 시작·끝의 2~7장짜리 조각은 하나의 평가 group으로 세면 group 수만
    # 많아 보일 뿐 독립 장면을 제공하지 못한다. 30장 미만 조각은 train 전용으로
    # 두고, validation/test는 실제 길이가 있는 block 중에서만 고른다.
    movable_names = [name for name in block_names if len(blocks[name]) >= 30]
    fixed_train_names = set(block_names) - set(movable_names)
    if len(movable_names) < 9:
        raise PreparationError(f"평가 분리에 필요한 유효 timestamp block이 부족합니다: {len(movable_names)}")
    class_ids = list(range(6))  # Addverb가 실제 annotation을 제공하는 cart 제외 6개 클래스
    block_counts = {name: sum((record.target_counts for record in blocks[name]), Counter()) for name in block_names}
    block_images = {name: len(blocks[name]) for name in block_names}
    total_images = sum(block_images.values())
    total_counts = sum(block_counts.values(), Counter())
    rng = random.Random(seed)
    holdout_groups = max(3, round(len(movable_names) * 0.15))
    best: dict[str, str] | None = None
    best_score = float("inf")

    for _ in range(trials):
        shuffled = movable_names[:]
        rng.shuffle(shuffled)
        valid_names = set(shuffled[:holdout_groups])
        test_names = set(shuffled[holdout_groups : holdout_groups * 2])
        assignment = {
            name: (
                "train"
                if name in fixed_train_names
                else "valid"
                if name in valid_names
                else "test"
                if name in test_names
                else "train"
            )
            for name in block_names
        }
        split_counts = {
            split: sum((block_counts[name] for name in block_names if assignment[name] == split), Counter())
            for split in MAIN_SPLITS
        }
        # 단순히 클래스가 1개 이상 있다는 조건만 쓰면 AMR 2개 같은 무의미한
        # validation이 선택될 수 있다. 전체 bbox의 5%를 기본으로 하되 희소 클래스는
        # 최소 10개, 많은 클래스도 최소 조건은 50개까지만 요구한다.
        minimum_counts = {
            class_id: max(10, min(50, round(total_counts[class_id] * 0.05)))
            for class_id in class_ids
        }
        if any(
            split_counts[split][class_id] < minimum_counts[class_id]
            for split in MAIN_SPLITS
            for class_id in class_ids
        ):
            continue
        split_images = {
            split: sum(block_images[name] for name in block_names if assignment[name] == split)
            for split in MAIN_SPLITS
        }
        ratios = {"train": 0.70, "valid": 0.15, "test": 0.15}
        score = sum(abs(split_images[split] / total_images - ratios[split]) * 5 for split in MAIN_SPLITS)
        for split in MAIN_SPLITS:
            for class_id in class_ids:
                target = total_counts[class_id] * ratios[split]
                # 희소 클래스의 절대 개수 차이를 비율로 정규화해 AMR·ladder가
                # 이미지 수가 많은 pallet에 가려지지 않도록 한다.
                score += ((split_counts[split][class_id] - target) / max(target, 10)) ** 2
        if score < best_score:
            best, best_score = assignment, score
    if best is None:
        raise PreparationError("모든 Addverb 클래스를 포함하는 block split을 찾지 못했습니다.")

    for group_id, group_records in blocks.items():
        for record in group_records:
            record.new_split = best[group_id]
    return [record for record in representatives if record.new_split in MAIN_SPLITS]


def resolve_loco_image(loco_root: Path, json_path: str) -> Path:
    """LOCO JSON의 실제 상대 경로를 현재 로컬 폴더와 연결한다."""

    normalized = json_path.replace("\\", "/").lstrip("/")
    candidates = [
        loco_root / normalized,
        loco_root / "dataset" / normalized,
        loco_root / "dataset" / "dataset" / Path(normalized).name,
    ]
    # 실제 JSON path는 dataset/subset-*/... 형태이며 로컬에는 dataset/dataset가
    # 한 단계 추가되어 있다. 명시적 후보를 먼저 사용하고, 마지막에 파일명 검색은
    # 유일한 경우에만 허용한다.
    candidates.insert(1, loco_root / "dataset" / normalized)
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    matches = list(loco_root.rglob(Path(normalized).name))
    if len(matches) == 1:
        return matches[0].resolve()
    raise PreparationError(f"LOCO JSON 이미지 경로를 연결할 수 없습니다: {json_path}")


def parse_loco_timestamp(path: Path) -> float | None:
    """LOCO 파일명의 epoch timestamp를 초 단위로 정규화한다."""

    value = path.stem.replace(",", ".")
    try:
        timestamp = float(value)
    except ValueError:
        return None
    # 일부 파일은 epoch milliseconds 형식으로 저장되어 자릿수가 다르다.
    while timestamp > 100_000_000_000:
        timestamp /= 1000
    return timestamp


def load_loco(root: Path) -> list[LocoRecord]:
    """LOCO COCO JSON의 실제 category와 bbox를 읽어 이미지에 연결한다."""

    annotation_path = root / "loco-all-v1.json"
    if not annotation_path.is_file():
        raise PreparationError(f"LOCO annotation이 없습니다: {annotation_path}")
    data = json.loads(annotation_path.read_text(encoding="utf-8"))
    category_by_id = {int(row["id"]): str(row["name"]) for row in data.get("categories", [])}
    if set(category_by_id.values()) != set(LOCO_NAME_MAP):
        raise PreparationError(f"LOCO 실제 클래스가 매핑표와 다릅니다: {sorted(category_by_id.values())}")
    images = {int(row["id"]): row for row in data.get("images", [])}
    boxes_by_image: dict[int, list[LocoBox]] = defaultdict(list)
    for annotation in data.get("annotations", []):
        image_id, category_id = int(annotation["image_id"]), int(annotation["category_id"])
        if image_id not in images or category_id not in category_by_id:
            raise PreparationError(f"LOCO annotation 참조 오류: {annotation.get('id')}")
        bbox = annotation.get("bbox")
        if not isinstance(bbox, list) or len(bbox) != 4:
            raise PreparationError(f"LOCO bbox 형식 오류: {annotation.get('id')}")
        x, y, width, height = (float(value) for value in bbox)
        info = images[image_id]
        if width <= 0 or height <= 0 or x < 0 or y < 0 or x + width > int(info["width"]) + 1 or y + height > int(info["height"]) + 1:
            raise PreparationError(f"LOCO bbox 좌표 오류: {annotation.get('id')}")
        boxes_by_image[image_id].append(LocoBox(category_by_id[category_id], x, y, width, height))

    records = []
    for image_id, info in images.items():
        boxes = tuple(boxes_by_image.get(image_id, []))
        if not boxes:
            continue
        json_path = str(info.get("path", "")).replace("\\", "/")
        image_path = resolve_loco_image(root, json_path)
        path_parts = [part for part in json_path.split("/") if part]
        group_id = "/".join(path_parts[1:-1]) if len(path_parts) > 2 else "unknown"
        records.append(
            LocoRecord(
                image_id=image_id,
                image_path=image_path,
                json_path=json_path,
                width=int(info["width"]),
                height=int(info["height"]),
                group_id=group_id,
                timestamp_seconds=parse_loco_timestamp(image_path),
                boxes=boxes,
            )
        )
    return sorted(records, key=lambda row: row.image_id)


def load_loco_audit_metadata(reports_dir: Path) -> tuple[dict[int, bool], dict[str, str]]:
    """기존 사람 후보 검사와 촬영 group split을 검증해 재사용한다.

    사람 후보 검사는 pseudo-label로 쓰지 않는다. person annotation이 없는 LOCO에서
    명백한 사람 이미지를 학습 배경으로 넣지 않기 위한 제외 필터로만 사용한다.
    """

    scan_path = reports_dir / "e3a_loco_person_scan.csv"
    split_path = reports_dir / "e3_loco_group_split.csv"
    if not scan_path.is_file() or not split_path.is_file():
        raise PreparationError("LOCO 사람 검사 또는 group split 보고서가 없습니다.")
    with scan_path.open("r", encoding="utf-8-sig", newline="") as stream:
        person_safe = {int(row["image_id"]): row["has_person_candidate"] == "no" for row in csv.DictReader(stream)}
    with split_path.open("r", encoding="utf-8-sig", newline="") as stream:
        group_split = {row["group_id"]: row["split"] for row in csv.DictReader(stream)}
    if any(split not in MAIN_SPLITS for split in group_split.values()):
        raise PreparationError("LOCO group split에 알 수 없는 split이 있습니다.")
    return person_safe, group_split


def loco_utility(record: LocoRecord) -> tuple[float, int, int, int]:
    """pallet 반복보다 희소한 이동 장비와 물류 용기를 우선하는 점수다."""

    counts = record.class_counts
    rare = 12 * counts["forklift"] + 8 * counts["pallet_truck"] + 2 * counts["stillage"] + counts["small_load_carrier"]
    return rare / (1 + counts["pallet"]), rare, -counts["pallet"], -record.image_id


def thin_loco_time_bins(records: list[LocoRecord], seconds: float) -> tuple[list[LocoRecord], set[int]]:
    """같은 촬영 group의 짧은 시간 구간에서 정보량이 높은 한 프레임만 남긴다."""

    if seconds <= 0:
        raise ValueError("LOCO 시간 bin은 0보다 커야 합니다.")
    by_bin: dict[tuple[str, int | str], list[LocoRecord]] = defaultdict(list)
    for record in records:
        bin_key: int | str
        if record.timestamp_seconds is None:
            bin_key = f"image_{record.image_id}"
        else:
            bin_key = math.floor(record.timestamp_seconds / seconds)
        by_bin[(record.group_id, bin_key)].append(record)
    selected = [max(group, key=loco_utility) for group in by_bin.values()]
    selected_ids = {record.image_id for record in selected}
    removed_ids = {record.image_id for record in records if record.image_id not in selected_ids}
    return sorted(selected, key=lambda row: row.image_id), removed_ids


def select_loco_train(records: list[LocoRecord], maximum: int) -> list[LocoRecord]:
    """시간 정제 후에도 pallet 편중을 막으며 최대 1,000장을 선별한다."""

    if len(records) <= maximum:
        return records
    counts = {record.image_id: record.class_counts for record in records}

    def target_score(record: LocoRecord, target: str) -> tuple[float, int, int, int]:
        row = counts[record.image_id]
        return row[target] / (1 + row["pallet"]), row[target], -row["pallet"], -record.image_id

    forklift = sorted(
        (record for record in records if counts[record.image_id]["forklift"]),
        key=lambda row: target_score(row, "forklift"),
        reverse=True,
    )[: round(maximum * 0.18)]
    selected = list(forklift)
    selected_ids = {record.image_id for record in selected}
    pallet_truck = sorted(
        (record for record in records if record.image_id not in selected_ids and counts[record.image_id]["pallet_truck"]),
        key=lambda row: target_score(row, "pallet_truck"),
        reverse=True,
    )[: round(maximum * 0.60)]
    selected.extend(pallet_truck)
    selected_ids.update(record.image_id for record in pallet_truck)
    remaining = sorted(
        (record for record in records if record.image_id not in selected_ids),
        key=loco_utility,
        reverse=True,
    )
    selected.extend(remaining[: maximum - len(selected)])
    return sorted(selected, key=lambda row: row.image_id)


def write_addverb_label(record: AddverbRecord, path: Path) -> Counter[int]:
    """cart 행을 제외하고 나머지 Addverb ID를 E4R 순서로 변환해 저장한다."""

    rows = []
    counts: Counter[int] = Counter()
    for source_id, x, y, width, height in record.label_rows:
        if source_id not in ADDVERB_ID_MAP:
            continue
        target_id = ADDVERB_ID_MAP[source_id]
        counts[target_id] += 1
        rows.append(f"{target_id} {x:.8f} {y:.8f} {width:.8f} {height:.8f}")
    path.write_text("\n".join(rows) + ("\n" if rows else ""), encoding="utf-8")
    return counts


def write_loco_label(record: LocoRecord, path: Path) -> Counter[int]:
    """LOCO COCO xywh를 실제 이미지 크기로 정규화해 E4R YOLO label로 저장한다."""

    rows = []
    counts: Counter[int] = Counter()
    for box in record.boxes:
        target_name = LOCO_NAME_MAP[box.class_name]
        target_id = TARGET_CLASSES.index(target_name)
        center_x = (box.x + box.width / 2) / record.width
        center_y = (box.y + box.height / 2) / record.height
        width, height = box.width / record.width, box.height / record.height
        if not (0 <= center_x <= 1 and 0 <= center_y <= 1 and 0 < width <= 1 and 0 < height <= 1):
            raise PreparationError(f"LOCO 정규화 bbox 오류: image_id={record.image_id}")
        counts[target_id] += 1
        rows.append(f"{target_id} {center_x:.8f} {center_y:.8f} {width:.8f} {height:.8f}")
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return counts


def safe_copy(source: Path, destination: Path) -> None:
    """원본과 inode를 공유하지 않는 복사본을 만들어 원본 수정 위험을 차단한다."""

    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def create_dataset_files(
    staging: Path,
    final_output_root: Path,
    addverb: list[AddverbRecord],
    loco_train: list[LocoRecord],
    loco_valid: list[LocoRecord],
    loco_test: list[LocoRecord],
    seed: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """선정된 이미지 복사본·변환 label·manifest·YAML을 staging에 생성한다."""

    manifest_rows: list[dict[str, Any]] = []
    class_rows: list[dict[str, Any]] = []
    paths_by_manifest: dict[str, list[Path]] = defaultdict(list)

    for record in sorted(addverb, key=lambda row: (row.new_split, row.source_key)):
        extension = record.image_path.suffix.lower()
        destination_name = f"addverb_{record.image_path.stem}{extension}"
        image_path = staging / record.new_split / "images" / destination_name
        label_path = staging / record.new_split / "labels" / f"{Path(destination_name).stem}.txt"
        safe_copy(record.image_path, image_path)
        label_path.parent.mkdir(parents=True, exist_ok=True)
        counts = write_addverb_label(record, label_path)
        paths_by_manifest[record.new_split].append(image_path)
        manifest_rows.append(
            {
                "dataset": "Addverb",
                "split": record.new_split,
                "output_image": str(image_path),
                "source_image": str(record.image_path),
                "source_key": record.source_key,
                "group_id": record.group_id,
                "bbox_count": sum(counts.values()),
                "classes": "|".join(TARGET_CLASSES[index] for index in sorted(counts)),
            }
        )
        for class_id, count in counts.items():
            class_rows.append({"dataset": "Addverb", "split": record.new_split, "class_id": class_id, "class_name": TARGET_CLASSES[class_id], "bbox_count": count})

    loco_sets = {"train": loco_train, "loco_valid": loco_valid, "loco_test": loco_test}
    for split_name, records in loco_sets.items():
        for record in records:
            extension = record.image_path.suffix.lower()
            destination_name = f"loco_{record.image_id}_{record.image_path.stem}{extension}"
            image_path = staging / split_name / "images" / destination_name
            label_path = staging / split_name / "labels" / f"{Path(destination_name).stem}.txt"
            safe_copy(record.image_path, image_path)
            label_path.parent.mkdir(parents=True, exist_ok=True)
            counts = write_loco_label(record, label_path)
            paths_by_manifest[split_name].append(image_path)
            manifest_rows.append(
                {
                    "dataset": "LOCO",
                    "split": split_name,
                    "output_image": str(image_path),
                    "source_image": str(record.image_path),
                    "source_key": record.image_id,
                    "group_id": record.group_id,
                    "bbox_count": sum(counts.values()),
                    "classes": "|".join(TARGET_CLASSES[index] for index in sorted(counts)),
                }
            )
            for class_id, count in counts.items():
                class_rows.append({"dataset": "LOCO", "split": split_name, "class_id": class_id, "class_name": TARGET_CLASSES[class_id], "bbox_count": count})

    # staging 이름은 최종 경로와 다르므로 manifest에는 data.yaml 기준 상대 경로를 쓴다.
    rng = random.Random(seed)
    for split_name, image_paths in paths_by_manifest.items():
        relative_paths = [path.relative_to(staging).as_posix() for path in image_paths]
        rng.shuffle(relative_paths)
        (staging / f"{split_name}.txt").write_text("\n".join(relative_paths) + "\n", encoding="utf-8")

    main_yaml = {
        "path": str(final_output_root.resolve()),
        "train": "train/images",
        "val": "valid/images",
        "test": "test/images",
        "nc": len(TARGET_CLASSES),
        "names": TARGET_CLASSES,
    }
    loco_yaml = {
        "path": str(final_output_root.resolve()),
        "train": "train/images",
        "val": "loco_valid/images",
        "test": "loco_test/images",
        "nc": len(TARGET_CLASSES),
        "names": TARGET_CLASSES,
    }
    (staging / "data.yaml").write_text(
        "# E4R: Addverb clean main 평가 + LOCO 선별 train, cart 제외\n" + yaml.safe_dump(main_yaml, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    (staging / "loco_eval.yaml").write_text(
        "# LOCO 5개 annotation class의 촬영 group held-out 보조 평가용\n" + yaml.safe_dump(loco_yaml, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return manifest_rows, class_rows


def validate_output(staging: Path, addverb: list[AddverbRecord], loco_sets: dict[str, list[LocoRecord]]) -> dict[str, Any]:
    """생성된 이미지-label 대응, class ID, bbox 범위와 split 누출을 최종 검사한다."""

    validation: dict[str, Any] = {}
    for split in (*MAIN_SPLITS, "loco_valid", "loco_test"):
        image_dir, label_dir = staging / split / "images", staging / split / "labels"
        images = sorted(path for path in image_dir.iterdir() if path.suffix.lower() in IMAGE_EXTENSIONS)
        labels = sorted(label_dir.glob("*.txt"))
        if {path.stem for path in images} != {path.stem for path in labels}:
            raise PreparationError(f"출력 이미지-label 1:1 대응 오류: {split}")
        for label in labels:
            for line_number, line in enumerate(label.read_text(encoding="utf-8").splitlines(), start=1):
                fields = line.split()
                if len(fields) != 5:
                    raise PreparationError(f"출력 YOLO 필드 오류: {label}:{line_number}")
                class_id = int(fields[0])
                values = [float(value) for value in fields[1:]]
                if not 0 <= class_id < len(TARGET_CLASSES) or not all(0 <= value <= 1 for value in values) or values[2] <= 0 or values[3] <= 0:
                    raise PreparationError(f"출력 YOLO 값 오류: {label}:{line_number}")
        validation[f"{split}_images"] = len(images)

    source_splits: dict[str, set[str]] = defaultdict(set)
    group_splits: dict[str, set[str]] = defaultdict(set)
    for record in addverb:
        source_splits[record.cluster_id].add(record.new_split)
        group_splits[record.group_id].add(record.new_split)
    if any(len(splits) > 1 for splits in source_splits.values()):
        raise PreparationError("Addverb source variant가 split 사이에 누출되었습니다.")
    if any(len(splits) > 1 for splits in group_splits.values()):
        raise PreparationError("Addverb 촬영 block이 split 사이에 누출되었습니다.")

    loco_group_splits: dict[str, set[str]] = defaultdict(set)
    for split, records in loco_sets.items():
        for record in records:
            loco_group_splits[record.group_id].add(split)
    if any(len(splits) > 1 for splits in loco_group_splits.values()):
        raise PreparationError("LOCO 촬영 group이 train/valid/test 사이에 누출되었습니다.")
    validation["addverb_source_cross_split"] = 0
    validation["addverb_block_cross_split"] = 0
    validation["loco_group_cross_split"] = 0
    values_by_split = {
        split: sorted(
            record.sequence_value
            for record in addverb
            if record.family == "timestamp" and record.new_split == split and record.sequence_value is not None
        )
        for split in MAIN_SPLITS
    }

    def minimum_gap(left: list[int], right: list[int]) -> float:
        """정렬된 timestamp 두 목록의 최소 차이를 선형 시간에 계산한다."""

        left_index = right_index = 0
        result = float("inf")
        while left_index < len(left) and right_index < len(right):
            result = min(result, abs(left[left_index] - right[right_index]) / 1_000_000_000)
            if left[left_index] < right[right_index]:
                left_index += 1
            else:
                right_index += 1
        return result

    validation["addverb_min_cross_split_gap_seconds"] = min(
        minimum_gap(values_by_split[left], values_by_split[right])
        for index, left in enumerate(MAIN_SPLITS)
        for right in MAIN_SPLITS[index + 1 :]
    )
    return validation


def aggregate_rows(manifest_rows: list[dict[str, Any]], class_rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """보고서용 split·데이터셋 통계와 클래스별 bbox 통계를 합산한다."""

    stats: dict[tuple[str, str], dict[str, Any]] = {}
    for row in manifest_rows:
        key = row["dataset"], row["split"]
        item = stats.setdefault(key, {"dataset": key[0], "split": key[1], "image_count": 0, "bbox_count": 0, "empty_label_images": 0})
        item["image_count"] += 1
        item["bbox_count"] += int(row["bbox_count"])
        item["empty_label_images"] += int(int(row["bbox_count"]) == 0)
    class_stats: dict[tuple[str, str, int], dict[str, Any]] = {}
    for row in class_rows:
        key = row["dataset"], row["split"], int(row["class_id"])
        item = class_stats.setdefault(
            key,
            {"dataset": key[0], "split": key[1], "class_id": key[2], "class_name": row["class_name"], "bbox_count": 0},
        )
        item["bbox_count"] += int(row["bbox_count"])
    return sorted(stats.values(), key=lambda row: (row["split"], row["dataset"])), sorted(class_stats.values(), key=lambda row: (row["split"], row["dataset"], row["class_id"]))


def write_csv(path: Path, rows: Iterable[dict[str, Any]], fieldnames: list[str]) -> None:
    """Excel에서도 한글이 깨지지 않는 UTF-8 BOM CSV를 저장한다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def update_project_report(path: Path, report: str) -> None:
    """project_report의 E4R 구간만 추가하거나 교체한다."""

    existing = path.read_text(encoding="utf-8") if path.is_file() else "# 프로젝트 보고서\n"
    embedded = report.replace("# E4R", "## E4R", 1).rstrip()
    marked = f"{REPORT_START}\n{embedded}\n{REPORT_END}"
    if REPORT_START in existing and REPORT_END in existing:
        prefix, remainder = existing.split(REPORT_START, 1)
        _, suffix = remainder.split(REPORT_END, 1)
        updated = prefix.rstrip() + "\n\n" + marked + suffix
    else:
        updated = existing.rstrip() + "\n\n" + marked + "\n"
    path.write_text(updated, encoding="utf-8")


def main() -> None:
    """Addverb·LOCO를 정제해 E4R 파일과 감사 보고서를 원자적으로 생성한다."""

    args = parse_args()
    paths = resolve_paths(args)
    output_root, reports_dir = paths["output_root"], paths["reports_dir"]
    if output_root.exists():
        raise PreparationError(f"기존 결과를 자동 덮어쓰지 않습니다: {output_root}")
    staging = output_root.with_name(f".{output_root.name}.building")
    if staging.exists():
        raise PreparationError(f"이전 미완료 staging을 확인해야 합니다: {staging}")

    addverb_all = collect_addverb(paths["addverb_root"])
    print(f"[E4R] Addverb 입력 {len(addverb_all):,}장", flush=True)
    representatives = select_addverb_representatives(addverb_all)
    addverb_selected = optimize_timestamp_split(
        representatives,
        args.time_block_seconds,
        args.time_guard_seconds,
        args.seed,
        args.assignment_trials,
    )

    loco_all = load_loco(paths["loco_root"])
    person_safe, loco_group_split = load_loco_audit_metadata(reports_dir)
    if set(record.image_id for record in loco_all) != set(person_safe):
        raise PreparationError("LOCO 현재 JSON과 기존 사람 검사 대상 image ID가 다릅니다.")
    if any(record.group_id not in loco_group_split for record in loco_all):
        raise PreparationError("LOCO 현재 촬영 group에 split 배정이 없습니다.")
    loco_safe_by_split = {
        split: [record for record in loco_all if person_safe[record.image_id] and loco_group_split[record.group_id] == split]
        for split in MAIN_SPLITS
    }
    loco_thinned: dict[str, list[LocoRecord]] = {}
    loco_temporal_removed: dict[str, set[int]] = {}
    for split in MAIN_SPLITS:
        loco_thinned[split], loco_temporal_removed[split] = thin_loco_time_bins(
            loco_safe_by_split[split], args.loco_time_bin_seconds
        )
    loco_train = select_loco_train(loco_thinned["train"], args.loco_train_images)
    loco_valid, loco_test = loco_thinned["valid"], loco_thinned["test"]
    print(
        f"[E4R] 대표본 Addverb {len(representatives):,}장 중 guard 제외 후 {len(addverb_selected):,}장, "
        f"LOCO train {len(loco_train):,} / valid {len(loco_valid):,} / test {len(loco_test):,}",
        flush=True,
    )

    staging.mkdir(parents=True)
    try:
        manifest_rows, raw_class_rows = create_dataset_files(
            staging, output_root, addverb_selected, loco_train, loco_valid, loco_test, args.seed
        )
        validation = validate_output(
            staging,
            addverb_selected,
            {"train": loco_train, "valid": loco_valid, "test": loco_test},
        )
        staging.rename(output_root)
    except Exception:
        # staging은 문제 원인 확인을 위해 남긴다. 원본·기존 processed는 건드리지 않는다.
        raise

    # staging 경로로 기록된 manifest 출력 경로를 최종 폴더로 바꾼다.
    for row in manifest_rows:
        row["output_image"] = str(Path(row["output_image"]).resolve()).replace(str(staging), str(output_root))
    stats_rows, class_rows = aggregate_rows(manifest_rows, raw_class_rows)

    variant_rows = []
    representative_by_path = {record.image_path: record for record in representatives}
    for record in addverb_all:
        representative = record.representative_path
        representative_record = representative_by_path.get(representative)
        variant_rows.append(
            {
                "source_key": record.source_key,
                "family": record.family,
                "cluster_id": record.cluster_id,
                "original_split": record.original_split,
                "image_path": str(record.image_path),
                "representative_path": str(representative or ""),
                "status": record.status,
                # 제외된 변형본도 자신이 속한 대표 source의 split을 기록해야 사람이
                # manifest만 보고 교차 split 누출이 없는지 재검산할 수 있다.
                "new_split": representative_record.new_split if representative_record else "",
            }
        )

    selected_loco_ids = {record.image_id for record in loco_train}
    loco_rows = []
    for record in loco_all:
        assigned = loco_group_split[record.group_id]
        if not person_safe[record.image_id]:
            status = "excluded_person_candidate"
        elif record.image_id in loco_temporal_removed[assigned]:
            status = "excluded_temporal_neighbor"
        elif assigned == "train" and record.image_id in selected_loco_ids:
            status = "selected_train"
        elif assigned == "train":
            status = "excluded_train_cap"
        else:
            status = f"selected_loco_{assigned}"
        loco_rows.append(
            {
                "image_id": record.image_id,
                "source_path": str(record.image_path),
                "group_id": record.group_id,
                "assigned_split": assigned,
                "status": status,
                "classes": "|".join(sorted(record.class_counts)),
                "bbox_count": len(record.boxes),
            }
        )

    write_csv(
        reports_dir / "e4r_clean_manifest.csv",
        manifest_rows,
        ["dataset", "split", "output_image", "source_image", "source_key", "group_id", "bbox_count", "classes"],
    )
    write_csv(
        reports_dir / "e4r_clean_statistics.csv",
        stats_rows,
        ["dataset", "split", "image_count", "bbox_count", "empty_label_images"],
    )
    write_csv(
        reports_dir / "e4r_clean_class_statistics.csv",
        class_rows,
        ["dataset", "split", "class_id", "class_name", "bbox_count"],
    )
    write_csv(
        reports_dir / "e4r_addverb_variant_manifest.csv",
        variant_rows,
        ["source_key", "family", "cluster_id", "original_split", "image_path", "representative_path", "status", "new_split"],
    )
    write_csv(
        reports_dir / "e4r_loco_sampling_manifest.csv",
        loco_rows,
        ["image_id", "source_path", "group_id", "assigned_split", "status", "classes", "bbox_count"],
    )

    selected_by_split = Counter(record.new_split for record in addverb_selected)
    guard_count = sum(record.new_split == "excluded" for record in representatives)
    reliable_extra = sum(
        1
        for record in addverb_all
        if record.status == "excluded_source_variant" and record.family not in {"numeric_ambiguous", "other_ambiguous"}
    )
    ambiguous_extra = sum(
        1
        for record in addverb_all
        if record.status == "excluded_source_variant" and record.family in {"numeric_ambiguous", "other_ambiguous"}
    )
    report_lines = [
        "# E4R clean cart 제외 데이터 재구성 결과",
        "",
        f"> 생성 시각: {datetime.now().astimezone().isoformat(timespec='seconds')}  ",
        "> 상태: 데이터 준비·감사 완료, 학습 미실행",
        "",
        "## 재구성 이유",
        "",
        "- Addverb 배포본에 같은 원본의 색상·밝기 등 Roboflow 변형본이 대량 포함됨",
        "- 기존 validation/test가 소수의 짧은 시간 block에 의존해 mAP@50 차이가 약 15%p 발생함",
        "- LOCO는 인공 증강 중복은 없지만 연속 촬영 프레임과 pallet 편중이 큼",
        "",
        "## Addverb 정제",
        "",
        f"- 입력 이미지: {len(addverb_all):,}장",
        f"- source/시각 cluster 대표본: {len(representatives):,}장",
        f"- 확실한 source key 추가 변형 제외: {reliable_extra:,}장",
        f"- 숫자·불명 이름에서 시각적으로 확인된 추가 변형 제외: {ambiguous_extra:,}장",
        f"- 시간 guard 제외 대표본: {guard_count:,}장",
        f"- 최종 Addverb: train {selected_by_split['train']:,} / valid {selected_by_split['valid']:,} / test {selected_by_split['test']:,}",
        f"- 촬영 block: {args.time_block_seconds}초, split 경계 guard: {args.time_guard_seconds}초",
        "- cart bbox 제거, cart-only 이미지는 음성 이미지로 유지",
        "",
        "## LOCO 정제",
        "",
        f"- annotation 연결 이미지: {len(loco_all):,}장",
        f"- person 후보 제외: {sum(not value for value in person_safe.values()):,}장",
        f"- 시간 대표 간격: 촬영 group별 {args.loco_time_bin_seconds:g}초 bin",
        f"- 통합 train 선별: {len(loco_train):,}장",
        f"- LOCO 전용 held-out: valid {len(loco_valid):,} / test {len(loco_test):,}",
        "- LOCO valid/test는 통합 mAP에 섞지 않고 5개 annotation 클래스만 별도 평가",
        "",
        "## 출력 및 검증",
        "",
        f"- 데이터셋: `{output_root}`",
        f"- 통합 설정: `{output_root / 'data.yaml'}`",
        f"- LOCO 보조 평가: `{output_root / 'loco_eval.yaml'}`",
        f"- Addverb source key 교차 split: {validation['addverb_source_cross_split']}",
        f"- Addverb 촬영 block 교차 split: {validation['addverb_block_cross_split']}",
        f"- Addverb 서로 다른 split의 최소 촬영시간 간격: {validation['addverb_min_cross_split_gap_seconds']:.2f}초",
        f"- LOCO 촬영 group 교차 split: {validation['loco_group_cross_split']}",
        "- 출력 이미지-label 1:1 및 모든 YOLO class ID/좌표 범위 검증 완료",
        "- 원본과 기존 processed 데이터 수정 없음, 출력 이미지는 독립 복사본",
        "- 학습 미실행",
        "",
        "## 남은 한계",
        "",
        "- Addverb 무증강 원본 표시가 없어 대표본은 시각적 중앙값 기준이며 진짜 원본을 보장하지 않음",
        "- Addverb는 한 장소의 연속 촬영이므로 완전히 새로운 현장에 대한 external test는 별도 필요",
        "- LOCO는 person 이외에도 Addverb 전용 클래스가 미라벨일 가능성이 있어 데이터셋별 평가를 분리함",
        "- AI-Hub는 라벨 품질 검토 결과 이번 재구성에 포함하지 않음",
    ]
    report = "\n".join(report_lines) + "\n"
    report_path = reports_dir / "e4r_clean_rebuild_report.md"
    report_path.write_text(report, encoding="utf-8")
    update_project_report(reports_dir / "project_report.md", report)
    print(f"[E4R] 데이터 재구성 완료: {output_root}", flush=True)
    print(f"[E4R] 보고서: {report_path}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"[E4R 준비 오류] {error}", file=sys.stderr, flush=True)
        raise
