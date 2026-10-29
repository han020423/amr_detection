"""최근 LOCO CVAT 검수본에서 palletjack 확대 표본을 만든다.

원본 클래스와의 좌표 일치만으로는 실제 물체를 판정할 수 없다. 따라서 Task
11~13의 palletjack 박스에서 재현 가능한 난수 표본을 뽑아 주변 장면과 함께
육안 확인한다. CVAT 데이터와 원본 이미지는 읽기만 한다.
"""

from __future__ import annotations

import csv
import argparse
import json
import random
from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "data/processed/cvat_loco_remaining_1194"
OUTPUT = ROOT / "reports/figures/loco_palletjack_random_review"
SEED = 42
SAMPLE_PER_TASK = 20
TILE = 400


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--full", action="store_true", help="Task 11~13의 모든 palletjack 박스를 확인용 시트로 출력")
    args = parser.parse_args()
    raw = json.loads((PACKAGE / "loco_remaining_1194_reviewed_raw.json").read_text(encoding="utf-8"))
    rng = random.Random(SEED)
    output = ROOT / "reports/figures/loco_palletjack_full_review" if args.full else OUTPUT
    output.mkdir(parents=True, exist_ok=True)
    rows = []
    for batch, task in enumerate(raw["tasks"], start=1):
        with (PACKAGE / f"loco_person_cart_batch{batch:02d}_mapping.csv").open(
            encoding="utf-8-sig", newline=""
        ) as stream:
            mapping = {row["cvat_frame_name"]: row for row in csv.DictReader(stream)}
        label = next(item["id"] for item in task["labels"] if item["name"] == "palletjack")
        shapes = [shape for shape in task["shapes"] if shape["label_id"] == label]
        selected = sorted(shapes, key=lambda shape: (shape["frame"], shape["id"])) if args.full else rng.sample(shapes, min(SAMPLE_PER_TASK, len(shapes)))
        canvas = Image.new("RGB", (5 * TILE, 4 * TILE), "white")
        for index, shape in enumerate(selected):
            if args.full and index > 0 and index % 20 == 0:
                canvas.save(output / f"task{task['task_id']}_page{(index - 1) // 20 + 1:02d}.jpg", quality=90)
                canvas = Image.new("RGB", (5 * TILE, 4 * TILE), "white")
            frame = task["frames"][shape["frame"]]
            source = Path(mapping[frame["name"]]["source_image_path"])
            with Image.open(source) as opened:
                image = opened.convert("RGB")
            x1, y1, x2, y2 = [float(value) for value in shape["points"]]
            width, height = x2 - x1, y2 - y1
            pad = max(60.0, max(width, height) * 0.65)
            crop_box = (
                max(0, int(x1 - pad)),
                max(0, int(y1 - pad)),
                min(image.width, int(x2 + pad)),
                min(image.height, int(y2 + pad)),
            )
            crop = image.crop(crop_box)
            scale = min((TILE - 10) / crop.width, (TILE - 35) / crop.height)
            crop = crop.resize((int(crop.width * scale), int(crop.height * scale)))
            tile = Image.new("RGB", (TILE, TILE), "#eeeeee")
            offset_x = (TILE - crop.width) // 2
            offset_y = 30 + (TILE - 30 - crop.height) // 2
            tile.paste(crop, (offset_x, offset_y))
            box = [
                offset_x + (x1 - crop_box[0]) * scale,
                offset_y + (y1 - crop_box[1]) * scale,
                offset_x + (x2 - crop_box[0]) * scale,
                offset_y + (y2 - crop_box[1]) * scale,
            ]
            ImageDraw.Draw(tile).rectangle(box, outline="red", width=4)
            ImageDraw.Draw(tile).text((8, 8), f"{index % 20 + 1:02d} T{task['task_id']} S{shape['id']}", fill="black")
            canvas.paste(tile, ((index % 5) * TILE, ((index % 20) // 5) * TILE))
            rows.append({
                "task_id": task["task_id"],
                "shape_id": shape["id"],
                "frame_name": frame["name"],
                "source_image_path": str(source),
                "sheet": f"task{task['task_id']}_page{index // 20 + 1:02d}" if args.full else batch,
                "cell": index % 20 + 1,
            })
        canvas.save(output / (f"task{task['task_id']}_page{(len(selected)-1)//20+1:02d}.jpg" if args.full else f"task{task['task_id']}_sample.jpg"), quality=90)
    with (output / "manifest.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"boxes={len(rows)} mode={'full' if args.full else 'sample'}")


if __name__ == "__main__":
    main()
