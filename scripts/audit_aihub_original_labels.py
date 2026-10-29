"""Verify that the AI-Hub YOLO dataset retains every valid original annotation."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from prepare_aihub_yolo import CLASS_ID, normalize_category, sequence, split_for, valid_bbox


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, default=Path(
        r"C:\Users\RND-001\Downloads\121.로봇 관점 주행 영상 데이터"))
    parser.add_argument("--dataset", type=Path, default=root / "data/processed/aihub_v1")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    json_files = sorted(args.source.rglob("*.json"))
    if len(json_files) != 54:
        raise ValueError(f"Expected 54 sequence JSON files, found {len(json_files)}")
    sources = {}
    for path in args.source.rglob("*.jpg"):
        key = (sequence(path), path.name)
        if key in sources:
            raise ValueError(f"Duplicate source image: {key}")
        sources[key] = path
    counts = defaultdict(Counter)
    class_counts = defaultdict(Counter)
    image_keys = defaultdict(set)
    skipped = []
    errors = []
    sampled_hashes = 0
    sequences = set()
    for json_path in json_files:
        seq = sequence(json_path)
        if seq in sequences:
            raise ValueError(f"Duplicate sequence: {seq}")
        sequences.add(seq)
        split = split_for(seq)
        data = json.loads(json_path.read_text(encoding="utf-8-sig"))
        categories = {item["id"]: normalize_category(item["name"])
                      for item in data["categories"]}
        infos = {item["id"]: item for item in data["images"]}
        expected = defaultdict(list)
        for annotation in data["annotations"]:
            info = infos.get(annotation.get("image_id"))
            category = categories.get(annotation.get("category_id"))
            if info is None or category not in CLASS_ID or not valid_bbox(
                    annotation.get("bbox"), int(info["width"]), int(info["height"])):
                skipped.append({"sequence": seq, "annotation_id": annotation.get("id")})
                continue
            x, y, width, height = map(float, annotation["bbox"])
            img_w, img_h = int(info["width"]), int(info["height"])
            expected[annotation["image_id"]].append(
                f"{CLASS_ID[category]} {(x + width / 2) / img_w:.8f} "
                f"{(y + height / 2) / img_h:.8f} {width / img_w:.8f} {height / img_h:.8f}")
            class_counts[split][category] += 1
        for index, (image_id, info) in enumerate(infos.items()):
            name = info["file_name"]
            relative = Path(seq) / name
            image_keys[split].add(relative)
            image = args.dataset / split / "images" / relative
            label = args.dataset / split / "labels" / relative.with_suffix(".txt")
            source = sources.get((seq, name))
            lines = expected.get(image_id, [])
            text = "\n".join(lines) + ("\n" if lines else "")
            if not label.is_file() or label.read_text(encoding="utf-8") != text:
                errors.append(f"Original annotation mismatch: {label}")
            if source is None or not image.is_file() or image.stat().st_size != source.stat().st_size:
                errors.append(f"Source image mismatch: {image}")
            elif index == 0:
                if sha256(image) != sha256(source):
                    errors.append(f"Image SHA256 mismatch: {image}")
                sampled_hashes += 1
            counts[split]["images"] += 1
            counts[split]["bboxes"] += len(lines)
            counts[split]["empty_images"] += int(not lines)
    for split, expected_keys in image_keys.items():
        image_root = args.dataset / split / "images"
        physical_keys = {path.relative_to(image_root) for path in image_root.rglob("*.jpg")}
        label_root = args.dataset / split / "labels"
        physical_labels = {path.relative_to(label_root) for path in label_root.rglob("*.txt")}
        if physical_keys != expected_keys:
            errors.append(f"Unexpected or missing images in {split}")
        if physical_labels != {path.with_suffix(".txt") for path in expected_keys}:
            errors.append(f"Unexpected or missing labels in {split}")
    summary = {
        "passed": not errors,
        "source": str(args.source.resolve()),
        "dataset": str(args.dataset.resolve()),
        "original_classes": CLASS_ID,
        "sequence_json_files": len(json_files),
        "all_labels_compared_to_original_json": True,
        "sampled_image_sha256_checks": sampled_hashes,
        "split_counts": dict(counts),
        "class_counts": dict(class_counts),
        "invalid_original_annotations_skipped": skipped,
        "errors": errors,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit("Original-label verification failed; do not start training")


if __name__ == "__main__":
    main()
