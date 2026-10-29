"""Addverb taxonomy 기준으로 LOCO·AI-Hub 반자동 라벨 후보를 생성한다.

이 스크립트는 세 종류의 정보를 합친다.

1. 의미가 정확히 일치하는 원본 annotation
2. Addverb Warehouse로 학습한 YOLO11s의 예측
3. Grounding DINO의 텍스트 기반 예측

자동 예측은 사람이 검수하지 않은 정답이 아니다. 따라서 결과를 일반적인
``labels`` 폴더가 아니라 ``candidate_labels``에 저장하고, 각 이미지의 상태를
항상 ``needs_review``로 기록한다. 원본 데이터와 기존 processed 데이터는
읽기만 하며 수정하거나 덮어쓰지 않는다.

SAM은 사용하지 않는다. 이번 프로젝트는 bounding box detection이 목적이고,
SAM의 mask 정밀화보다 누락 객체를 찾고 클래스 의미를 통일하는 것이 우선이기
때문이다.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

import torch
import yaml
from PIL import Image, ImageDraw, ImageFont
from transformers import pipeline
from ultralytics import YOLO


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp"}


@dataclass
class SourceImage:
    """모델 입력 이미지와 검증된 기존 annotation을 함께 보관한다."""

    dataset: str
    group: str
    image_key: str
    image_path: Path
    width: int
    height: int
    existing_boxes: list["CandidateBox"]


@dataclass
class CandidateBox:
    """서로 다른 모델과 원본 annotation을 공통 좌표계로 표현한다."""

    class_id: int
    class_name: str
    x1: float
    y1: float
    x2: float
    y2: float
    score: float
    source: str
    prompt: str = ""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="LOCO·AI-Hub 반자동 라벨 후보 생성")
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--config", type=Path, default=Path("configs/taxonomy_addverb_v1.yaml"))
    parser.add_argument("--datasets", nargs="+", choices=("loco", "aihub"), default=("loco", "aihub"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/addverb_relabel_candidates_v1"))
    parser.add_argument("--limit", type=int, default=0, help="0이면 전체, 양수이면 데이터셋별 최대 이미지 수")
    parser.add_argument("--stride", type=int, default=1, help="각 원본 group에서 N장마다 한 장 처리")
    parser.add_argument("--offset", type=int, default=0, help="stride 적용 전에 건너뛸 이미지 수")
    parser.add_argument("--grounding-batch", type=int, default=2)
    parser.add_argument("--visualize", type=int, default=20, help="데이터셋별 시각화 최대 개수")
    parser.add_argument("--device", default="0")
    parser.add_argument("--force", action="store_true", help="이미 생성된 metadata도 다시 처리")
    return parser.parse_args()


def load_config(path: Path) -> dict[str, Any]:
    """사용자가 승인한 taxonomy와 모델 임계값을 한 파일에서 읽는다."""

    with path.open(encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    if config.get("status") != "approved_for_relabel_candidates":
        raise ValueError("승인된 재라벨링 taxonomy만 사용할 수 있습니다.")
    return config


def normalize_name(value: str) -> str:
    return value.strip().lower().replace("-", "_").replace(" ", "_")


def clip_box(box: CandidateBox, width: int, height: int) -> CandidateBox | None:
    """이미지 경계를 벗어난 예측을 자르고 면적이 없는 박스를 제거한다."""

    box.x1 = max(0.0, min(float(width), box.x1))
    box.y1 = max(0.0, min(float(height), box.y1))
    box.x2 = max(0.0, min(float(width), box.x2))
    box.y2 = max(0.0, min(float(height), box.y2))
    if box.x2 - box.x1 < 2 or box.y2 - box.y1 < 2:
        return None
    return box


def iou(left: CandidateBox, right: CandidateBox) -> float:
    """두 후보가 같은 실물 객체를 가리키는지 판단하기 위한 IoU를 계산한다."""

    x1, y1 = max(left.x1, right.x1), max(left.y1, right.y1)
    x2, y2 = min(left.x2, right.x2), min(left.y2, right.y2)
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    left_area = max(0.0, left.x2 - left.x1) * max(0.0, left.y2 - left.y1)
    right_area = max(0.0, right.x2 - right.x1) * max(0.0, right.y2 - right.y1)
    union = left_area + right_area - intersection
    return intersection / union if union > 0 else 0.0


def find_loco_root(project_root: Path) -> Path:
    candidates = (project_root / "loco", project_root / "data" / "raw" / "loco")
    for root in candidates:
        if (root / "loco-all-v1.json").is_file():
            return root
    raise FileNotFoundError("loco-all-v1.json을 찾지 못했습니다.")


def resolve_loco_image(root: Path, file_name: str) -> Path:
    """LOCO JSON 경로가 배포본마다 한 단계 다를 수 있어 실제 파일로 확인한다."""

    relative = Path(file_name.replace("\\", "/"))
    candidates = (root / relative, root / "dataset" / relative)
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    raise FileNotFoundError(f"LOCO 이미지 누락: {file_name}")


def load_loco(project_root: Path, class_ids: dict[str, int]) -> list[SourceImage]:
    """LOCO COCO JSON에서 Addverb와 의미가 같은 세 클래스만 보존한다.

    stillage와 small_load_carrier는 이번 7-class taxonomy에 포함되지 않으므로
    cart로 억지 변환하지 않는다. 이미지에는 남아 있지만 target box로 쓰지 않는다.
    """

    root = find_loco_root(project_root)
    with (root / "loco-all-v1.json").open(encoding="utf-8") as stream:
        data = json.load(stream)
    categories = {int(row["id"]): normalize_name(row["name"]) for row in data["categories"]}
    source_mapping = {"forklift": "forklift", "pallet": "pallet", "pallet_truck": "palletjack"}
    annotations: dict[int, list[dict[str, Any]]] = {}
    for annotation in data["annotations"]:
        annotations.setdefault(int(annotation["image_id"]), []).append(annotation)

    records: list[SourceImage] = []
    for image in data["images"]:
        image_id = int(image["id"])
        width, height = int(image["width"]), int(image["height"])
        # 실제 LOCO JSON은 file_name에는 basename만, path에는 dataset/subset-* 이하
        # 상대 경로를 저장한다. 배포본의 선행 슬래시는 절대경로 의미가 아니므로 제거한다.
        json_path = str(image.get("path") or image["file_name"]).lstrip("/\\")
        path = resolve_loco_image(root, json_path)
        boxes: list[CandidateBox] = []
        for annotation in annotations.get(image_id, []):
            original_name = categories[int(annotation["category_id"])]
            target_name = source_mapping.get(original_name)
            if target_name is None:
                continue
            x, y, box_width, box_height = map(float, annotation["bbox"])
            candidate = CandidateBox(
                class_ids[target_name], target_name, x, y, x + box_width, y + box_height,
                1.0, "original_loco"
            )
            clipped = clip_box(candidate, width, height)
            if clipped:
                boxes.append(clipped)
        group = str(path.parent.relative_to(root)).replace("\\", "/")
        records.append(SourceImage("loco", group, f"{image_id}_{path.stem}", path, width, height, boxes))
    return records


def load_aihub(project_root: Path, class_ids: dict[str, int]) -> list[SourceImage]:
    """AI-Hub YOLO 변환본에서 person만 보존한다.

    AI-Hub class 0~2는 door/fixed_object/moving_object다. 이 coarse label은
    Addverb 세부 클래스와 의미가 다르므로 읽더라도 자동 병합하지 않는다.
    """

    root = project_root / "data" / "processed" / "aihub_v1"
    records: list[SourceImage] = []
    for split in ("train", "valid", "test"):
        image_root = root / split / "images"
        label_root = root / split / "labels"
        for image_path in sorted(image_root.rglob("*.jpg")):
            sequence = image_path.parent.name
            with Image.open(image_path) as image:
                width, height = image.size
            boxes: list[CandidateBox] = []
            label_path = label_root / sequence / f"{image_path.stem}.txt"
            if label_path.is_file():
                for line in label_path.read_text(encoding="utf-8").splitlines():
                    values = line.split()
                    if len(values) != 5 or int(values[0]) != 3:
                        continue
                    _, cx, cy, bw, bh = map(float, values)
                    x1, y1 = (cx - bw / 2) * width, (cy - bh / 2) * height
                    x2, y2 = (cx + bw / 2) * width, (cy + bh / 2) * height
                    candidate = CandidateBox(
                        class_ids["person"], "person", x1, y1, x2, y2, 1.0, "original_aihub_person"
                    )
                    clipped = clip_box(candidate, width, height)
                    if clipped:
                        boxes.append(clipped)
            records.append(
                SourceImage("aihub", f"{split}/{sequence}", f"{sequence}_{image_path.stem}",
                            image_path.resolve(), width, height, boxes)
            )
    return records


def select_records(records: list[SourceImage], stride: int, offset: int, limit: int) -> list[SourceImage]:
    """연속 영상은 group별 간격을 적용해 파일 순서 편향과 중복을 줄인다."""

    grouped: dict[str, list[SourceImage]] = {}
    for record in records:
        grouped.setdefault(record.group, []).append(record)
    sampled_groups: list[list[SourceImage]] = []
    for group in sorted(grouped):
        sampled_groups.append(sorted(grouped[group], key=lambda row: row.image_key)[offset::stride])

    # 첫 번째 시퀀스의 이미지로 limit가 모두 소진되지 않도록 group을 순환하며
    # 한 장씩 선택한다. 파일럿 결과가 촬영 장소 한 곳에 편향되는 것을 막는다.
    selected: list[SourceImage] = []
    longest = max((len(group) for group in sampled_groups), default=0)
    for position in range(longest):
        for group in sampled_groups:
            if position < len(group):
                selected.append(group[position])
                if limit > 0 and len(selected) >= limit:
                    return selected
    return selected[:limit] if limit > 0 else selected


def yolo_predictions(
    model: YOLO,
    records: list[SourceImage],
    thresholds: dict[str, float],
    allowed_classes: dict[str, set[str]],
    maximum_area_ratio: dict[str, float],
    device: str,
) -> list[list[CandidateBox]]:
    """Addverb 모델을 batch 실행하고 클래스별 Recall을 고려한 임계값을 적용한다."""

    if not records:
        return []
    minimum = min(thresholds.values())
    results = model.predict(
        source=[str(record.image_path) for record in records], imgsz=640, batch=16,
        conf=minimum, iou=0.60, device=device, verbose=False
    )
    output: list[list[CandidateBox]] = []
    for record, result in zip(records, results):
        boxes: list[CandidateBox] = []
        if result.boxes is not None:
            for predicted in result.boxes:
                class_id = int(predicted.cls.item())
                class_name = str(model.names[class_id])
                score = float(predicted.conf.item())
                if class_name not in allowed_classes[record.dataset] or score < thresholds[class_name]:
                    continue
                x1, y1, x2, y2 = map(float, predicted.xyxy[0].tolist())
                area_ratio = ((x2 - x1) * (y2 - y1)) / (record.width * record.height)
                if area_ratio > maximum_area_ratio[class_name]:
                    continue
                candidate = CandidateBox(class_id, class_name, x1, y1, x2, y2, score, "addverb_yolo")
                clipped = clip_box(candidate, record.width, record.height)
                if clipped:
                    boxes.append(clipped)
        output.append(boxes)
    return output


def validate_yolo_taxonomy(model: YOLO, classes: dict[int, str]) -> None:
    """가중치의 실제 클래스 순서가 승인 taxonomy와 같은지 확인한다.

    YOLO txt는 클래스 이름이 아니라 숫자 ID만 저장한다. 가중치와 설정 파일의
    순서가 다르면 정상적으로 보이는 파일에도 전혀 다른 클래스명이 붙으므로,
    추측해서 계속하지 않고 실행 초기에 즉시 중단한다.
    """

    actual = {int(class_id): str(name) for class_id, name in model.names.items()}
    if actual != classes:
        raise ValueError(
            "Addverb YOLO 가중치의 실제 클래스 순서가 taxonomy와 다릅니다. "
            f"weight={actual}, taxonomy={classes}"
        )


def build_grounding_detector(config: dict[str, Any], device: str, project_root: Path):
    """공식 Transformers zero-shot-object-detection pipeline을 초기화한다.

    최초 다운로드 뒤에는 Hugging Face 서버에 버전 확인 요청을 보내지 않도록
    프로젝트 내부 cache snapshot을 직접 사용한다. 폐쇄망에서도 같은 가중치로
    재현할 수 있고, 장시간 작업 재시작 때 불필요한 네트워크 대기를 피할 수 있다.
    """

    device_index = int(device) if device not in {"cpu", "-1"} else -1
    model_name = config["grounding_dino"]["model"]
    cache_root = project_root / "weights" / "huggingface"
    repository_dir = cache_root / f"models--{model_name.replace('/', '--')}" / "snapshots"
    snapshots = sorted(path for path in repository_dir.glob("*") if (path / "model.safetensors").is_file())
    model_source = str(snapshots[-1]) if snapshots else model_name
    return pipeline(
        task="zero-shot-object-detection",
        model=model_source,
        device=device_index,
        model_kwargs={"cache_dir": str(cache_root)},
    )


def grounding_predictions_batch(
    detector: Any,
    records: list[SourceImage],
    prompts: list[str],
    prompt_to_class: dict[str, tuple[int, str]],
    thresholds: dict[str, float],
    allowed_classes: dict[str, set[str]],
    maximum_area_ratio: dict[str, float],
    batch_size: int,
) -> list[list[CandidateBox]]:
    """Grounding DINO를 batch 실행하고 prompt를 Addverb class ID로 변환한다.

    고해상도 산업 이미지를 한 장씩 GPU에 전달하면 모델 실행보다 호출 준비 시간이
    커진다. 여러 이미지를 pipeline batch로 전달해 전체 재라벨링 시간을 줄이되,
    16GB GPU에서 메모리 부족이 나지 않도록 기본 batch는 2로 보수적으로 둔다.
    """

    if not records:
        return []
    # Transformers pipeline은 서로 다른 종횡비의 tensor를 한 batch로 묶을 때
    # 자동 padding하지 못한다. 따라서 원본 해상도가 같은 이미지끼리만 묶는다.
    # AI-Hub는 대부분 동일 해상도여서 batch 이점을 유지할 수 있다.
    groups: dict[tuple[int, int], list[int]] = {}
    for index, record in enumerate(records):
        groups.setdefault((record.width, record.height), []).append(index)
    predictions_by_index: list[list[dict[str, Any]] | None] = [None] * len(records)
    for indices in groups.values():
        images: list[Image.Image] = []
        for index in indices:
            with Image.open(records[index].image_path) as source:
                images.append(source.convert("RGB"))
        group_predictions = detector(
            images, candidate_labels=prompts, threshold=min(thresholds.values()), batch_size=batch_size
        )
        for index, predictions in zip(indices, group_predictions):
            predictions_by_index[index] = predictions

    output: list[list[CandidateBox]] = []
    for record, predictions in zip(records, predictions_by_index):
        boxes: list[CandidateBox] = []
        if predictions is None:
            output.append(boxes)
            continue
        for predicted in predictions:
            prompt = str(predicted["label"])
            mapping = prompt_to_class.get(prompt)
            if mapping is None:
                continue
            class_id, class_name = mapping
            if class_name not in allowed_classes[record.dataset]:
                continue
            if float(predicted["score"]) < thresholds[class_name]:
                continue
            raw_box = predicted["box"]
            area_ratio = (
                (float(raw_box["xmax"]) - float(raw_box["xmin"]))
                * (float(raw_box["ymax"]) - float(raw_box["ymin"]))
                / (record.width * record.height)
            )
            if area_ratio > maximum_area_ratio[class_name]:
                continue
            candidate = CandidateBox(
                class_id, class_name,
                float(raw_box["xmin"]), float(raw_box["ymin"]),
                float(raw_box["xmax"]), float(raw_box["ymax"]),
                float(predicted["score"]), "grounding_dino", prompt,
            )
            clipped = clip_box(candidate, record.width, record.height)
            if clipped:
                boxes.append(clipped)
        output.append(boxes)
    return output


def merge_candidates(
    candidates: list[CandidateBox], same_class_iou: float, conflict_iou: float
) -> tuple[list[CandidateBox], list[dict[str, Any]]]:
    """기존 라벨을 우선하면서 중복과 클래스 충돌을 분리한다.

    원본 annotation은 이미 사람이 만든 라벨이므로 자동 모델보다 항상 우선한다.
    Addverb YOLO는 고정 taxonomy로 학습됐으므로 Grounding DINO보다 우선한다.
    서로 다른 클래스가 같은 물체를 가리키면 낮은 우선순위 후보를 결과에서 빼되,
    사람이 다시 확인할 수 있도록 metadata의 conflicts에 모두 기록한다.
    """

    priority = {
        "original_loco": 3,
        "original_aihub_person": 3,
        "addverb_yolo": 2,
        "aihub_seed_yolo": 2,
        "yoloe_visual_person": 2,
        "grounding_dino": 1,
    }
    ordered = sorted(candidates, key=lambda box: (priority.get(box.source, 0), box.score), reverse=True)
    kept: list[CandidateBox] = []
    conflicts: list[dict[str, Any]] = []
    for candidate in ordered:
        rejected = False
        for accepted in kept:
            overlap = iou(candidate, accepted)
            if candidate.class_id == accepted.class_id and overlap >= same_class_iou:
                rejected = True
                break
            if candidate.class_id != accepted.class_id and overlap >= conflict_iou:
                conflicts.append({
                    "iou": round(overlap, 6),
                    "kept": asdict(accepted),
                    "rejected": asdict(candidate),
                })
                rejected = True
                break
        if not rejected:
            kept.append(candidate)
    return kept, conflicts


def relative_output_path(output_root: Path, folder: str, record: SourceImage, suffix: str) -> Path:
    group = Path(record.group)
    return output_root / folder / record.dataset / group / f"{record.image_key}{suffix}"


def write_yolo_candidate(path: Path, boxes: Iterable[CandidateBox], width: int, height: int) -> None:
    """검수 도구에서 불러올 수 있도록 후보 박스를 YOLO normalized 형식으로 쓴다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = []
    for box in boxes:
        cx = ((box.x1 + box.x2) / 2) / width
        cy = ((box.y1 + box.y2) / 2) / height
        bw = (box.x2 - box.x1) / width
        bh = (box.y2 - box.y1) / height
        lines.append(f"{box.class_id} {cx:.8f} {cy:.8f} {bw:.8f} {bh:.8f}")
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def write_metadata(
    path: Path,
    record: SourceImage,
    raw_candidates: list[CandidateBox],
    merged: list[CandidateBox],
    conflicts: list[dict[str, Any]],
    candidate_path: Path,
) -> None:
    """모델 출처와 검수 상태를 보존해 pseudo-label 오사용을 방지한다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "dataset": record.dataset,
        "group": record.group,
        "image_key": record.image_key,
        "image_path": str(record.image_path),
        "width": record.width,
        "height": record.height,
        "candidate_label_path": str(candidate_path),
        "review_status": "needs_review",
        "is_ground_truth": False,
        "raw_candidates": [asdict(box) for box in raw_candidates],
        "merged_candidates": [asdict(box) for box in merged],
        "conflicts": conflicts,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def render_visualization(path: Path, record: SourceImage, boxes: list[CandidateBox]) -> None:
    """검수자가 모델 출처까지 볼 수 있는 bbox 샘플 이미지를 생성한다."""

    colors = {
        "original_loco": "#00c853",
        "original_aihub_person": "#00c853",
        "addverb_yolo": "#ff8f00",
        "aihub_seed_yolo": "#ff8f00",
        "grounding_dino": "#00a8ff",
    }
    with Image.open(record.image_path) as source:
        image = source.convert("RGB")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default()
    width = max(2, round(min(image.size) / 300))
    for box in boxes:
        color = colors.get(box.source, "white")
        draw.rectangle((box.x1, box.y1, box.x2, box.y2), outline=color, width=width)
        label = f"{box.class_name} {box.score:.2f} {box.source}"
        draw.text((box.x1 + 2, max(0, box.y1 - 12)), label, fill=color, font=font)
    path.parent.mkdir(parents=True, exist_ok=True)
    image.thumbnail((1600, 1000))
    image.save(path, quality=90)


def rebuild_manifest(output_root: Path) -> Path:
    """중단 후 재실행해도 metadata 전체를 기준으로 manifest를 일관되게 재생성한다."""

    rows: list[dict[str, Any]] = []
    for path in sorted((output_root / "metadata").rglob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        sources: dict[str, int] = {}
        classes: dict[str, int] = {}
        for box in payload["merged_candidates"]:
            sources[box["source"]] = sources.get(box["source"], 0) + 1
            classes[box["class_name"]] = classes.get(box["class_name"], 0) + 1
        rows.append({
            "dataset": payload["dataset"],
            "group": payload["group"],
            "image_key": payload["image_key"],
            "image_path": payload["image_path"],
            "candidate_label_path": payload["candidate_label_path"],
            "review_status": payload["review_status"],
            "is_ground_truth": payload["is_ground_truth"],
            "candidate_count": len(payload["merged_candidates"]),
            "conflict_count": len(payload["conflicts"]),
            "source_counts": json.dumps(sources, ensure_ascii=False, sort_keys=True),
            "class_counts": json.dumps(classes, ensure_ascii=False, sort_keys=True),
        })
    manifest = output_root / "review_manifest.csv"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0]) if rows else ["dataset", "group", "image_key", "image_path", "review_status"]
    with manifest.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return manifest


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    config_path = args.config if args.config.is_absolute() else root / args.config
    output_root = args.output if args.output.is_absolute() else root / args.output
    config = load_config(config_path)
    classes = {int(key): str(value) for key, value in config["classes"].items()}
    class_ids = {name: class_id for class_id, name in classes.items()}

    records: list[SourceImage] = []
    if "loco" in args.datasets:
        records.extend(select_records(load_loco(root, class_ids), args.stride, args.offset, args.limit))
    if "aihub" in args.datasets:
        records.extend(select_records(load_aihub(root, class_ids), args.stride, args.offset, args.limit))
    if not records:
        print("처리할 이미지가 없습니다.", file=sys.stderr)
        return 2

    yolo_config = config["addverb_yolo"]
    yolo_path = root / yolo_config["weight"]
    yolo_model = YOLO(yolo_path)
    validate_yolo_taxonomy(yolo_model, classes)
    thresholds = {str(name): float(value) for name, value in yolo_config["thresholds"].items()}
    allowed_classes = {
        str(dataset): {str(name) for name in names}
        for dataset, names in config["candidate_classes"].items()
    }
    maximum_area_ratio = {
        str(name): float(value) for name, value in config["maximum_area_ratio"].items()
    }

    grounding_config = config["grounding_dino"]
    prompts: list[str] = []
    prompt_to_class: dict[str, tuple[int, str]] = {}
    for class_name, class_prompts in grounding_config["prompts"].items():
        for prompt in class_prompts:
            prompts.append(prompt)
            prompt_to_class[prompt] = (class_ids[class_name], class_name)
    detector = build_grounding_detector(config, args.device, root)

    review = config["review_policy"]
    visualization_counts: dict[str, int] = {dataset: 0 for dataset in args.datasets}
    chunk_size = 16
    total = len(records)
    processed = 0
    skipped = 0
    for start in range(0, total, chunk_size):
        chunk = records[start:start + chunk_size]
        pending: list[SourceImage] = []
        for record in chunk:
            metadata_path = relative_output_path(output_root, "metadata", record, ".json")
            if metadata_path.is_file() and not args.force:
                skipped += 1
            else:
                pending.append(record)
        predictions = yolo_predictions(
            yolo_model, pending, thresholds, allowed_classes, maximum_area_ratio, args.device
        )
        grounding_results = grounding_predictions_batch(
            detector, pending, prompts, prompt_to_class,
            {str(name): float(value) for name, value in grounding_config["thresholds"].items()},
            allowed_classes, maximum_area_ratio, args.grounding_batch
        )
        for record, yolo_boxes, dino_boxes in zip(pending, predictions, grounding_results):
            raw = list(record.existing_boxes) + yolo_boxes + dino_boxes
            merged, conflicts = merge_candidates(
                raw, float(review["same_class_nms_iou"]), float(review["cross_class_conflict_iou"])
            )
            label_path = relative_output_path(output_root, "candidate_labels", record, ".txt")
            metadata_path = relative_output_path(output_root, "metadata", record, ".json")
            write_yolo_candidate(label_path, merged, record.width, record.height)
            write_metadata(metadata_path, record, raw, merged, conflicts, label_path)
            if visualization_counts[record.dataset] < args.visualize and merged:
                visual_path = root / "reports" / "figures" / "relabel_candidates" / record.dataset / f"{record.image_key}.jpg"
                render_visualization(visual_path, record, merged)
                visualization_counts[record.dataset] += 1
            processed += 1
        print(f"진행: {min(start + chunk_size, total):,}/{total:,} (신규 {processed:,}, 건너뜀 {skipped:,})", flush=True)

    manifest = rebuild_manifest(output_root)
    print(f"완료: {manifest}")
    print("주의: candidate_labels는 사람 검수 전이며 Ground Truth가 아닙니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
