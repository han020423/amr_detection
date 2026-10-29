"""LOCO CVAT 검수본에서 지정한 palletjack 박스를 원본 위에 표시한다.

원본 LOCO의 ``pallet_truck`` 라벨과 CVAT 박스가 같아도 원본 자체가
잘못되었을 수 있다. 그래서 의심 ID를 실제 사진과 함께 확대해 판단한다.
이 스크립트는 원본 이미지와 CVAT 내보내기를 읽기만 하고 보고용 JPG만 만든다.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "data/processed/cvat_loco_remaining_1194"
OUTPUT = ROOT / "reports/figures/loco_palletjack_flagged"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("shape_ids", nargs="+", type=int)
    args = parser.parse_args()
    requested = set(args.shape_ids)
    raw = json.loads((PACKAGE / "loco_remaining_1194_reviewed_raw.json").read_text(encoding="utf-8"))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    found = set()
    for batch, task in enumerate(raw["tasks"], start=1):
        with (PACKAGE / f"loco_person_cart_batch{batch:02d}_mapping.csv").open(
            encoding="utf-8-sig", newline=""
        ) as stream:
            mapping = {row["cvat_frame_name"]: row for row in csv.DictReader(stream)}
        for shape in task["shapes"]:
            if shape["id"] not in requested:
                continue
            found.add(shape["id"])
            frame = task["frames"][shape["frame"]]
            source = Path(mapping[frame["name"]]["source_image_path"])
            with Image.open(source) as opened:
                picture = opened.convert("RGB")
            box = tuple(int(round(value)) for value in shape["points"])
            draw = ImageDraw.Draw(picture)
            draw.rectangle(box, outline="red", width=8)
            draw.text((box[0], max(0, box[1] - 22)), f"palletjack / shape {shape['id']}", fill="red", stroke_fill="white", stroke_width=2)
            picture.save(OUTPUT / f"task{task['task_id']}_shape{shape['id']}.jpg", quality=93)
            print(f"{shape['id']}\t{source}\t{box}")
    if missing := requested - found:
        raise SystemExit(f"Unknown shape IDs: {sorted(missing)}")


if __name__ == "__main__":
    main()
