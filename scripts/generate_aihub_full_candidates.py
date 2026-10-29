"""AI-Hub 미검수 전체 이미지에 최종 6-class 자동 라벨 후보를 생성한다.

입력은 :mod:`prepare_aihub_full_relabel_pool`이 만든 31,970장 manifest다.
AI-Hub 원본 annotation 중 최종 taxonomy와 의미가 정확히 같은 ``person``은
그대로 보존하고, AMR·cart·forklift·pallet·palletjack 및 누락 person은 최종
6-class Seed v2로 보완한다. 추가로 450장 교차 평가에서 효과를 확인한
cart·forklift·person에 한해서 YOLOE-26S visual prompt 후보를 합친다. AI-Hub의
포괄적인 fixed/moving object는 세부 클래스로 추측 변환하지 않는다.

모델 예측은 사람이 검수하기 전까지 Ground Truth가 아니다. 그래서 일반 학습용
``labels``가 아니라 ``candidate_labels``에 쓰고 모든 행을 ``needs_review``로
표시한다. 원본 이미지와 원본 라벨, 기존 450장 검수본은 읽기만 한다.
"""

from __future__ import annotations

import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

import cv2
import yaml
from PIL import Image, ImageDraw, ImageFont
from ultralytics import YOLO, YOLOE


@dataclass
class CandidateBox:
    """원본 라벨과 모델 예측을 같은 픽셀 좌표계로 보관한다."""

    class_id: int
    class_name: str
    x1: float
    y1: float
    x2: float
    y2: float
    score: float
    source: str


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="AI-Hub 전체 6-class 후보 생성")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=Path(
            "data/processed/final_six_class/aihub_full_relabel_pool/relabel_manifest.csv"
        ),
    )
    parser.add_argument(
        "--config", type=Path, default=Path("configs/taxonomy_addverb_v2_no_ladder.yaml")
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/final_six_class/aihub_full_candidates_v2_hybrid"),
    )
    parser.add_argument("--device", default="0")
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--chunk-size", type=int, default=128)
    parser.add_argument(
        "--decode-workers",
        type=int,
        default=8,
        help="4K JPEG 병렬 읽기·축소 worker 수",
    )
    parser.add_argument("--limit", type=int, default=0, help="0이면 31,970장 전체")
    parser.add_argument("--visualize", type=int, default=30)
    parser.add_argument(
        "--disable-yoloe",
        action="store_true",
        help="문제 비교용으로 YOLOE 보완 후보를 끈다. 기본값은 Seed+YOLOE 함께 사용",
    )
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def load_inference_image(path: Path, image_size: int) -> tuple[object, int, int]:
    """4K JPEG를 읽고 종횡비를 유지한 추론 크기로 미리 축소한다.

    AI-Hub 이미지는 대부분 3840×2160이다. 이를 YOLO에 파일 경로로 한 장씩
    전달하면 JPEG 해제와 축소 사이에 GPU가 오래 기다린다. 여러 CPU worker가
    병렬로 읽어 640×360 수준으로 줄인 배열을 넘기면 GPU 대기와 메모리 사용을
    함께 줄일 수 있다. 최종 박스는 아래 main에서 원본 크기로 다시 환산한다.
    """

    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"이미지를 읽지 못했습니다: {path}")
    original_height, original_width = image.shape[:2]
    scale = image_size / max(original_width, original_height)
    resized_width = max(1, round(original_width * scale))
    resized_height = max(1, round(original_height * scale))
    resized = cv2.resize(image, (resized_width, resized_height), interpolation=cv2.INTER_AREA)
    return resized, original_width, original_height


def clip_box(box: CandidateBox, width: int, height: int) -> CandidateBox | None:
    """이미지 밖 좌표를 자르고, 폭이나 높이가 사실상 없는 박스를 버린다."""

    box.x1 = max(0.0, min(float(width), box.x1))
    box.y1 = max(0.0, min(float(height), box.y1))
    box.x2 = max(0.0, min(float(width), box.x2))
    box.y2 = max(0.0, min(float(height), box.y2))
    return box if box.x2 - box.x1 >= 2 and box.y2 - box.y1 >= 2 else None


def iou(left: CandidateBox, right: CandidateBox) -> float:
    """두 박스가 같은 물체 후보인지 판단할 IoU를 계산한다."""

    x1, y1 = max(left.x1, right.x1), max(left.y1, right.y1)
    x2, y2 = min(left.x2, right.x2), min(left.y2, right.y2)
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    left_area = (left.x2 - left.x1) * (left.y2 - left.y1)
    right_area = (right.x2 - right.x1) * (right.y2 - right.y1)
    union = left_area + right_area - intersection
    return intersection / union if union > 0 else 0.0


def merge_candidates(
    boxes: list[CandidateBox], same_class_iou: float, conflict_iou: float
) -> tuple[list[CandidateBox], int]:
    """원본 person을 우선해 중복 박스와 심한 클래스 충돌을 제거한다.

    원본 person은 사람이 만든 AI-Hub 라벨이므로 모델 person보다 우선한다.
    같은 클래스끼리 겹치면 우선순위와 confidence가 높은 하나만 남긴다. 서로
    다른 클래스가 거의 같은 영역을 차지하면 낮은 우선순위 후보를 버리고 충돌
    수를 기록해 이후 검수 난이도를 파악한다.
    """

    # 사람이 만든 원본 person, 현 데이터에 미세조정된 Seed, 범용 YOLOE 순으로
    # 신뢰 우선순위를 둔다. YOLOE가 Seed와 같은 객체를 중복 제안하면 Seed 박스를
    # 남기고, Seed가 놓친 객체에만 YOLOE 후보가 실질적으로 추가된다.
    priority = {
        "original_aihub_person": 3,
        "final_six_seed_v2": 2,
        "yoloe26s_visual_prompt": 1,
    }
    ordered = sorted(boxes, key=lambda b: (priority[b.source], b.score), reverse=True)
    kept: list[CandidateBox] = []
    conflict_count = 0
    for candidate in ordered:
        rejected = False
        for accepted in kept:
            overlap = iou(candidate, accepted)
            if candidate.class_id == accepted.class_id and overlap >= same_class_iou:
                rejected = True
                break
            if candidate.class_id != accepted.class_id and overlap >= conflict_iou:
                conflict_count += 1
                rejected = True
                break
        if not rejected:
            kept.append(candidate)
    return kept, conflict_count


def load_original_person(
    label_path: Path, width: int, height: int, person_id: int
) -> list[CandidateBox]:
    """AI-Hub class 3인 person만 최종 class ID로 옮긴다."""

    boxes: list[CandidateBox] = []
    for line in label_path.read_text(encoding="utf-8").splitlines():
        values = line.split()
        if len(values) != 5 or int(float(values[0])) != 3:
            continue
        _, cx, cy, bw, bh = map(float, values)
        candidate = CandidateBox(
            person_id,
            "person",
            (cx - bw / 2) * width,
            (cy - bh / 2) * height,
            (cx + bw / 2) * width,
            (cy + bh / 2) * height,
            1.0,
            "original_aihub_person",
        )
        clipped = clip_box(candidate, width, height)
        if clipped:
            boxes.append(clipped)
    return boxes


def write_yolo(path: Path, boxes: Iterable[CandidateBox], width: int, height: int) -> None:
    """CVAT가 읽을 수 있는 정규화 YOLO bbox 형식으로 후보를 쓴다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for box in boxes:
        cx = ((box.x1 + box.x2) / 2) / width
        cy = ((box.y1 + box.y2) / 2) / height
        bw = (box.x2 - box.x1) / width
        bh = (box.y2 - box.y1) / height
        lines.append(f"{box.class_id} {cx:.8f} {cy:.8f} {bw:.8f} {bh:.8f}")
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


def render(path: Path, image_path: Path, boxes: list[CandidateBox]) -> None:
    """후보 품질을 빠르게 눈으로 볼 수 있는 소수 샘플만 만든다."""

    with Image.open(image_path) as source:
        image = source.convert("RGB")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default()
    line_width = max(2, round(min(image.size) / 300))
    for box in boxes:
        color = {
            "original_aihub_person": "#00c853",
            "final_six_seed_v2": "#ff8f00",
            "yoloe26s_visual_prompt": "#2979ff",
        }[box.source]
        draw.rectangle((box.x1, box.y1, box.x2, box.y2), outline=color, width=line_width)
        draw.text(
            (box.x1 + 2, max(0, box.y1 - 12)),
            f"{box.class_name} {box.score:.2f}",
            fill=color,
            font=font,
        )
    image.thumbnail((1600, 1000))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, quality=90)


def write_csv(path: Path, rows: list[dict[str, object]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    config = yaml.safe_load(resolve(root, args.config).read_text(encoding="utf-8"))
    if config.get("status") != "approved_final":
        raise ValueError("확정된 6-class taxonomy만 사용할 수 있습니다.")
    classes = {int(key): str(value) for key, value in config["classes"].items()}
    class_ids = {name: class_id for class_id, name in classes.items()}
    thresholds = {
        str(name): float(value)
        for name, value in config["addverb_yolo"]["thresholds"].items()
    }
    maximum_area = {
        str(name): float(value) for name, value in config["maximum_area_ratio"].items()
    }
    review = config["review_policy"]

    rows = read_csv(resolve(root, args.manifest))
    if args.limit > 0:
        rows = rows[: args.limit]
    output = resolve(root, args.output)
    if output.exists():
        raise FileExistsError(f"기존 후보를 덮어쓰지 않습니다: {output}")
    model = YOLO(resolve(root, Path(config["addverb_yolo"]["weight"])))
    actual_names = {int(key): str(value) for key, value in model.names.items()}
    if actual_names != classes:
        raise ValueError(f"모델 클래스 순서 불일치: model={actual_names}, config={classes}")

    # YOLOE는 최종 6-class 검수본과 Addverb 균형 표본으로 미리 만든 visual
    # embedding을 불러온다. 텍스트 zero-shot 전체 클래스를 섞지 않고, 실제
    # 450장 교차 평가에서 보완 가능성이 확인된 클래스만 허용한다.
    yoloe_config = config.get("yoloe_visual", {})
    use_yoloe = bool(yoloe_config.get("enabled", False)) and not args.disable_yoloe
    yoloe = None
    yoloe_thresholds: dict[str, float] = {}
    yoloe_allowed: set[str] = set()
    if use_yoloe:
        yoloe_weight = resolve(root, Path(yoloe_config["weight"]))
        yoloe_embedding = resolve(root, Path(yoloe_config["embedding"]))
        if not yoloe_weight.is_file() or not yoloe_embedding.is_file():
            raise FileNotFoundError(
                "YOLOE weight 또는 최종 6-class visual prompt가 없습니다. "
                "먼저 scripts/prepare_yoloe_final_six_prompt.py를 실행하세요: "
                f"{yoloe_weight}, {yoloe_embedding}"
            )
        yoloe_thresholds = {
            str(name): float(value)
            for name, value in yoloe_config["thresholds"].items()
        }
        yoloe_allowed = {str(name) for name in yoloe_config["candidate_classes"]}
        if set(yoloe_thresholds) != yoloe_allowed:
            raise ValueError("YOLOE candidate_classes와 thresholds 클래스가 다릅니다.")
        if not yoloe_allowed <= set(class_ids):
            raise ValueError(f"최종 taxonomy에 없는 YOLOE 클래스: {yoloe_allowed - set(class_ids)}")
        yoloe = YOLOE("yoloe-26s.yaml").load(str(yoloe_weight))
        yoloe.load_prompt_embeddings(yoloe_embedding)
        yoloe_names = {int(key): str(value) for key, value in yoloe.names.items()}
        if yoloe_names != classes:
            raise ValueError(
                f"YOLOE embedding 클래스 순서 불일치: {yoloe_names} != {classes}"
            )

    manifest_rows: list[dict[str, object]] = []
    detail_rows: list[dict[str, object]] = []
    visualized = 0
    minimum_conf = min(thresholds.values())
    # OpenCV 자체 thread와 Python worker가 동시에 중첩되지 않게 해 CPU 과부하를
    # 막는다. 파일별 병렬성은 ThreadPoolExecutor 한 곳에서만 관리한다.
    cv2.setNumThreads(1)
    for start in range(0, len(rows), args.chunk_size):
        chunk = rows[start : start + args.chunk_size]
        image_paths = [Path(row["image_path"]) for row in chunk]
        with ThreadPoolExecutor(max_workers=args.decode_workers) as executor:
            loaded = list(
                executor.map(
                    lambda path: load_inference_image(path, args.image_size), image_paths
                )
            )
        inference_images = [item[0] for item in loaded]
        # chunk 단위 추론으로 전체 경로와 결과 tensor가 한꺼번에 메모리에 쌓이는
        # 것을 막는다. 축소 배열 32장 GPU batch는 16GB 환경에서 여유가 있다.
        results = model.predict(
            source=inference_images,
            imgsz=args.image_size,
            batch=args.batch,
            conf=minimum_conf,
            iou=0.60,
            device=args.device,
            verbose=False,
        )
        # 동일한 축소 이미지를 YOLOE에도 전달해 JPEG를 두 번 해제하지 않는다.
        # YOLOE 결과는 검증된 세 클래스만 사용하며 Seed 결과와 합친 뒤 NMS한다.
        yoloe_results = None
        if yoloe is not None:
            yoloe_results = yoloe.predict(
                source=inference_images,
                imgsz=args.image_size,
                batch=args.batch,
                conf=min(yoloe_thresholds.values()),
                iou=0.60,
                device=args.device,
                verbose=False,
            )
        result_groups = zip(
            chunk,
            image_paths,
            loaded,
            results,
            yoloe_results if yoloe_results is not None else [None] * len(chunk),
        )
        for row, image_path, loaded_item, result, yoloe_result in result_groups:
            _, width, height = loaded_item
            inference_height, inference_width = result.orig_shape
            scale_x = width / inference_width
            scale_y = height / inference_height
            original = load_original_person(
                Path(row["original_label_path"]), width, height, class_ids["person"]
            )
            predicted: list[CandidateBox] = []
            if result.boxes is not None:
                for item in result.boxes:
                    class_id = int(item.cls.item())
                    class_name = classes[class_id]
                    score = float(item.conf.item())
                    if score < thresholds[class_name]:
                        continue
                    resized_x1, resized_y1, resized_x2, resized_y2 = map(
                        float, item.xyxy[0].tolist()
                    )
                    x1, x2 = resized_x1 * scale_x, resized_x2 * scale_x
                    y1, y2 = resized_y1 * scale_y, resized_y2 * scale_y
                    area_ratio = ((x2 - x1) * (y2 - y1)) / (width * height)
                    if area_ratio > maximum_area[class_name]:
                        continue
                    clipped = clip_box(
                        CandidateBox(
                            class_id,
                            class_name,
                            x1,
                            y1,
                            x2,
                            y2,
                            score,
                            "final_six_seed_v2",
                        ),
                        width,
                        height,
                    )
                    if clipped:
                        predicted.append(clipped)

            yoloe_predicted: list[CandidateBox] = []
            if yoloe_result is not None and yoloe_result.boxes is not None:
                yoloe_height, yoloe_width = yoloe_result.orig_shape
                yoloe_scale_x = width / yoloe_width
                yoloe_scale_y = height / yoloe_height
                for item in yoloe_result.boxes:
                    class_id = int(item.cls.item())
                    class_name = classes[class_id]
                    if class_name not in yoloe_allowed:
                        continue
                    score = float(item.conf.item())
                    if score < yoloe_thresholds[class_name]:
                        continue
                    resized_x1, resized_y1, resized_x2, resized_y2 = map(
                        float, item.xyxy[0].tolist()
                    )
                    x1, x2 = resized_x1 * yoloe_scale_x, resized_x2 * yoloe_scale_x
                    y1, y2 = resized_y1 * yoloe_scale_y, resized_y2 * yoloe_scale_y
                    area_ratio = ((x2 - x1) * (y2 - y1)) / (width * height)
                    if area_ratio > maximum_area[class_name]:
                        continue
                    clipped = clip_box(
                        CandidateBox(
                            class_id,
                            class_name,
                            x1,
                            y1,
                            x2,
                            y2,
                            score,
                            "yoloe26s_visual_prompt",
                        ),
                        width,
                        height,
                    )
                    if clipped:
                        yoloe_predicted.append(clipped)

            merged, conflicts = merge_candidates(
                original + predicted + yoloe_predicted,
                float(review["same_class_nms_iou"]),
                float(review["cross_class_conflict_iou"]),
            )
            label_path = (
                output
                / "candidate_labels"
                / row["source_split"]
                / row["sequence"]
                / f"{image_path.stem}.txt"
            )
            write_yolo(label_path, merged, width, height)
            class_counts = {name: 0 for name in classes.values()}
            for box in merged:
                class_counts[box.class_name] += 1
                detail_rows.append(
                    {
                        "image_key": row["image_key"],
                        "class_id": box.class_id,
                        "class_name": box.class_name,
                        "confidence": round(box.score, 6),
                        "source": box.source,
                        "x1": round(box.x1, 3),
                        "y1": round(box.y1, 3),
                        "x2": round(box.x2, 3),
                        "y2": round(box.y2, 3),
                    }
                )
            manifest_rows.append(
                {
                    **row,
                    "candidate_label_path": str(label_path),
                    "candidate_count": len(merged),
                    "model_candidate_count": sum(
                        box.source == "final_six_seed_v2" for box in merged
                    ),
                    "yoloe_candidate_count": sum(
                        box.source == "yoloe26s_visual_prompt" for box in merged
                    ),
                    "preserved_person_count": sum(
                        box.source == "original_aihub_person" for box in merged
                    ),
                    "conflict_count": conflicts,
                    **{f"candidate_{name}": class_counts[name] for name in classes.values()},
                }
            )
            if visualized < args.visualize and merged:
                render(
                    output / "visualizations" / f"{row['image_key']}.jpg",
                    image_path,
                    merged,
                )
                visualized += 1
        print(f"진행: {min(start + args.chunk_size, len(rows)):,}/{len(rows):,}", flush=True)

    manifest_fields = list(manifest_rows[0])
    write_csv(output / "review_manifest.csv", manifest_rows, manifest_fields)
    detail_fields = [
        "image_key", "class_id", "class_name", "confidence", "source",
        "x1", "y1", "x2", "y2",
    ]
    write_csv(output / "candidate_details.csv", detail_rows, detail_fields)

    class_totals = {
        name: sum(int(row[f"candidate_{name}"]) for row in manifest_rows)
        for name in classes.values()
    }
    summary = [
        {"item": "images", "count": len(manifest_rows)},
        {"item": "images_with_candidates", "count": sum(int(r["candidate_count"]) > 0 for r in manifest_rows)},
        {"item": "empty_candidate_images", "count": sum(int(r["candidate_count"]) == 0 for r in manifest_rows)},
        {"item": "all_candidate_boxes", "count": len(detail_rows)},
        {"item": "model_candidate_boxes", "count": sum(int(r["model_candidate_count"]) for r in manifest_rows)},
        {"item": "yoloe_candidate_boxes", "count": sum(int(r["yoloe_candidate_count"]) for r in manifest_rows)},
        {"item": "preserved_original_person_boxes", "count": sum(int(r["preserved_person_count"]) for r in manifest_rows)},
        *({"item": f"class_{name}", "count": count} for name, count in class_totals.items()),
    ]
    write_csv(output / "candidate_summary.csv", summary, ["item", "count"])
    (output / "classes.txt").write_text(
        "\n".join(classes[index] for index in sorted(classes)) + "\n", encoding="utf-8"
    )

    print(f"완료 이미지: {len(manifest_rows):,}장")
    print(f"후보 박스: {len(detail_rows):,}개")
    print(
        "YOLOE visual prompt: cart·forklift·person 보완 사용"
        if yoloe is not None else "YOLOE visual prompt: 비활성"
    )
    print(f"사람 검수 전 상태: {output / 'review_manifest.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
