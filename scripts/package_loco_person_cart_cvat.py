"""LOCO person·cart 후보를 중복 완화한 CVAT 검수 묶음으로 만든다.

연속 촬영된 LOCO의 후보 양성 1,543장을 그대로 검수하면 거의 같은 장면이 반복될
수 있다. 같은 촬영 경로의 10초 구간에서 ``person``과 ``cart`` 각각 정보량이 큰
대표 프레임을 선택한다. 세 모델이 모두 놓친 객체가 없는지 확인할 수 있도록 후보가
없는 이미지도 촬영 그룹별로 나누어 일부 포함한다.

이 과정은 모델 후보를 정답으로 승격하지 않는다. 결과 ZIP과 COCO/YOLO annotation은
CVAT 화면을 미리 채우는 용도이며 모든 프레임은 사람이 검수해야 한다.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import re
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any

from PIL import Image


CLASSES = ["AMR", "cart", "forklift", "palletjack", "person"]


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="LOCO person·cart CVAT 검수 패키지 생성")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/processed/final_five_class/loco_person_cart_candidates_v1"),
    )
    parser.add_argument(
        "--group-split", type=Path, default=Path("reports/e3_loco_group_split.csv")
    )
    parser.add_argument(
        "--output", type=Path, default=Path("data/processed/cvat_loco_person_cart_v1")
    )
    parser.add_argument(
        "--report", type=Path, default=Path("reports/cvat_loco_person_cart_v1.md")
    )
    parser.add_argument("--time-bin-seconds", type=float, default=10.0)
    parser.add_argument("--negative-images", type=int, default=150)
    parser.add_argument("--images-per-package", type=int, default=500)
    parser.add_argument("--seed", type=int, default=42)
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


def normalized_group(group: str) -> str:
    """전체 풀의 실제 경로 접두사를 기존 LOCO split group ID와 맞춘다."""

    value = group.replace("\\", "/").strip("/")
    for prefix in ("dataset/dataset/", "dataset/"):
        if value.startswith(prefix):
            return value[len(prefix) :]
    return value


def parse_timestamp(path: Path) -> float | None:
    """LOCO 파일명에 저장된 초·밀리초 timestamp를 초 단위로 정규화한다."""

    value = path.stem.replace(",", ".")
    try:
        timestamp = float(value)
    except ValueError:
        return None
    while timestamp > 100_000_000_000:
        timestamp /= 1000
    return timestamp


def source_diversity(row: dict[str, str]) -> int:
    counts = json.loads(row["source_counts"])
    return sum(
        int(counts.get(source, 0)) > 0
        for source in ("current_yolo", "yoloe_visual", "grounding_dino")
    )


def representative_score(row: dict[str, str], class_name: str) -> tuple[int, int, int, int]:
    """같은 구간에서 모델 동의와 목표 객체 수가 많은 프레임을 우선한다."""

    target_count = int(row[f"candidate_{class_name}"])
    return (
        source_diversity(row),
        target_count,
        int(row["review_candidate_count"]),
        -int(row["sequence"]),
    )


def select_rows(
    rows: list[dict[str, str]], seconds: float, negative_count: int, seed: int
) -> list[dict[str, str]]:
    if seconds <= 0:
        raise ValueError("time-bin-seconds는 0보다 커야 합니다.")
    positives = [row for row in rows if int(row["review_candidate_count"]) > 0]
    negatives = [row for row in rows if int(row["review_candidate_count"]) == 0]

    # 한 구간 안에서 person과 cart가 서로 다른 프레임에 나타날 수 있으므로
    # 클래스별 대표를 각각 뽑은 뒤 sequence ID로 중복 제거한다.
    bins: dict[tuple[str, int | str, str], list[dict[str, str]]] = defaultdict(list)
    for row in positives:
        timestamp = parse_timestamp(Path(row["source_image_path"]))
        time_key: int | str = (
            math.floor(timestamp / seconds)
            if timestamp is not None
            else f"image_{row['sequence']}"
        )
        for class_name in ("cart", "person"):
            if int(row[f"candidate_{class_name}"]) > 0:
                bins[(row["normalized_group"], time_key, class_name)].append(row)

    selected: dict[str, dict[str, str]] = {}
    for (_, _, class_name), candidates in bins.items():
        best = max(candidates, key=lambda row: representative_score(row, class_name))
        best["selection_reason"] = (
            f"{class_name}_representative"
            if not best.get("selection_reason")
            else best["selection_reason"] + f"+{class_name}_representative"
        )
        selected[best["sequence"]] = best

    # DINO 단독 후보는 기존 모델·YOLOE가 놓친 사례일 수 있어 낮은 품질이어도
    # 모두 검수 대상에 포함한다. CVAT에서 오탐이면 삭제한다.
    for row in positives:
        counts = json.loads(row["source_counts"])
        model_sources = {
            source
            for source in ("current_yolo", "yoloe_visual", "grounding_dino")
            if int(counts.get(source, 0)) > 0
        }
        if model_sources == {"grounding_dino"}:
            row["selection_reason"] = (
                row.get("selection_reason", "") + "+dino_only"
            ).strip("+")
            selected[row["sequence"]] = row

    # 후보가 없는 장면은 그룹별 목록을 섞은 뒤 round-robin으로 한 장씩 뽑는다.
    # 특정 대형 시퀀스가 음성 검수 표본을 독점하지 않게 하기 위한 방식이다.
    by_group: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in negatives:
        by_group[row["normalized_group"]].append(row)
    rng = random.Random(seed)
    for group_rows in by_group.values():
        rng.shuffle(group_rows)
    negative_selected: list[dict[str, str]] = []
    position = 0
    groups = sorted(by_group)
    while len(negative_selected) < min(negative_count, len(negatives)):
        added = False
        for group in groups:
            if position < len(by_group[group]):
                row = by_group[group][position]
                row["selection_reason"] = "candidate_empty_audit"
                negative_selected.append(row)
                added = True
                if len(negative_selected) >= negative_count:
                    break
        if not added:
            break
        position += 1
    for row in negative_selected:
        selected[row["sequence"]] = row

    return sorted(
        selected.values(),
        key=lambda row: (
            row["split"],
            row["normalized_group"],
            parse_timestamp(Path(row["source_image_path"])) or float(row["sequence"]),
        ),
    )


def safe_stem(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._")
    return cleaned or "frame"


def package_batch(
    batch_number: int,
    rows: list[dict[str, str]],
    output: Path,
) -> dict[str, object]:
    """한 묶음의 이미지 ZIP, COCO, YOLO 1.1, 원본 대응표를 만든다."""

    stem = f"loco_person_cart_batch{batch_number:02d}"
    images_zip = output / f"{stem}_images.zip"
    yolo_zip = output / f"{stem}_annotations_yolo11.zip"
    coco_path = output / f"{stem}_annotations_coco.json"
    mapping_path = output / f"{stem}_mapping.csv"
    train_lines: list[str] = []
    mappings: list[dict[str, object]] = []
    coco_images: list[dict[str, object]] = []
    coco_annotations: list[dict[str, object]] = []
    annotation_id = 1

    with zipfile.ZipFile(images_zip, "w", compression=zipfile.ZIP_STORED) as image_zip, \
            zipfile.ZipFile(yolo_zip, "w", compression=zipfile.ZIP_DEFLATED) as annotation_zip:
        for frame, row in enumerate(rows, start=1):
            image_path = Path(row["pool_image_path"])
            label_path = Path(row["candidate_label_path"])
            base = f"{frame:06d}_loco_{int(row['sequence']):06d}_{safe_stem(image_path.stem)}"
            image_name = base + image_path.suffix.lower()
            image_zip.write(image_path, arcname=image_name)
            annotation_zip.write(label_path, arcname=f"obj_train_data/{base}.txt")
            train_lines.append(f"obj_train_data/{image_name}")
            with Image.open(image_path) as image:
                width, height = image.size
            coco_images.append(
                {"id": frame, "file_name": image_name, "width": width, "height": height}
            )
            for line in label_path.read_text(encoding="utf-8").splitlines():
                values = line.split()
                if len(values) != 5:
                    raise ValueError(f"YOLO 후보 형식 오류: {label_path}: {line}")
                class_id = int(float(values[0]))
                cx, cy, bw, bh = map(float, values[1:])
                pixel_width, pixel_height = bw * width, bh * height
                coco_annotations.append(
                    {
                        "id": annotation_id,
                        "image_id": frame,
                        "category_id": class_id + 1,
                        "bbox": [
                            (cx - bw / 2) * width,
                            (cy - bh / 2) * height,
                            pixel_width,
                            pixel_height,
                        ],
                        "area": pixel_width * pixel_height,
                        "iscrowd": 0,
                        "segmentation": [],
                    }
                )
                annotation_id += 1
            mappings.append(
                {
                    "cvat_frame_name": image_name,
                    "sequence": row["sequence"],
                    "split": row["split"],
                    "group": row["normalized_group"],
                    "selection_reason": row["selection_reason"],
                    "source_image_path": row["source_image_path"],
                    "source_candidate_label_path": row["candidate_label_path"],
                    "candidate_cart": row["candidate_cart"],
                    "candidate_person": row["candidate_person"],
                    "preserved_forklift": row["preserved_forklift"],
                    "preserved_palletjack": row["preserved_palletjack"],
                    "review_status": "needs_review",
                }
            )
        annotation_zip.writestr("obj.names", "\n".join(CLASSES) + "\n")
        annotation_zip.writestr("train.txt", "\n".join(train_lines) + "\n")
        annotation_zip.writestr(
            "obj.data",
            f"classes = {len(CLASSES)}\nnames = obj.names\ntrain = train.txt\nbackup = backup/\n",
        )

    coco_payload = {
        "info": {"description": "LOCO person/cart review candidates; not ground truth"},
        "licenses": [],
        "images": coco_images,
        "annotations": coco_annotations,
        "categories": [
            {"id": index + 1, "name": name, "supercategory": ""}
            for index, name in enumerate(CLASSES)
        ],
    }
    coco_path.write_text(json.dumps(coco_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    write_csv(mapping_path, mappings, list(mappings[0]))
    return {
        "batch": batch_number,
        "images": len(rows),
        "candidate_boxes": len(coco_annotations),
        "images_zip": str(images_zip),
        "yolo_zip": str(yolo_zip),
        "coco_json": str(coco_path),
        "mapping_csv": str(mapping_path),
    }


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    input_root = resolve(root, args.input)
    output = resolve(root, args.output)
    report_path = resolve(root, args.report)
    if output.exists():
        raise FileExistsError(f"기존 CVAT 패키지를 덮어쓰지 않습니다: {output}")
    rows = read_csv(input_root / "review_manifest.csv")
    if len(rows) != 5_593:
        raise ValueError(f"LOCO 후보 전체 5,593장과 다릅니다: {len(rows):,}")
    split_rows = read_csv(resolve(root, args.group_split))
    split_by_group = {row["group_id"]: row["split"] for row in split_rows}
    for row in rows:
        row["normalized_group"] = normalized_group(row["group"])
        if row["normalized_group"] not in split_by_group:
            raise ValueError(f"기존 LOCO split에 없는 촬영 그룹: {row['normalized_group']}")
        row["split"] = split_by_group[row["normalized_group"]]

    selected = select_rows(rows, args.time_bin_seconds, args.negative_images, args.seed)
    if len({row["sequence"] for row in selected}) != len(selected):
        raise AssertionError("선별 결과에 중복 sequence가 있습니다.")
    output.mkdir(parents=True)
    (output / "cvat_labels_raw.json").write_text(
        json.dumps(
            [{"name": name, "type": "rectangle", "attributes": []} for name in CLASSES],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    write_csv(output / "selected_manifest.csv", selected, list(selected[0]))
    packages: list[dict[str, object]] = []
    for start in range(0, len(selected), args.images_per_package):
        packages.append(
            package_batch(
                len(packages) + 1,
                selected[start : start + args.images_per_package],
                output,
            )
        )
    write_csv(output / "package_summary.csv", packages, list(packages[0]))

    reason_counts: dict[str, int] = defaultdict(int)
    for row in selected:
        for reason in row["selection_reason"].split("+"):
            reason_counts[reason] += 1
    split_counts = {
        split: sum(row["split"] == split for row in selected)
        for split in ("train", "valid", "test")
    }
    report = [
        "# LOCO person·cart CVAT 검수 패키지",
        "",
        "> 자동 후보는 정답이 아니며 모든 이미지는 CVAT 사람 검수 필요",
        "",
        "## 선별 결과",
        "",
        f"- 전체 후보 이미지: {len(rows):,}장",
        f"- person/cart 양성 후보 이미지: {sum(int(row['review_candidate_count']) > 0 for row in rows):,}장",
        f"- {args.time_bin_seconds:g}초 구간·클래스별 대표 + 음성 감사 표본: {len(selected):,}장",
        f"- 후보 없는 장면 감사 표본: {reason_counts['candidate_empty_audit']:,}장",
        f"- DINO 단독 후보 포함: {reason_counts['dino_only']:,}장",
        f"- 기존 split 유지: Train {split_counts['train']:,} / Validation {split_counts['valid']:,} / Test {split_counts['test']:,}",
        f"- CVAT 패키지: {len(packages)}개, 패키지당 최대 {args.images_per_package:,}장",
        "",
        "## 검수 기준",
        "",
        "- person: 서 있거나 걷는 사람뿐 아니라 지게차 탑승자도 별도 person 박스로 표시",
        "- cart: 바퀴가 달린 카트·롤 케이지·이동식 선반만 표시",
        "- cart 제외: 고정 선반, 바퀴 없는 stillage, 플라스틱 상자, palletjack",
        "- 기존 forklift·palletjack 박스도 누락·위치 오류가 있으면 수정",
        "- 틀린 자동 박스 삭제, 누락된 person/cart 직접 추가",
        "",
        "## CVAT 등록",
        "",
        "1. `cvat_labels_raw.json` 내용을 Labels의 Raw 입력에 사용",
        "2. 각 `*_images.zip`으로 Task 생성",
        "3. 같은 번호의 `*_annotations_coco.json`을 COCO 1.0으로 업로드",
        "4. 완료 후 Ultralytics YOLO Detection 1.0으로 export",
        "",
        "YOLO 1.1 ZIP도 제공하지만 COCO와 동시에 올리면 박스가 중복되므로 하나만 사용한다.",
    ]
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"선별 이미지: {len(selected):,}장")
    print(f"패키지: {len(packages)}개")
    print(f"보고서: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
