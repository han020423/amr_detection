"""수동 검수를 거치지 않은 LOCO palletjack 학습 라벨의 육안 감사 시트.

LOCO 확장 학습셋은 자동 후보가 없던 이미지에도 기존 원본의 forklift와
palletjack 라벨을 남겼다. '후보 없음'은 cart/person 후보가 없다는 뜻이지
palletjack까지 사람이 확인했다는 뜻이 아니다. 따라서 검수본을 제외하고
자동 채택분의 palletjack 박스를 원본 사진 위에 그려 시트로 만든다.
원본 이미지와 학습용 라벨은 읽기만 한다.
"""

from __future__ import annotations

import csv
from pathlib import Path

from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data/processed/final_five_class/loco_full_train_v2/manifest.csv"
OUTPUT = ROOT / "reports/figures/loco_unreviewed_palletjack_audit"
TILE = 400
PER_SHEET = 20
DETAIL_ITEMS = {341, 342, 345, 346, 521, 527, 561}
# 번호는 아래 manifest.csv의 안정적인 정렬 순서다. 육안 판정은 원본 크기로
# 재확인한 경우만 적고, 애매한 박스는 확정 오류 수에 포함하지 않는다.
FLAGGED = {
    341: "바퀴 달린 철제 롤테이너",
    342: "같은 롤테이너의 일부분",
    345: "원거리 철제 롤테이너",
    346: "철제 롤테이너와 뒤쪽 차량을 한 박스로 포함",
    521: "상자 적재 카트",
    527: "상자 적재 카트",
}


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with MANIFEST.open(encoding="utf-8-sig", newline="") as stream:
        records = list(csv.DictReader(stream))
    items: list[dict[str, str | int | float]] = []
    for record in records:
        if record["label_source"] not in {"audited_auto_accept", "audited_candidate_empty"}:
            continue
        label_path = Path(record["output_label_path"])
        with Image.open(record["source_image_path"]) as opened:
            image_width, image_height = opened.size
        for line_number, line in enumerate(label_path.read_text(encoding="utf-8").splitlines(), start=1):
            parts = line.split()
            if len(parts) != 5 or parts[0] != "3":
                continue
            cx, cy, width, height = (float(value) for value in parts[1:])
            x1 = (cx - width / 2) * image_width
            y1 = (cy - height / 2) * image_height
            x2 = (cx + width / 2) * image_width
            y2 = (cy + height / 2) * image_height
            items.append({
                "label_source": record["label_source"],
                "source_image_path": record["source_image_path"],
                "output_label_path": str(label_path),
                "line_number": line_number,
                "x1": x1, "y1": y1, "x2": x2, "y2": y2,
            })

    # 경로·줄 번호 정렬로 출력 순서가 재실행마다 같도록 만든다.
    items.sort(key=lambda row: (str(row["source_image_path"]).casefold(), int(row["line_number"])))
    manifest_rows: list[dict[str, str | int | float]] = []
    for index, item in enumerate(items):
        if index % PER_SHEET == 0:
            canvas = Image.new("RGB", (5 * TILE, 4 * TILE), "white")
        with Image.open(str(item["source_image_path"])) as opened:
            image = opened.convert("RGB")
        x1, y1, x2, y2 = (float(item[key]) for key in ("x1", "y1", "x2", "y2"))
        pad = max(60.0, max(x2 - x1, y2 - y1) * 0.65)
        crop_box = (max(0, int(x1 - pad)), max(0, int(y1 - pad)),
                    min(image.width, int(x2 + pad)), min(image.height, int(y2 + pad)))
        crop = image.crop(crop_box)
        scale = min((TILE - 10) / crop.width, (TILE - 35) / crop.height)
        crop = crop.resize((int(crop.width * scale), int(crop.height * scale)))
        tile = Image.new("RGB", (TILE, TILE), "#eeeeee")
        ox = (TILE - crop.width) // 2
        oy = 30 + (TILE - 30 - crop.height) // 2
        tile.paste(crop, (ox, oy))
        ImageDraw.Draw(tile).rectangle(
            (ox + (x1 - crop_box[0]) * scale, oy + (y1 - crop_box[1]) * scale,
             ox + (x2 - crop_box[0]) * scale, oy + (y2 - crop_box[1]) * scale),
            outline="red", width=4,
        )
        ImageDraw.Draw(tile).text((8, 8), f"{index + 1:04d} {item['label_source']}", fill="black")
        cell = index % PER_SHEET
        canvas.paste(tile, ((cell % 5) * TILE, (cell // 5) * TILE))
        sheet = f"page_{index // PER_SHEET + 1:02d}.jpg"
        manifest_rows.append({"item": index + 1, "sheet": sheet, "cell": cell + 1, **item})
        if index + 1 in DETAIL_ITEMS:
            # 접촉시트에서는 작은 부품이나 가림 관계를 오판하기 쉬워
            # 의심 박스만 원본 해상도에 다시 표시한다.
            detail_dir = OUTPUT / "details"
            detail_dir.mkdir(exist_ok=True)
            with Image.open(str(item["source_image_path"])) as opened:
                detail = opened.convert("RGB")
            painter = ImageDraw.Draw(detail)
            painter.rectangle((x1, y1, x2, y2), outline="red", width=8)
            painter.text((max(0, x1), max(0, y1 - 18)), f"palletjack #{index + 1}", fill="red")
            detail.save(detail_dir / f"item_{index + 1:04d}.jpg", quality=95)
        if cell == PER_SHEET - 1 or index == len(items) - 1:
            canvas.save(OUTPUT / sheet, quality=90)
    with (OUTPUT / "manifest.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(manifest_rows[0]))
        writer.writeheader()
        writer.writerows(manifest_rows)
    with (OUTPUT / "flagged.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=[*manifest_rows[0], "judgment", "reason"])
        writer.writeheader()
        for row in manifest_rows:
            number = int(row["item"])
            if number in FLAGGED:
                writer.writerow({**row, "judgment": "confirmed_wrong", "reason": FLAGGED[number]})
            elif number == 561:
                writer.writerow({**row, "judgment": "needs_review", "reason": "가려진 차량 일부; 차종 판별 불확실"})
    print(f"unreviewed_palletjack_boxes={len(items)} sheets={(len(items) + PER_SHEET - 1) // PER_SHEET}")


if __name__ == "__main__":
    main()
