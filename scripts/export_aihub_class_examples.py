"""AI-Hub 실제 COCO annotation에서 클래스별 대표 이미지 5장을 생성한다.

AI-Hub 수신본은 Training/Validation 아래 54개 주행 시퀀스로 나뉘고, 각 JSON마다
동일한 숫자 category ID의 의미가 달라진다. 따라서 ID를 전역 class 번호로 추측하지
않고 :func:`audit_aihub`가 각 JSON의 ``categories``를 통해 복원한 클래스 이름과
bbox를 그대로 사용한다.

연속 프레임은 거의 같은 화면이므로 단순히 bbox가 큰 순서로 고르면 같은 장면만
반복된다. 클래스마다 서로 다른 S_I 시퀀스를 우선하여 5장을 선정한다. 원본 이미지,
JSON, 동영상 ZIP은 읽거나 수정하지 않으며 결과 JPEG와 선정 근거 CSV만 reports에
저장한다.
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from typing import Any

from audit_datasets import audit_aihub
from export_loco_class_examples import (
    Candidate,
    candidate_score,
    render_candidate_sheet,
    render_representative,
)


def find_audit_root(project_root: Path) -> Path:
    """기존 Audit CSV에서 사용자가 실제로 검사한 AI-Hub 원본 경로를 읽는다.

    다운로드 위치를 코드에 고정하면 다른 PC에서 잘못된 폴더를 볼 수 있다. 현재
    프로젝트의 ``dataset_statistics.csv``에 기록된 실제 source_root만 사용한다.
    """

    statistics_path = project_root / "reports/dataset_statistics.csv"
    with statistics_path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        for row in csv.DictReader(csv_file):
            if row.get("dataset") == "AI-Hub 로봇 관점 주행 영상":
                return Path(row["source_root"])
    raise RuntimeError("dataset_statistics.csv에서 AI-Hub source_root를 찾지 못했습니다.")


def parse_args() -> argparse.Namespace:
    """원본 경로와 대표 이미지 개수를 구성한다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="AI-Hub 클래스별 대표 이미지 생성")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument(
        "--aihub-root",
        type=Path,
        help="생략하면 reports/dataset_statistics.csv의 실제 Audit 경로를 사용합니다.",
    )
    parser.add_argument("--representatives", type=int, default=5)
    parser.add_argument("--sheet-candidates", type=int, default=15)
    return parser.parse_args()


def safe_class_token(class_name: str) -> str:
    """공백이 있는 AI-Hub 클래스 이름을 읽기 쉬운 파일명으로 바꾼다."""

    return class_name.replace(" ", "_")


def collect_candidates(
    records: list[dict[str, Any]],
    class_names: list[str],
) -> dict[str, list[Candidate]]:
    """Audit가 실제 JSON에서 복원한 bbox를 대표 후보 객체로 변환한다.

    AI-Hub 이미지는 모두 4K이므로 전체 파일을 다시 decode하지 않는다. Audit에서
    검증한 JSON의 width/height를 이용해 면적과 화면 경계 접촉 여부를 계산한다.
    같은 클래스가 한 화면에 여러 번 나오면 형태가 가장 잘 보이는 가장 큰 bbox를
    대표 후보로 사용한다.
    """

    candidates: dict[str, list[Candidate]] = defaultdict(list)
    for record in records:
        image_width = int(record["image_width"])
        image_height = int(record["image_height"])
        total_box_count = len(record["boxes"])
        def box_area_ratio(box: tuple[float, float, float, float]) -> float:
            """픽셀 bbox가 전체 이미지에서 차지하는 비율을 반환한다."""

            return (
                max(0.0, box[2] - box[0])
                * max(0.0, box[3] - box[1])
                / (image_width * image_height)
            )

        for class_name in class_names:
            target_boxes = [box for name, box in record["boxes"] if name == class_name]
            if not target_boxes:
                continue
            target_pool = target_boxes
            if class_name == "person":
                # 카메라 바로 앞의 얼굴·몸 일부보다 사람 전체 형태가 드러난 bbox를
                # 대표본으로 고른다. 원본 bbox를 삭제하는 필터가 아니라 한 화면에서
                # 확대할 target 하나를 선택하는 기준이다.
                full_body_boxes = [
                    box
                    for box in target_boxes
                    if (box[3] - box[1]) / max(box[2] - box[0], 1e-9) >= 1.2
                    and box_area_ratio(box) <= 0.40
                ]
                target_pool = full_body_boxes or target_boxes
            elif class_name == "moving object":
                # 실제 후보 검수 결과 moving object에는 지게차·팔레트 운반차와 함께
                # 카메라를 가린 운반 박스도 포함된다. 장비 형태 비교에 유용한 후보를
                # 우선하되 coarse label의 원래 의미나 annotation은 변경하지 않는다.
                visible_equipment_boxes = [
                    box
                    for box in target_boxes
                    if (box[2] - box[0]) / max(box[3] - box[1], 1e-9) <= 2.2
                    and box_area_ratio(box) <= 0.60
                ]
                target_pool = visible_equipment_boxes or target_boxes
            target = max(target_pool, key=box_area_ratio)
            x1, y1, x2, y2 = (float(value) for value in target)
            area_ratio = (x2 - x1) * (y2 - y1) / (image_width * image_height)
            margin_x = image_width * 0.015
            margin_y = image_height * 0.015
            touches_edge = (
                x1 <= margin_x
                or y1 <= margin_y
                or x2 >= image_width - margin_x
                or y2 >= image_height - margin_y
            )
            score = candidate_score(
                area_ratio,
                touches_edge,
                len(target_boxes),
                total_box_count,
            )
            box_width = x2 - x1
            box_height = y2 - y1
            if class_name == "person":
                person_aspect = box_height / max(box_width, 1e-9)
                if person_aspect >= 1.2 and 0.005 <= area_ratio <= 0.40:
                    score += 0.45 + min(person_aspect, 4.0) * 0.04
                elif area_ratio > 0.50:
                    score -= 0.50
            elif class_name == "moving object":
                moving_aspect = box_width / max(box_height, 1e-9)
                if moving_aspect <= 2.2 and 0.01 <= area_ratio <= 0.60:
                    score += 0.30
                if moving_aspect > 2.2 or area_ratio > 0.60:
                    score -= 0.45
            candidates[class_name].append(
                Candidate(
                    class_name=class_name,
                    image_path=Path(record["path"]),
                    partition=str(record["partition"]),
                    box=(x1, y1, x2, y2),
                    image_width=image_width,
                    image_height=image_height,
                    target_box_count=len(target_boxes),
                    total_box_count=total_box_count,
                    area_ratio=area_ratio,
                    touches_edge=touches_edge,
                    score=score,
                )
            )
    for class_name in class_names:
        candidates[class_name].sort(key=lambda item: (-item.score, str(item.image_path)))
    return candidates


def select_sequence_diverse(candidates: list[Candidate], count: int) -> list[Candidate]:
    """같은 연속 촬영 장면을 피하도록 서로 다른 partition/S_I 시퀀스를 고른다."""

    selected: list[Candidate] = []
    used_sequences: set[str] = set()
    for candidate in candidates:
        sequence_key = candidate.partition.casefold()
        if sequence_key in used_sequences:
            continue
        selected.append(candidate)
        used_sequences.add(sequence_key)
        if len(selected) >= count:
            return selected
    raise RuntimeError(f"서로 다른 시퀀스에서 대표 후보 {count}장을 찾지 못했습니다.")


def write_manifest(path: Path, rows: list[dict[str, Any]]) -> None:
    """선정 이미지와 원본 시퀀스 및 bbox 가시성 점수를 CSV로 기록한다."""

    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    """AI-Hub 네 클래스에서 서로 다른 시퀀스의 대표 이미지 5장씩을 저장한다."""

    args = parse_args()
    project_root = args.project_root.resolve()
    aihub_root = (args.aihub_root or find_audit_root(project_root)).resolve()
    result = audit_aihub(aihub_root, check_duplicates=False)
    if result["status"] != "사용 가능":
        raise RuntimeError(f"AI-Hub 데이터를 사용할 수 없습니다: {result.get('note', '')}")

    class_names = [str(row["source_class_name"]) for row in result["class_rows"]]
    candidates = collect_candidates(result["samples"], class_names)
    output_dir = project_root / "reports/figures/aihub_class_examples"
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_rows: list[dict[str, Any]] = []

    for class_name in class_names:
        class_token = safe_class_token(class_name)
        if len(candidates[class_name]) < args.representatives:
            raise RuntimeError(f"{class_name} 대표 후보 수가 부족합니다.")
        representatives = select_sequence_diverse(
            candidates[class_name],
            args.representatives,
        )
        # 상위 후보 시트는 자동 선택이 클래스 의미와 실제 라벨을 잘 보여주는지
        # 검토하기 위한 자료이고, selected 시트는 최종 선택 5장을 보여준다.
        render_candidate_sheet(
            class_name,
            candidates[class_name][: args.sheet_candidates],
            output_dir / f"candidates_{class_token}.jpg",
        )
        render_candidate_sheet(
            class_name,
            representatives,
            output_dir / f"selected_{class_token}_5_examples.jpg",
        )
        for rank, representative in enumerate(representatives, start=1):
            representative_path = output_dir / f"representative_{class_token}_{rank:02d}.jpg"
            render_representative(
                representative,
                representative_path,
                dataset_name="AI-Hub",
            )
            partition, sequence = representative.partition.split("_S_I_", 1)
            manifest_rows.append(
                {
                    "class_name": class_name,
                    "rank": rank,
                    "representative_path": str(representative_path),
                    "source_path": str(representative.image_path),
                    "partition": partition,
                    "sequence": "S_I_" + sequence,
                    "area_ratio": round(representative.area_ratio, 6),
                    "target_box_count": representative.target_box_count,
                    "total_box_count": representative.total_box_count,
                    "touches_edge": representative.touches_edge,
                    "selection_score": round(representative.score, 6),
                }
            )

    write_manifest(project_root / "reports/aihub_class_examples.csv", manifest_rows)
    print(f"[완료] {output_dir}", flush=True)


if __name__ == "__main__":
    main()
