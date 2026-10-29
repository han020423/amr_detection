"""LOCO 원본 이미지 5,593장을 빠짐없이 재라벨링 대기 풀로 구성한다.

이 스크립트의 목적은 LOCO를 곧바로 학습 데이터로 만드는 것이 아니다. LOCO의
원본 COCO annotation에는 ``person``이 없고, JSON에 등록되지 않은 이미지도 있어
그대로 학습하면 실제 사람이 배경으로 학습될 수 있다. 따라서 모든 이미지를
``needs_review`` 상태로 보존하고, 기존 annotation은 CVAT 검수를 돕는 후보로만
변환한다.

데이터 처리 원칙
----------------
* 실제 원본 ``loco`` 폴더와 ``loco-all-v1.json``을 읽고 절대 수정하지 않는다.
* JSON 등록 5,097장뿐 아니라 미등록 물리 이미지 496장도 모두 포함한다.
* 최종 6-class와 의미가 명확히 같은 ``forklift``, ``pallet``, ``pallet_truck``만
  후보 label로 변환한다. ``pallet_truck``은 최종 ``palletjack``으로 대응한다.
* ``stillage``와 ``small_load_carrier``는 ``cart``로 추측해 합치지 않는다. 원본
  클래스별 개수는 통계에 남기고 후보 label에서는 제외한다.
* 빈 label도 의도적으로 생성한다. 이는 객체가 없다는 확정 정답이 아니라 사람이
  처음부터 확인해야 하는 이미지라는 뜻이며, 전체 풀은 학습 split에 연결하지 않는다.
* 이미지는 같은 디스크의 hardlink로 연결해 용량을 중복 사용하지 않는다. hardlink가
  불가능할 때만 복사하며, 어느 경우에도 원본 이미지 바이트는 수정하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
from collections import Counter, defaultdict
from pathlib import Path


FINAL_CLASSES = {
    0: "AMR",
    1: "cart",
    2: "forklift",
    3: "pallet",
    4: "palletjack",
    5: "person",
}

# LOCO 고유 적재함 두 클래스는 cart와 형태·용도가 다르므로 자동 매핑하지 않는다.
# None은 원본 정보를 삭제한다는 뜻이 아니라 6-class 후보 label에는 넣지 않는다는 뜻이다.
LOCO_TO_FINAL = {
    "small_load_carrier": None,
    "forklift": 2,
    "pallet": 3,
    "stillage": None,
    "pallet_truck": 4,
}

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp"}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="LOCO 전체 재라벨링 대기 풀 생성")
    parser.add_argument("--loco-root", type=Path, default=Path("loco"))
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/final_six_class/loco_full_relabel_pool"),
    )
    parser.add_argument(
        "--report", type=Path, default=Path("reports/loco_full_relabel_pool.md")
    )
    return parser.parse_args()


def resolve(project_root: Path, path: Path) -> Path:
    """명령행 상대 경로를 프로젝트 루트 기준 절대 경로로 만든다."""

    return path.resolve() if path.is_absolute() else (project_root / path).resolve()


def link_or_copy(source: Path, target: Path) -> str:
    """원본을 수정하지 않는 hardlink를 우선 만들고 사용 방식을 반환한다."""

    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, target)
        return "hardlink"
    except OSError:
        shutil.copy2(source, target)
        return "copy"


def resolve_json_image(loco_root: Path, json_path: str) -> Path:
    """COCO JSON의 경로를 현재 내려받은 LOCO 폴더 구조와 연결한다.

    JSON에는 ``dataset/subset-*``로 기록되어 있지만 현재 폴더에는 압축 해제 과정에서
    ``dataset/dataset/subset-*``가 생겼다. 파일명만으로 추측하지 않고 두 실제 구조를
    순서대로 확인하며, 둘 다 없으면 즉시 오류로 처리한다.
    """

    normalized = Path(json_path.replace("\\", "/").lstrip("/"))
    candidates = (loco_root / normalized, loco_root / "dataset" / normalized)
    matches = [path.resolve() for path in candidates if path.is_file()]
    if len(matches) != 1:
        raise FileNotFoundError(
            f"LOCO JSON 이미지 경로를 하나로 연결할 수 없습니다: {json_path} -> {matches}"
        )
    return matches[0]


def yolo_line(class_id: int, bbox: list[float], width: int, height: int) -> str:
    """COCO의 픽셀 xywh bbox를 YOLO 정규화 좌표 한 줄로 변환한다."""

    x, y, box_width, box_height = (float(value) for value in bbox)
    if (
        width <= 0
        or height <= 0
        or box_width <= 0
        or box_height <= 0
        or x < 0
        or y < 0
        or x + box_width > width + 1
        or y + box_height > height + 1
    ):
        raise ValueError(f"유효하지 않은 COCO bbox: bbox={bbox}, image={width}x{height}")
    center_x = (x + box_width / 2) / width
    center_y = (y + box_height / 2) / height
    return (
        f"{class_id} {center_x:.8f} {center_y:.8f} "
        f"{box_width / width:.8f} {box_height / height:.8f}"
    )


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    args = parse_args()
    project_root = Path(__file__).resolve().parents[1]
    loco_root = resolve(project_root, args.loco_root)
    output = resolve(project_root, args.output)
    report_path = resolve(project_root, args.report)
    annotation_path = loco_root / "loco-all-v1.json"

    if output.exists():
        raise FileExistsError(
            f"기존 결과를 덮어쓰지 않습니다: {output}. 다시 만들려면 결과를 별도로 보관한 뒤 실행하세요."
        )
    if not annotation_path.is_file():
        raise FileNotFoundError(f"LOCO annotation을 찾을 수 없습니다: {annotation_path}")

    physical_images = sorted(
        path.resolve()
        for path in loco_root.rglob("*")
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    )
    if len(physical_images) != 5_593:
        raise ValueError(f"예상한 LOCO 실제 이미지 5,593장과 다릅니다: {len(physical_images):,}")

    data = json.loads(annotation_path.read_text(encoding="utf-8"))
    for key in ("images", "categories", "annotations"):
        if not isinstance(data.get(key), list):
            raise ValueError(f"LOCO JSON의 {key!r}가 list가 아닙니다.")

    category_by_id = {int(row["id"]): str(row["name"]) for row in data["categories"]}
    if set(category_by_id.values()) != set(LOCO_TO_FINAL):
        raise ValueError(f"실제 LOCO 클래스가 확정 매핑과 다릅니다: {category_by_id}")

    image_by_id = {int(row["id"]): row for row in data["images"]}
    if len(image_by_id) != len(data["images"]):
        raise ValueError("LOCO JSON에 중복 image ID가 있습니다.")

    # 각 annotation을 image ID에 연결한다. 원본 클래스 통계와 6-class 후보 통계를
    # 모두 남겨 나중에 검수 범위를 계산할 수 있게 한다.
    boxes_by_image: dict[int, list[dict]] = defaultdict(list)
    source_class_counts = Counter()
    candidate_class_counts = Counter()
    for annotation in data["annotations"]:
        image_id = int(annotation["image_id"])
        category_id = int(annotation["category_id"])
        if image_id not in image_by_id or category_id not in category_by_id:
            raise ValueError(f"annotation 참조 오류: {annotation.get('id')}")
        bbox = annotation.get("bbox")
        if not isinstance(bbox, list) or len(bbox) != 4:
            raise ValueError(f"annotation bbox 형식 오류: {annotation.get('id')}")
        boxes_by_image[image_id].append(annotation)
        source_name = category_by_id[category_id]
        source_class_counts[source_name] += 1
        target_id = LOCO_TO_FINAL[source_name]
        if target_id is not None:
            candidate_class_counts[FINAL_CLASSES[target_id]] += 1

    registered_path_to_id: dict[Path, int] = {}
    for image_id, image_info in image_by_id.items():
        image_path = resolve_json_image(loco_root, str(image_info.get("path", "")))
        if image_path in registered_path_to_id:
            raise ValueError(f"여러 JSON image ID가 같은 파일을 가리킵니다: {image_path}")
        registered_path_to_id[image_path] = image_id

    physical_set = set(physical_images)
    missing_registered = set(registered_path_to_id) - physical_set
    if missing_registered:
        raise FileNotFoundError(f"JSON 등록 이미지가 실제 파일 목록에 없습니다: {len(missing_registered)}장")

    images_dir = output / "images"
    labels_dir = output / "candidate_labels"
    images_dir.mkdir(parents=True)
    labels_dir.mkdir(parents=True)

    manifest_rows: list[dict] = []
    link_modes = Counter()
    for sequence, source_image in enumerate(physical_images, start=1):
        # 순번을 앞에 붙여 서로 다른 하위 폴더에 같은 파일명이 있어도 충돌하지 않게 한다.
        output_name = f"{sequence:06d}_{source_image.name}"
        output_image = images_dir / output_name
        output_label = labels_dir / f"{Path(output_name).stem}.txt"
        link_modes[link_or_copy(source_image, output_image)] += 1

        image_id = registered_path_to_id.get(source_image)
        candidate_lines: list[str] = []
        source_boxes = 0
        excluded_boxes = 0
        if image_id is not None:
            image_info = image_by_id[image_id]
            width, height = int(image_info["width"]), int(image_info["height"])
            source_boxes = len(boxes_by_image.get(image_id, []))
            for annotation in boxes_by_image.get(image_id, []):
                source_name = category_by_id[int(annotation["category_id"])]
                target_id = LOCO_TO_FINAL[source_name]
                if target_id is None:
                    excluded_boxes += 1
                    continue
                candidate_lines.append(yolo_line(target_id, annotation["bbox"], width, height))

        # 빈 파일 역시 '검수 필요'를 의미한다. background 확정 label로 사용하면 안 된다.
        output_label.write_text(
            "\n".join(candidate_lines) + ("\n" if candidate_lines else ""), encoding="utf-8"
        )
        manifest_rows.append(
            {
                "sequence": sequence,
                "source_image_path": str(source_image),
                "output_image_path": str(output_image),
                "candidate_label_path": str(output_label),
                "coco_image_id": "" if image_id is None else image_id,
                "source_status": "physical_only" if image_id is None else "coco_registered",
                "review_status": "needs_review",
                "source_bbox_count": source_boxes,
                "candidate_bbox_count": len(candidate_lines),
                "excluded_source_bbox_count": excluded_boxes,
            }
        )

    if len(manifest_rows) != 5_593:
        raise AssertionError(f"재라벨링 풀 이미지가 누락됐습니다: {len(manifest_rows):,}")
    if sum(1 for row in manifest_rows if row["source_status"] == "coco_registered") != 5_097:
        raise AssertionError("COCO 등록 이미지 수가 실제 JSON과 다릅니다.")
    if sum(1 for row in manifest_rows if row["source_status"] == "physical_only") != 496:
        raise AssertionError("JSON 미등록 이미지 수가 감사 결과와 다릅니다.")

    write_csv(
        output / "manifest.csv",
        manifest_rows,
        [
            "sequence",
            "source_image_path",
            "output_image_path",
            "candidate_label_path",
            "coco_image_id",
            "source_status",
            "review_status",
            "source_bbox_count",
            "candidate_bbox_count",
            "excluded_source_bbox_count",
        ],
    )
    source_stat_rows = [
        {
            "source_class_id": category_id,
            "source_class_name": source_name,
            "bbox_count": source_class_counts[source_name],
            "final_class_id": "" if LOCO_TO_FINAL[source_name] is None else LOCO_TO_FINAL[source_name],
            "final_class_name": ""
            if LOCO_TO_FINAL[source_name] is None
            else FINAL_CLASSES[LOCO_TO_FINAL[source_name]],
            "use_as_candidate": "no" if LOCO_TO_FINAL[source_name] is None else "yes",
        }
        for category_id, source_name in sorted(category_by_id.items())
    ]
    write_csv(
        output / "source_class_statistics.csv",
        source_stat_rows,
        [
            "source_class_id",
            "source_class_name",
            "bbox_count",
            "final_class_id",
            "final_class_name",
            "use_as_candidate",
        ],
    )
    (output / "classes.txt").write_text(
        "\n".join(FINAL_CLASSES[index] for index in sorted(FINAL_CLASSES)) + "\n",
        encoding="utf-8",
    )

    candidate_total = sum(candidate_class_counts.values())
    excluded_total = sum(source_class_counts.values()) - candidate_total
    empty_candidate_count = sum(
        1 for row in manifest_rows if row["candidate_bbox_count"] == 0
    )
    report_lines = [
        "# LOCO 전체 재라벨링 대기 풀",
        "",
        "> 학습 데이터가 아닌 사람 검수용 풀, 원본 수정 없음",
        "",
        "## 구성 결과",
        "",
        f"- 실제 LOCO 이미지: {len(physical_images):,}장 전부 포함",
        f"- COCO JSON 등록 이미지: {len(registered_path_to_id):,}장",
        f"- JSON 미등록 이미지: {len(physical_images) - len(registered_path_to_id):,}장",
        f"- 검수 상태: 전체 {len(physical_images):,}장 `needs_review`",
        f"- 이미지 연결: hardlink {link_modes['hardlink']:,}장, copy {link_modes['copy']:,}장",
        f"- 최종 6-class로 보존한 기존 후보 bbox: {candidate_total:,}개",
        f"- 의미 불일치로 후보에서 제외한 bbox: {excluded_total:,}개",
        f"- 후보 bbox가 없는 이미지: {empty_candidate_count:,}장(미등록 496장 포함)",
        "",
        "## LOCO 원본 클래스별 처리",
        "",
        "| 원본 클래스 | 원본 bbox | 6-class 후보 처리 |",
        "| --- | ---: | --- |",
    ]
    for row in source_stat_rows:
        target = row["final_class_name"] or "자동 매핑 안 함"
        report_lines.append(
            f"| {row['source_class_name']} | {row['bbox_count']:,} | {target} |"
        )
    report_lines.extend(
        [
            "",
            "## 사용 주의",
            "",
            "- 이 폴더를 YOLO 학습 data.yaml에 직접 연결하지 않음",
            "- candidate label은 기존 LOCO annotation을 옮긴 검수 시작점이며 확정 정답이 아님",
            "- 특히 person, AMR, cart 누락 여부를 모든 이미지에서 사람 검수해야 함",
            "- JSON 미등록 496장은 빈 후보에서 시작하므로 처음부터 전체 객체를 확인해야 함",
            "- 검수 완료 후 촬영 시퀀스 단위로 train/validation/test를 나누어야 함",
        ]
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    print(f"LOCO 전체 풀: {len(manifest_rows):,}장")
    print(f"COCO 등록/미등록: {len(registered_path_to_id):,}/{len(physical_images) - len(registered_path_to_id):,}")
    print(f"후보/제외 bbox: {candidate_total:,}/{excluded_total:,}")
    print(f"hardlink/copy: {link_modes['hardlink']:,}/{link_modes['copy']:,}")
    print(f"출력: {output}")
    print(f"보고서: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
