"""Show original moving_object targets and full-frame predictions, with zoomed crops."""

from __future__ import annotations

import argparse
import html
import json
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image, ImageDraw
from ultralytics import YOLO

from render_aihub_original_comparisons import NAMES, font, iou, labels, render_panel


def target_status(target: list, predictions: list) -> dict:
    moving = [(iou(target[1:5], p[1:5]), p) for p in predictions if p[0] == 2]
    overlap, box = max(moving, key=lambda pair: pair[0], default=(0, None))
    if overlap >= 0.5:
        return {"status": "correct", "label": f"CORRECT: moving_object {box[5]:.2f} | IoU {overlap:.2f}"}
    others = [(iou(target[1:5], p[1:5]), p) for p in predictions if p[0] != 2]
    other_overlap, other = max(others, key=lambda pair: pair[0], default=(0, None))
    if other_overlap >= 0.5:
        return {"status": "wrong_class", "label": f"WRONG CLASS: {NAMES[other[0]]} {other[5]:.2f} | IoU {other_overlap:.2f}"}
    return {"status": "missed", "label": "MISS: no moving_object match at IoU >= 0.50"}


def compare_canvas(left: Image.Image, right: Image.Image, title: str, status: dict, conf: float) -> Image.Image:
    width = left.width + right.width + 12
    canvas = Image.new("RGB", (width, left.height + 88), (20, 26, 34))
    draw = ImageDraw.Draw(canvas)
    draw.text((10, 4), title, font=font(21), fill="white")
    draw.text((10, 34), "GROUND TRUTH: moving_object", font=font(20), fill=(240, 105, 220))
    draw.text((left.width + 22, 34), f"PREDICTION: conf >= {conf:.2f}", font=font(20), fill=(200, 220, 235))
    status_color = {"correct": (110, 240, 130), "wrong_class": (255, 190, 80), "missed": (255, 120, 120)}[status["status"]]
    draw.text((10, 61), status["label"], font=font(18), fill=status_color)
    canvas.paste(left, (0, 88))
    canvas.paste(right, (left.width + 12, 88))
    return canvas


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=root / "data/processed/aihub_v1")
    parser.add_argument("--weights", type=Path, default=root / "runs/e5_aihub/yolo11s_aihub_original_20261007_30/weights/best.pt")
    parser.add_argument("--output", type=Path, default=root / "reports/figures/aihub_original_20261007_moving30")
    parser.add_argument("--conf", type=float, default=0.25)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    grouped = defaultdict(list)
    for label in sorted((args.dataset / "test/labels").rglob("*.txt")):
        moving = [box for box in labels(label) if int(box[0]) == 2]
        if moving:
            image = args.dataset / "test/images" / label.parent.name / label.with_suffix(".jpg").name
            grouped[label.parent.name].append({"image": image, "normalized_targets": moving, "sequence": label.parent.name})
    records = [item for seq in sorted(grouped) for item in grouped[seq]]
    selected_sources = set()
    for seq, items in grouped.items():
        if len(items) < 10:
            raise ValueError(f"Insufficient moving_object frames for {seq}")
        selected_sources.update(str(items[round(i * (len(items) - 1) / 9)]["image"]) for i in range(10))
    if len(selected_sources) != 30:
        raise ValueError(f"Expected 30 selected frames, found {len(selected_sources)}")
    model = YOLO(str(args.weights))
    if [model.names[i] for i in range(4)] != NAMES:
        raise ValueError("Unexpected model class mapping")
    results = model.predict(source=[str(item["image"]) for item in records], imgsz=640,
                            conf=args.conf, iou=0.7, device=0, batch=4, verbose=False, stream=True)
    manifest, row_paths = [], []
    all_statuses, selected_statuses = Counter(), Counter()
    for item, result in zip(records, results):
        with Image.open(item["image"]) as source:
            image = source.convert("RGB")
        targets = [[int(c), (x - w / 2) * image.width, (y - h / 2) * image.height,
                    (x + w / 2) * image.width, (y + h / 2) * image.height]
                   for c, x, y, w, h in item["normalized_targets"]]
        predictions = [[int(c), *map(float, b), float(conf)] for c, b, conf in zip(
            result.boxes.cls.cpu().tolist(), result.boxes.xyxy.cpu().tolist(), result.boxes.conf.cpu().tolist())]
        statuses = [target_status(target, predictions) for target in targets]
        all_statuses.update(status["status"] for status in statuses)
        entry = {"source": str(item["image"]), "sequence": item["sequence"],
                 "ground_truth_moving": targets, "predictions_full_frame": predictions,
                 "target_statuses": statuses, "selected": str(item["image"]) in selected_sources}
        manifest.append(entry)
        if not entry["selected"]:
            continue
        if len(targets) != 1:
            raise ValueError("This crop layout expects exactly one moving target per selected frame")
        selected_statuses.update(status["status"] for status in statuses)
        target, status = targets[0], statuses[0]
        number = len(row_paths) + 1
        title = f"{number:02d} | {item['sequence']} / {item['image'].name}"
        full = compare_canvas(render_panel(image, targets, 960, highlight_class=2),
                              render_panel(image, predictions, 960, highlight_class=2),
                              title + " | FULL FRAME", status, args.conf)
        full_path = args.output / f"full_{number:02d}.jpg"
        full.save(full_path, quality=94)
        x1, y1, x2, y2 = target[1:5]
        crop_w = min(image.width, max((x2 - x1) * 1.8, (y2 - y1) * 1.8 * 16 / 9, image.width * 0.1))
        crop_h = crop_w * 9 / 16
        left = round(max(0, min((x1 + x2 - crop_w) / 2, image.width - crop_w)))
        top = round(max(0, min((y1 + y2 - crop_h) / 2, image.height - crop_h)))
        crop_box = (left, top, min(image.width, left + round(crop_w)), min(image.height, top + round(crop_h)))
        crop = image.crop(crop_box)
        def shifted(box: list) -> list:
            return [box[0], box[1] - left, box[2] - top, box[3] - left, box[4] - top, *box[5:]]
        # Retain wrong-class detections overlapping the target, plus all moving predictions in the crop.
        visible_predictions = [p for p in predictions if iou(target[1:5], p[1:5]) >= 0.05
                               or (p[0] == 2 and iou(list(crop_box), p[1:5]) > 0)]
        closeup = compare_canvas(render_panel(crop, [shifted(target)], 800, highlight_class=2),
                                 render_panel(crop, [shifted(p) for p in visible_predictions], 800, highlight_class=2),
                                 title + " | ZOOM", status, args.conf)
        row_path = args.output / f"zoom_{number:02d}.jpg"
        closeup.save(row_path, quality=94)
        row_paths.append(row_path)
        entry.update({"number": number, "full_comparison": str(full_path),
                      "zoom_comparison": str(row_path), "crop_xyxy": crop_box})
        print(f"{number:02d}/30 {item['sequence']} {status['label']}", flush=True)
    for offset in range(0, 30, 5):
        rows = [Image.open(path) for path in row_paths[offset:offset + 5]]
        sheet = Image.new("RGB", (max(row.width for row in rows), sum(row.height for row in rows) + 48), (35, 43, 54))
        y = 0
        for row in rows:
            sheet.paste(row, (0, y))
            y += row.height + 12
            row.close()
        sheet.save(args.output / f"sheet_{offset // 5 + 1:02d}.jpg", quality=94)
    summary = {"weights": str(args.weights.resolve()), "split": "test", "confidence": args.conf,
               "imgsz": 640, "inference": "Full original frames; crops used only for visualization",
               "matching_iou": 0.5, "selection": "10 evenly spaced positive frames per sequence, independent of prediction",
               "positive_frames_per_sequence": {seq: len(items) for seq, items in grouped.items()},
               "all_positive_target_statuses": dict(all_statuses),
               "selected30_target_statuses": dict(selected_statuses), "examples": manifest}
    (args.output / "manifest.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    cards = "\n".join(f'<article><h2>{entry["number"]:02d}: {html.escape(entry["sequence"])} '
                       f'{html.escape(Path(entry["source"]).name)}</h2><p>{html.escape(entry["target_statuses"][0]["label"])}</p>'
                       f'<img loading="lazy" src="{Path(entry["zoom_comparison"]).name}">'
                       f'<details><summary>Full original frame comparison</summary><img loading="lazy" '
                       f'src="{Path(entry["full_comparison"]).name}"></details></article>'
                       for entry in manifest if entry["selected"])
    (args.output / "gallery.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Moving object: original GT vs predictions</title>'
        '<style>body{background:#141a22;color:#eef;font-family:Arial;margin:24px}'
        'article{margin:32px 0}img{width:100%;max-width:1932px}summary{cursor:pointer;padding:12px}</style>'
        f'<h1>30 moving_object test frames</h1><p>Left: original GT. Right: full-frame predictions at conf &ge; '
        f'{args.conf:.2f}. Zooms use original GT crop coordinates; no re-inference on crops.</p>' + cards,
        encoding="utf-8")
    print(json.dumps({"all_46": dict(all_statuses), "selected30": dict(selected_statuses)}, indent=2), flush=True)


if __name__ == "__main__":
    main()
