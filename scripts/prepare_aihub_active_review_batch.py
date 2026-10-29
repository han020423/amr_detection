"""AI-Hub 전체 후보에서 중복을 줄인 600장 Active Learning 검수 묶음을 만든다.

전체 후보를 순서대로 검수하지 않는다. 최신 Seed가 약한 희소 클래스,
사람, 팔레트, 빈 후보 이미지를 목적별로 나누고 기존 시퀀스 split 비율을 유지해
600장을 선별한다. 같은 주행 영상의 거의 같은 프레임이 반복되지 않도록 기본
225 frame(45 fps 기준 약 5초) 간격을 적용한다.

선별 결과는 CVAT용 이미지 ZIP과 COCO/YOLO 후보 annotation으로 패키징한다.
후보는 여전히 ``needs_review``이며 이 스크립트는 원본과 기존 검수본을 수정하거나
학습 데이터를 만들지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml
from PIL import Image


SPLIT_BUCKET_TARGETS = {
    "train": {"rare": 200, "person": 67, "pallet": 66, "empty": 67},
    "valid": {"rare": 50, "person": 16, "pallet": 17, "empty": 17},
    "test": {"rare": 50, "person": 17, "pallet": 17, "empty": 16},
}
RARE_CLASSES = ("AMR", "palletjack", "forklift", "cart")


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="AI-Hub Active Learning 600장 패키지")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/processed/final_six_class/aihub_full_candidates_v2_hybrid"),
    )
    parser.add_argument(
        "--group-split",
        type=Path,
        default=Path("data/processed/aihub_seed_v5/group_split.csv"),
    )
    parser.add_argument(
        "--config", type=Path, default=Path("configs/taxonomy_addverb_v2_no_ladder.yaml")
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/cvat_aihub_active_batch2_600"),
    )
    parser.add_argument(
        "--batch-name",
        default="aihub_active_batch2",
        help="출력 파일명과 CVAT 안내문에 사용할 영문 묶음 이름",
    )
    parser.add_argument(
        "--exclude-mapping",
        type=Path,
        action="append",
        default=[
            Path(
                "data/processed/cvat_aihub_active_batch1_600/"
                "aihub_active_batch1_mapping.csv"
            )
        ],
        help="이미 검수한 source_image_path를 제외할 mapping CSV. 여러 번 지정 가능",
    )
    parser.add_argument("--min-frame-gap", type=int, default=225)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def frame_number(image_key: str) -> int:
    """실제 AI-Hub 파일명의 ``frame_숫자``를 시간 간격 비교에 사용한다."""

    match = re.search(r"frame_(\d+)$", image_key)
    if not match:
        raise ValueError(f"AI-Hub frame 번호를 읽지 못했습니다: {image_key}")
    return int(match.group(1))


def confidence_band(value: float) -> str:
    """확실한 후보와 불확실한 후보가 모두 검수되도록 세 구간으로 나눈다."""

    if value >= 0.50:
        return "high"
    if value >= 0.15:
        return "medium"
    return "low"


def add_prediction_summary(
    rows: list[dict[str, Any]], details: list[dict[str, str]]
) -> None:
    """박스 상세 CSV를 이미지별 클래스 최고 confidence로 집계한다."""

    maximums: dict[str, dict[str, float]] = defaultdict(dict)
    for detail in details:
        name = detail["class_name"]
        score = float(detail["confidence"])
        maximums[detail["image_key"]][name] = max(
            score, maximums[detail["image_key"]].get(name, 0.0)
        )
    for row in rows:
        row["frame_number"] = frame_number(row["image_key"])
        for name in ("AMR", "cart", "forklift", "pallet", "palletjack", "person"):
            row[f"max_conf_{name}"] = maximums[row["image_key"]].get(name, 0.0)


def can_select(
    row: dict[str, Any], selected_frames: dict[str, list[int]], min_gap: int
) -> bool:
    """동일 시퀀스에서 이미 뽑은 프레임과 최소 시간 간격을 보장한다."""

    frame = int(row["frame_number"])
    return all(abs(frame - old) >= min_gap for old in selected_frames[row["sequence"]])


def balanced_take(
    candidates: list[dict[str, Any]],
    count: int,
    selection_bucket: str,
    selection_reason: str,
    selected: dict[str, dict[str, Any]],
    selected_frames: dict[str, list[int]],
    rng: random.Random,
    min_gap: int,
    confidence_field: str | None,
) -> int:
    """시퀀스와 confidence 구간을 섞어 지정 수만큼 고른다.

    한 시퀀스의 긴 영상이 묶음을 독점하지 않도록 시퀀스를 순환한다. 모델 후보는
    high 40%, medium 30%, low 30%를 목표로 해 쉬운 정답뿐 아니라 학습 가치가
    큰 경계 사례도 포함한다. 후보가 부족할 때만 구간 목표를 넘겨 채운다.
    """

    available = [row for row in candidates if row["image_key"] not in selected]
    rng.shuffle(available)
    if confidence_field:
        by_band = {
            band: [
                row
                for row in available
                if confidence_band(float(row[confidence_field])) == band
            ]
            for band in ("high", "medium", "low")
        }
        band_targets = {
            "high": round(count * 0.40),
            "medium": round(count * 0.30),
        }
        band_targets["low"] = count - sum(band_targets.values())
    else:
        by_band = {"all": available}
        band_targets = {"all": count}

    def take_from(pool: list[dict[str, Any]], needed: int) -> int:
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in pool:
            groups[row["sequence"]].append(row)
        sequences = list(groups)
        rng.shuffle(sequences)
        taken = 0
        while taken < needed:
            progressed = False
            # 현재까지 적게 선택된 시퀀스를 먼저 순회해 장소 편향을 줄인다.
            sequences.sort(key=lambda seq: len(selected_frames[seq]))
            for sequence in sequences:
                while groups[sequence]:
                    row = groups[sequence].pop()
                    if row["image_key"] in selected:
                        continue
                    if not can_select(row, selected_frames, min_gap):
                        continue
                    row["selection_bucket"] = selection_bucket
                    row["selection_reason"] = selection_reason
                    selected[row["image_key"]] = row
                    selected_frames[sequence].append(int(row["frame_number"]))
                    taken += 1
                    progressed = True
                    break
                if taken >= needed:
                    break
            if not progressed:
                break
        return taken

    total = 0
    for band, target in band_targets.items():
        total += take_from(by_band[band], target)
    if total < count:
        total += take_from(available, count - total)
    return total


def select_split(
    split: str,
    rows: list[dict[str, Any]],
    targets: dict[str, int],
    selected: dict[str, dict[str, Any]],
    selected_frames: dict[str, list[int]],
    rng: random.Random,
    min_gap: int,
) -> None:
    """한 split에서 rare/person/pallet/empty 목표 수를 정확히 채운다."""

    split_rows = [row for row in rows if row["assigned_split"] == split]
    rare_rows = [
        row
        for row in split_rows
        if any(int(row[f"candidate_{name}"]) > 0 for name in RARE_CLASSES)
        and int(row["candidate_count"]) <= 20
    ]

    # AMR 후보는 매우 적지만 이전 검수 프레임과 가까우면 같은 장면을 반복해서
    # 보는 셈이다. 따라서 AMR도 최소 프레임 간격을 지키고, 제외된 수량은 아래
    # rare_fill에서 다른 희소 클래스 장면으로 보충한다.
    rare_before = len(selected)
    amr_rows = [row for row in rare_rows if int(row["candidate_AMR"]) > 0]
    for row in amr_rows:
        if (
            row["image_key"] not in selected
            and len(selected) - rare_before < targets["rare"]
            and can_select(row, selected_frames, min_gap)
        ):
            row["selection_bucket"] = "rare"
            row["selection_reason"] = "AMR_all_candidates"
            selected[row["image_key"]] = row
            selected_frames[row["sequence"]].append(int(row["frame_number"]))

    remaining = targets["rare"] - (len(selected) - rare_before)
    subtype_targets = {
        "palletjack": remaining // 3,
        "forklift": remaining // 3,
    }
    subtype_targets["cart"] = remaining - sum(subtype_targets.values())
    for name in ("palletjack", "forklift", "cart"):
        pool = [row for row in rare_rows if int(row[f"candidate_{name}"]) > 0]
        balanced_take(
            pool,
            subtype_targets[name],
            "rare",
            name,
            selected,
            selected_frames,
            rng,
            min_gap,
            f"max_conf_{name}",
        )
    # 다중 클래스 겹침이나 간격 제약으로 부족하면 희소 클래스 전체에서 보충한다.
    rare_taken = len(selected) - rare_before
    if rare_taken < targets["rare"]:
        balanced_take(
            rare_rows,
            targets["rare"] - rare_taken,
            "rare",
            "rare_fill",
            selected,
            selected_frames,
            rng,
            min_gap,
            "max_conf_cart",
        )

    # person은 신뢰할 수 있는 원본 person 보존 장면과 모델만 찾은 장면을 절반씩
    # 확인한다. 전자는 박스 품질, 후자는 새 탐지의 오탐 여부를 확인하는 목적이다.
    person_before = len(selected)
    person_pool = [
        row
        for row in split_rows
        if int(row["candidate_person"]) > 0
        and not any(int(row[f"candidate_{name}"]) > 0 for name in RARE_CLASSES)
        and int(row["candidate_count"]) <= 20
    ]
    original_person = [row for row in person_pool if int(row["original_person_count"]) > 0]
    model_only_person = [row for row in person_pool if int(row["original_person_count"]) == 0]
    first_half = targets["person"] // 2
    balanced_take(
        original_person, first_half, "person", "original_person", selected,
        selected_frames, rng, min_gap, "max_conf_person"
    )
    balanced_take(
        model_only_person, targets["person"] - first_half, "person", "model_person",
        selected, selected_frames, rng, min_gap, "max_conf_person"
    )
    person_taken = len(selected) - person_before
    if person_taken < targets["person"]:
        balanced_take(
            person_pool, targets["person"] - person_taken, "person", "person_fill",
            selected, selected_frames, rng, min_gap, "max_conf_person"
        )

    # pallet은 이미 전체 후보의 81%이므로 다른 클래스를 포함하지 않는 장면만
    # 제한적으로 선택한다. pallet 수가 많은 장면의 검수 부담도 20개 이하로 제한한다.
    pallet_pool = [
        row
        for row in split_rows
        if int(row["candidate_pallet"]) > 0
        and int(row["candidate_person"]) == 0
        and not any(int(row[f"candidate_{name}"]) > 0 for name in RARE_CLASSES)
        and int(row["candidate_count"]) <= 20
    ]
    pallet_taken = balanced_take(
        pallet_pool, targets["pallet"], "pallet", "pallet_only", selected,
        selected_frames, rng, min_gap, "max_conf_pallet"
    )

    # 빈 후보는 실제 배경뿐 아니라 모델이 모든 대상 객체를 놓친 hard negative일 수
    # 있다. 반드시 전 화면을 확인하도록 별도 100장을 포함한다.
    empty_pool = [row for row in split_rows if int(row["candidate_count"]) == 0]
    empty_taken = balanced_take(
        empty_pool, targets["empty"], "empty", "no_candidate_full_review", selected,
        selected_frames, rng, min_gap, None
    )

    actual = {
        bucket: sum(
            row["assigned_split"] == split and row["selection_bucket"] == bucket
            for row in selected.values()
        )
        for bucket in targets
    }
    if actual != targets:
        raise ValueError(
            f"{split} 선별 목표를 채우지 못했습니다: target={targets}, actual={actual}, "
            f"pallet_take={pallet_taken}, empty_take={empty_taken}"
        )


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        # 원본 manifest의 추적용 열은 계속 메모리에 보존하되, 용도별 CSV에는
        # 명시한 열만 기록한다. 그래야 패키지 mapping과 통계 파일이 불필요하게
        # 넓어지지 않는다.
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def package_for_cvat(
    rows: list[dict[str, Any]], output: Path, classes: list[str], batch_name: str
) -> list[dict[str, Any]]:
    """600장 이미지와 같은 이름의 후보 라벨을 CVAT 가져오기 형식으로 묶는다."""

    image_zip = output / f"{batch_name}_images_600.zip"
    yolo_zip = output / f"{batch_name}_annotations_yolo11.zip"
    coco_path = output / f"{batch_name}_annotations_coco.json"
    mapping_rows: list[dict[str, Any]] = []
    coco_images: list[dict[str, Any]] = []
    coco_annotations: list[dict[str, Any]] = []
    train_lines: list[str] = []
    annotation_id = 1

    with zipfile.ZipFile(image_zip, "w", compression=zipfile.ZIP_STORED) as images, \
            zipfile.ZipFile(yolo_zip, "w", compression=zipfile.ZIP_DEFLATED) as labels:
        for index, row in enumerate(rows, start=1):
            image_path = Path(row["image_path"])
            label_path = Path(row["candidate_label_path"])
            name = f"{index:06d}_aihub__{row['image_key']}.jpg"
            images.write(image_path, arcname=name)
            labels.write(label_path, arcname=f"obj_train_data/{Path(name).stem}.txt")
            train_lines.append(f"obj_train_data/{name}")
            with Image.open(image_path) as image:
                width, height = image.size
            coco_images.append(
                {"id": index, "file_name": name, "width": width, "height": height}
            )
            for line in label_path.read_text(encoding="utf-8").splitlines():
                class_id, cx, cy, bw, bh = line.split()
                class_id_int = int(class_id)
                cx_f, cy_f, bw_f, bh_f = map(float, (cx, cy, bw, bh))
                pixel_width, pixel_height = bw_f * width, bh_f * height
                x, y = (cx_f - bw_f / 2) * width, (cy_f - bh_f / 2) * height
                coco_annotations.append(
                    {
                        "id": annotation_id,
                        "image_id": index,
                        "category_id": class_id_int + 1,
                        "bbox": [x, y, pixel_width, pixel_height],
                        "area": pixel_width * pixel_height,
                        "iscrowd": 0,
                        "segmentation": [],
                    }
                )
                annotation_id += 1
            mapping_rows.append(
                {
                    "cvat_frame_name": name,
                    "assigned_split": row["assigned_split"],
                    "selection_bucket": row["selection_bucket"],
                    "selection_reason": row["selection_reason"],
                    "sequence": row["sequence"],
                    "frame_number": row["frame_number"],
                    "source_image_path": row["image_path"],
                    "source_candidate_label_path": row["candidate_label_path"],
                    "candidate_count": row["candidate_count"],
                    "review_status": "needs_review",
                }
            )
        labels.writestr("obj.names", "\n".join(classes) + "\n")
        labels.writestr("train.txt", "\n".join(train_lines) + "\n")
        labels.writestr(
            "obj.data",
            f"classes = {len(classes)}\nnames = obj.names\ntrain = train.txt\nbackup = backup/\n",
        )

    coco_path.write_text(
        json.dumps(
            {
                "info": {"description": f"AI-Hub {batch_name} needs_review"},
                "licenses": [],
                "images": coco_images,
                "annotations": coco_annotations,
                "categories": [
                    {"id": index + 1, "name": name, "supercategory": ""}
                    for index, name in enumerate(classes)
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    return mapping_rows


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    input_root = resolve(root, args.input)
    output = resolve(root, args.output)
    output.mkdir(parents=True, exist_ok=True)

    config = yaml.safe_load(resolve(root, args.config).read_text(encoding="utf-8"))
    classes_by_id = {int(key): str(value) for key, value in config["classes"].items()}
    classes = [classes_by_id[index] for index in range(len(classes_by_id))]
    rows: list[dict[str, Any]] = read_csv(input_root / "review_manifest.csv")
    details = read_csv(input_root / "candidate_details.csv")
    add_prediction_summary(rows, details)

    # 이전 CVAT 묶음에서 이미 사람이 확인한 원본 경로는 다시 뽑지 않는다.
    # 또한 같은 주행 구간의 인접 프레임을 새 묶음에서 다시 보지 않도록 이전
    # sequence/frame도 간격 검사에 넣는다. 이 두 검사는 검수 시간 중복을 막는
    # 핵심 장치이므로 mapping 파일이 없거나 필드가 다르면 조용히 넘어가지 않는다.
    excluded_paths: set[str] = set()
    previous_frames: dict[str, list[int]] = defaultdict(list)
    for mapping_arg in args.exclude_mapping:
        mapping_path = resolve(root, mapping_arg)
        if not mapping_path.is_file():
            raise FileNotFoundError(f"기존 검수 mapping이 없습니다: {mapping_path}")
        for reviewed in read_csv(mapping_path):
            excluded_paths.add(str(Path(reviewed["source_image_path"]).resolve()).casefold())
            previous_frames[reviewed["sequence"]].append(int(reviewed["frame_number"]))
    before_exclusion = len(rows)
    rows = [
        row
        for row in rows
        if str(Path(row["image_path"]).resolve()).casefold() not in excluded_paths
    ]
    excluded_count = before_exclusion - len(rows)
    if excluded_count != len(excluded_paths):
        raise ValueError(
            "기존 검수 이미지 제외 수가 mapping과 다릅니다: "
            f"mapping={len(excluded_paths)}, 후보에서 제외={excluded_count}"
        )

    sequence_splits = {
        row["sequence"]: row["split"] for row in read_csv(resolve(root, args.group_split))
    }
    for row in rows:
        if row["sequence"] not in sequence_splits:
            raise ValueError(f"split이 없는 시퀀스: {row['sequence']}")
        row["assigned_split"] = sequence_splits[row["sequence"]]

    selected: dict[str, dict[str, Any]] = {}
    selected_frames: dict[str, list[int]] = defaultdict(list)
    for sequence, frames in previous_frames.items():
        selected_frames[sequence].extend(frames)
    rng = random.Random(args.seed)
    for split, targets in SPLIT_BUCKET_TARGETS.items():
        select_split(
            split, rows, targets, selected, selected_frames, rng, args.min_frame_gap
        )
    if len(selected) != 600:
        raise ValueError(f"600장이 아닌 {len(selected)}장이 선택됐습니다.")

    # CVAT의 100장 Job마다 특정 클래스만 몰리지 않도록 고정 seed로 섞는다.
    ordered = list(selected.values())
    rng.shuffle(ordered)
    mapping_rows = package_for_cvat(ordered, output, classes, args.batch_name)
    write_csv(output / f"{args.batch_name}_mapping.csv", mapping_rows, list(mapping_rows[0]))

    selection_fields = [
        "assigned_split", "selection_bucket", "selection_reason", "source_split",
        "sequence", "frame_number", "image_key", "image_path", "candidate_label_path",
        "candidate_count", "candidate_AMR", "candidate_cart", "candidate_forklift",
        "candidate_pallet", "candidate_palletjack", "candidate_person",
        "max_conf_AMR", "max_conf_cart", "max_conf_forklift", "max_conf_pallet",
        "max_conf_palletjack", "max_conf_person", "review_status",
    ]
    write_csv(output / "selection_manifest.csv", ordered, selection_fields)

    statistics: list[dict[str, Any]] = []
    for split in ("train", "valid", "test"):
        for bucket in ("rare", "person", "pallet", "empty"):
            statistics.append(
                {
                    "statistic": "image_bucket",
                    "split": split,
                    "name": bucket,
                    "count": sum(
                        row["assigned_split"] == split
                        and row["selection_bucket"] == bucket
                        for row in ordered
                    ),
                }
            )
    for name in classes:
        statistics.append(
            {
                "statistic": "candidate_box",
                "split": "all",
                "name": name,
                "count": sum(int(row[f"candidate_{name}"]) for row in ordered),
            }
        )
    write_csv(
        output / "selection_statistics.csv",
        statistics,
        ["statistic", "split", "name", "count"],
    )
    (output / "cvat_labels_raw.json").write_text(
        json.dumps(
            [{"name": name, "type": "rectangle", "attributes": []} for name in classes],
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    guide = [
        f"# AI-Hub {args.batch_name} CVAT 검수",
        "",
        f"- 이미지: `{args.batch_name}_images_600.zip`",
        f"- 권장 annotation: `{args.batch_name}_annotations_coco.json` (COCO 1.0)",
        f"- 대체 annotation: `{args.batch_name}_annotations_yolo11.zip` (YOLO 1.1)",
        "- 클래스: AMR, cart, forklift, pallet, palletjack, person",
        "- Task 생성 시 Job/segment size를 100으로 지정해 6개 Job으로 나눔",
        "- 맞는 박스 유지, 오탐 삭제, 클래스·위치 수정, 누락 객체 추가",
        "- 빈 후보 100장은 실제 객체 누락 여부를 전체 화면에서 확인",
        "- 검수 완료 후 Ultralytics YOLO Detection 1.0으로 export",
        "",
        "모든 후보는 검수 전이며 Ground Truth가 아니다.",
    ]
    (output / "CVAT_REVIEW_GUIDE.md").write_text("\n".join(guide) + "\n", encoding="utf-8")

    candidate_boxes = sum(int(row["candidate_count"]) for row in ordered)
    print(f"기존 검수 제외: {excluded_count:,}장")
    print(f"선별 완료: {len(ordered):,}장, 후보 박스 {candidate_boxes:,}개")
    for split in ("train", "valid", "test"):
        print(
            f"{split}: "
            + ", ".join(
                f"{bucket}={sum(r['assigned_split'] == split and r['selection_bucket'] == bucket for r in ordered)}"
                for bucket in ("rare", "person", "pallet", "empty")
            )
        )
    print(f"완료: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
