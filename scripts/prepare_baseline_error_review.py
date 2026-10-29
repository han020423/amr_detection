"""640 기준 모델의 학습 이미지에서 오류 검수용 300장을 선별한다.

고정 Validation/Test를 고쳐 모델을 그 점수에 맞추면 평가가 오염된다. 따라서
현재 혼합 학습의 *실사 Train*만 추론하고, AMR·cart·person의 정답/예측 불일치와
모델도 정답도 없는 음성 장면을 별도로 뽑는다. 불일치는 라벨 오류의 증거가 아니라
사람이 확인해야 할 후보이다. 기존 원본·정제 이미지·라벨·가중치는 수정하지 않는다.

Addverb의 색/밝기 파생본은 원본 timestamp와 camera의 5초 묶음으로 제한한다.
LOCO는 원본 manifest의 촬영 경로·timestamp, AI-Hub은 시퀀스·프레임 번호의
5초 구간을 사용한다. 같은 연속 장면을 많이 검수해 수량만 늘리지 않기 위해서다.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

from PIL import Image, ImageDraw
from ultralytics import YOLO


ROOT = Path(__file__).resolve().parents[1]
TRAIN = ROOT / "data/processed/final_five_coco_synthetic_mixed_v1/train.txt"
WEIGHT = ROOT / "runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/weights/epoch22.pt"
LOCO_MANIFEST = ROOT / "data/processed/final_five_class/loco_all_5593_pool_v1/manifest.csv"
OUTPUT = ROOT / "data/processed/cvat_baseline_error_review_v1"
REPORT = ROOT / "reports/baseline_error_review_v1.md"
NAMES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}
FOCUS = (0, 1, 4)
TARGETS = {
    0: {"addverb": 90},
    1: {"addverb": 45, "loco": 30, "aihub": 15},
    4: {"addverb": 35, "loco": 35, "aihub": 20},
}
NEGATIVE_TARGETS = {"addverb": 10, "loco": 10, "aihub": 10}


def label_path(image: Path) -> Path:
    """서로 다른 정제본의 동명 이미지를 피하도록 해당 images 폴더만 바꾼다."""
    parts = list(image.parts)
    indices = [index for index, part in enumerate(parts) if part.lower() == "images"]
    if not indices:
        raise ValueError(f"images 폴더가 없는 학습 이미지: {image}")
    parts[indices[-1]] = "labels"
    return Path(*parts).with_suffix(".txt")


def read_loco_metadata() -> dict[str, tuple[str, str]]:
    """LOCO의 000001.jpg 같은 출력명에서 실제 촬영 경로와 시간을 복원한다."""
    result = {}
    with LOCO_MANIFEST.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            result[row["image_id"]] = (row["source_group"], row["source_image_path"])
    return result


def domain_and_group(image: Path, loco: dict[str, tuple[str, str]]) -> tuple[str, str]:
    """데이터셋마다 다른 파일명에서 5초 안팎의 독립 검수 단위를 만든다."""
    value = str(image).lower()
    if "loco_all_5593_pool_v1" in value:
        group, original = loco[image.stem]
        timestamp = float(Path(original).stem.replace(",", "."))
        if timestamp > 100_000_000_000:
            timestamp /= 1000
        return "loco", f"{group}:{int(timestamp // 5)}"
    if "aihub" in value or "s_i_" in value:
        found = re.search(r"s_i_(\d+)_frame_(\d+)", image.stem, re.I)
        if not found:
            raise ValueError(f"AI-Hub 시퀀스/프레임 확인 불가: {image}")
        return "aihub", f"S_I_{found.group(1)}:{int(found.group(2)) // 225}"
    if "addverb" in value or "warehouse" in value:
        found = re.search(r"(\d{19})_camera(\d+)", image.stem, re.I)
        if found:
            return "addverb", f"camera{found.group(2)}:{int(found.group(1)) // 5_000_000_000}"
        # 파일명에 카메라 timestamp가 없는 변형은 서로 섞어 동일 장면으로
        # 취급하지 않는다. 대신 Roboflow의 변형 해시만 제거한다.
        return "addverb", image.stem.split(".rf.")[0]
    raise ValueError(f"출처를 분류하지 못한 이미지: {image}")


def boxes_from_label(image: Path, width: int, height: int) -> dict[int, list[tuple[float, ...]]]:
    """검수 전 기존 YOLO 라벨을 원본 픽셀 좌표로 변환한다."""
    label = label_path(image)
    if not label.is_file():
        raise FileNotFoundError(label)
    found: dict[int, list[tuple[float, ...]]] = {index: [] for index in NAMES}
    for line_number, line in enumerate(label.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        values = line.split()
        if len(values) != 5:
            raise ValueError(f"라벨 형식 오류: {label}:{line_number}")
        class_id = int(values[0])
        cx, cy, bw, bh = map(float, values[1:])
        if class_id not in NAMES or min(bw, bh) <= 0 or any(
            not 0 <= number <= 1 for number in (cx, cy, bw, bh)
        ):
            raise ValueError(f"라벨 값 오류: {label}:{line_number}")
        found[class_id].append((
            (cx - bw / 2) * width, (cy - bh / 2) * height,
            (cx + bw / 2) * width, (cy + bh / 2) * height,
        ))
    return found


def iou(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    left, top = max(a[0], b[0]), max(a[1], b[1])
    right, bottom = min(a[2], b[2]), min(a[3], b[3])
    area = max(0.0, right - left) * max(0.0, bottom - top)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - area
    return area / union if union > 0 else 0.0


def find_issues(
    truth: dict[int, list[tuple[float, ...]]],
    predictions: dict[int, list[tuple[float, tuple[float, ...]]]],
) -> dict[int, dict[str, object]]:
    """미탐과 높은 점수의 오탐을 분리한다. 어느 쪽도 자동 라벨 수정은 아니다."""
    issues: dict[int, dict[str, object]] = {}
    for class_id in FOCUS:
        all_same = predictions[class_id]
        for target in truth[class_id]:
            same = max(((iou(box, target), conf) for conf, box in all_same), default=(0.0, 0.0))
            if same[0] >= 0.5 and same[1] >= 0.25:
                continue
            other = max(
                ((iou(box, target), conf, NAMES[other_id])
                 for other_id, rows in predictions.items() if other_id != class_id
                 for conf, box in rows),
                default=(0.0, 0.0, ""),
            )
            if other[0] >= 0.5 and other[1] >= 0.25:
                reason = "class_confusion"
            elif same[0] >= 0.5:
                reason = "low_confidence"
            elif same[0] >= 0.1 and same[1] >= 0.25:
                reason = "localization"
            else:
                reason = "missing_prediction"
            candidate = {"kind": "miss", "reason": reason, "score": 2.0 + (1.0 - same[1]),
                         "box": target, "confidence": same[1], "other_class": other[2]}
            if candidate["score"] > issues.get(class_id, {}).get("score", -1):
                issues[class_id] = candidate
        for conf, box in all_same:
            if conf < 0.50 or any(iou(box, target) >= 0.5 for target in truth[class_id]):
                continue
            other = max(
                ((iou(box, target), NAMES[other_id])
                 for other_id, targets in truth.items() if other_id != class_id
                 for target in targets),
                default=(0.0, ""),
            )
            reason = "class_confusion" if other[0] >= 0.5 else "unlabeled_or_false_positive"
            candidate = {"kind": "false_positive", "reason": reason,
                         "score": 1.5 + conf, "box": box, "confidence": conf,
                         "other_class": other[1]}
            if candidate["score"] > issues.get(class_id, {}).get("score", -1):
                issues[class_id] = candidate
    return issues


def select(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    """클래스·출처 목표를 채우되 5초 촬영 묶음은 클래스마다 한 장만 뽑는다.

    모델과 라벨이 일치하는 쉬운 학습 장면만 무작위로 늘리지 않는다. 불일치
    후보가 모자라면 맞혔지만 확신이 낮은 양성 장면, 그다음 불확실한 예측
    장면으로 보충한다. 이 장면 역시 재학습 입력이 아닌 *검수 후보*이다.
    """
    pools: dict[tuple[int, str], list[dict[str, object]]] = defaultdict(list)
    for row in rows:
        for class_id in FOCUS:
            issue = row["issues"].get(class_id)
            if issue is None and row["truth"][class_id]:
                hardest = min(
                    row["truth"][class_id],
                    key=lambda target: max(
                        (conf for conf, box in row["predictions"][class_id]
                         if iou(box, target) >= 0.5), default=0.0,
                    ),
                )
                confidence = max(
                    (conf for conf, box in row["predictions"][class_id]
                     if iou(box, hardest) >= 0.5), default=0.0,
                )
                issue = {"kind": "hard_positive", "reason": "low_margin_correct_detection",
                         "score": 1.0 - confidence, "box": hardest,
                         "confidence": confidence, "other_class": ""}
            if issue is None:
                uncertain = [(conf, box) for conf, box in row["predictions"][class_id]
                             if 0.10 <= conf < 0.50]
                if uncertain:
                    confidence, box = max(uncertain)
                    issue = {"kind": "uncertain_prediction", "reason": "no_existing_target",
                             "score": 0.5 + confidence, "box": box,
                             "confidence": confidence, "other_class": ""}
            if issue is not None:
                pools[(class_id, row["domain"])].append(
                    {**row, "focus_class": class_id, **issue}
                )
    for pool in pools.values():
        pool.sort(key=lambda item: (-item["score"], str(item["image"])))

    chosen: list[dict[str, object]] = []
    images: set[Path] = set()
    groups: set[tuple[int, str]] = set()
    counts: Counter[tuple[int, str]] = Counter()

    def take(pool: list[dict[str, object]], target: int, class_id: int, domain: str | None) -> None:
        for item in pool:
            if counts[(class_id, domain or "all")] >= target:
                break
            key = (class_id, item["group"])
            if item["image"] in images or key in groups:
                continue
            chosen.append(item)
            images.add(item["image"])
            groups.add(key)
            counts[(class_id, domain or "all")] += 1

    for class_id, targets in TARGETS.items():
        for domain, count in targets.items():
            take(pools[(class_id, domain)], count, class_id, domain)
        # 일부 도메인에서 오류 후보가 부족하면 같은 클래스의 다른 도메인으로
        # 보충하되, 대표 촬영 묶음 제한은 유지한다.
        shortfall = 90 - sum(counts[(class_id, domain)] for domain in targets)
        if shortfall:
            combined = sorted(
                (item for (index, _), pool in pools.items() if index == class_id for item in pool),
                key=lambda item: (-item["score"], str(item["image"])),
            )
            take(combined, shortfall, class_id, None)

    # 모델이 감지하지 못하고 기존 라벨에도 없는 장면은 위 불일치 검색으로는
    # 발견할 수 없다. 각 출처에서 음성으로 보이는 장면을 별도로 감사한다.
    rng = random.Random(42)
    for domain, count in NEGATIVE_TARGETS.items():
        candidates = [row for row in rows if row["domain"] == domain and
                      not any(row["truth"][index] or row["predictions"][index]
                              for index in FOCUS)]
        rng.shuffle(candidates)
        used_groups: set[str] = set()
        added = 0
        for row in candidates:
            if added == count:
                break
            if row["image"] in images or row["group"] in used_groups:
                continue
            chosen.append({**row, "focus_class": -1, "kind": "negative_audit",
                           "reason": "no_focus_gt_or_prediction", "score": 0.0,
                           "box": (), "confidence": 0.0, "other_class": ""})
            images.add(row["image"])
            used_groups.add(row["group"])
            added += 1
    if len(chosen) < 300:
        # 어떤 클래스는 독립 촬영 묶음 자체가 90개보다 적다. 숫자를 맞추려고
        # 같은 장면의 변형을 반복하지 않고 아직 보지 않은 묶음의 일반 감사로 채운다.
        rng.shuffle(rows)
        used_groups = {str(row["group"]) for row in chosen}
        for row in rows:
            if len(chosen) == 300:
                break
            if row["image"] in images or row["group"] in used_groups:
                continue
            chosen.append({**row, "focus_class": -1, "kind": "coverage_audit",
                           "reason": "diverse_scene_check", "score": 0.0,
                           "box": (), "confidence": 0.0, "other_class": ""})
            images.add(row["image"])
            used_groups.add(row["group"])
    return chosen


def draw_preview(selected: list[dict[str, object]], output: Path) -> None:
    """상위 사례를 작은 접촉 시트로 그려 자동 선별이 엉뚱하지 않은지 확인한다."""
    for class_id in FOCUS:
        samples = [row for row in selected if row["focus_class"] == class_id][:20]
        sheet = Image.new("RGB", (1600, 1120), "white")
        pen = ImageDraw.Draw(sheet)
        for index, row in enumerate(samples):
            with Image.open(row["image"]) as source:
                image = source.convert("RGB")
            width, height = image.size
            image.thumbnail((390, 200))
            x, y = (index % 4) * 400, (index // 4) * 224
            sheet.paste(image, (x, y + 20))
            sx, sy = image.width / width, image.height / height
            for target in row["truth"][class_id]:
                pen.rectangle((x + target[0] * sx, y + 20 + target[1] * sy,
                               x + target[2] * sx, y + 20 + target[3] * sy),
                              outline="lime", width=2)
            for conf, box in row["predictions"][class_id]:
                if conf >= 0.25:
                    pen.rectangle((x + box[0] * sx, y + 20 + box[1] * sy,
                                   x + box[2] * sx, y + 20 + box[3] * sy),
                                  outline="red", width=2)
            pen.text((x + 2, y + 2), f"{row['domain']} {row['kind']} {row['reason']}",
                     fill="black")
        sheet.save(output / f"preview_{NAMES[class_id]}.jpg", quality=88)


def package(selected: list[dict[str, object]], output: Path) -> None:
    """기존 annotation을 CVAT의 수정 가능한 초안으로 묶고 원본 대응표를 남긴다."""
    categories = [{"id": index + 1, "name": name, "supercategory": ""}
                  for index, name in NAMES.items()]
    coco_images = []
    annotations = []
    mappings = []
    with zipfile.ZipFile(output / "images.zip", "w", compression=zipfile.ZIP_STORED) as archive:
        for number, row in enumerate(selected, 1):
            image: Path = row["image"]
            name = f"{number:06d}_{row['domain']}_{image.stem[:48]}{image.suffix.lower()}"
            archive.write(image, name)
            width, height = row["width"], row["height"]
            coco_images.append({"id": number, "file_name": name, "width": width, "height": height})
            for class_id, boxes in row["truth"].items():
                for box in boxes:
                    left, top, right, bottom = box
                    if right <= left or bottom <= top:
                        raise ValueError(f"비정상 bbox: {image} {box}")
                    annotations.append({
                        "id": len(annotations) + 1, "image_id": number,
                        "category_id": class_id + 1,
                        "bbox": [left, top, right - left, bottom - top],
                        "area": (right - left) * (bottom - top),
                        "segmentation": [], "iscrowd": 0,
                    })
            mappings.append({
                "cvat_frame_name": name, "source_image_path": str(image),
                "source_label_path": str(label_path(image)), "source_split": "train",
                "domain": row["domain"], "scene_group": row["group"],
                "focus_class": NAMES.get(row["focus_class"], "negative_audit"),
                "issue_kind": row["kind"], "issue_reason": row["reason"],
                "issue_confidence": f"{row['confidence']:.4f}",
                "other_class": row["other_class"],
                "existing_boxes": sum(map(len, row["truth"].values())),
            })
    (output / "annotations_coco.json").write_text(
        json.dumps({"images": coco_images, "annotations": annotations,
                    "categories": categories, "info": {}, "licenses": []}, ensure_ascii=False),
        encoding="utf-8",
    )
    with (output / "mapping.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(mappings[0]))
        writer.writeheader()
        writer.writerows(mappings)
    (output / "cvat_labels_raw.json").write_text(
        json.dumps([{"name": name, "type": "rectangle", "attributes": []}
                    for name in NAMES.values()], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (output / "package_summary.json").write_text(
        json.dumps({"images": len(coco_images), "annotations": len(annotations),
                    "classes": list(NAMES.values())}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=int, default=32)
    args = parser.parse_args()
    if OUTPUT.exists():
        raise FileExistsError(f"기존 검수 패키지를 덮어쓰지 않습니다: {OUTPUT}")
    if not TRAIN.is_file() or not WEIGHT.is_file() or not LOCO_MANIFEST.is_file():
        raise FileNotFoundError("실사 Train, 선택 모델 또는 LOCO 원본 manifest 누락")
    all_images = [Path(line.strip()) for line in TRAIN.read_text(encoding="utf-8").splitlines()
                  if line.strip() and "isaac_sdg" not in line.lower()]
    images = list(dict.fromkeys(all_images))
    if len(images) != 21_251:
        raise ValueError(f"예상한 고유 실사 Train 21,251장과 다름: {len(images)}")
    loco = read_loco_metadata()
    model = YOLO(str(WEIGHT))
    if {int(index): str(name) for index, name in model.names.items()} != NAMES:
        raise ValueError(f"기준 모델 클래스 순서가 다름: {model.names}")

    rows = []
    issue_counts: Counter[tuple[str, str, str]] = Counter()
    for start in range(0, len(images), args.batch):
        batch = images[start:start + args.batch]
        results = model.predict(source=[str(path) for path in batch], imgsz=640,
                                batch=args.batch, device="0", conf=0.05, iou=0.7,
                                max_det=300, save=False, verbose=False)
        if len(results) != len(batch):
            raise ValueError(f"추론 결과 수 불일치: {start}")
        for image, result in zip(batch, results):
            domain, group = domain_and_group(image, loco)
            height, width = result.orig_shape
            truth = boxes_from_label(image, width, height)
            predicted: dict[int, list[tuple[float, tuple[float, ...]]]] = {
                index: [] for index in NAMES
            }
            for cls, conf, box in zip(result.boxes.cls, result.boxes.conf, result.boxes.xyxy):
                predicted[int(cls.item())].append(
                    (float(conf.item()), tuple(float(value) for value in box.tolist()))
                )
            issues = find_issues(truth, predicted)
            for class_id, issue in issues.items():
                issue_counts[(domain, NAMES[class_id], str(issue["kind"]))] += 1
            rows.append({"image": image, "domain": domain, "group": group,
                         "width": width, "height": height, "truth": truth,
                         "predictions": predicted, "issues": issues})
        if (start // args.batch + 1) % 25 == 0:
            print(f"실사 Train 추론: {min(start + args.batch, len(images)):,}/{len(images):,}", flush=True)

    selected = select(rows)
    if len(selected) != 300:
        raise ValueError(f"검수 후보가 300장에 못 미침: {len(selected)}; 임의 중복 보충 금지")
    OUTPUT.mkdir(parents=True)
    package(selected, OUTPUT)
    draw_preview(selected, OUTPUT)
    summary = Counter((row["domain"], NAMES.get(row["focus_class"], "negative_audit"),
                       row["kind"]) for row in selected)
    class_totals = Counter(NAMES.get(row["focus_class"], "audit") for row in selected)
    kind_totals = Counter(str(row["kind"]) for row in selected)
    lines = [
        "# 640 기준 모델 오류 중심 Train 검수 후보",
        "",
        f"- 기준 모델: `{WEIGHT}`",
        f"- 실사 Train 고유 이미지 {len(images):,}장만 추론; 합성/Validation/Test는 미사용",
        "- 목표 300장: AMR/cart/person 각 90장 + 모델·정답 모두 비어 있는 음성 감사 30장",
        "- 실제 선별: " + ", ".join(f"{name} {class_totals[name]}장" for name in
                                ("AMR", "cart", "person", "audit")),
        "- 실제 후보 유형: " + ", ".join(f"{name} {count}장" for name, count in
                                 sorted(kind_totals.items())),
        "- 불일치 후보가 부족한 클래스는 낮은 신뢰도 양성·불확실한 예측·다양한 장면 감사로 보충",
        "- AMR은 서로 다른 촬영 묶음이 부족해 90장을 강제하지 않고 나머지를 장면 감사로 보충",
        "- 같은 Addverb 원본 변형 및 5초 안팎의 연속 촬영 장면은 클래스마다 최대 1장",
        "- 모델과 기존 라벨의 불일치는 오류 *후보*이며 자동으로 정답을 변경하지 않음",
        "- CVAT에서는 기존 박스를 검수 초안으로 불러와 맞는 것 유지, 오탐 삭제, 클래스·위치 수정, 누락 추가",
        "- 검수본 export 전까지 학습 데이터·모델 재학습 금지",
        "",
        "## 검수 후보 분포",
        "",
        "| 출처 | 대상 | 구분 | 이미지 |",
        "| --- | --- | --- | ---: |",
    ]
    for (domain, class_name, kind), count in sorted(summary.items()):
        lines.append(f"| {domain} | {class_name} | {kind} | {count} |")
    lines += [
        "", "## 산출물", "",
        f"- 이미지 ZIP: `{OUTPUT / 'images.zip'}`",
        f"- CVAT COCO 1.0 기존 라벨 초안: `{OUTPUT / 'annotations_coco.json'}`",
        f"- 원본 대응표: `{OUTPUT / 'mapping.csv'}`",
        f"- 빠른 시각 감사: `{OUTPUT / 'preview_AMR.jpg'}`, `preview_cart.jpg`, `preview_person.jpg`",
        "", "## 해석 주의", "",
        "- 학습 이미지에 대해 같은 모델을 추론했으므로 여기서 계산한 오류 개수는 독립 성능 지표가 아님",
        "- 원본 라벨 누락과 실제 모델 오탐을 자동으로 구별하지 못함",
        "- Addverb 원본 변형·LOCO 연속 프레임의 독립성은 5초 근사값이며 실제 장면 차이는 사람이 확인해야 함",
    ]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"검수 후보 {len(selected)}장 저장: {OUTPUT}", flush=True)
    print("검수 대상 집계:", dict(summary), flush=True)


if __name__ == "__main__":
    main()
