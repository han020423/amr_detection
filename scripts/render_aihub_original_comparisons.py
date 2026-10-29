"""Render 30 deterministic test examples with original GT and trained predictions."""

from __future__ import annotations

import argparse
import html
import json
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from ultralytics import YOLO


NAMES = ["door", "fixed_object", "moving_object", "person"]
COLORS = [(250, 192, 60), (70, 210, 245), (240, 105, 220), (105, 235, 110)]
REASONS = ["moving object", "person", "door", "dense scene", "typical frame"]


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype("C:/Windows/Fonts/arial.ttf", size)


def labels(path: Path) -> list[list[float]]:
    return [[float(x) for x in line.split()] for line in path.read_text().splitlines() if line.strip()]


def choose_examples(dataset: Path) -> list[dict]:
    selected = []
    for seq in sorted((dataset / "test/images").iterdir()):
        if not seq.is_dir():
            continue
        records = []
        for index, image in enumerate(sorted(seq.glob("*.jpg"))):
            target = dataset / "test/labels" / seq.name / image.with_suffix(".txt").name
            boxes = labels(target)
            records.append({"image": image, "index": index, "boxes": boxes,
                            "counts": Counter(int(box[0]) for box in boxes)})
        chosen = []
        gap = max(10, len(records) // 20)
        for reason in REASONS:
            remaining = [r for r in records if r not in chosen]
            if reason in ("moving object", "person", "door"):
                category = {"moving object": 2, "person": 3, "door": 0}[reason]
                eligible = [r for r in remaining if r["counts"][category]]
                if eligible:
                    remaining = eligible
                else:
                    reason = "typical frame"
            spaced = [r for r in remaining if all(abs(r["index"] - c["index"]) >= gap for c in chosen)]
            pool = spaced or remaining
            if reason == "dense scene":
                pick = max(pool, key=lambda r: (len(r["boxes"]), -abs(r["index"] - len(records) / 2)))
            elif reason == "typical frame":
                pick = max(pool, key=lambda r: min([abs(r["index"] - c["index"]) for c in chosen]
                                                  or [len(records) / 2 - abs(r["index"] - len(records) / 2)]))
            else:
                pick = min(pool, key=lambda r: abs(r["index"] - len(records) / 2))
            chosen.append(pick)
            selected.append({"image": pick["image"], "boxes": pick["boxes"],
                             "sequence": seq.name, "reason": reason})
    if len(selected) != 30:
        raise ValueError(f"Expected exactly 30 examples from six sequences, got {len(selected)}")
    return selected


def iou(a: list, b: list) -> float:
    width = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    height = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    intersection = width * height
    return intersection / max(1e-9, (a[2] - a[0]) * (a[3] - a[1])
                              + (b[2] - b[0]) * (b[3] - b[1]) - intersection)


def match_counts(gt: list, pred: list) -> dict:
    used = set()
    tp = 0
    for item in sorted(pred, key=lambda x: -x[5]):
        candidates = [(iou(item[1:5], target[1:5]), index)
                      for index, target in enumerate(gt) if index not in used and target[0] == item[0]]
        overlap, index = max(candidates, default=(0.0, -1))
        if overlap >= 0.5:
            used.add(index)
            tp += 1
    return {"TP": tp, "FP": len(pred) - tp, "FN": len(gt) - tp}


def render_panel(image: Image.Image, boxes: list, width: int = 960,
                 highlight_class: int | None = None) -> Image.Image:
    scale = width / image.width
    panel = image.resize((width, round(image.height * scale)), Image.Resampling.LANCZOS)
    draw = ImageDraw.Draw(panel)
    label_font = font(17)
    for item in sorted(boxes, key=lambda b: (int(b[0]) == highlight_class,
                                            -((b[3] - b[1]) * (b[4] - b[2])))):
        cls = int(item[0])
        x1, y1, x2, y2 = [round(v * scale) for v in item[1:5]]
        color = COLORS[cls]
        draw.rectangle((x1, y1, x2, y2), outline=color, width=3)
        title = NAMES[cls] + (f" {item[5]:.2f}" if len(item) == 6 else "")
        bbox = draw.textbbox((0, 0), title, font=label_font)
        tw, th = bbox[2] + 8, 25
        tx = max(0, min(x1, panel.width - tw))
        ty = max(0, y1 - th)
        draw.rectangle((tx, ty, tx + tw, ty + th), fill=color)
        draw.text((tx + 4, ty + 2), title, fill=(10, 15, 20), font=label_font)
    return panel


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=root / "data/processed/aihub_v1")
    parser.add_argument("--weights", type=Path, default=root / "runs/e5_aihub/yolo11s_aihub_original_20261007_30/weights/best.pt")
    parser.add_argument("--output", type=Path, default=root / "reports/figures/aihub_original_20261007_gt_pred30")
    parser.add_argument("--conf", type=float, default=0.25)
    args = parser.parse_args()
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    examples = choose_examples(args.dataset)
    model = YOLO(str(args.weights))
    if [model.names[i] for i in range(4)] != NAMES:
        raise ValueError("Model class mapping does not match original AI-Hub labels")
    predictions = model.predict(source=[str(item["image"]) for item in examples],
                                imgsz=640, conf=args.conf, iou=0.7, device=0,
                                batch=4, verbose=False, stream=True)
    manifest = []
    row_paths = []
    for number, (item, result) in enumerate(zip(examples, predictions), start=1):
        with Image.open(item["image"]) as source:
            image = source.convert("RGB")
        gt = []
        for category, x, y, w, h in item["boxes"]:
            gt.append([int(category), (x - w / 2) * image.width, (y - h / 2) * image.height,
                       (x + w / 2) * image.width, (y + h / 2) * image.height])
        pred = [[int(category), *map(float, box), float(conf)] for category, box, conf
                in zip(result.boxes.cls.cpu().tolist(), result.boxes.xyxy.cpu().tolist(),
                       result.boxes.conf.cpu().tolist())]
        matches = match_counts(gt, pred)
        panels = [render_panel(image, gt), render_panel(image, pred)]
        canvas = Image.new("RGB", (1932, panels[0].height + 86), (20, 26, 34))
        draw = ImageDraw.Draw(canvas)
        draw.text((10, 5), f"{number:02d} | {item['sequence']} / {item['image'].name} | {item['reason']}",
                  font=font(23), fill="white")
        draw.text((10, 42), f"GROUND TRUTH | {len(gt)} boxes", font=font(21), fill=(200, 220, 235))
        draw.text((982, 42), f"PREDICTION | conf >= {args.conf:.2f} | {len(pred)} boxes | "
                  f"TP {matches['TP']}  FP {matches['FP']}  FN {matches['FN']}  (IoU 0.50)",
                  font=font(19), fill=(200, 220, 235))
        canvas.paste(panels[0], (0, 86))
        canvas.paste(panels[1], (972, 86))
        row = output / f"comparison_{number:02d}_{item['sequence']}_{item['image'].stem}.jpg"
        canvas.save(row, quality=94)
        row_paths.append(row)
        manifest.append({"number": number, "sequence": item["sequence"], "source": str(item["image"]),
                         "selection_reason": item["reason"], "comparison": str(row),
                         "ground_truth": gt, "predictions": pred, "matches_at_iou_0_5": matches})
        print(f"Rendered {number}/30: {item['sequence']} {item['reason']}", flush=True)
    for index in range(0, 30, 5):
        images = [Image.open(path) for path in row_paths[index:index + 5]]
        sheet = Image.new("RGB", (1932, sum(image.height for image in images) + 12 * 4), (35, 43, 54))
        y = 0
        for image in images:
            sheet.paste(image, (0, y))
            y += image.height + 12
            image.close()
        sheet.save(output / f"sheet_{index // 5 + 1:02d}.jpg", quality=94)
    (output / "manifest.json").write_text(json.dumps({
        "weights": str(args.weights.resolve()), "split": "test", "conf": args.conf,
        "prediction_nms_iou": 0.7, "matching_iou": 0.5, "classes": NAMES,
        "selection": "Five GT-driven examples per sequence; no prediction-based cherry picking",
        "examples": manifest,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    cards = "\n".join(f'<figure><img loading="lazy" src="{html.escape(path.name)}">'
                       f'<figcaption>{index:02d}: {html.escape(path.name)}</figcaption></figure>'
                       for index, path in enumerate(row_paths, start=1))
    (output / "gallery.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>AI-Hub: GT vs predictions, 30 examples</title>'
        '<style>body{background:#141a22;color:#eef;font-family:Arial;margin:24px}'
        'figure{margin:24px 0}img{width:100%;height:auto;max-width:1932px}'
        'figcaption{padding:8px;color:#abc}</style>'
        '<h1>AI-Hub original labels: 30 test examples</h1>'
        '<p>Left: original ground truth. Right: predictions with confidence &ge; 0.25. '
        'Colors indicate classes. TP / FP / FN use class-aware IoU &ge; 0.50. '
        'Samples are chosen using GT and temporal spacing, not prediction accuracy.</p>' + cards,
        encoding="utf-8")
    print(f"Saved 30 individual comparisons and 6 sheets to {output}", flush=True)


if __name__ == "__main__":
    main()
