"""CVAT에서 검수한 LOCO 라벨과 LOCO 원본 라벨을 좌표 기준으로 대조한다.

LOCO 원본에는 ``pallet``과 ``pallet_truck``이 서로 다른 클래스로 정의되어 있다.
현재 프로젝트의 최종 분류에서는 ``pallet_truck``만 ``palletjack``으로 이름을
통합하고, 단순 팔레트인 ``pallet``은 학습 대상에서 제외한다. 따라서 검수본의
``palletjack`` 박스가 원본 ``pallet`` 박스와 거의 같은 위치에 남아 있으면 단순
팔레트를 운반차로 잘못 분류했을 가능성이 있다.

이 스크립트는 원본 이미지, LOCO COCO JSON, CVAT 데이터를 절대 수정하지 않는다.
의심 박스 목록과 확인용 이미지만 reports 아래에 생성한다. 자동 삭제 전에 사람이
확인할 수 있도록 보수적인 기준을 사용한다.
"""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont


PROJECT_ROOT = Path(__file__).resolve().parents[1]
LOCO_ROOT = PROJECT_ROOT / "loco"
COCO_PATH = LOCO_ROOT / "loco-all-v1.json"
CVAT_EXPORT = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "cvat_exports"
    / "loco_person_cart_reviewed_raw.json"
)
MAPPING_ROOT = PROJECT_ROOT / "data" / "processed" / "cvat_loco_person_cart_v1"
REPORT_CSV = PROJECT_ROOT / "reports" / "loco_reviewed_palletjack_audit.csv"
SUMMARY_JSON = PROJECT_ROOT / "reports" / "loco_reviewed_label_summary.json"
PREVIEW_ROOT = PROJECT_ROOT / "reports" / "figures" / "loco_palletjack_audit"

FINAL_CLASSES = ("AMR", "cart", "forklift", "palletjack", "person")
TASK_TO_MAPPING = {
    5: "loco_person_cart_batch01_mapping.csv",
    6: "loco_person_cart_batch02_mapping.csv",
    7: "loco_person_cart_batch03_mapping.csv",
}


def box_iou(box_a: list[float], box_b: list[float]) -> float:
    """두 ``[x1, y1, x2, y2]`` 박스의 IoU를 계산한다."""

    left = max(box_a[0], box_b[0])
    top = max(box_a[1], box_b[1])
    right = min(box_a[2], box_b[2])
    bottom = min(box_a[3], box_b[3])
    intersection = max(0.0, right - left) * max(0.0, bottom - top)
    if intersection <= 0:
        return 0.0
    area_a = max(0.0, box_a[2] - box_a[0]) * max(0.0, box_a[3] - box_a[1])
    area_b = max(0.0, box_b[2] - box_b[0]) * max(0.0, box_b[3] - box_b[1])
    union = area_a + area_b - intersection
    return intersection / union if union > 0 else 0.0


def coco_bbox_to_xyxy(bbox: list[float]) -> list[float]:
    """COCO의 ``[x, y, width, height]``를 모서리 좌표로 바꾼다."""

    x, y, width, height = map(float, bbox)
    return [x, y, x + width, y + height]


def normalize_coco_path(path: str) -> str:
    """Windows/JSON 경로 구분자 차이를 없애 비교 가능한 키를 만든다."""

    return path.replace("\\", "/").lstrip("/").casefold()


def source_to_coco_key(source: Path) -> str:
    """실제 LOCO 파일 경로를 ``loco-all-v1.json``의 path 형식으로 변환한다.

    배포 압축을 풀면 실제 파일은 ``loco/dataset/dataset/subset-*``에 있지만
    JSON은 ``/dataset/subset-*``로 기록되어 있어 중복된 dataset 한 단계를
    제거해야 한다.
    """

    relative = source.resolve().relative_to(LOCO_ROOT.resolve())
    parts = list(relative.parts)
    if len(parts) >= 2 and parts[0].casefold() == parts[1].casefold() == "dataset":
        parts.pop(0)
    return normalize_coco_path(Path(*parts).as_posix())


def read_mapping(path: Path) -> dict[str, dict[str, str]]:
    """CVAT 프레임 이름을 원본 경로와 split 정보에 연결한다."""

    with path.open(newline="", encoding="utf-8-sig") as stream:
        return {row["cvat_frame_name"]: row for row in csv.DictReader(stream)}


def draw_preview(
    source: Path,
    output: Path,
    reviewed_box: list[float],
    pallet_boxes: list[list[float]],
    truck_boxes: list[list[float]],
    title: str,
) -> None:
    """의심 박스와 두 원본 클래스를 한 이미지에 겹쳐 저장한다."""

    with Image.open(source) as opened:
        image = opened.convert("RGB")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default()

    # 빨강: 최종 검수 palletjack, 노랑: 원본 pallet, 청록: 원본 pallet_truck
    for box in pallet_boxes:
        draw.rectangle(box, outline=(255, 215, 0), width=4)
    for box in truck_boxes:
        draw.rectangle(box, outline=(0, 220, 220), width=4)
    draw.rectangle(reviewed_box, outline=(255, 40, 40), width=5)
    draw.rectangle((5, 5, min(image.width - 5, 760), 58), fill=(0, 0, 0))
    draw.text((12, 10), title, fill=(255, 255, 255), font=font)
    draw.text(
        (12, 32),
        "red=reviewed palletjack / yellow=LOCO pallet / cyan=LOCO pallet_truck",
        fill=(255, 255, 255),
        font=font,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output, quality=92)


def main() -> None:
    """검수본 통계, pallet/palletjack 충돌 목록, 확인용 이미지를 생성한다."""

    with COCO_PATH.open(encoding="utf-8") as stream:
        coco = json.load(stream)
    with CVAT_EXPORT.open(encoding="utf-8") as stream:
        exported = json.load(stream)

    category_name = {item["id"]: item["name"] for item in coco["categories"]}
    image_by_key = {
        normalize_coco_path(item["path"]): item for item in coco["images"]
    }
    boxes_by_image: dict[int, dict[str, list[list[float]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for annotation in coco["annotations"]:
        name = category_name.get(annotation["category_id"], "")
        if name in {"pallet", "pallet_truck"}:
            boxes_by_image[annotation["image_id"]][name].append(
                coco_bbox_to_xyxy(annotation["bbox"])
            )

    class_counts: Counter[tuple[str, str]] = Counter()
    image_counts: Counter[str] = Counter()
    palletjack_total = 0
    rows: list[dict[str, Any]] = []

    for task in exported["tasks"]:
        task_id = int(task["task_id"])
        mapping = read_mapping(MAPPING_ROOT / TASK_TO_MAPPING[task_id])
        # 박스가 하나도 없는 정상 배경 이미지도 데이터셋 이미지 수에 포함해야 한다.
        # shape를 기준으로 세면 음성 이미지가 빠지므로 mapping 전체를 센다.
        for mapping_row in mapping.values():
            image_counts[mapping_row["split"]] += 1
        labels = {int(label["id"]): label["name"] for label in task["labels"]}
        frames = task["frames"]

        for shape in task["shapes"]:
            frame_index = int(shape["frame"])
            frame_name = frames[frame_index]["name"]
            row = mapping[frame_name]
            split = row["split"]
            label = labels[int(shape["label_id"])]
            class_counts[(split, label)] += 1
            if label != "palletjack" or shape["type"] != "rectangle":
                continue

            palletjack_total += 1
            source = Path(row["source_image_path"])
            coco_info = image_by_key.get(source_to_coco_key(source))
            if coco_info is None:
                raise KeyError(f"COCO images에서 원본을 찾지 못함: {source}")
            original = boxes_by_image[int(coco_info["id"])]
            reviewed_box = list(map(float, shape["points"][:4]))
            pallet_ious = [box_iou(reviewed_box, box) for box in original["pallet"]]
            truck_ious = [box_iou(reviewed_box, box) for box in original["pallet_truck"]]
            max_pallet_iou = max(pallet_ious, default=0.0)
            max_truck_iou = max(truck_ious, default=0.0)

            # 단순 pallet과 절반 이상 일치하면서 실제 pallet_truck과는 거의 겹치지
            # 않는 경우만 'likely_pallet_error'로 잡아 자동 과검출을 줄인다.
            if max_pallet_iou >= 0.50 and max_truck_iou < 0.20:
                status = "likely_pallet_error"
            elif max_truck_iou >= 0.50:
                status = "confirmed_pallet_truck"
            elif max_pallet_iou >= 0.30 and max_pallet_iou > max_truck_iou:
                status = "manual_review"
            else:
                status = "new_or_changed_box"

            rows.append(
                {
                    "status": status,
                    "task_id": task_id,
                    "shape_id": shape["id"],
                    "split": split,
                    "cvat_frame_name": frame_name,
                    "source_image_path": str(source),
                    "reviewed_box_xyxy": " ".join(f"{value:.2f}" for value in reviewed_box),
                    "max_original_pallet_iou": f"{max_pallet_iou:.6f}",
                    "max_original_pallet_truck_iou": f"{max_truck_iou:.6f}",
                    "original_pallet_count": len(original["pallet"]),
                    "original_pallet_truck_count": len(original["pallet_truck"]),
                }
            )

    rows.sort(
        key=lambda row: (
            0 if row["status"] == "likely_pallet_error" else 1,
            -float(row["max_original_pallet_iou"]),
            row["cvat_frame_name"],
        )
    )
    REPORT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with REPORT_CSV.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    status_counts = Counter(row["status"] for row in rows)
    preview_count = 0
    for row in rows:
        if row["status"] not in {
            "likely_pallet_error",
            "manual_review",
            "new_or_changed_box",
        }:
            continue
        source = Path(row["source_image_path"])
        coco_info = image_by_key[source_to_coco_key(source)]
        original = boxes_by_image[int(coco_info["id"])]
        reviewed_box = [float(value) for value in row["reviewed_box_xyxy"].split()]
        output = PREVIEW_ROOT / f"{row['status']}_{int(row['shape_id']):06d}_{source.name}"
        draw_preview(
            source,
            output,
            reviewed_box,
            original["pallet"],
            original["pallet_truck"],
            (
                f"{row['status']} pallet_iou={row['max_original_pallet_iou']} "
                f"truck_iou={row['max_original_pallet_truck_iou']}"
            ),
        )
        row["preview_path"] = str(output)
        preview_count += 1

    summary = {
        "source_cvat_export": str(CVAT_EXPORT),
        "source_loco_annotation": str(COCO_PATH),
        "images_by_split": dict(sorted(image_counts.items())),
        "annotations_by_split_and_class": {
            split: {
                label: class_counts[(split, label)] for label in FINAL_CLASSES
            }
            for split in ("train", "valid", "test")
        },
        "total_annotations": sum(class_counts.values()),
        "palletjack_annotations": palletjack_total,
        "palletjack_audit_status": dict(sorted(status_counts.items())),
        "preview_images": preview_count,
        "rule": {
            "likely_pallet_error": "original pallet IoU >= 0.50 and original pallet_truck IoU < 0.20",
            "manual_review": "original pallet IoU >= 0.30 and pallet IoU > pallet_truck IoU",
        },
    }
    with SUMMARY_JSON.open("w", encoding="utf-8") as stream:
        json.dump(summary, stream, ensure_ascii=False, indent=2)

    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"audit_csv={REPORT_CSV}")
    print(f"preview_root={PREVIEW_ROOT}")


if __name__ == "__main__":
    main()
