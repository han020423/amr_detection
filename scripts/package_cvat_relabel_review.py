"""반자동 재라벨링 후보를 CVAT에서 검수할 수 있는 ZIP으로 묶는다.

후보 생성 결과는 원본 이미지가 여러 데이터셋과 하위 폴더에 흩어져 있고 파일명도
일부 겹칠 수 있다. CVAT가 이미지와 YOLO txt를 확실히 연결하도록 각 프레임에
고유한 순번·데이터셋 접두사를 붙여 평탄화한다. 원본 이미지는 읽어서 ZIP에 넣을
뿐이며 이름을 바꾸거나 수정하지 않는다.

데이터셋마다 다음 두 파일을 만든다.

* ``<dataset>_images.zip``: CVAT Task 생성 시 업로드할 이미지
* ``<dataset>_annotations_yolo11.zip``: Task 생성 뒤 YOLO 1.1로 불러올 후보 박스

후보 박스는 여전히 사람이 확정하지 않은 ``needs_review`` 상태다. 패키징은 파일
형식만 바꾸며 ground truth 승격이나 학습 데이터 생성을 수행하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import zipfile
from pathlib import Path
from typing import Any

import yaml
from PIL import Image


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="재라벨링 파일럿 CVAT 검수 패키지 생성")
    parser.add_argument(
        "--project-root", type=Path, default=Path(__file__).resolve().parents[1]
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/processed/addverb_relabel_candidates_pilot_v2"),
        help="review_manifest.csv와 candidate_labels가 있는 후보 결과 폴더",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/cvat_relabel_pilot_v2"),
    )
    parser.add_argument(
        "--config", type=Path, default=Path("configs/taxonomy_addverb_v1.yaml")
    )
    parser.add_argument(
        "--datasets", nargs="+", choices=("loco", "aihub"), default=("loco", "aihub")
    )
    parser.add_argument(
        "--limit-per-dataset",
        type=int,
        default=0,
        help="0이면 전체, 양수이면 고정 seed로 섞은 뒤 데이터셋별 지정 장수만 패키징",
    )
    parser.add_argument(
        "--offset-per-dataset",
        type=int,
        default=0,
        help="고정 순서에서 앞의 N장을 건너뜀. 같은 후보를 100장씩 겹치지 않게 나눌 때 사용",
    )
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def resolve_under_root(root: Path, value: Path) -> Path:
    """CLI 상대경로를 프로젝트 기준으로 해석해 실행 위치 영향을 없앤다."""

    return value.resolve() if value.is_absolute() else (root / value).resolve()


def safe_stem(value: str) -> str:
    """CVAT와 ZIP에서 문제없는 영문·숫자 중심 파일명으로 바꾼다."""

    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._")
    return cleaned or "frame"


def load_classes(config_path: Path) -> list[str]:
    """승인 taxonomy의 숫자 ID 순서대로 CVAT label 목록을 만든다."""

    with config_path.open(encoding="utf-8") as stream:
        config: dict[str, Any] = yaml.safe_load(stream)
    classes = {int(key): str(value) for key, value in config["classes"].items()}
    expected_ids = list(range(len(classes)))
    if sorted(classes) != expected_ids:
        raise ValueError(f"클래스 ID가 0부터 연속되지 않습니다: {classes}")
    return [classes[class_id] for class_id in expected_ids]


def load_manifest(path: Path) -> list[dict[str, str]]:
    """사람 검수 전 후보만 받으며 이미 확정된 라벨처럼 취급하지 않는다."""

    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError(f"검수 대상이 없습니다: {path}")
    invalid = [row["image_key"] for row in rows if row.get("review_status") != "needs_review"]
    if invalid:
        raise ValueError(f"needs_review가 아닌 항목이 포함됐습니다: {invalid[:5]}")
    return rows


def build_dataset_package(
    dataset: str,
    rows: list[dict[str, str]],
    output_root: Path,
    classes: list[str],
    seed: int,
    limit: int,
    offset: int,
) -> tuple[Path, Path, Path, Path, int]:
    """한 데이터셋의 이미지 ZIP, YOLO 1.1 annotation ZIP, 대응표를 생성한다."""

    # 검수자가 첫 촬영 시퀀스만 연속으로 보지 않도록 고정 seed로 섞는다.
    # 재실행해도 CVAT 프레임 번호가 달라지지 않아 검수 이력을 연결할 수 있다.
    ordered = list(rows)
    random.Random(seed).shuffle(ordered)
    if offset < 0:
        raise ValueError("offset-per-dataset은 0 이상이어야 합니다.")
    ordered = ordered[offset:]
    if limit > 0:
        ordered = ordered[:limit]

    images_zip = output_root / f"{dataset}_images.zip"
    annotations_zip = output_root / f"{dataset}_annotations_yolo11.zip"
    coco_json = output_root / f"{dataset}_annotations_coco.json"
    mapping_csv = output_root / f"{dataset}_review_mapping.csv"
    output_root.mkdir(parents=True, exist_ok=True)

    mapping_rows: list[dict[str, str | int]] = []
    train_lines: list[str] = []
    used_names: set[str] = set()
    coco_images: list[dict[str, int | str]] = []
    coco_annotations: list[dict[str, Any]] = []
    annotation_id = 1

    # JPEG/PNG는 이미 압축된 파일이므로 ZIP_STORED가 빠르고 크기 차이도 작다.
    with zipfile.ZipFile(images_zip, "w", compression=zipfile.ZIP_STORED) as image_archive, \
            zipfile.ZipFile(annotations_zip, "w", compression=zipfile.ZIP_DEFLATED) as label_archive:
        for index, row in enumerate(ordered, start=1):
            image_path = Path(row["image_path"])
            label_path = Path(row["candidate_label_path"])
            if not image_path.is_file():
                raise FileNotFoundError(f"원본 이미지 누락: {image_path}")
            if not label_path.is_file():
                raise FileNotFoundError(f"후보 라벨 누락: {label_path}")

            base = f"{index:06d}_{dataset}__{safe_stem(row['image_key'])}"
            image_name = f"{base}{image_path.suffix.lower()}"
            if image_name in used_names:
                raise ValueError(f"평탄화 뒤 파일명 충돌: {image_name}")
            used_names.add(image_name)

            image_archive.write(image_path, arcname=image_name)
            label_archive.write(label_path, arcname=f"obj_train_data/{base}.txt")
            train_lines.append(f"obj_train_data/{image_name}")

            # 일부 CVAT 배포 환경에서 YOLO annotation ZIP을 오류 없이 받으면서도
            # 박스를 표시하지 않는 사례가 있어, 같은 후보를 표준 COCO JSON으로도
            # 제공한다. 두 파일은 내용이 같고 사용자는 둘 중 하나만 가져오면 된다.
            with Image.open(image_path) as image:
                width, height = image.size
            image_id = index
            coco_images.append({
                "id": image_id,
                "file_name": image_name,
                "width": width,
                "height": height,
            })
            for line_number, line in enumerate(
                label_path.read_text(encoding="utf-8").splitlines(), start=1
            ):
                values = line.split()
                if len(values) != 5:
                    raise ValueError(f"잘못된 YOLO 후보: {label_path}:{line_number}")
                class_id = int(values[0])
                cx, cy, box_width, box_height = map(float, values[1:])
                pixel_width, pixel_height = box_width * width, box_height * height
                x = (cx - box_width / 2) * width
                y = (cy - box_height / 2) * height
                coco_annotations.append({
                    "id": annotation_id,
                    "image_id": image_id,
                    "category_id": class_id + 1,
                    "bbox": [x, y, pixel_width, pixel_height],
                    "area": pixel_width * pixel_height,
                    "iscrowd": 0,
                    "segmentation": [],
                })
                annotation_id += 1
            mapping_rows.append({
                "cvat_frame_name": image_name,
                "dataset": dataset,
                "group": row["group"],
                "image_key": row["image_key"],
                "source_image_path": str(image_path),
                "source_candidate_label_path": str(label_path),
                "candidate_count": int(row["candidate_count"]),
                "class_counts": row["class_counts"],
                "source_counts": row["source_counts"],
                "review_status": "needs_review",
            })

        label_archive.writestr("obj.names", "\n".join(classes) + "\n")
        label_archive.writestr("train.txt", "\n".join(train_lines) + "\n")
        label_archive.writestr(
            "obj.data",
            f"classes = {len(classes)}\nnames = obj.names\ntrain = train.txt\nbackup = backup/\n",
        )

    coco_payload = {
        "info": {"description": f"{dataset} Addverb taxonomy relabel candidates"},
        "licenses": [],
        "images": coco_images,
        "annotations": coco_annotations,
        "categories": [
            {"id": class_id + 1, "name": name, "supercategory": ""}
            for class_id, name in enumerate(classes)
        ],
    }
    coco_json.write_text(
        json.dumps(coco_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    with mapping_csv.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(mapping_rows[0]))
        writer.writeheader()
        writer.writerows(mapping_rows)
    return images_zip, annotations_zip, coco_json, mapping_csv, len(ordered)


def write_guide(output_root: Path, classes: list[str], counts: dict[str, int]) -> Path:
    """CVAT에서 사용자가 실제로 눌러야 할 순서를 패키지 옆에 기록한다."""

    labels = ", ".join(classes)
    lines = [
        "# CVAT 반자동 라벨 검수 방법",
        "",
        "이 패키지의 박스는 정답이 아니라 `needs_review` 후보다.",
        "",
        "## Task 생성",
        "",
        "데이터셋별로 Task를 하나씩 만든다.",
        "",
        f"1. Labels에 다음 7개를 순서대로 추가: `{labels}`",
        "2. Task data로 `<dataset>_images.zip` 업로드",
        "3. Task 생성 후 Actions → Upload annotations 선택",
        "4. 우선 Format을 `COCO 1.0`으로 선택",
        "5. `<dataset>_annotations_coco.json` 업로드",
        "",
        "YOLO 형식이 필요한 경우에만 `YOLO 1.1`과",
        "`<dataset>_annotations_yolo11.zip`을 대신 사용한다. 두 annotation 파일을",
        "동시에 올리면 박스가 중복되므로 하나만 사용한다.",
        "",
        "## 이미지마다 할 일",
        "",
        "- 맞는 박스: 유지",
        "- 없는 객체를 잡은 박스: 삭제",
        "- 이름이 틀린 박스: 올바른 클래스로 변경",
        "- 위치가 부정확한 박스: 크기·위치 수정",
        "- 모델이 놓친 7개 대상: 새 박스 추가",
        "- 해당 객체가 없으면 빈 이미지로 두기",
        "- 한 이미지를 모두 확인한 뒤 다음 프레임으로 이동",
        "",
        "## 완료 뒤",
        "",
        "Task → Export task dataset → `Ultralytics YOLO Detection 1.0`으로 내보낸다.",
        "내보낸 ZIP은 원본이나 현재 후보 폴더에 덮어쓰지 않는다.",
        "",
        "## 패키지 수량",
        "",
    ]
    lines.extend(f"- {dataset}: {count:,}장" for dataset, count in sorted(counts.items()))
    path = output_root / "CVAT_REVIEW_GUIDE.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def main() -> int:
    args = parse_args()
    project_root = args.project_root.resolve()
    input_root = resolve_under_root(project_root, args.input)
    output_root = resolve_under_root(project_root, args.output)
    config_path = resolve_under_root(project_root, args.config)
    classes = load_classes(config_path)
    rows = load_manifest(input_root / "review_manifest.csv")
    output_root.mkdir(parents=True, exist_ok=True)
    # CVAT Labels → Raw 입력창에 그대로 붙여 넣을 수 있는 필수 type 포함 JSON이다.
    # 사용자가 클래스마다 Constructor로 반복 입력하거나 type을 빠뜨리지 않게 한다.
    (output_root / "cvat_labels_raw.json").write_text(
        json.dumps(
            [
                {"name": name, "type": "rectangle", "attributes": []}
                for name in classes
            ],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    available = {row["dataset"] for row in rows}
    datasets = [dataset for dataset in args.datasets if dataset in available]
    counts: dict[str, int] = {}
    for dataset in datasets:
        selected = [row for row in rows if row["dataset"] == dataset]
        images_zip, annotations_zip, coco_json, mapping_csv, packaged_count = build_dataset_package(
            dataset, selected, output_root, classes, args.seed,
            args.limit_per_dataset, args.offset_per_dataset
        )
        counts[dataset] = packaged_count
        print(f"{dataset}: {packaged_count:,}장")
        print(f"  이미지: {images_zip}")
        print(f"  후보 라벨: {annotations_zip}")
        print(f"  COCO 후보 라벨: {coco_json}")
        print(f"  원본 대응표: {mapping_csv}")

    guide = write_guide(output_root, classes, counts)
    print(f"검수 안내: {guide}")
    print("주의: 이 패키지는 사람 검수 전 후보이며 학습 정답이 아닙니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
