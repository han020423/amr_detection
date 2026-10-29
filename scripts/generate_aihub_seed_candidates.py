"""AI-Hub seed 적응 YOLO로 다음 active-learning batch 후보를 생성한다.

첫 50장 실험에서 Grounding DINO와 Addverb YOLO의 후보 품질이 낮았으므로 이번
batch에는 Grounding DINO를 사용하지 않는다. 사람이 확정한 50장으로 적응한
YOLO와 의미가 확실한 AI-Hub 원본 person annotation만 합친다.

결과는 다시 ``candidate_labels``와 ``needs_review`` metadata로 저장한다. manifest는
별도 데이터 준비 단계에서 학습에 사용할 시퀀스 안의 미검수 프레임만 선정한다.
후보는 사람이 CVAT에서 확정하기 전까지 학습 정답으로 사용하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Any

import yaml
from PIL import Image
from ultralytics import YOLO, YOLOE

from generate_relabel_candidates import (
    CandidateBox,
    SourceImage,
    clip_box,
    merge_candidates,
    rebuild_manifest,
    relative_output_path,
    render_visualization,
    validate_yolo_taxonomy,
    write_metadata,
    write_yolo_candidate,
    yolo_predictions,
)


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="AI-Hub seed 모델 다음 검수 batch 후보 생성")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--manifest", type=Path,
        default=Path("data/processed/aihub_seed_v1/next_batch_manifest.csv"),
    )
    parser.add_argument(
        "--weight", type=Path,
        default=Path("runs/e6_aihub_seed/yolo11s_aihub_seed_v1/weights/best.pt"),
    )
    parser.add_argument(
        "--config", type=Path, default=Path("configs/taxonomy_addverb_v1.yaml")
    )
    parser.add_argument(
        "--output", type=Path,
        default=Path("data/processed/aihub_seed_candidates_batch1"),
    )
    parser.add_argument(
        "--yoloe-visual-weight", type=Path,
        default=Path("weights/pretrained/yoloe-26s-seg.pt"),
        help="검수 train 특징으로 person 누락 후보를 보완할 YOLOE 공개 가중치",
    )
    parser.add_argument(
        "--yoloe-embedding", type=Path,
        default=Path(
            "data/processed/aihub_seed_v3/yoloe26s_visual_prompt_train_unique.npz"
        ),
        help="평가 split을 보지 않고 검수 train bbox에서만 만든 visual prompt 특징",
    )
    parser.add_argument(
        "--use-yoloe-person", action="store_true",
        help="고정 test에서 개선이 확인된 person 클래스 후보만 YOLOE로 추가",
    )
    parser.add_argument(
        "--yoloe-person-confidence", type=float, default=0.25,
        help="YOLOE visual prompt person 후보 confidence 하한",
    )
    parser.add_argument("--device", default="0")
    parser.add_argument("--visualize", type=int, default=20)
    parser.add_argument(
        "--minimum-confidence", type=float, default=0.15,
        help="seed 모델의 모든 클래스에 적용할 최소 confidence",
    )
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def original_person_boxes(
    image_path: Path, width: int, height: int, person_id: int
) -> list[CandidateBox]:
    """AI-Hub YOLO 변환본의 class 3 person만 의미가 같아 보존한다."""

    parts = list(image_path.parts)
    image_folder_index = max(index for index, part in enumerate(parts) if part == "images")
    parts[image_folder_index] = "labels"
    label_path = Path(*parts).with_suffix(".txt")
    boxes: list[CandidateBox] = []
    if not label_path.is_file():
        return boxes
    for line in label_path.read_text(encoding="utf-8").splitlines():
        values = line.split()
        if len(values) != 5 or int(values[0]) != 3:
            continue
        _, cx, cy, box_width, box_height = map(float, values)
        candidate = CandidateBox(
            person_id,
            "person",
            (cx - box_width / 2) * width,
            (cy - box_height / 2) * height,
            (cx + box_width / 2) * width,
            (cy + box_height / 2) * height,
            1.0,
            "original_aihub_person",
        )
        clipped = clip_box(candidate, width, height)
        if clipped:
            boxes.append(clipped)
    return boxes


def load_records(manifest: Path, person_id: int) -> list[SourceImage]:
    """manifest로 선정된 미검수 이미지만 읽어 seed 학습 이미지 혼입을 막는다."""

    with manifest.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    records: list[SourceImage] = []
    for row in rows:
        image_path = Path(row["image_path"])
        with Image.open(image_path) as image:
            width, height = image.size
        boxes = original_person_boxes(image_path, width, height, person_id)
        records.append(SourceImage(
            dataset="aihub",
            group=row["group"],
            image_key=row["image_key"],
            image_path=image_path,
            width=width,
            height=height,
            existing_boxes=boxes,
        ))
    if len({str(record.image_path) for record in records}) != len(records):
        raise ValueError("다음 batch manifest에 중복 이미지가 있습니다.")
    return records


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    manifest = resolve(root, args.manifest)
    weight = resolve(root, args.weight)
    config_path = resolve(root, args.config)
    output = resolve(root, args.output)
    if output.exists():
        raise FileExistsError(f"기존 후보를 덮어쓰지 않습니다: {output}")

    config: dict[str, Any] = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    classes = {int(key): str(value) for key, value in config["classes"].items()}
    class_ids = {name: class_id for class_id, name in classes.items()}
    records = load_records(manifest, class_ids["person"])
    model = YOLO(str(weight))
    validate_yolo_taxonomy(model, classes)

    # 이전 batch와 비교할 수 있도록 같은 class별 최소 confidence를 사용한다.
    # Grounding DINO는 초기 정밀도가 낮았으므로 넣지 않고 검수 seed YOLO만 쓴다.
    thresholds = {
        str(name): max(float(value), args.minimum_confidence)
        for name, value in config["addverb_yolo"]["thresholds"].items()
    }
    allowed = {"aihub": set(class_ids)}
    maximum_area_ratio = {
        str(name): float(value) for name, value in config["maximum_area_ratio"].items()
    }
    predictions = yolo_predictions(
        model, records, thresholds, allowed, maximum_area_ratio, args.device
    )

    # 누수 없는 고정 test에서 YOLOE visual prompt는 person만 개선했고 cart,
    # forklift, pallet에는 도움이 되지 않았다. 따라서 전체 예측을 섞지 않고
    # person 누락 후보만 보조 출처로 사용한다. 이 박스 역시 정답이 아니며 CVAT
    # 검수에서 삭제·수정될 수 있다.
    yoloe_predictions: list[list[CandidateBox]] = [[] for _ in records]
    if args.use_yoloe_person:
        yoloe_weight = resolve(root, args.yoloe_visual_weight)
        yoloe_embedding = resolve(root, args.yoloe_embedding)
        if not yoloe_weight.is_file() or not yoloe_embedding.is_file():
            raise FileNotFoundError(
                "YOLOE weight 또는 train-only embedding 누락: "
                f"{yoloe_weight}, {yoloe_embedding}"
            )
        yoloe = YOLOE("yoloe-26s.yaml").load(str(yoloe_weight))
        yoloe.load_prompt_embeddings(yoloe_embedding)
        yoloe_thresholds = {
            class_name: (
                args.yoloe_person_confidence if class_name == "person" else 1.01
            )
            for class_name in class_ids
        }
        yoloe_allowed = {"aihub": {"person"}}
        yoloe_predictions = yolo_predictions(
            yoloe, records, yoloe_thresholds, yoloe_allowed,
            maximum_area_ratio, args.device
        )
        for boxes in yoloe_predictions:
            for box in boxes:
                box.source = "yoloe_visual_person"

    review = config["review_policy"]
    visualized = 0
    for record, predicted, yoloe_person in zip(
        records, predictions, yoloe_predictions
    ):
        for box in predicted:
            box.source = "aihub_seed_yolo"
        raw = list(record.existing_boxes) + predicted + yoloe_person
        merged, conflicts = merge_candidates(
            raw,
            float(review["same_class_nms_iou"]),
            float(review["cross_class_conflict_iou"]),
        )
        label_path = relative_output_path(output, "candidate_labels", record, ".txt")
        metadata_path = relative_output_path(output, "metadata", record, ".json")
        write_yolo_candidate(label_path, merged, record.width, record.height)
        write_metadata(metadata_path, record, raw, merged, conflicts, label_path)
        if visualized < args.visualize and merged:
            visual_path = (
                root / "reports" / "figures" / output.name
                / f"{record.image_key}.jpg"
            )
            render_visualization(visual_path, record, merged)
            visualized += 1

    review_manifest = rebuild_manifest(output)
    print(f"이미지: {len(records)}")
    print(f"검수 목록: {review_manifest}")
    print("Grounding DINO: 미사용")
    print(
        "YOLOE visual prompt: person 후보만 사용"
        if args.use_yoloe_person else "YOLOE visual prompt: 미사용"
    )
    print("주의: 사람 검수 전 후보이며 학습 정답이 아닙니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
