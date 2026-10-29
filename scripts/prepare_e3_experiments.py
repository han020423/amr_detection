"""LOCO 활용 방식 3가지를 비교하는 E3 실험 데이터를 준비한다.

세 데이터 설정은 모델 구조와 학습 조건을 같게 유지하고 LOCO 사용량만 바꾼다.

* ``e3_loco_only``: LOCO만 촬영 group 기준 train/valid/test로 분할
* ``e3_selected_1000``: Addverb E2B train + 사람 없는 LOCO 선별 1,000장
* ``e3_full_safe``: Addverb E2B train + 사람 없는 LOCO 전체

통합 실험에서는 COCO 사전학습 YOLO11s로 LOCO 전체를 검사하고, 사람 후보가
하나라도 검출된 이미지를 제외한다. 자동 검출기가 작은 사람을 놓칠 수 있으므로
두 통합본은 정식 정제본이 아니라 데이터 통합 효과를 비교하는 실험용이다.

데이터셋별 차이는 다음처럼 처리한다.

* Addverb의 7개 class ID는 기존 E2B와 같게 유지한다.
* LOCO ``forklift``와 ``pallet``은 같은 이름의 Addverb 클래스로 변환한다.
* LOCO ``pallet_truck``은 기능과 형태가 대응하는 Addverb ``palletjack``으로 변환한다.
* ``stillage``와 ``small_load_carrier``는 ``cart``로 억지 통합하지 않고 별도 클래스로
  남긴다. 두 객체를 삭제하면 화면에 존재하는 물체를 배경으로 가르치게 되기 때문이다.
* 1,000장 선별본은 forklift와 pallet_truck bbox 대비 pallet 수가 적은 장면을
  우선해, pallet 반복 장면이 Addverb 학습을 압도하지 않게 한다.

원본 LOCO JSON·이미지와 기존 Addverb 이미지·label은 읽기만 한다. 변환한 LOCO
이미지/label, manifest와 보고서는 각각 ``data/processed``와 ``reports``에 새로 쓴다.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import shutil
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import yaml
from ultralytics import YOLO

from audit_datasets import resolve_loco_image


ADDVERB_CLASSES = ["AMR", "cart", "forklift", "ladder", "pallet", "palletjack", "person"]
UNIFIED_CLASSES = [*ADDVERB_CLASSES, "stillage", "small_load_carrier"]
LOCO_TO_UNIFIED = {
    "forklift": "forklift",
    "pallet": "pallet",
    "pallet_truck": "palletjack",
    "stillage": "stillage",
    "small_load_carrier": "small_load_carrier",
}
REPORT_MARKER_START = "<!-- E3_DATA_PREPARATION_START -->"
REPORT_MARKER_END = "<!-- E3_DATA_PREPARATION_END -->"


@dataclass(frozen=True)
class CocoBox:
    """LOCO COCO JSON에서 검증한 하나의 픽셀 좌표 bbox."""

    class_name: str
    x: float
    y: float
    width: float
    height: float


@dataclass(frozen=True)
class LocoImage:
    """실제 파일과 연결된 LOCO image record 및 그 annotation 목록."""

    image_id: int
    source_path: Path
    json_path: str
    width: int
    height: int
    group_id: str
    boxes: tuple[CocoBox, ...]


def parse_args() -> argparse.Namespace:
    """E3 입력 경로, 사람 탐지 기준과 선별 LOCO 수를 정의한다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="E3 LOCO 활용 비교 데이터 준비")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument("--loco-root", type=Path, default=project_root / "loco")
    parser.add_argument(
        "--addverb-data",
        type=Path,
        default=project_root / "data/processed/addverb_v2_balanced/data.yaml",
    )
    parser.add_argument(
        "--person-model",
        type=Path,
        default=project_root / "weights/pretrained/yolo11s.pt",
    )
    parser.add_argument("--person-confidence", type=float, default=0.10)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--device", default="0")
    parser.add_argument("--selected-loco-images", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument(
        "--rescan-person",
        action="store_true",
        help="조건이 같은 기존 사람 탐지 CSV가 있어도 다시 추론",
    )
    return parser.parse_args()


def write_csv(path: Path, rows: Iterable[dict[str, Any]], fieldnames: list[str]) -> None:
    """한글과 Windows Excel 호환을 위해 UTF-8 BOM CSV를 저장한다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def load_addverb_config(path: Path) -> dict[str, Any]:
    """E2B YAML을 읽고 실제 클래스 순서와 세 manifest를 검증한다."""

    if not path.is_file():
        raise FileNotFoundError(f"Addverb data.yaml이 없습니다: {path}")
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    names = config.get("names")
    if isinstance(names, dict):
        names = [names[index] for index in sorted(names)]
    names = [str(name) for name in names] if isinstance(names, list) else []
    if names != ADDVERB_CLASSES:
        raise ValueError(f"Addverb 실제 클래스 순서가 예상과 다릅니다: {names}")

    dataset_root = Path(config.get("path", path.parent))
    if not dataset_root.is_absolute():
        dataset_root = (path.parent / dataset_root).resolve()
    manifests: dict[str, Path] = {}
    for key, split in (("train", "train"), ("val", "valid"), ("test", "test")):
        manifest = Path(config[key])
        if not manifest.is_absolute():
            manifest = (dataset_root / manifest).resolve()
        if not manifest.is_file():
            raise FileNotFoundError(f"Addverb {split} manifest가 없습니다: {manifest}")
        manifests[split] = manifest
    return {"class_names": names, "manifests": manifests}


def load_loco(loco_root: Path) -> tuple[list[LocoImage], Path]:
    """실제 LOCO COCO 구조를 검증하고 image와 annotation을 연결한다.

    JSON의 category ID는 0부터 연속되지 않는다. 따라서 ID를 추측해 변환하지 않고
    ``categories``에서 읽은 실제 이름을 기준으로 통합 class ID를 결정한다.
    """

    annotation_path = loco_root / "loco-all-v1.json"
    if not annotation_path.is_file():
        raise FileNotFoundError(f"LOCO annotation이 없습니다: {annotation_path}")
    data = json.loads(annotation_path.read_text(encoding="utf-8"))
    for key in ("images", "categories", "annotations"):
        if not isinstance(data.get(key), list):
            raise ValueError(f"LOCO JSON의 {key}가 list가 아닙니다.")

    category_by_id = {int(row["id"]): str(row["name"]) for row in data["categories"]}
    actual_names = set(category_by_id.values())
    if actual_names != set(LOCO_TO_UNIFIED):
        raise ValueError(f"LOCO 실제 클래스가 매핑표와 다릅니다: {sorted(actual_names)}")

    annotations_by_image: dict[int, list[CocoBox]] = defaultdict(list)
    image_info_by_id = {int(row["id"]): row for row in data["images"]}
    for annotation in data["annotations"]:
        image_id = int(annotation["image_id"])
        category_id = int(annotation["category_id"])
        if image_id not in image_info_by_id or category_id not in category_by_id:
            raise ValueError(f"LOCO annotation 참조 오류: {annotation.get('id')}")
        bbox = annotation.get("bbox")
        if not isinstance(bbox, list) or len(bbox) != 4:
            raise ValueError(f"LOCO bbox 형식 오류: {annotation.get('id')}")
        x, y, width, height = (float(value) for value in bbox)
        image_info = image_info_by_id[image_id]
        image_width, image_height = int(image_info["width"]), int(image_info["height"])
        if width <= 0 or height <= 0 or x < 0 or y < 0 or x + width > image_width + 1 or y + height > image_height + 1:
            raise ValueError(f"LOCO bbox 좌표 오류: {annotation.get('id')} {bbox}")
        annotations_by_image[image_id].append(CocoBox(category_by_id[category_id], x, y, width, height))

    records: list[LocoImage] = []
    for image_id, image_info in image_info_by_id.items():
        source_path = resolve_loco_image(loco_root, image_info)
        if source_path is None:
            raise FileNotFoundError(f"LOCO image record와 연결할 파일이 없습니다: {image_info}")
        boxes = tuple(annotations_by_image.get(image_id, []))
        if not boxes:
            # annotation 없는 물리 이미지는 E3A 학습에 넣지 않는다. 빈 label로 넣으면
            # 라벨 대상 물체가 실제로 없는 음성 이미지인지 확인할 수 없기 때문이다.
            continue
        json_path = str(image_info.get("path", "")).replace("\\", "/")
        path_parts = [part for part in json_path.split("/") if part]
        group_id = "/".join(path_parts[1:-1]) if len(path_parts) > 2 else "unknown"
        records.append(
            LocoImage(
                image_id=image_id,
                source_path=source_path.resolve(),
                json_path=json_path,
                width=int(image_info["width"]),
                height=int(image_info["height"]),
                group_id=group_id,
                boxes=boxes,
            )
        )
    return sorted(records, key=lambda row: row.image_id), annotation_path


def scan_metadata(args: argparse.Namespace, annotation_path: Path, record_count: int) -> dict[str, Any]:
    """사람 탐지 캐시가 같은 입력과 threshold로 생성됐는지 확인할 메타데이터."""

    return {
        "annotation_path": str(annotation_path.resolve()),
        "annotation_size": annotation_path.stat().st_size,
        "annotation_mtime_ns": annotation_path.stat().st_mtime_ns,
        "record_count": record_count,
        "model_path": str(args.person_model.resolve()),
        "model_size": args.person_model.stat().st_size,
        "model_mtime_ns": args.person_model.stat().st_mtime_ns,
        "confidence": args.person_confidence,
        "image_size": args.image_size,
    }


def detect_people(
    records: list[LocoImage],
    args: argparse.Namespace,
    reports_dir: Path,
    annotation_path: Path,
) -> dict[int, dict[str, Any]]:
    """LOCO 전체에서 COCO ``person`` 후보를 탐지하고 재사용 가능한 CSV로 남긴다.

    confidence 0.10은 정밀도보다 누락 방지를 우선한 값이다. 오탐 이미지가 일부
    제외되는 것은 학습량 감소로 끝나지만, 미탐 사람은 배경 정답으로 학습되어
    Addverb person 성능을 직접 해칠 수 있기 때문이다.
    """

    scan_path = reports_dir / "e3a_loco_person_scan.csv"
    meta_path = reports_dir / "e3a_loco_person_scan_meta.json"
    expected_meta = scan_metadata(args, annotation_path, len(records))
    if scan_path.is_file() and meta_path.is_file() and not args.rescan_person:
        stored_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if stored_meta == expected_meta:
            with scan_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
                rows = {int(row["image_id"]): row for row in csv.DictReader(csv_file)}
            if len(rows) == len(records):
                print(f"[E3A] 기존 사람 탐지 결과 재사용: {scan_path}", flush=True)
                return rows

    if not args.person_model.is_file():
        raise FileNotFoundError(f"사람 탐지 모델이 없습니다: {args.person_model}")
    model = YOLO(str(args.person_model))
    model_names = model.names
    person_ids = [int(class_id) for class_id, name in model_names.items() if str(name) == "person"]
    if len(person_ids) != 1:
        raise ValueError(f"COCO 모델에서 person class ID를 하나로 결정할 수 없습니다: {model_names}")
    person_id = person_ids[0]

    rows: list[dict[str, Any]] = []
    for start in range(0, len(records), args.batch):
        chunk = records[start : start + args.batch]
        results = model.predict(
            source=[str(record.source_path) for record in chunk],
            classes=[person_id],
            conf=args.person_confidence,
            iou=0.70,
            imgsz=args.image_size,
            batch=args.batch,
            device=args.device,
            max_det=100,
            save=False,
            verbose=False,
        )
        for record, result in zip(chunk, results):
            confidences = [] if result.boxes is None else result.boxes.conf.detach().cpu().tolist()
            rows.append(
                {
                    "image_id": record.image_id,
                    "source_path": str(record.source_path),
                    "group_id": record.group_id,
                    "has_person_candidate": "yes" if confidences else "no",
                    "person_detection_count": len(confidences),
                    "max_confidence": round(max(confidences), 6) if confidences else "",
                }
            )
        completed = min(start + args.batch, len(records))
        if completed % 320 == 0 or completed == len(records):
            print(f"[E3A] LOCO 사람 검사 {completed:,}/{len(records):,}장", flush=True)

    write_csv(
        scan_path,
        rows,
        ["image_id", "source_path", "group_id", "has_person_candidate", "person_detection_count", "max_confidence"],
    )
    meta_path.write_text(json.dumps(expected_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return {int(row["image_id"]): row for row in rows}


def select_loco_images(
    records: list[LocoImage],
    scans: dict[int, dict[str, Any]],
    max_images: int,
    seed: int,
) -> tuple[list[LocoImage], list[dict[str, Any]]]:
    """사람 후보를 제외하고 목표 객체 대비 pallet이 적은 LOCO 장면을 고른다.

    LOCO는 이미지 수보다 한 화면의 pallet box 수가 매우 많다. 단순히 희소 클래스가
    있는 이미지를 전부 선택해도 pallet이 다시 학습량 대부분을 차지한다. 따라서
    선별본의 약 18%는 forklift, 60%는 pallet_truck 양성 장면으로 채우며 각 목록은
    ``목표 bbox / (1 + pallet bbox)``가 높은 순서로 정렬한다. 남은 자리는
    stillage·small_load_carrier 대비 pallet이 적은 장면으로 채운다.

    이 비율은 클래스 빈도를 같게 만드는 값이 아니라, 1,000장 안에서 LOCO의 두
    희소 공통 클래스를 최대한 보존하면서 pallet-only 반복을 줄이기 위한 실험값이다.
    """

    if max_images <= 0:
        raise ValueError("selected-loco-images는 1 이상이어야 합니다.")
    safe = [record for record in records if scans[record.image_id]["has_person_candidate"] == "no"]
    if max_images > len(safe):
        raise ValueError(f"선별 요청 {max_images}장이 안전 이미지 {len(safe)}장보다 많습니다.")

    box_counts = {
        record.image_id: Counter(box.class_name for box in record.boxes) for record in safe
    }

    def target_quality(record: LocoImage, target: str) -> tuple[float, int, int, int]:
        counts = box_counts[record.image_id]
        return (
            counts[target] / (1 + counts["pallet"]),
            counts[target],
            -counts["pallet"],
            -record.image_id,
        )

    forklift_candidates = sorted(
        (record for record in safe if box_counts[record.image_id]["forklift"] > 0),
        key=lambda record: target_quality(record, "forklift"),
        reverse=True,
    )
    forklift_quota = min(len(forklift_candidates), max(1, round(max_images * 0.18)))
    selected = forklift_candidates[:forklift_quota]
    selected_ids = {record.image_id for record in selected}

    pallet_truck_candidates = sorted(
        (
            record for record in safe
            if record.image_id not in selected_ids
            and box_counts[record.image_id]["pallet_truck"] > 0
        ),
        key=lambda record: target_quality(record, "pallet_truck"),
        reverse=True,
    )
    pallet_truck_quota = min(len(pallet_truck_candidates), round(max_images * 0.60))
    selected.extend(pallet_truck_candidates[:pallet_truck_quota])
    selected_ids.update(record.image_id for record in selected)

    def fill_quality(record: LocoImage) -> tuple[float, int, int, int]:
        counts = box_counts[record.image_id]
        useful = counts["stillage"] + counts["small_load_carrier"]
        return useful / (1 + counts["pallet"]), useful, -counts["pallet"], -record.image_id

    remaining = sorted(
        (record for record in safe if record.image_id not in selected_ids),
        key=fill_quality,
        reverse=True,
    )
    selected.extend(remaining[: max_images - len(selected)])
    selected_ids = {record.image_id for record in selected}

    person_ids = {
        record.image_id for record in records if scans[record.image_id]["has_person_candidate"] == "yes"
    }
    selection_rows: list[dict[str, Any]] = []
    for record in records:
        names = sorted({box.class_name for box in record.boxes})
        if record.image_id in person_ids:
            status, reason = "excluded", "person_candidate"
        elif record.image_id in selected_ids:
            status = "selected"
            counts = box_counts[record.image_id]
            if counts["forklift"]:
                reason = "forklift_priority"
            elif counts["pallet_truck"]:
                reason = "pallet_truck_priority"
            else:
                reason = "low_pallet_fill"
        else:
            status, reason = "excluded", "loco_image_cap"
        selection_rows.append(
            {
                "image_id": record.image_id,
                "source_path": str(record.source_path),
                "group_id": record.group_id,
                "classes": "|".join(names),
                "bbox_count": len(record.boxes),
                "status": status,
                "reason": reason,
            }
        )
    return sorted(selected, key=lambda row: row.image_id), selection_rows


def yolo_lines(record: LocoImage) -> list[str]:
    """LOCO 픽셀 xywh를 통합 class ID의 정규화 YOLO xywh로 변환한다."""

    lines: list[str] = []
    for box in record.boxes:
        target_name = LOCO_TO_UNIFIED[box.class_name]
        class_id = UNIFIED_CLASSES.index(target_name)
        center_x = (box.x + box.width / 2.0) / record.width
        center_y = (box.y + box.height / 2.0) / record.height
        width = box.width / record.width
        height = box.height / record.height
        values = (center_x, center_y, width, height)
        if any(value < 0.0 or value > 1.000001 for value in values) or width <= 0 or height <= 0:
            raise ValueError(f"정규화 후 bbox 범위 오류: image_id={record.image_id}, box={box}")
        lines.append(f"{class_id} {center_x:.8f} {center_y:.8f} {width:.8f} {height:.8f}")
    return lines


def label_path_for_image(image_path: Path) -> Path:
    """기존 Addverb ``images`` 경로를 대응하는 ``labels`` 경로로 바꾼다."""

    parts = list(image_path.parts)
    indexes = [index for index, value in enumerate(parts) if value.casefold() == "images"]
    if not indexes:
        raise ValueError(f"이미지 경로에 images 폴더가 없습니다: {image_path}")
    parts[indexes[-1]] = "labels"
    return Path(*parts).with_suffix(".txt")


def count_addverb_labels(paths: list[Path]) -> Counter[int]:
    """oversampling 중복을 포함한 Addverb의 실제 학습 노출 bbox 수를 센다."""

    counts: Counter[int] = Counter()
    for image_path in paths:
        label_path = label_path_for_image(image_path)
        if not label_path.is_file():
            raise FileNotFoundError(f"Addverb label이 없습니다: {label_path}")
        for line_number, line in enumerate(label_path.read_text(encoding="utf-8-sig").splitlines(), start=1):
            fields = line.split()
            if len(fields) != 5:
                raise ValueError(f"Addverb YOLO label 형식 오류: {label_path}:{line_number}")
            class_id = int(fields[0])
            if not 0 <= class_id < len(ADDVERB_CLASSES):
                raise ValueError(f"Addverb class ID 오류: {label_path}:{line_number}")
            counts[class_id] += 1
    return counts


def convert_loco_images(records: list[LocoImage], output_root: Path) -> dict[int, Path]:
    """annotation이 있는 LOCO 전체를 한 번만 복사·변환해 세 실험에서 공유한다."""

    images_dir = output_root / "loco/images"
    labels_dir = output_root / "loco/labels"
    images_dir.mkdir(parents=True, exist_ok=False)
    labels_dir.mkdir(parents=True, exist_ok=False)
    paths_by_id: dict[int, Path] = {}
    for record in records:
        destination_name = f"loco_{record.image_id}_{record.source_path.name}"
        destination_image = images_dir / destination_name
        destination_label = labels_dir / Path(destination_name).with_suffix(".txt")
        shutil.copy2(record.source_path, destination_image)
        lines = yolo_lines(record)
        destination_label.write_text("\n".join(lines) + "\n", encoding="utf-8")
        paths_by_id[record.image_id] = destination_image.resolve()
    return paths_by_id


def count_loco_labels(records: Iterable[LocoImage]) -> Counter[int]:
    """LOCO record의 실제 이름을 통합 class ID로 매핑해 bbox 수를 센다."""

    counts: Counter[int] = Counter()
    for record in records:
        for box in record.boxes:
            counts[UNIFIED_CLASSES.index(LOCO_TO_UNIFIED[box.class_name])] += 1
    return counts


def split_loco_groups(
    records: list[LocoImage], seed: int
) -> tuple[dict[str, list[LocoImage]], dict[str, str]]:
    """촬영 경로가 서로 섞이지 않도록 LOCO를 group 단위로 70/15/15 분할한다.

    LOCO에는 공식 train/validation/test가 없다. 연속 프레임을 무작위 이미지 단위로
    나누면 거의 같은 장면이 여러 split에 들어가 성능이 과대평가된다. 여기서는 JSON
    path의 촬영 세션·카메라 부모 경로를 group으로 사용하고, 20,000개 결정적 후보
    분할 중 이미지 수와 5개 클래스 비율이 목표에 가장 가까운 배치를 선택한다.
    """

    ratios = {"train": 0.70, "valid": 0.15, "test": 0.15}
    grouped: dict[str, list[LocoImage]] = defaultdict(list)
    for record in records:
        grouped[record.group_id].append(record)
    group_names = sorted(grouped)
    class_names = list(LOCO_TO_UNIFIED)
    total_images = len(records)
    total_classes = Counter(box.class_name for record in records for box in record.boxes)
    randomizer = random.Random(seed)
    best_score = float("inf")
    best_assignment: dict[str, str] | None = None

    for _ in range(20_000):
        assignment: dict[str, str] = {}
        for group_name in group_names:
            value = randomizer.random()
            assignment[group_name] = "train" if value < 0.70 else "valid" if value < 0.85 else "test"
        split_records = {
            split: [record for group in group_names if assignment[group] == split for record in grouped[group]]
            for split in ratios
        }
        if any(not values for values in split_records.values()):
            continue
        split_classes = {
            split: Counter(box.class_name for record in values for box in record.boxes)
            for split, values in split_records.items()
        }
        if any(split_classes[split][name] == 0 for split in ratios for name in class_names):
            continue
        image_error = sum(
            abs(len(split_records[split]) / total_images - ratio)
            for split, ratio in ratios.items()
        )
        class_error = sum(
            abs(split_classes[split][name] / total_classes[name] - ratio)
            for split, ratio in ratios.items() for name in class_names
        ) / len(class_names)
        score = image_error * 5 + class_error
        if score < best_score:
            best_score = score
            best_assignment = assignment

    if best_assignment is None:
        raise RuntimeError("모든 LOCO 클래스를 포함하는 group 분할을 만들지 못했습니다.")
    result = {
        split: sorted(
            [record for group in group_names if best_assignment[group] == split for record in grouped[group]],
            key=lambda record: record.image_id,
        )
        for split in ratios
    }
    return result, best_assignment


def write_manifest(path: Path, image_paths: list[Path], seed: int, shuffle: bool = True) -> None:
    """절대 이미지 경로를 기록하며 필요하면 seed 고정 순서로 섞는다."""

    paths = list(image_paths)
    if shuffle:
        random.Random(seed).shuffle(paths)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(str(item.resolve()) for item in paths) + "\n", encoding="utf-8")


def write_data_yaml(path: Path, train: Path, valid: Path, test: Path, note: str) -> None:
    """세 실험이 같은 9-class ontology를 쓰는 Ultralytics YAML을 저장한다."""

    config = {
        "path": str(path.parent.resolve()),
        "train": str(train.resolve()),
        "val": str(valid.resolve()),
        "test": str(test.resolve()),
        "nc": len(UNIFIED_CLASSES),
        "names": UNIFIED_CLASSES,
    }
    text = f"# {note}\n" + yaml.safe_dump(config, allow_unicode=True, sort_keys=False)
    path.write_text(text, encoding="utf-8")


def update_project_report(path: Path, report: str) -> None:
    """누적 project_report에서 E3 데이터 준비 구간만 추가하거나 교체한다."""

    existing = path.read_text(encoding="utf-8") if path.is_file() else "# 프로젝트 보고서\n"
    embedded = report.replace("# E3", "## E3", 1).rstrip()
    marked = f"{REPORT_MARKER_START}\n{embedded}\n{REPORT_MARKER_END}"
    if REPORT_MARKER_START in existing and REPORT_MARKER_END in existing:
        prefix, remainder = existing.split(REPORT_MARKER_START, 1)
        _, suffix = remainder.split(REPORT_MARKER_END, 1)
        updated = prefix.rstrip() + "\n\n" + marked + suffix
    else:
        updated = existing.rstrip() + "\n\n" + marked + "\n"
    path.write_text(updated, encoding="utf-8")


def main() -> None:
    """LOCO 변환 후 단독·선별 통합·전체 안전 통합 설정을 함께 생성한다."""

    args = parse_args()
    project_root = args.project_root.resolve()
    reports_dir = project_root / "reports"
    output_root = project_root / "data/processed/e3_experiments"
    if output_root.exists():
        raise FileExistsError(
            f"E3 비교 파생 데이터 폴더가 이미 있습니다: {output_root}\n"
            "기존 결과를 자동 삭제하지 않습니다. 조건을 확인한 뒤 명시적으로 정리하세요."
        )

    addverb = load_addverb_config(args.addverb_data.resolve())
    records, annotation_path = load_loco(args.loco_root.resolve())
    print(f"[E3] 실제 LOCO annotation 연결: {len(records):,}장", flush=True)
    scans = detect_people(records, args, reports_dir, annotation_path)
    selected, selection_rows = select_loco_images(
        records, scans, args.selected_loco_images, args.seed
    )
    safe_records = [
        record for record in records
        if scans[record.image_id]["has_person_candidate"] == "no"
    ]
    person_excluded = sum(row["has_person_candidate"] == "yes" for row in scans.values())
    print(
        f"[E3] 사람 후보 제외 {person_excluded:,}장, 선별본 {len(selected):,}장, "
        f"전체 안전본 {len(safe_records):,}장",
        flush=True,
    )

    output_root.mkdir(parents=True, exist_ok=False)
    paths_by_id = convert_loco_images(records, output_root)
    addverb_train = [
        Path(line.strip()).resolve()
        for line in addverb["manifests"]["train"].read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    addverb_counts = count_addverb_labels(addverb_train)
    loco_splits, group_assignment = split_loco_groups(records, args.seed)
    manifests_dir = output_root / "manifests"
    configs_dir = output_root / "configs"
    configs_dir.mkdir(parents=True, exist_ok=True)

    loco_manifests: dict[str, Path] = {}
    for offset, split in enumerate(("train", "valid", "test")):
        manifest = manifests_dir / f"loco_{split}.txt"
        write_manifest(
            manifest,
            [paths_by_id[record.image_id] for record in loco_splits[split]],
            args.seed + offset,
        )
        loco_manifests[split] = manifest

    selected_train = manifests_dir / "selected_1000_train.txt"
    full_safe_train = manifests_dir / "full_safe_train.txt"
    write_manifest(
        selected_train,
        [*addverb_train, *(paths_by_id[record.image_id] for record in selected)],
        args.seed,
    )
    write_manifest(
        full_safe_train,
        [*addverb_train, *(paths_by_id[record.image_id] for record in safe_records)],
        args.seed,
    )

    write_data_yaml(
        configs_dir / "e3_loco_only.yaml",
        loco_manifests["train"],
        loco_manifests["valid"],
        loco_manifests["test"],
        "E3-L: LOCO만 group 기반으로 분리한 9-class 공통 ontology",
    )
    write_data_yaml(
        configs_dir / "e3_selected_1000.yaml",
        selected_train,
        addverb["manifests"]["valid"],
        addverb["manifests"]["test"],
        "E3-S: Addverb E2B + 사람 후보 제외 LOCO 선별 1,000장",
    )
    write_data_yaml(
        configs_dir / "e3_full_safe.yaml",
        full_safe_train,
        addverb["manifests"]["valid"],
        addverb["manifests"]["test"],
        "E3-F: Addverb E2B + 사람 후보 제외 LOCO 전체",
    )

    write_csv(
        reports_dir / "e3_loco_selection.csv",
        selection_rows,
        ["image_id", "source_path", "group_id", "classes", "bbox_count", "status", "reason"],
    )
    distribution_rows = []
    experiment_records = {
        "e3_loco_only_train": loco_splits["train"],
        "e3_selected_1000": selected,
        "e3_full_safe": safe_records,
    }
    for experiment, experiment_loco_records in experiment_records.items():
        loco_counts = count_loco_labels(experiment_loco_records)
        includes_addverb = experiment != "e3_loco_only_train"
        combined = loco_counts + (addverb_counts if includes_addverb else Counter())
        total_boxes = sum(combined.values())
        for class_id, class_name in enumerate(UNIFIED_CLASSES):
            distribution_rows.append(
                {
                    "experiment": experiment,
                    "class_id": class_id,
                    "class_name": class_name,
                    "addverb_effective_bbox_count": addverb_counts[class_id] if includes_addverb else 0,
                    "loco_bbox_count": loco_counts[class_id],
                    "combined_bbox_count": combined[class_id],
                    "combined_bbox_share_pct": round(combined[class_id] / total_boxes * 100, 4),
                }
            )
    write_csv(
        reports_dir / "e3_train_class_distribution.csv",
        distribution_rows,
        [
            "experiment", "class_id", "class_name", "addverb_effective_bbox_count", "loco_bbox_count",
            "combined_bbox_count", "combined_bbox_share_pct",
        ],
    )

    selected_reasons = Counter(row["reason"] for row in selection_rows if row["status"] == "selected")
    group_rows = []
    for group_id in sorted(group_assignment):
        group_records = [record for record in records if record.group_id == group_id]
        counts = count_loco_labels(group_records)
        group_rows.append(
            {
                "group_id": group_id,
                "split": group_assignment[group_id],
                "image_count": len(group_records),
                **{f"bbox_{name}": counts[class_id] for class_id, name in enumerate(UNIFIED_CLASSES)},
            }
        )
    write_csv(
        reports_dir / "e3_loco_group_split.csv",
        group_rows,
        ["group_id", "split", "image_count", *(f"bbox_{name}" for name in UNIFIED_CLASSES)],
    )

    valid_count = sum(1 for line in addverb["manifests"]["valid"].open() if line.strip())
    test_count = sum(1 for line in addverb["manifests"]["test"].open() if line.strip())
    report_lines = [
        "# E3 LOCO 활용 비교 데이터 준비 결과",
        "",
        f"> 생성 시각: {datetime.now().astimezone().isoformat(timespec='seconds')}  ",
        "> 목적: LOCO 단독·1,000장 선별 통합·전체 안전 통합의 효과 비교",
        "",
        "## 데이터 구성",
        "",
        f"- LOCO 실제 annotation 연결 이미지: {len(records):,}",
        f"- 사람 후보 이미지 제외: {person_excluded:,} (YOLO11s, conf {args.person_confidence})",
        f"- LOCO 단독 split: train {len(loco_splits['train']):,} / valid {len(loco_splits['valid']):,} / test {len(loco_splits['test']):,}",
        f"- Addverb E2B 학습 항목: {len(addverb_train):,}",
        f"- 선별 통합: Addverb {len(addverb_train):,} + LOCO {len(selected):,}",
        f"- 전체 안전 통합: Addverb {len(addverb_train):,} + LOCO {len(safe_records):,}",
        f"- 통합 validation/test: 기존 Addverb 고정 split {valid_count:,} / {test_count:,}",
        f"- 선별 이유: forklift {selected_reasons['forklift_priority']:,}, pallet_truck {selected_reasons['pallet_truck_priority']:,}, 저-pallet 보충 {selected_reasons['low_pallet_fill']:,}",
        "",
        "## 클래스 매핑",
        "",
        "- LOCO forklift → forklift",
        "- LOCO pallet → pallet",
        "- LOCO pallet_truck → palletjack",
        "- LOCO stillage → 별도 stillage",
        "- LOCO small_load_carrier → 별도 small_load_carrier",
        "- Addverb AMR, cart, ladder, person → Addverb annotation만 사용",
        "",
        "## 실험별 train bbox 분포",
        "",
        "| 실험 | 클래스 | Addverb 유효 노출 | LOCO | 통합 bbox | 비율 |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for row in distribution_rows:
        report_lines.append(
            f"| {row['experiment']} | {row['class_name']} | {row['addverb_effective_bbox_count']:,} | "
            f"{row['loco_bbox_count']:,} | {row['combined_bbox_count']:,} | "
            f"{row['combined_bbox_share_pct']:.2f}% |"
        )
    report_lines.extend(
        [
            "",
            "## 주의사항",
            "",
            "- 사람 자동 탐지는 완전한 annotation 보완이 아니므로 두 통합본은 비교 실험용",
            "- confidence 0.10 미만의 사람 또는 심하게 가려진 사람은 남아 있을 가능성 존재",
            "- LOCO 단독 모델은 AMR·cart·ladder·person 양성 label을 학습하지 않음",
            "- LOCO 두 독립 클래스를 cart로 합치지 않아 cart 개선은 이번 실험의 직접 목표가 아님",
            "- 원본 LOCO·Addverb 파일 변경 없음",
        ]
    )
    report = "\n".join(report_lines) + "\n"
    (reports_dir / "e3_data_preparation.md").write_text(report, encoding="utf-8")
    update_project_report(reports_dir / "project_report.md", report)
    print(f"[E3] 데이터 준비 완료: {configs_dir}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"[E3 준비 오류] {error}", file=sys.stderr, flush=True)
        raise
