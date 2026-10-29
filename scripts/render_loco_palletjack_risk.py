"""LOCO palletjack 의심 사례의 원본/검수 박스를 한 화면에 그린다.

이전 감사는 검수 박스와 원본 ``pallet_truck``의 일치 여부를 확인했다. 그러나
원본 annotation이 팔레트를 운반차로 잘못 지정했다면 그 감사만으로는 발견할 수
없다. 그래서 원본 ``pallet``과 검수 ``palletjack``이 크게 겹치는 박스와 원본
``pallet_truck``과 일치하지 않는 박스를 육안 확인 대상으로 추린다.

이 스크립트는 원본 이미지와 CVAT 결과를 읽기만 하고, 확인용 그림만 reports에
저장한다. 색상은 빨강=검수 palletjack, 노랑=원본 pallet, 청록=원본 pallet_truck.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from PIL import Image, ImageDraw

from audit_loco_reviewed_labels import (
    LOCO_ROOT,
    coco_bbox_to_xyxy,
    draw_preview,
    normalize_coco_path,
    source_to_coco_key,
)


ROOT = Path(__file__).resolve().parents[1]
INPUTS = (
    ROOT / "reports/loco_reviewed_palletjack_audit.csv",
    ROOT / "reports/loco_cart_person_v2_palletjack_audit.csv",
    ROOT / "reports/loco_remaining_1194_palletjack_audit.csv",
)
OUTPUT = ROOT / "reports/figures/loco_palletjack_risk_review"


def main() -> None:
    with (LOCO_ROOT / "loco-all-v1.json").open(encoding="utf-8") as stream:
        coco = json.load(stream)
    categories = {item["id"]: item["name"] for item in coco["categories"]}
    images = {normalize_coco_path(item["path"]): item for item in coco["images"]}
    objects: dict[int, dict[str, list[list[float]]]] = {}
    for annotation in coco["annotations"]:
        name = categories[annotation["category_id"]]
        if name not in {"pallet", "pallet_truck"}:
            continue
        image_boxes = objects.setdefault(annotation["image_id"], {})
        image_boxes.setdefault(name, []).append(coco_bbox_to_xyxy(annotation["bbox"]))

    candidates = []
    for audit in INPUTS:
        with audit.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                pallet_iou = float(row["max_original_pallet_iou"])
                truck_iou = float(row["max_original_pallet_truck_iou"])
                if pallet_iou >= 0.2 or truck_iou < 0.5:
                    candidates.append((pallet_iou, truck_iou, row))
    candidates.sort(key=lambda entry: (-entry[0], entry[1]))

    OUTPUT.mkdir(parents=True, exist_ok=True)
    for index, (pallet_iou, truck_iou, row) in enumerate(candidates, start=1):
        source = Path(row["source_image_path"])
        image_info = images[source_to_coco_key(source)]
        original = objects.get(image_info["id"], {})
        reviewed = [float(value) for value in row["reviewed_box_xyxy"].split()]
        output = OUTPUT / (
            f"{index:02d}_task{row['task_id']}_shape{row['shape_id']}_{source.name}"
        )
        draw_preview(
            source,
            output,
            reviewed,
            original.get("pallet", []),
            original.get("pallet_truck", []),
            f"task={row['task_id']} shape={row['shape_id']} "
            f"pallet_iou={pallet_iou:.2f} truck_iou={truck_iou:.2f}",
        )
        # 멀리 있는 작은 박스는 전체 이미지에서 구분하기 어렵다. 박스 주변을
        # 넉넉히 포함한 확대본을 별도로 저장해 실제 형상을 확인한다.
        with Image.open(source) as opened:
            zoom = opened.convert("RGB")
        x1, y1, x2, y2 = reviewed
        pad_x = max(100, (x2 - x1) * 1.5)
        pad_y = max(100, (y2 - y1) * 1.5)
        crop_box = (
            max(0, int(x1 - pad_x)),
            max(0, int(y1 - pad_y)),
            min(zoom.width, int(x2 + pad_x)),
            min(zoom.height, int(y2 + pad_y)),
        )
        cropped = zoom.crop(crop_box)
        scale = min(4.0, max(1.0, 900 / max(cropped.width, cropped.height)))
        cropped = cropped.resize(
            (int(cropped.width * scale), int(cropped.height * scale))
        )
        draw = ImageDraw.Draw(cropped)
        draw.rectangle(
            [
                (x1 - crop_box[0]) * scale,
                (y1 - crop_box[1]) * scale,
                (x2 - crop_box[0]) * scale,
                (y2 - crop_box[1]) * scale,
            ],
            outline=(255, 0, 0),
            width=5,
        )
        cropped.save(OUTPUT / f"{index:02d}_crop.jpg", quality=92)
        print(output)
    print(f"risk_boxes={len(candidates)}")


if __name__ == "__main__":
    main()
