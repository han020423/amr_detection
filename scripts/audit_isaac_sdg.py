"""변환된 Isaac Sim YOLO 데이터셋을 검사하고 bbox contact sheet를 만든다."""

from __future__ import annotations

import argparse
import hashlib
from collections import Counter, defaultdict
from pathlib import Path
from typing import TypeVar

import yaml
from PIL import Image, ImageDraw, ImageFont


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
COLORS = ("#ff595e", "#ffca3a", "#8ac926", "#1982c4", "#6a4c93")
T = TypeVar("T")


class AuditError(RuntimeError):
    """학습 전에 수정해야 하는 데이터셋 오류."""


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Isaac Sim YOLO 데이터 감사")
    parser.add_argument(
        "--dataset", type=Path, default=root / "data/processed/isaac_sdg_v1"
    )
    parser.add_argument(
        "--report", type=Path, default=root / "reports/isaac_sdg_v1_audit.md"
    )
    parser.add_argument(
        "--figures", type=Path, default=root / "reports/figures/isaac_sdg_v1"
    )
    parser.add_argument("--sample-count", type=int, default=40)
    return parser.parse_args()


def read_classes(dataset: Path) -> dict[int, str]:
    """변환 결과 data.yaml의 class ID를 검증한다."""

    config = yaml.safe_load((dataset / "data.yaml").read_text(encoding="utf-8"))
    classes = {int(key): str(value) for key, value in config["names"].items()}
    if sorted(classes) != list(range(len(classes))):
        raise AuditError("data.yaml class ID가 연속적이지 않습니다.")
    return classes


def label_path(dataset: Path, split: str, image: Path) -> Path:
    return dataset / "labels" / split / f"{image.stem}.txt"


def read_boxes(path: Path, classes: dict[int, str]) -> list[tuple[int, float, float, float, float]]:
    """YOLO 한 파일을 읽고 모든 값의 범위를 엄격히 검사한다."""

    boxes = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        parts = line.split()
        if len(parts) != 5:
            raise AuditError(f"YOLO 필드 수 오류: {path}:{line_number}")
        class_id = int(parts[0])
        values = tuple(map(float, parts[1:]))
        if class_id not in classes:
            raise AuditError(f"알 수 없는 class ID: {path}:{line_number}: {class_id}")
        x, y, width, height = values
        if not all(0.0 <= value <= 1.0 for value in values) or width <= 0 or height <= 0:
            raise AuditError(f"bbox 범위 오류: {path}:{line_number}: {values}")
        if x - width / 2 < -1e-6 or x + width / 2 > 1 + 1e-6:
            raise AuditError(f"bbox x 경계 오류: {path}:{line_number}")
        if y - height / 2 < -1e-6 or y + height / 2 > 1 + 1e-6:
            raise AuditError(f"bbox y 경계 오류: {path}:{line_number}")
        boxes.append((class_id, x, y, width, height))
    return boxes


def digest(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def is_blank_render(image: Image.Image, threshold: int = 1) -> bool:
    """모든 RGB 채널이 사실상 0인 렌더 실패 프레임을 찾는다."""

    extrema = image.convert("RGB").getextrema()
    return all(maximum <= threshold for _, maximum in extrema)


def is_implausible_top_crop(
    box: tuple[int, float, float, float, float], edge_tolerance: float = 0.002
) -> bool:
    """큰 객체가 화면 상단에서 잘려 천장/하늘처럼 보이는 배치 실패를 찾는다."""

    _, _, center_y, width, height = box
    top = center_y - height / 2.0
    return top <= edge_tolerance and (width >= 0.60 or height >= 0.75)


def make_contact_sheet(
    samples: list[tuple[Path, list[tuple[int, float, float, float, float]]]],
    classes: dict[int, str],
    output: Path,
) -> None:
    """표본 이미지에 bbox와 클래스명을 그린 contact sheet를 저장한다."""

    if not samples:
        return
    thumb_width = 480
    with Image.open(samples[0][0]) as first_source:
        thumb_height = round(thumb_width * first_source.height / first_source.width)
    # 8장처럼 4의 배수인 표본은 4열로 배치해 마지막 검은 빈 칸을 만들지 않는다.
    columns = 4 if len(samples) % 4 == 0 and len(samples) % 3 != 0 else 3
    rows = (len(samples) + columns - 1) // columns
    sheet = Image.new(
        "RGB", (columns * thumb_width, rows * thumb_height), "#202020"
    )
    try:
        font = ImageFont.truetype("arial.ttf", 16)
    except OSError:
        font = ImageFont.load_default()
    for index, (image_path, boxes) in enumerate(samples):
        with Image.open(image_path) as source:
            image = source.convert("RGB").resize(
                (thumb_width, thumb_height), Image.Resampling.LANCZOS
            )
        draw = ImageDraw.Draw(image)
        width, height = image.size
        for class_id, x, y, box_width, box_height in boxes:
            left = (x - box_width / 2) * width
            top = (y - box_height / 2) * height
            right = (x + box_width / 2) * width
            bottom = (y + box_height / 2) * height
            color = COLORS[class_id % len(COLORS)]
            draw.rectangle((left, top, right, bottom), outline=color, width=3)
            label = classes[class_id]
            text_box = draw.textbbox((left + 2, top + 2), label, font=font)
            draw.rectangle(text_box, fill="#101010")
            draw.text((left + 2, top + 2), label, fill=color, font=font)
        cell_x = index % columns * thumb_width
        cell_y = index // columns * thumb_height
        sheet.paste(image, (cell_x, cell_y))
    output.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output, quality=92)


def evenly_spaced_samples(items: list[T], limit: int) -> list[T]:
    """정렬된 전체 구간에서 중복 없이 균등한 시각 검수 표본을 고른다."""

    if limit <= 0 or not items:
        return []
    if len(items) <= limit:
        return items.copy()
    if limit == 1:
        return [items[len(items) // 2]]
    last = len(items) - 1
    return [items[round(index * last / (limit - 1))] for index in range(limit)]


def audit(dataset: Path, report: Path, figures: Path, sample_count: int) -> None:
    """두 split 전체를 읽고 오류, 통계, 중복, 시각 표본을 기록한다."""

    dataset = dataset.resolve()
    classes = read_classes(dataset)
    class_boxes: Counter[str] = Counter()
    class_images: Counter[str] = Counter()
    split_images: Counter[str] = Counter()
    split_boxes: Counter[str] = Counter()
    empty_images: Counter[str] = Counter()
    small_boxes: Counter[str] = Counter()
    samples_by_split: dict[str, list[tuple[Path, list[tuple[int, float, float, float, float]]]]] = defaultdict(list)
    hard_negative_samples: list[
        tuple[Path, list[tuple[int, float, float, float, float]]]
    ] = []
    hashes: dict[str, list[tuple[str, Path]]] = defaultdict(list)

    for split in ("train", "audit"):
        image_dir = dataset / "images" / split
        if not image_dir.is_dir():
            raise AuditError(f"split 이미지 폴더 누락: {image_dir}")
        images = sorted(
            path for path in image_dir.iterdir() if path.suffix.lower() in IMAGE_SUFFIXES
        )
        for image_path in images:
            target_label = label_path(dataset, split, image_path)
            if not target_label.is_file():
                raise AuditError(f"라벨 누락: {image_path}")
            with Image.open(image_path) as image:
                width, height = image.size
                image.verify()
            with Image.open(image_path) as image:
                if is_blank_render(image):
                    raise AuditError(f"검은 렌더 실패 프레임: {image_path}")
            boxes = read_boxes(target_label, classes)
            invalid_crop = next((box for box in boxes if is_implausible_top_crop(box)), None)
            if invalid_crop is not None:
                raise AuditError(
                    f"비현실적 상단 잘림 bbox: {image_path}, "
                    f"class={classes[invalid_crop[0]]}, box={invalid_crop[1:]}"
                )
            split_images[split] += 1
            split_boxes[split] += len(boxes)
            if not boxes:
                empty_images[split] += 1
                hard_negative_samples.append((image_path, boxes))
            present = set()
            for class_id, _, _, box_width, box_height in boxes:
                name = classes[class_id]
                class_boxes[name] += 1
                present.add(name)
                if box_width * width < 16 or box_height * height < 16:
                    small_boxes[name] += 1
            class_images.update(present)
            hashes[digest(image_path)].append((split, image_path))
            samples_by_split[split].append((image_path, boxes))

    cross_split_duplicates = [
        values for values in hashes.values() if len({split for split, _ in values}) > 1
    ]
    if cross_split_duplicates:
        first = cross_split_duplicates[0]
        raise AuditError(f"train/audit 정확 중복 발견: {first}")

    figures = figures.resolve()
    for split, samples in samples_by_split.items():
        make_contact_sheet(
            evenly_spaced_samples(samples, sample_count),
            classes,
            figures / f"{split}_contact_sheet.jpg",
        )
    make_contact_sheet(
        evenly_spaced_samples(hard_negative_samples, sample_count),
        classes,
        figures / "hard_negative_contact_sheet.jpg",
    )

    lines = [
        "# Isaac Sim 합성 데이터셋 감사",
        "",
        f"- 데이터셋: `{dataset}`",
        f"- train/audit 이미지: {split_images['train']:,}/{split_images['audit']:,}",
        f"- train/audit bbox: {split_boxes['train']:,}/{split_boxes['audit']:,}",
        f"- 빈 이미지: train {empty_images['train']:,}, audit {empty_images['audit']:,}",
        "- train/audit 정확 중복: 0건",
        "",
        "## 클래스 분포",
        "",
        "| 클래스 | bbox | 포함 이미지 | 16px 미만 bbox |",
        "| --- | ---: | ---: | ---: |",
    ]
    for class_id in sorted(classes):
        name = classes[class_id]
        lines.append(
            f"| {name} | {class_boxes[name]:,} | {class_images[name]:,} | {small_boxes[name]:,} |"
        )
    lines.extend(
        [
            "",
            "## 판정",
            "",
            "- 이미지·라벨 연결과 YOLO 좌표 범위 검사를 통과함",
            "- contact sheet에서 클래스 의미, 부품 단위 bbox, 바닥 침투를 사람이 확인해야 함",
            "- 합성 audit은 생성 품질 확인용이며 모델 성능 평가에는 사용하지 않음",
        ]
    )
    report = report.resolve()
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"감사 완료: {report}")


def main() -> int:
    args = parse_args()
    audit(args.dataset, args.report, args.figures, args.sample_count)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
