"""LOCO 실제 annotation에서 클래스별 대표 이미지를 한 장씩 만든다.

기존 Audit 샘플은 데이터 전반을 보여주기 위한 것이어서 한 이미지에 수십 개의
bbox가 겹칠 수 있다. 클래스 통합 판단에는 물체 형태가 잘 보이는 예시가 필요하므로
다음 조건으로 후보를 정렬한다.

- target bbox가 이미지에서 충분히 크게 보이는가
- bbox가 화면 경계에서 잘리지 않았는가
- 같은 화면의 다른 annotation이 지나치게 많지 않은가

각 결과는 왼쪽에 target bbox만 표시한 전체 화면, 오른쪽에 해당 객체 확대 crop을
배치한다. 원본 LOCO JSON과 이미지는 읽기만 하고 reports 아래에 JPEG 복사본과
선정 근거 CSV만 저장한다.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from audit_datasets import audit_loco


@dataclass(frozen=True)
class Candidate:
    """한 클래스의 대표 후보 이미지와 가장 큰 target bbox."""

    class_name: str
    image_path: Path
    partition: str
    box: tuple[float, float, float, float]
    image_width: int
    image_height: int
    target_box_count: int
    total_box_count: int
    area_ratio: float
    touches_edge: bool
    score: float


def parse_args() -> argparse.Namespace:
    """LOCO 경로와 출력 위치를 구성한다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="LOCO 클래스별 대표 이미지 생성")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument("--loco-root", type=Path, default=project_root / "loco")
    parser.add_argument("--top-k", type=int, default=12)
    parser.add_argument("--representatives", type=int, default=3)
    return parser.parse_args()


def candidate_score(
    area_ratio: float,
    touches_edge: bool,
    target_box_count: int,
    total_box_count: int,
) -> float:
    """사람이 형태를 비교하기 좋은 후보에 높은 점수를 준다.

    매우 큰 bbox만 고르면 화면 밖으로 잘린 객체가 뽑힐 수 있어 경계 접촉에 큰
    감점을 준다. 다른 box 수는 완전히 배제하지 않고 작은 감점만 적용한다.
    """

    visible_area = min(area_ratio, 0.45)
    edge_penalty = 0.25 if touches_edge else 0.0
    clutter_penalty = min(max(total_box_count - target_box_count, 0), 30) * 0.003
    repeated_target_penalty = min(max(target_box_count - 1, 0), 10) * 0.008
    return visible_area - edge_penalty - clutter_penalty - repeated_target_penalty


def collect_candidates(records: list[dict[str, Any]], class_names: list[str]) -> dict[str, list[Candidate]]:
    """Audit가 실제 COCO JSON에서 읽은 record를 클래스별 후보로 변환한다."""

    candidates: dict[str, list[Candidate]] = {name: [] for name in class_names}
    for record in records:
        image_path = Path(record["path"])
        with Image.open(image_path) as image:
            image_width, image_height = image.size
        total_box_count = len(record["boxes"])
        for class_name in class_names:
            target_boxes = [box for name, box in record["boxes"] if name == class_name]
            if not target_boxes:
                continue
            # 한 이미지에 같은 클래스가 여러 개면 가장 크게 보이는 객체를 확대한다.
            box = max(target_boxes, key=lambda value: (value[2] - value[0]) * (value[3] - value[1]))
            x1, y1, x2, y2 = box
            area_ratio = max(0.0, x2 - x1) * max(0.0, y2 - y1) / (image_width * image_height)
            margin_x = image_width * 0.015
            margin_y = image_height * 0.015
            touches_edge = x1 <= margin_x or y1 <= margin_y or x2 >= image_width - margin_x or y2 >= image_height - margin_y
            score = candidate_score(area_ratio, touches_edge, len(target_boxes), total_box_count)
            candidates[class_name].append(
                Candidate(
                    class_name,
                    image_path,
                    str(record["partition"]),
                    tuple(float(value) for value in box),
                    image_width,
                    image_height,
                    len(target_boxes),
                    total_box_count,
                    area_ratio,
                    touches_edge,
                    score,
                )
            )
    for class_name in class_names:
        candidates[class_name].sort(key=lambda item: (-item.score, str(item.image_path)))
    return candidates


def expanded_crop(box: tuple[float, float, float, float], width: int, height: int) -> tuple[int, int, int, int]:
    """객체 주변 문맥이 조금 남도록 bbox를 20% 확장한다."""

    x1, y1, x2, y2 = box
    pad_x = (x2 - x1) * 0.20
    pad_y = (y2 - y1) * 0.20
    return (
        max(0, int(round(x1 - pad_x))),
        max(0, int(round(y1 - pad_y))),
        min(width, int(round(x2 + pad_x))),
        min(height, int(round(y2 + pad_y))),
    )


def fit_image(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    """비율을 유지하고 흰 여백을 넣어 지정 크기에 맞춘다."""

    copy = image.copy()
    copy.thumbnail(size, Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", size, "white")
    x = (size[0] - copy.width) // 2
    y = (size[1] - copy.height) // 2
    canvas.paste(copy, (x, y))
    return canvas


def render_representative(
    candidate: Candidate,
    output_path: Path,
    dataset_name: str = "LOCO",
) -> None:
    """전체 화면과 target 확대를 나란히 배치한 대표 JPEG를 저장한다.

    이 함수는 Addverb 대표본 생성에서도 함께 사용한다. 따라서 제목에 표시할
    데이터셋 이름을 인자로 받아 서로 다른 데이터셋을 LOCO로 잘못 표기하지 않는다.
    """

    with Image.open(candidate.image_path) as source:
        original = source.convert("RGB")
    full = original.copy()
    draw = ImageDraw.Draw(full)
    line_width = max(3, round(min(full.size) / 220))
    draw.rectangle(candidate.box, outline="#00d050", width=line_width)
    font = ImageFont.load_default(size=max(14, round(min(full.size) / 45)))
    x1, y1, _, _ = candidate.box
    label = candidate.class_name
    text_box = draw.textbbox((max(0, x1), max(0, y1)), label, font=font)
    draw.rectangle(text_box, fill="#00d050")
    draw.text((max(0, x1), max(0, y1)), label, fill="black", font=font)

    crop = original.crop(expanded_crop(candidate.box, *original.size))
    panel_width, panel_height = 720, 540
    header_height = 54
    canvas = Image.new("RGB", (panel_width * 2, panel_height + header_height), "white")
    canvas.paste(fit_image(full, (panel_width, panel_height)), (0, header_height))
    canvas.paste(fit_image(crop, (panel_width, panel_height)), (panel_width, header_height))
    header = ImageDraw.Draw(canvas)
    title_font = ImageFont.load_default(size=24)
    header.text((14, 13), f"{dataset_name} {candidate.class_name}: full image", fill="black", font=title_font)
    header.text((panel_width + 14, 13), "target crop", fill="black", font=title_font)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path, quality=94)


def render_candidate_sheet(class_name: str, candidates: list[Candidate], output_path: Path) -> None:
    """자동 선정이 부적절한지 확인할 수 있도록 상위 후보 crop을 한 장에 모은다."""

    cell_width, cell_height = 420, 300
    header_height = 42
    columns = 3
    rows = (len(candidates) + columns - 1) // columns
    sheet = Image.new("RGB", (cell_width * columns, (cell_height + header_height) * rows), "white")
    font = ImageFont.load_default(size=18)
    for index, candidate in enumerate(candidates):
        with Image.open(candidate.image_path) as source:
            crop = source.convert("RGB").crop(expanded_crop(candidate.box, *source.size))
        x = (index % columns) * cell_width
        y = (index // columns) * (cell_height + header_height)
        sheet.paste(fit_image(crop, (cell_width, cell_height)), (x, y + header_height))
        draw = ImageDraw.Draw(sheet)
        draw.text((x + 8, y + 9), f"#{index + 1} {class_name}  area={candidate.area_ratio:.1%}", fill="black", font=font)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output_path, quality=92)


def select_diverse_candidates(candidates: list[Candidate], count: int) -> list[Candidate]:
    """동일 촬영 세션만 반복되지 않도록 서로 다른 부모 폴더를 먼저 선택한다."""

    selected: list[Candidate] = []
    used_sessions: set[str] = set()
    for candidate in candidates:
        session = str(candidate.image_path.parent).casefold()
        if session in used_sessions:
            continue
        selected.append(candidate)
        used_sessions.add(session)
        if len(selected) >= count:
            return selected
    # 드문 클래스에 촬영 세션이 부족하면 다음 점수 후보로 남은 수를 채운다.
    for candidate in candidates:
        if candidate in selected:
            continue
        selected.append(candidate)
        if len(selected) >= count:
            break
    return selected


def write_manifest(path: Path, rows: list[dict[str, Any]]) -> None:
    """대표 이미지의 원본 경로와 선정 점수를 CSV로 기록한다."""

    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    """실제 LOCO 5개 클래스를 읽어 대표 이미지와 후보 sheet를 생성한다."""

    args = parse_args()
    result = audit_loco(args.loco_root.resolve(), check_duplicates=False)
    if result["status"] != "사용 가능":
        raise RuntimeError(f"LOCO 데이터를 사용할 수 없습니다: {result.get('note', '')}")
    class_names = [str(row["source_class_name"]) for row in result["class_rows"]]
    candidates = collect_candidates(result["samples"], class_names)
    output_dir = args.project_root.resolve() / "reports/figures/loco_class_examples"
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_rows: list[dict[str, Any]] = []
    for class_name in class_names:
        selected_candidates = candidates[class_name][: args.top_k]
        if not selected_candidates:
            raise RuntimeError(f"{class_name} 후보 이미지가 없습니다.")
        representatives = select_diverse_candidates(selected_candidates, args.representatives)
        # 이전 1장 대표 경로도 첫 번째 선택 결과로 갱신해 기존 보고서 링크를 유지한다.
        render_representative(representatives[0], output_dir / f"representative_{class_name}.jpg")
        for rank, representative in enumerate(representatives, start=1):
            representative_path = output_dir / f"representative_{class_name}_{rank:02d}.jpg"
            render_representative(representative, representative_path)
            manifest_rows.append(
                {
                    "class_name": class_name,
                    "rank": rank,
                    "representative_path": str(representative_path),
                    "source_path": str(representative.image_path),
                    "partition": representative.partition,
                    "area_ratio": round(representative.area_ratio, 6),
                    "target_box_count": representative.target_box_count,
                    "total_box_count": representative.total_box_count,
                    "touches_edge": representative.touches_edge,
                    "selection_score": round(representative.score, 6),
                }
            )
        render_candidate_sheet(
            class_name,
            representatives,
            output_dir / f"selected_{class_name}_3_examples.jpg",
        )
        render_candidate_sheet(
            class_name,
            selected_candidates,
            output_dir / f"candidates_{class_name}.jpg",
        )
    write_manifest(args.project_root.resolve() / "reports/loco_class_examples.csv", manifest_rows)
    print(f"[완료] {output_dir}", flush=True)


if __name__ == "__main__":
    main()
