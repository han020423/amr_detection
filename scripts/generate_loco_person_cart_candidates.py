"""LOCO 전체 이미지에 person·cart 검수 후보를 생성한다.

LOCO 원본은 ``forklift``와 ``pallet_truck`` 라벨을 제공하지만 사람과 Addverb식
``cart`` 라벨은 제공하지 않는다. 이 스크립트는 기존 원본 라벨 중 의미가 확실한
두 클래스만 보존하고 다음 세 모델의 ``person``·``cart`` 예측을 합친다.

* 현재 5-class YOLO11s: 물류 데이터에 미세조정된 주 모델
* YOLOE-26S visual prompt: 주 모델이 놓친 후보를 보완하는 모델
* Grounding DINO tiny: 두 모델이 모두 놓칠 수 있는 객체를 텍스트로 넓게 검색

자동 예측은 정답이 아니므로 결과는 ``candidate_labels``와 ``needs_review``
manifest에만 저장한다. LOCO의 ``stillage``와 ``small_load_carrier``는 cart로 자동
변환하지 않으며, 원본 이미지·annotation과 기존 processed 결과는 수정하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Iterable

# 로컬에 내려받은 Grounding DINO snapshot만 사용해 실행 중 네트워크 조회를 막는다.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

import cv2
from PIL import Image, ImageDraw, ImageFont
from transformers import pipeline
from ultralytics import YOLO, YOLOE


FINAL_CLASSES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}
MODEL_CLASSES = {"cart", "person"}
SOURCE_ID_TO_FINAL = {2: 2, 4: 3}  # LOCO 풀의 forklift(2), palletjack(4)
PROMPTS = {
    "warehouse cart": "cart",
    "rolling storage cart": "cart",
    "roll cage trolley": "cart",
    "person": "person",
    "warehouse worker": "person",
}


@dataclass
class CandidateBox:
    """서로 다른 모델의 박스를 원본 이미지 픽셀 좌표로 통일한 구조다."""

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
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="LOCO person·cart 혼합 검수 후보 생성")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--pool",
        type=Path,
        default=Path("data/processed/final_six_class/loco_full_relabel_pool"),
    )
    parser.add_argument(
        "--current-weight",
        type=Path,
        default=Path(
            "runs/final_five_no_pallet/"
            "yolo11s_final_five_addverb_aihub400_v1/weights/best.pt"
        ),
    )
    parser.add_argument(
        "--yoloe-weight", type=Path, default=Path("weights/pretrained/yoloe-26s-seg.pt")
    )
    parser.add_argument(
        "--yoloe-embedding",
        type=Path,
        default=Path("data/processed/yoloe_final_six_prompt/yoloe26s_final_six_visual_prompt.npz"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/final_five_class/loco_person_cart_candidates_v1"),
    )
    parser.add_argument(
        "--report", type=Path, default=Path("reports/loco_person_cart_candidates_v1.md")
    )
    parser.add_argument("--device", default="0")
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--chunk-size", type=int, default=64)
    parser.add_argument("--decode-workers", type=int, default=8)
    parser.add_argument("--dino-batch", type=int, default=2)
    parser.add_argument("--limit", type=int, default=0, help="0이면 5,593장 전체")
    parser.add_argument("--visualize", type=int, default=40)
    parser.add_argument("--force", action="store_true")
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path: Path, rows: list[dict[str, object]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def load_image(path: Path, image_size: int) -> tuple[object, int, int]:
    """JPEG를 읽고 모델 공통 입력 크기로 축소하며 원본 크기도 반환한다."""

    image = cv2.imread(str(path), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"이미지를 읽지 못했습니다: {path}")
    height, width = image.shape[:2]
    scale = image_size / max(width, height)
    resized = cv2.resize(
        image,
        (max(1, round(width * scale)), max(1, round(height * scale))),
        interpolation=cv2.INTER_AREA,
    )
    return resized, width, height


def clip_box(box: CandidateBox, width: int, height: int) -> CandidateBox | None:
    box.x1 = max(0.0, min(float(width), box.x1))
    box.y1 = max(0.0, min(float(height), box.y1))
    box.x2 = max(0.0, min(float(width), box.x2))
    box.y2 = max(0.0, min(float(height), box.y2))
    return box if box.x2 - box.x1 >= 2 and box.y2 - box.y1 >= 2 else None


def iou(left: CandidateBox, right: CandidateBox) -> float:
    x1, y1 = max(left.x1, right.x1), max(left.y1, right.y1)
    x2, y2 = min(left.x2, right.x2), min(left.y2, right.y2)
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    left_area = (left.x2 - left.x1) * (left.y2 - left.y1)
    right_area = (right.x2 - right.x1) * (right.y2 - right.y1)
    union = left_area + right_area - intersection
    return intersection / union if union > 0 else 0.0


def merge_same_class(boxes: list[CandidateBox], threshold: float = 0.60) -> list[CandidateBox]:
    """출처 우선순위에 따라 같은 클래스의 중복만 제거한다.

    지게차 운전자처럼 person과 forklift가 실제로 겹칠 수 있으므로 서로 다른
    클래스의 박스는 제거하지 않는다. 검수 후보 생성에서 이를 충돌로 간주하면
    필요한 person 라벨이 사라질 수 있다.
    """

    priority = {"original_loco": 4, "current_yolo": 3, "yoloe_visual": 2, "grounding_dino": 1}
    ordered = sorted(boxes, key=lambda box: (priority[box.source], box.score), reverse=True)
    kept: list[CandidateBox] = []
    for candidate in ordered:
        if any(
            candidate.class_id == accepted.class_id and iou(candidate, accepted) >= threshold
            for accepted in kept
        ):
            continue
        kept.append(candidate)
    return kept


def read_original_candidates(path: Path, width: int, height: int) -> list[CandidateBox]:
    """기존 6-class LOCO 후보에서 forklift·palletjack만 5-class ID로 옮긴다.

    기존 class 3인 pallet은 사용자가 제외하기로 했으므로 복사하지 않는다.
    class 0·1·5는 원본 LOCO가 제공하지 않으며, 혹시 파일에 들어 있다면 오류로
    숨기지 않고 단순히 무시해 새 모델 후보와 섞이지 않게 한다.
    """

    boxes: list[CandidateBox] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        values = line.split()
        if len(values) != 5:
            raise ValueError(f"YOLO label 형식 오류: {path}: {line}")
        source_id = int(float(values[0]))
        final_id = SOURCE_ID_TO_FINAL.get(source_id)
        if final_id is None:
            continue
        _, cx, cy, bw, bh = map(float, values)
        candidate = CandidateBox(
            final_id,
            FINAL_CLASSES[final_id],
            (cx - bw / 2) * width,
            (cy - bh / 2) * height,
            (cx + bw / 2) * width,
            (cy + bh / 2) * height,
            1.0,
            "original_loco",
        )
        clipped = clip_box(candidate, width, height)
        if clipped:
            boxes.append(clipped)
    return boxes


def build_dino(root: Path, device: str) -> Any:
    """프로젝트 내부 Grounding DINO tiny snapshot을 오프라인으로 연다."""

    snapshot_root = (
        root / "weights" / "huggingface" /
        "models--IDEA-Research--grounding-dino-tiny" / "snapshots"
    )
    snapshots = sorted(path for path in snapshot_root.glob("*") if (path / "model.safetensors").is_file())
    if not snapshots:
        raise FileNotFoundError(f"Grounding DINO snapshot이 없습니다: {snapshot_root}")
    device_index = int(device) if device not in {"cpu", "-1"} else -1
    return pipeline(
        task="zero-shot-object-detection",
        model=str(snapshots[-1]),
        device=device_index,
    )


def dino_predict(
    detector: Any,
    paths: list[Path],
    sizes: list[tuple[int, int]],
    batch_size: int,
) -> list[list[CandidateBox]]:
    """같은 해상도끼리 DINO batch를 구성하고 cart·person 후보만 반환한다."""

    groups: dict[tuple[int, int], list[int]] = {}
    for index, size in enumerate(sizes):
        groups.setdefault(size, []).append(index)
    raw_by_index: list[list[dict[str, Any]] | None] = [None] * len(paths)
    prompts = list(PROMPTS)
    for indices in groups.values():
        images: list[Image.Image] = []
        for index in indices:
            with Image.open(paths[index]) as image:
                images.append(image.convert("RGB"))
        predictions = detector(
            images,
            candidate_labels=prompts,
            threshold=0.25,
            batch_size=batch_size,
        )
        for index, rows in zip(indices, predictions):
            raw_by_index[index] = rows

    thresholds = {"cart": 0.35, "person": 0.30}
    output: list[list[CandidateBox]] = []
    for (width, height), predictions in zip(sizes, raw_by_index):
        boxes: list[CandidateBox] = []
        for prediction in predictions or []:
            prompt = str(prediction["label"])
            class_name = PROMPTS.get(prompt)
            if class_name is None or float(prediction["score"]) < thresholds[class_name]:
                continue
            raw = prediction["box"]
            candidate = CandidateBox(
                1 if class_name == "cart" else 4,
                class_name,
                float(raw["xmin"]),
                float(raw["ymin"]),
                float(raw["xmax"]),
                float(raw["ymax"]),
                float(prediction["score"]),
                "grounding_dino",
                prompt,
            )
            area_ratio = ((candidate.x2 - candidate.x1) * (candidate.y2 - candidate.y1)) / (width * height)
            if area_ratio <= (0.50 if class_name == "cart" else 0.60):
                clipped = clip_box(candidate, width, height)
                if clipped:
                    boxes.append(clipped)
        output.append(boxes)
    return output


def model_boxes(
    result: Any,
    model_names: dict[int, str],
    width: int,
    height: int,
    source: str,
    thresholds: dict[str, float],
) -> list[CandidateBox]:
    """축소 입력에서 나온 YOLO 계열 박스를 원본 좌표로 복원한다."""

    boxes: list[CandidateBox] = []
    if result.boxes is None:
        return boxes
    input_height, input_width = result.orig_shape
    scale_x, scale_y = width / input_width, height / input_height
    for item in result.boxes:
        source_id = int(item.cls.item())
        class_name = str(model_names[source_id])
        if class_name not in MODEL_CLASSES:
            continue
        score = float(item.conf.item())
        if score < thresholds[class_name]:
            continue
        x1, y1, x2, y2 = map(float, item.xyxy[0].tolist())
        candidate = CandidateBox(
            1 if class_name == "cart" else 4,
            class_name,
            x1 * scale_x,
            y1 * scale_y,
            x2 * scale_x,
            y2 * scale_y,
            score,
            source,
        )
        area_ratio = ((candidate.x2 - candidate.x1) * (candidate.y2 - candidate.y1)) / (width * height)
        if area_ratio <= (0.50 if class_name == "cart" else 0.60):
            clipped = clip_box(candidate, width, height)
            if clipped:
                boxes.append(clipped)
    return boxes


def write_yolo(path: Path, boxes: Iterable[CandidateBox], width: int, height: int) -> None:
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
    with Image.open(image_path) as source_image:
        image = source_image.convert("RGB")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default()
    colors = {
        "original_loco": "#00c853",
        "current_yolo": "#ff8f00",
        "yoloe_visual": "#2979ff",
        "grounding_dino": "#d500f9",
    }
    line_width = max(2, round(min(image.size) / 300))
    for box in boxes:
        color = colors[box.source]
        draw.rectangle((box.x1, box.y1, box.x2, box.y2), outline=color, width=line_width)
        draw.text(
            (box.x1 + 2, max(0, box.y1 - 12)),
            f"{box.class_name} {box.score:.2f} {box.source}",
            fill=color,
            font=font,
        )
    image.thumbnail((1600, 1000))
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, quality=90)


def rebuild_outputs(output: Path, report_path: Path) -> None:
    """개별 metadata를 다시 모아 중단·재개 후에도 일관된 통계를 만든다."""

    manifest: list[dict[str, object]] = []
    details: list[dict[str, object]] = []
    totals = Counter()
    sources = Counter()
    for metadata_path in sorted((output / "metadata").glob("*.json")):
        payload = json.loads(metadata_path.read_text(encoding="utf-8"))
        boxes = payload["merged_candidates"]
        review_boxes = [box for box in boxes if box["class_name"] in MODEL_CLASSES]
        class_counts = Counter(box["class_name"] for box in boxes)
        source_counts = Counter(box["source"] for box in boxes)
        totals.update(class_counts)
        sources.update(source_counts)
        manifest.append(
            {
                "sequence": payload["sequence"],
                "group": payload["group"],
                "source_image_path": payload["source_image_path"],
                "pool_image_path": payload["pool_image_path"],
                "candidate_label_path": payload["candidate_label_path"],
                "review_status": "needs_review",
                "candidate_count": len(boxes),
                "review_candidate_count": len(review_boxes),
                "candidate_cart": class_counts["cart"],
                "candidate_person": class_counts["person"],
                "preserved_forklift": class_counts["forklift"],
                "preserved_palletjack": class_counts["palletjack"],
                "source_counts": json.dumps(source_counts, ensure_ascii=False, sort_keys=True),
            }
        )
        for box in boxes:
            details.append({"sequence": payload["sequence"], **box})
    if not manifest:
        return
    write_csv(output / "review_manifest.csv", manifest, list(manifest[0]))
    write_csv(output / "candidate_details.csv", details, list(details[0]))
    summary = [
        {"item": "images", "count": len(manifest)},
        {
            "item": "images_with_person_or_cart",
            "count": sum(int(row["review_candidate_count"]) > 0 for row in manifest),
        },
        {
            "item": "images_without_person_or_cart_candidate",
            "count": sum(int(row["review_candidate_count"]) == 0 for row in manifest),
        },
        *({"item": f"class_{name}", "count": totals[name]} for name in FINAL_CLASSES.values()),
        *({"item": f"source_{name}", "count": count} for name, count in sorted(sources.items())),
    ]
    write_csv(output / "candidate_summary.csv", summary, ["item", "count"])
    (output / "classes.txt").write_text(
        "\n".join(FINAL_CLASSES[index] for index in sorted(FINAL_CLASSES)) + "\n",
        encoding="utf-8",
    )
    report = [
        "# LOCO person·cart 혼합 자동 라벨 후보",
        "",
        "> 사람 검수 전 `needs_review`, 원본 데이터 수정 없음",
        "",
        "## 처리 결과",
        "",
        f"- 처리 이미지: {len(manifest):,}장",
        f"- person/cart 후보가 있는 이미지: {sum(int(row['review_candidate_count']) > 0 for row in manifest):,}장",
        f"- person/cart 후보가 없는 이미지: {sum(int(row['review_candidate_count']) == 0 for row in manifest):,}장",
        f"- cart 후보: {totals['cart']:,}개",
        f"- person 후보: {totals['person']:,}개",
        f"- 보존한 원본 forklift: {totals['forklift']:,}개",
        f"- 보존한 원본 palletjack: {totals['palletjack']:,}개",
        "",
        "## 모델 사용 원칙",
        "",
        "- 현재 5-class YOLO11s, YOLOE-26S visual prompt, Grounding DINO의 합집합 사용",
        "- 같은 클래스의 중복 박스만 제거하고 person과 forklift의 실제 겹침은 보존",
        "- LOCO pallet은 최종 클래스에서 제외",
        "- stillage와 small_load_carrier는 cart로 자동 변환하지 않음",
        "- 모든 person·cart 후보는 CVAT에서 사람이 삭제·수정·추가해야 학습 가능",
    ]
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    pool = resolve(root, args.pool)
    output = resolve(root, args.output)
    report_path = resolve(root, args.report)
    rows = read_csv(pool / "manifest.csv")
    if len(rows) != 5_593:
        raise ValueError(f"LOCO 전체 풀 5,593장과 다릅니다: {len(rows):,}")
    if args.limit > 0:
        rows = rows[: args.limit]

    current = YOLO(resolve(root, args.current_weight))
    current_names = {int(index): str(name) for index, name in current.names.items()}
    if current_names != FINAL_CLASSES:
        raise ValueError(f"현재 모델 taxonomy 불일치: {current_names}")

    yoloe = YOLOE("yoloe-26s.yaml").load(str(resolve(root, args.yoloe_weight)))
    yoloe.load_prompt_embeddings(resolve(root, args.yoloe_embedding))
    yoloe_names = {int(index): str(name) for index, name in yoloe.names.items()}
    if not MODEL_CLASSES <= set(yoloe_names.values()):
        raise ValueError(f"YOLOE prompt에 cart/person이 없습니다: {yoloe_names}")
    dino = build_dino(root, args.device)

    output.mkdir(parents=True, exist_ok=True)
    visualized = len(list((output / "visualizations").glob("*.jpg")))
    cv2.setNumThreads(1)
    for start in range(0, len(rows), args.chunk_size):
        chunk = rows[start : start + args.chunk_size]
        pending = [
            row
            for row in chunk
            if args.force or not (output / "metadata" / f"{int(row['sequence']):06d}.json").is_file()
        ]
        if not pending:
            print(f"진행: {min(start + args.chunk_size, len(rows)):,}/{len(rows):,} (기존 재사용)", flush=True)
            continue
        paths = [Path(row["output_image_path"]) for row in pending]
        with ThreadPoolExecutor(max_workers=args.decode_workers) as executor:
            loaded = list(executor.map(lambda path: load_image(path, args.image_size), paths))
        inference_images = [item[0] for item in loaded]
        current_results = current.predict(
            source=inference_images,
            imgsz=args.image_size,
            batch=args.batch,
            conf=0.05,
            iou=0.60,
            device=args.device,
            verbose=False,
        )
        yoloe_results = yoloe.predict(
            source=inference_images,
            imgsz=args.image_size,
            batch=args.batch,
            conf=0.25,
            iou=0.60,
            device=args.device,
            verbose=False,
        )
        sizes = [(item[1], item[2]) for item in loaded]
        dino_results = dino_predict(dino, paths, sizes, args.dino_batch)

        for row, path, loaded_item, current_result, yoloe_result, dino_boxes in zip(
            pending, paths, loaded, current_results, yoloe_results, dino_results
        ):
            _, width, height = loaded_item
            original = read_original_candidates(Path(row["candidate_label_path"]), width, height)
            current_boxes = model_boxes(
                current_result,
                current_names,
                width,
                height,
                "current_yolo",
                {"cart": 0.05, "person": 0.15},
            )
            yoloe_boxes = model_boxes(
                yoloe_result,
                yoloe_names,
                width,
                height,
                "yoloe_visual",
                {"cart": 0.25, "person": 0.25},
            )
            raw = original + current_boxes + yoloe_boxes + dino_boxes
            merged = merge_same_class(raw)
            sequence = int(row["sequence"])
            label_path = output / "candidate_labels" / f"{sequence:06d}.txt"
            write_yolo(label_path, merged, width, height)
            source_path = Path(row["source_image_path"])
            try:
                group = str(source_path.parent.relative_to(root / "loco")).replace("\\", "/")
            except ValueError:
                group = str(source_path.parent).replace("\\", "/")
            metadata = {
                "sequence": sequence,
                "group": group,
                "source_image_path": str(source_path),
                "pool_image_path": str(path),
                "candidate_label_path": str(label_path),
                "review_status": "needs_review",
                "is_ground_truth": False,
                "width": width,
                "height": height,
                "raw_candidates": [asdict(box) for box in raw],
                "merged_candidates": [asdict(box) for box in merged],
            }
            metadata_path = output / "metadata" / f"{sequence:06d}.json"
            metadata_path.parent.mkdir(parents=True, exist_ok=True)
            metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
            if visualized < args.visualize and any(box.class_name in MODEL_CLASSES for box in merged):
                render(output / "visualizations" / f"{sequence:06d}.jpg", path, merged)
                visualized += 1
        rebuild_outputs(output, report_path)
        print(f"진행: {min(start + args.chunk_size, len(rows)):,}/{len(rows):,}", flush=True)

    rebuild_outputs(output, report_path)
    print(f"완료: {output / 'review_manifest.csv'}")
    print("주의: person·cart는 사람 검수 전 후보이며 학습 정답이 아닙니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
