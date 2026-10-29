"""Addverb 실제 grouped split에서 클래스별 대표 이미지 3장을 생성한다.

모델 결과가 아니라 원본 YOLO annotation을 기준으로 후보를 찾는다. 같은 촬영
시퀀스의 연속 프레임이나 같은 원본의 Roboflow 증강본만 반복해서 보여주지 않도록
``addverb_grouped_split_manifest.csv``의 group_id가 서로 다른 후보를 우선한다.

각 개별 결과는 target bbox를 표시한 전체 화면과 확대 crop을 나란히 배치한다.
클래스별 ``selected_*_3_examples.jpg``에는 선정된 세 객체 crop을 한 장에 모은다.
원본 이미지와 label 및 기존 split manifest는 읽기만 한다.
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from typing import Any

from PIL import Image

from export_loco_class_examples import (
    Candidate,
    candidate_score,
    render_candidate_sheet,
    render_representative,
)
from prepare_e2b_addverb import DatasetImage, load_split, read_yaml_config


def parse_args() -> argparse.Namespace:
    """Addverb split과 출력 개수를 구성한다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Addverb 클래스별 대표 이미지 생성")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument(
        "--data",
        type=Path,
        default=project_root / "data/processed/addverb_v2_grouped/data.yaml",
    )
    parser.add_argument("--representatives", type=int, default=3)
    parser.add_argument("--candidate-limit", type=int, default=100)
    parser.add_argument("--sheet-candidates", type=int, default=12)
    return parser.parse_args()


def read_group_ids(path: Path) -> dict[str, str]:
    """grouped split 생성 보고서에서 이미지 절대 경로별 group_id를 읽는다.""" 

    with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        return {
            str(Path(row["image_path"]).resolve()).casefold(): row["group_id"]
            for row in csv.DictReader(csv_file)
        }


def collect_candidates(
    splits: dict[str, list[DatasetImage]],
    class_names: list[str],
) -> dict[str, list[Candidate]]:
    """정규화 YOLO bbox를 실제 픽셀 후보로 바꾸고 가시성 점수를 계산한다.

    Addverb의 person에는 장비 전체를 사람으로 둘러싼 것으로 보이는 가로형 bbox도
    섞여 있다. 대표 이미지 선정 단계에서만 사람다운 세로형 bbox를 우선하고,
    annotation 자체는 수정하거나 제외하지 않는다. 이 처리는 데이터 정제가 아니라
    사용자가 원본 라벨 품질을 오해하지 않도록 대표본을 고르는 보조 기준이다.
    """

    candidates: dict[str, list[Candidate]] = defaultdict(list)
    for split_name, samples in splits.items():
        for sample in samples:
            with Image.open(sample.image_path) as image:
                image_width, image_height = image.size
            for class_id, class_name in enumerate(class_names):
                target_boxes = [box for box in sample.boxes if box.class_id == class_id]
                if not target_boxes:
                    continue
                if class_name == "person":
                    portrait_boxes = [
                        box for box in target_boxes
                        if box.height / max(box.width, 1e-9) >= 1.2
                    ]
                    target_pool = portrait_boxes or target_boxes
                else:
                    target_pool = target_boxes
                target = max(target_pool, key=lambda box: box.width * box.height)
                x1 = (target.x_center - target.width / 2.0) * image_width
                y1 = (target.y_center - target.height / 2.0) * image_height
                x2 = (target.x_center + target.width / 2.0) * image_width
                y2 = (target.y_center + target.height / 2.0) * image_height
                area_ratio = target.width * target.height
                margin_x = image_width * 0.015
                margin_y = image_height * 0.015
                touches_edge = x1 <= margin_x or y1 <= margin_y or x2 >= image_width - margin_x or y2 >= image_height - margin_y
                score = candidate_score(area_ratio, touches_edge, len(target_boxes), len(sample.boxes))
                if class_name == "person":
                    # 정상적인 보행자 bbox는 대체로 높이가 폭보다 크다. 세로형일수록
                    # 작은 객체라도 후보 상단에 오도록 하되 극단적인 비율은 제한한다.
                    aspect_ratio = target.height / max(target.width, 1e-9)
                    score += min(aspect_ratio, 4.0) * 0.12 if aspect_ratio >= 1.2 else -0.35
                candidates[class_name].append(
                    Candidate(
                        class_name,
                        sample.image_path,
                        split_name,
                        (x1, y1, x2, y2),
                        image_width,
                        image_height,
                        len(target_boxes),
                        len(sample.boxes),
                        area_ratio,
                        touches_edge,
                        score,
                    )
                )
    for class_name in class_names:
        candidates[class_name].sort(key=lambda item: (-item.score, str(item.image_path)))
    return candidates


def select_group_diverse(
    candidates: list[Candidate],
    group_ids: dict[str, str],
    count: int,
    candidate_limit: int,
) -> list[tuple[Candidate, str]]:
    """서로 다른 촬영 group 후보를 먼저 선택하고 부족할 때만 같은 group을 허용한다."""

    pool = candidates[:candidate_limit]
    selected: list[tuple[Candidate, str]] = []
    used_groups: set[str] = set()
    used_source_keys: set[str] = set()
    for candidate in pool:
        group = group_ids.get(str(candidate.image_path).casefold(), "unknown")
        # ``.rf.<hash>`` 앞부분이 같으면 같은 원본의 증강본으로 보고 중복 선택하지 않는다.
        source_key = candidate.image_path.stem.split(".rf.", 1)[0].casefold()
        if group in used_groups or source_key in used_source_keys:
            continue
        selected.append((candidate, group))
        used_groups.add(group)
        used_source_keys.add(source_key)
        if len(selected) >= count:
            return selected
    for candidate in pool:
        source_key = candidate.image_path.stem.split(".rf.", 1)[0].casefold()
        if source_key in used_source_keys:
            continue
        group = group_ids.get(str(candidate.image_path).casefold(), "unknown")
        selected.append((candidate, group))
        used_source_keys.add(source_key)
        if len(selected) >= count:
            break
    return selected


def write_manifest(path: Path, rows: list[dict[str, Any]]) -> None:
    """선정된 이미지와 group_id를 UTF-8 BOM CSV로 기록한다."""

    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    """Addverb 7개 클래스에서 서로 다른 group의 대표 이미지 3장씩을 저장한다."""

    args = parse_args()
    project_root = args.project_root.resolve()
    class_names, manifests = read_yaml_config(args.data.resolve())
    splits = {
        split_name: load_split(manifest, len(class_names))
        for split_name, manifest in manifests.items()
    }
    group_ids = read_group_ids(project_root / "reports/addverb_grouped_split_manifest.csv")
    candidates = collect_candidates(splits, class_names)
    output_dir = project_root / "reports/figures/addverb_class_examples"
    output_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    for class_name in class_names:
        # 대표 3장 외에도 상위 후보를 남겨 자동 선택과 원본 라벨 상태를 사람이
        # 검토할 수 있게 한다. 특히 person처럼 오라벨 가능성이 있는 클래스는
        # 일부 좋은 샘플만 보는 것보다 후보군을 함께 보는 편이 안전하다.
        render_candidate_sheet(
            class_name,
            candidates[class_name][: args.sheet_candidates],
            output_dir / f"candidates_{class_name}.jpg",
        )
        selected = select_group_diverse(
            candidates[class_name],
            group_ids,
            args.representatives,
            args.candidate_limit,
        )
        if len(selected) != args.representatives:
            raise RuntimeError(f"{class_name}에서 서로 다른 대표 후보 {args.representatives}장을 찾지 못했습니다.")
        selected_candidates = [candidate for candidate, _ in selected]
        for rank, (candidate, group_id) in enumerate(selected, start=1):
            output_path = output_dir / f"representative_{class_name}_{rank:02d}.jpg"
            render_representative(candidate, output_path, dataset_name="Addverb")
            rows.append(
                {
                    "class_name": class_name,
                    "rank": rank,
                    "representative_path": str(output_path),
                    "source_path": str(candidate.image_path),
                    "split": candidate.partition,
                    "group_id": group_id,
                    "area_ratio": round(candidate.area_ratio, 6),
                    "target_box_count": candidate.target_box_count,
                    "total_box_count": candidate.total_box_count,
                    "touches_edge": candidate.touches_edge,
                    "selection_score": round(candidate.score, 6),
                }
            )
        render_candidate_sheet(
            class_name,
            selected_candidates,
            output_dir / f"selected_{class_name}_3_examples.jpg",
        )
    write_manifest(project_root / "reports/addverb_class_examples.csv", rows)
    print(f"[완료] {output_dir}", flush=True)


if __name__ == "__main__":
    main()
