"""SORDI ZIP에서 운반장비 클래스별 bbox 예시를 contact sheet로 내보낸다.

원본 ZIP을 전체 해제하지 않고 JSON annotation과 선택된 JPEG만 읽는다. 각 클래스는
DR-1과 DR-2에서 다섯 장씩 뽑으며, 각 데이터셋 안에서는 frame 범위를 다섯 구간으로
나눈 뒤 target bbox가 크고 화면 경계에서 잘리지 않은 이미지를 대표로 선택한다.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont


TARGET_CLASSES = (
    "dolly",
    "trolley",
    "tugger_cart",
    "jack",
    "electrical_jack",
    "forklift",
)

CLASS_COLORS = {
    "dolly": "#00E5FF",
    "trolley": "#FFB000",
    "tugger_cart": "#C77DFF",
    "jack": "#00E676",
    "electrical_jack": "#FF4D6D",
    "forklift": "#FFD600",
}


@dataclass(frozen=True)
class Candidate:
    class_name: str
    dataset: str
    stem: str
    image_member: str
    label_member: str
    boxes: tuple[dict[str, Any], ...]
    score: float


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="SORDI 클래스별 bbox 예시 추출")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--sordi-zip",
        type=Path,
        default=Path("data/raw/sordi/industrial-scene-01-dataset.zip"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("reports/figures/sordi_class_samples"),
    )
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    names = (
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/malgunbd.ttf" if bold else "C:/Windows/Fonts/malgun.ttf",
    )
    for name in names:
        if Path(name).is_file():
            return ImageFont.truetype(name, size=size)
    return ImageFont.load_default()


def candidate_score(boxes: list[dict[str, Any]]) -> float:
    """가장 잘 보이는 target bbox의 면적을 쓰되 경계 절단에는 감점을 준다."""

    best = 0.0
    for box in boxes:
        left = float(box["Left"])
        top = float(box["Top"])
        right = float(box["Right"])
        bottom = float(box["Bottom"])
        width = max(0.0, right - left)
        height = max(0.0, bottom - top)
        area = width * height
        touches_edge = left <= 1 or top <= 1 or right >= 1278 or bottom >= 718
        if touches_edge:
            area *= 0.2
        best = max(best, area)
    return best


def scan_archive(
    archive: zipfile.ZipFile,
) -> tuple[dict[str, list[Candidate]], Counter[str], Counter[str]]:
    members = set(archive.namelist())
    candidates: dict[str, list[Candidate]] = defaultdict(list)
    image_counts: Counter[str] = Counter()
    box_counts: Counter[str] = Counter()

    for label_member in sorted(
        member
        for member in members
        if "/labels/json/" in member and member.endswith(".json")
    ):
        dataset, _, _, filename = Path(label_member).parts
        stem = Path(filename).stem
        image_member = f"{dataset}/images/{stem}.jpg"
        if image_member not in members:
            raise FileNotFoundError(f"annotation 대응 이미지 누락: {label_member}")
        raw_boxes = json.loads(archive.read(label_member))
        by_class: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for box in raw_boxes:
            class_name = str(box.get("ObjectClassName", ""))
            if class_name in TARGET_CLASSES:
                by_class[class_name].append(box)
                box_counts[class_name] += 1
        for class_name, boxes in by_class.items():
            image_counts[class_name] += 1
            candidates[class_name].append(
                Candidate(
                    class_name=class_name,
                    dataset=dataset,
                    stem=stem,
                    image_member=image_member,
                    label_member=label_member,
                    boxes=tuple(boxes),
                    score=candidate_score(boxes),
                )
            )
    return candidates, image_counts, box_counts


def natural_stem_key(candidate: Candidate) -> tuple[int, str]:
    try:
        return int(candidate.stem), candidate.stem
    except ValueError:
        return math.inf, candidate.stem


def select_examples(values: list[Candidate], per_dataset: int = 5) -> list[Candidate]:
    """각 DR dataset의 frame 범위를 균등 분할해 대표 이미지 중복을 줄인다."""

    by_dataset: dict[str, list[Candidate]] = defaultdict(list)
    for candidate in values:
        by_dataset[candidate.dataset].append(candidate)

    selected: list[Candidate] = []
    for dataset in sorted(by_dataset):
        ordered = sorted(by_dataset[dataset], key=natural_stem_key)
        if not ordered:
            continue
        count = min(per_dataset, len(ordered))
        for index in range(count):
            start = index * len(ordered) // count
            end = (index + 1) * len(ordered) // count
            segment = ordered[start:end] or [ordered[start]]
            selected.append(max(segment, key=lambda item: item.score))
    return selected[: per_dataset * 2]


def annotate_image(
    image: Image.Image, candidate: Candidate, line_width: int = 6
) -> Image.Image:
    result = image.convert("RGB")
    draw = ImageDraw.Draw(result)
    font = load_font(24, bold=True)
    color = CLASS_COLORS[candidate.class_name]
    for box in candidate.boxes:
        xy = (
            int(box["Left"]),
            int(box["Top"]),
            int(box["Right"]),
            int(box["Bottom"]),
        )
        draw.rectangle(xy, outline=color, width=line_width)
        label = candidate.class_name
        text_box = draw.textbbox((xy[0], xy[1]), label, font=font, stroke_width=1)
        text_height = text_box[3] - text_box[1] + 10
        label_top = max(0, xy[1] - text_height)
        label_width = text_box[2] - text_box[0] + 12
        draw.rectangle(
            (xy[0], label_top, min(result.width, xy[0] + label_width), xy[1]),
            fill=color,
        )
        draw.text(
            (xy[0] + 6, label_top + 3),
            label,
            fill="#111827",
            font=font,
            stroke_width=1,
            stroke_fill="#111827",
        )
    return result


def render_sheet(
    class_name: str,
    items: list[tuple[Candidate, Image.Image]],
    image_count: int,
    box_count: int,
) -> Image.Image:
    title_font = load_font(34, bold=True)
    meta_font = load_font(21)
    tile_font = load_font(18, bold=True)
    columns = 5
    tile_width = 420
    image_height = 236
    caption_height = 42
    gap = 12
    margin = 24
    header_height = 94

    if not items:
        canvas = Image.new("RGB", (1300, 260), "#F8FAFC")
        draw = ImageDraw.Draw(canvas)
        draw.text((36, 32), class_name, fill="#111827", font=title_font)
        draw.text(
            (36, 100),
            "No labeled instances in 46,268 annotation files",
            fill="#B42318",
            font=load_font(30, bold=True),
        )
        draw.text(
            (36, 158),
            "The class exists in objectclasses.json, but image count = 0 and bbox count = 0.",
            fill="#475467",
            font=meta_font,
        )
        return canvas

    rows = math.ceil(len(items) / columns)
    width = margin * 2 + columns * tile_width + (columns - 1) * gap
    height = margin * 2 + header_height + rows * (image_height + caption_height) + (rows - 1) * gap
    canvas = Image.new("RGB", (width, height), "#F8FAFC")
    draw = ImageDraw.Draw(canvas)
    draw.text((margin, 18), class_name, fill="#111827", font=title_font)
    draw.text(
        (margin, 60),
        f"10 selected images | archive: {image_count:,} images, {box_count:,} boxes | target boxes only",
        fill="#475467",
        font=meta_font,
    )

    for index, (candidate, annotated) in enumerate(items):
        row, column = divmod(index, columns)
        x = margin + column * (tile_width + gap)
        y = margin + header_height + row * (image_height + caption_height + gap)
        thumb = annotated.copy()
        thumb.thumbnail((tile_width, image_height), Image.Resampling.LANCZOS)
        tile = Image.new("RGB", (tile_width, image_height), "#111827")
        tile.paste(thumb, ((tile_width - thumb.width) // 2, (image_height - thumb.height) // 2))
        canvas.paste(tile, (x, y))
        caption = f"{index + 1:02d}  {candidate.dataset}/{candidate.stem}.jpg  ({len(candidate.boxes)} box{'es' if len(candidate.boxes) != 1 else ''})"
        draw.rectangle((x, y + image_height, x + tile_width, y + image_height + caption_height), fill="#FFFFFF")
        draw.text((x + 10, y + image_height + 10), caption, fill="#344054", font=tile_font)
    return canvas


def write_manifest(path: Path, rows: list[dict[str, Any]]) -> None:
    fieldnames = [
        "class_name",
        "rank",
        "dataset",
        "stem",
        "image_member",
        "label_member",
        "target_bbox_count",
        "annotated_output",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    args = parse_args()
    root = args.project_root.resolve()
    archive_path = resolve(root, args.sordi_zip)
    output = resolve(root, args.output)
    output.mkdir(parents=True, exist_ok=True)

    manifest_rows: list[dict[str, Any]] = []
    with zipfile.ZipFile(archive_path) as archive:
        candidates, image_counts, box_counts = scan_archive(archive)
        for class_name in TARGET_CLASSES:
            selected = select_examples(candidates.get(class_name, []))
            class_dir = output / class_name
            class_dir.mkdir(parents=True, exist_ok=True)
            rendered: list[tuple[Candidate, Image.Image]] = []
            for rank, candidate in enumerate(selected, start=1):
                source = Image.open(io.BytesIO(archive.read(candidate.image_member)))
                annotated = annotate_image(source, candidate)
                output_path = class_dir / f"{rank:02d}_{candidate.dataset}_{candidate.stem}.jpg"
                annotated.save(output_path, quality=93, subsampling=0)
                rendered.append((candidate, annotated))
                manifest_rows.append(
                    {
                        "class_name": class_name,
                        "rank": rank,
                        "dataset": candidate.dataset,
                        "stem": candidate.stem,
                        "image_member": candidate.image_member,
                        "label_member": candidate.label_member,
                        "target_bbox_count": len(candidate.boxes),
                        "annotated_output": str(output_path),
                    }
                )
            sheet = render_sheet(
                class_name,
                rendered,
                image_counts[class_name],
                box_counts[class_name],
            )
            sheet.save(output / f"{class_name}_contact_sheet.jpg", quality=94, subsampling=0)

    write_manifest(output / "selection_manifest.csv", manifest_rows)
    summary = {
        class_name: {
            "images": image_counts[class_name],
            "boxes": box_counts[class_name],
            "selected": min(10, image_counts[class_name]),
        }
        for class_name in TARGET_CLASSES
    }
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"output: {output}")


if __name__ == "__main__":
    main()
