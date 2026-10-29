"""Replicator BasicWriter의 RGB와 2D bbox 출력을 YOLO 데이터셋으로 변환한다.

지원하는 한 프레임의 기본 파일명은 다음과 같다.

* ``rgb_<frame>.png`` 또는 ``rgb_<frame>.jpg``
* ``bounding_box_2d_tight_<frame>.npy``
* ``bounding_box_2d_tight_labels_<frame>.json``

원본 출력은 수정하지 않는다. 연속 프레임이 train/audit에 흩어지는 것을 줄이기
위해 frame 번호를 고정 크기 block으로 묶은 뒤 block 단위로 분리한다.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import re
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
import yaml
from PIL import Image

try:
    from scripts.generate_isaac_sdg import load_config
except ModuleNotFoundError:  # direct ``python scripts/...py`` execution
    from generate_isaac_sdg import load_config


RGB_PATTERN = re.compile(r"^rgb_(\d+)\.(png|jpg|jpeg)$", re.IGNORECASE)
REQUIRED_BBOX_FIELDS = {"semanticId", "x_min", "y_min", "x_max", "y_max"}


class ConversionError(RuntimeError):
    """잘못된 라벨을 조용히 학습 데이터로 만들지 않기 위한 오류."""


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Replicator BasicWriter → YOLO")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument(
        "--output", type=Path, default=root / "data/processed/isaac_sdg_v1"
    )
    parser.add_argument(
        "--config", type=Path, default=root / "configs/isaac_sdg_v1.yaml"
    )
    parser.add_argument("--seed", type=int)
    return parser.parse_args()


def load_settings(path: Path) -> tuple[dict[int, str], dict[str, Any]]:
    """공통 클래스와 변환 기준을 한 설정 파일에서 읽는다."""

    raw = yaml.safe_load(path.resolve().read_text(encoding="utf-8"))
    # 기존 독립 변환 테스트용 최소 config는 version 필드가 없을 수 있다.
    # extends가 있는 실제 SDG 설정만 생성기와 같은 상속 로더를 사용한다.
    config = load_config(path) if isinstance(raw, dict) and raw.get("extends") else raw
    classes = {int(key): str(value) for key, value in config["classes"].items()}
    if sorted(classes) != list(range(len(classes))):
        raise ConversionError("class ID는 0부터 연속이어야 합니다.")
    return classes, config


def discover_frames(input_dir: Path) -> list[tuple[int, Path, Path, Path]]:
    """RGB와 같은 frame 번호를 가진 bbox/label 파일을 연결한다."""

    frames = []
    for image in sorted(input_dir.iterdir()):
        match = RGB_PATTERN.match(image.name)
        if not match:
            continue
        frame_token = match.group(1)
        frame_id = int(frame_token)
        # Writer의 frame_padding 설정이 0 또는 4여도 RGB와 동일한 문자열을 쓴다.
        bbox = input_dir / f"bounding_box_2d_tight_{frame_token}.npy"
        labels = input_dir / f"bounding_box_2d_tight_labels_{frame_token}.json"
        if not bbox.is_file() or not labels.is_file():
            raise ConversionError(f"frame {frame_id}의 bbox 또는 label mapping 누락")
        frames.append((frame_id, image, bbox, labels))
    if not frames:
        raise ConversionError(f"rgb_<frame> 이미지가 없습니다: {input_dir}")
    return frames


def extract_class(mapping_value: Any) -> str | None:
    """BasicWriter 버전별 semantic mapping 표현에서 class 값만 꺼낸다."""

    if isinstance(mapping_value, dict):
        value = mapping_value.get("class")
        return str(value) if value is not None else None
    if isinstance(mapping_value, str):
        # 일부 Writer는 "class:cart" 또는 단일 값으로 저장한다.
        for token in mapping_value.split(","):
            token = token.strip()
            if token.startswith("class:"):
                return token.split(":", 1)[1].strip()
        return mapping_value.strip() or None
    return None


def extract_instance(mapping_value: Any) -> str | None:
    """새 출력의 자산별 instance 키를 읽고 과거 class-only 출력도 허용한다."""

    if isinstance(mapping_value, dict):
        value = mapping_value.get("asset_instance")
        return str(value) if value is not None else None
    if isinstance(mapping_value, str):
        for token in mapping_value.split(","):
            token = token.strip()
            if token.startswith("asset_instance:"):
                return token.split(":", 1)[1].strip() or None
    return None


def split_by_frame_group(
    frames: list[tuple[int, Path, Path, Path]], audit_fraction: float, group_size: int, seed: int
) -> dict[int, str]:
    """인접 frame block 전체를 같은 split에 배정한다."""

    if not 0.0 <= audit_fraction < 1.0:
        raise ConversionError("audit_fraction은 0 이상 1 미만이어야 합니다.")
    if group_size <= 0:
        raise ConversionError("split_group_size는 양수여야 합니다.")
    groups = sorted({frame_id // group_size for frame_id, *_ in frames})
    shuffled = groups[:]
    random.Random(seed).shuffle(shuffled)
    audit_count = min(len(groups), math.ceil(len(groups) * audit_fraction))
    audit_groups = set(shuffled[:audit_count])
    return {
        frame_id: ("audit" if frame_id // group_size in audit_groups else "train")
        for frame_id, *_ in frames
    }


def link_or_copy(source: Path, target: Path) -> str:
    """가능하면 hardlink로 공간을 아끼고 실패하면 복사한다."""

    try:
        os.link(source, target)
        return "hardlink"
    except OSError:
        shutil.copy2(source, target)
        return "copy"


def convert_frame(
    bbox_path: Path,
    mapping_path: Path,
    width: int,
    height: int,
    class_to_id: dict[str, int],
    minimum_pixels: int,
    maximum_occlusion: float,
    ignore_unmapped_semantics: bool = False,
    require_asset_instance: bool = False,
    allow_missing_instance_classes: set[str] | None = None,
    background_minimum_pixels: int | None = None,
    visibility_bbox_path: Path | None = None,
    minimum_projected_visibility: float = 0.0,
) -> tuple[list[str], Counter[str], int, Counter[str]]:
    """구조화 NPY bbox를 clipping하고 YOLO 정규화 좌표로 변환한다."""

    boxes = np.load(bbox_path, allow_pickle=False)
    names = set(boxes.dtype.names or ())
    if not REQUIRED_BBOX_FIELDS.issubset(names):
        raise ConversionError(f"지원하지 않는 bbox dtype: {bbox_path}: {sorted(names)}")
    mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
    visibility_occlusion_by_semantic: dict[int, float] = {}
    loose_bounds_by_semantic: dict[int, tuple[float, float, float, float]] = {}
    if visibility_bbox_path is not None and visibility_bbox_path.is_file():
        visibility_boxes = np.load(visibility_bbox_path, allow_pickle=False)
        visibility_names = set(visibility_boxes.dtype.names or ())
        if {"semanticId", "occlusionRatio"}.issubset(visibility_names):
            for visibility_box in visibility_boxes:
                ratio = float(visibility_box["occlusionRatio"])
                if ratio < 0.0:
                    continue
                semantic_id = int(visibility_box["semanticId"])
                visibility_occlusion_by_semantic[semantic_id] = max(
                    ratio,
                    visibility_occlusion_by_semantic.get(semantic_id, 0.0),
                )
        if REQUIRED_BBOX_FIELDS.issubset(visibility_names):
            for visibility_box in visibility_boxes:
                semantic_id = int(visibility_box["semanticId"])
                bounds = (
                    float(visibility_box["x_min"]),
                    float(visibility_box["y_min"]),
                    float(visibility_box["x_max"]),
                    float(visibility_box["y_max"]),
                )
                previous = loose_bounds_by_semantic.get(semantic_id)
                loose_bounds_by_semantic[semantic_id] = (
                    min(previous[0], bounds[0]) if previous else bounds[0],
                    min(previous[1], bounds[1]) if previous else bounds[1],
                    max(previous[2], bounds[2]) if previous else bounds[2],
                    max(previous[3], bounds[3]) if previous else bounds[3],
                )
    class_name_lookup = {name.casefold(): name for name in class_to_id}
    if len(class_name_lookup) != len(class_to_id):
        raise ConversionError("대소문자만 다른 class 이름은 함께 사용할 수 없습니다.")
    grouped: dict[tuple[Any, ...], tuple[str, list[Any], bool]] = {}
    ignored_semantics: Counter[str] = Counter()
    for row_index, box in enumerate(boxes):
        semantic_id = int(box["semanticId"])
        raw_label = mapping.get(str(semantic_id), mapping.get(semantic_id))
        raw_class_name = extract_class(raw_label)
        class_name = (
            class_name_lookup.get(raw_class_name.casefold())
            if raw_class_name is not None
            else None
        )
        if class_name is None:
            if ignore_unmapped_semantics:
                ignored_semantics[raw_class_name or "<missing-class>"] += 1
                continue
            raise ConversionError(
                f"알 수 없는 semantic class {raw_class_name!r}: {mapping_path}, id={semantic_id}"
            )
        instance_name = extract_instance(raw_label)
        allowed_without_instance = allow_missing_instance_classes or set()
        if (
            require_asset_instance
            and instance_name is None
            and class_name not in allowed_without_instance
        ):
            ignored_semantics[f"{class_name}:missing_asset_instance"] += 1
            continue
        # asset_instance가 있는 새 출력은 같은 자산의 차체·바퀴 등 여러 행을
        # 하나의 객체 bbox로 합친다. 과거 class-only 출력은 행별 동작을 유지한다.
        group_key = (
            ("instance", semantic_id, instance_name)
            if instance_name is not None
            else ("legacy_row", row_index)
        )
        if group_key not in grouped:
            grouped[group_key] = (class_name, [], instance_name is not None)
        grouped[group_key][1].append(box)

    lines: list[str] = []
    counts: Counter[str] = Counter()
    rejected = 0
    for class_name, parts, has_asset_instance in grouped.values():
        occlusions = [
            float(part["occlusionRatio"])
            for part in parts
            if "occlusionRatio" in names and float(part["occlusionRatio"]) >= 0.0
        ]
        semantic_id = int(parts[0]["semanticId"])
        occlusion = visibility_occlusion_by_semantic.get(
            semantic_id,
            min(occlusions) if occlusions else 0.0,
        )
        if occlusion > maximum_occlusion:
            rejected += 1
            continue
        left = max(0.0, min(float(width), min(float(part["x_min"]) for part in parts)))
        top = max(0.0, min(float(height), min(float(part["y_min"]) for part in parts)))
        right = max(0.0, min(float(width), max(float(part["x_max"]) for part in parts)))
        bottom = max(0.0, min(float(height), max(float(part["y_max"]) for part in parts)))
        box_width = right - left
        box_height = bottom - top
        loose_bounds = loose_bounds_by_semantic.get(semantic_id)
        if loose_bounds is not None and minimum_projected_visibility > 0.0:
            loose_left = max(0.0, min(float(width), loose_bounds[0]))
            loose_top = max(0.0, min(float(height), loose_bounds[1]))
            loose_right = max(0.0, min(float(width), loose_bounds[2]))
            loose_bottom = max(0.0, min(float(height), loose_bounds[3]))
            loose_area = max(0.0, loose_right - loose_left) * max(
                0.0, loose_bottom - loose_top
            )
            tight_area = max(0.0, box_width) * max(0.0, box_height)
            projected_visibility = tight_area / loose_area if loose_area > 0.0 else 0.0
            if projected_visibility < minimum_projected_visibility:
                rejected += 1
                continue
        minimum_for_box = (
            minimum_pixels
            if has_asset_instance or background_minimum_pixels is None
            else background_minimum_pixels
        )
        if box_width < minimum_for_box or box_height < minimum_for_box:
            if has_asset_instance or background_minimum_pixels is None:
                rejected += 1
            else:
                ignored_semantics[f"{class_name}:below_background_minimum"] += 1
            continue
        class_id = class_to_id[class_name]
        center_x = (left + right) / 2.0 / width
        center_y = (top + bottom) / 2.0 / height
        lines.append(
            f"{class_id} {center_x:.8f} {center_y:.8f} "
            f"{box_width / width:.8f} {box_height / height:.8f}"
        )
        counts[class_name] += 1
    return lines, counts, rejected, ignored_semantics


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """Excel에서도 한글이 깨지지 않는 manifest를 쓴다."""

    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def maximum_pairwise_intersection_over_smaller(lines: list[str]) -> float:
    """YOLO 박스 쌍의 intersection / smaller-area 최댓값을 반환한다."""

    boxes: list[tuple[float, float, float, float]] = []
    for line in lines:
        _, center_x, center_y, width, height = line.split()
        x, y, w, h = map(float, (center_x, center_y, width, height))
        boxes.append((x - w / 2.0, y - h / 2.0, x + w / 2.0, y + h / 2.0))
    maximum = 0.0
    for index, first in enumerate(boxes):
        first_area = max(0.0, first[2] - first[0]) * max(0.0, first[3] - first[1])
        for second in boxes[index + 1 :]:
            second_area = max(0.0, second[2] - second[0]) * max(
                0.0, second[3] - second[1]
            )
            intersection_width = max(
                0.0, min(first[2], second[2]) - max(first[0], second[0])
            )
            intersection_height = max(
                0.0, min(first[3], second[3]) - max(first[1], second[1])
            )
            smaller_area = min(first_area, second_area)
            if smaller_area > 0.0:
                maximum = max(
                    maximum,
                    intersection_width * intersection_height / smaller_area,
                )
    return maximum


def has_implausible_top_crop(
    lines: list[str],
    edge_tolerance: float = 0.002,
    minimum_width: float = 0.60,
    minimum_height: float = 0.75,
) -> bool:
    """천장/하늘처럼 보일 정도로 큰 target의 상단 잘림을 찾는다."""

    for line in lines:
        _, _, center_y, width, height = line.split()
        y, w, h = map(float, (center_y, width, height))
        if y - h / 2.0 <= edge_tolerance and (
            w >= minimum_width or h >= minimum_height
        ):
            return True
    return False


def convert(input_dir: Path, output: Path, config_path: Path, seed_override: int | None) -> None:
    """원본을 보존하면서 독립 YOLO train/audit 폴더를 만든다."""

    input_dir = input_dir.resolve()
    output = output.resolve()
    if output.exists():
        raise FileExistsError(f"기존 결과를 덮어쓰지 않습니다: {output}")
    classes, config = load_settings(config_path)
    class_to_id = {name: class_id for class_id, name in classes.items()}
    frames = discover_frames(input_dir)
    output_cfg = config["output"]
    conversion_cfg = config["conversion"]
    seed = int(seed_override if seed_override is not None else config["seed"])
    split_for_frame = split_by_frame_group(
        frames,
        float(output_cfg["audit_fraction"]),
        int(output_cfg["split_group_size"]),
        seed,
    )

    for split in ("train", "audit"):
        (output / "images" / split).mkdir(parents=True)
        (output / "labels" / split).mkdir(parents=True)

    rows: list[dict[str, Any]] = []
    dropped_rows: list[dict[str, Any]] = []
    total_counts: Counter[str] = Counter()
    total_ignored_semantics: Counter[str] = Counter()
    for frame_id, image_path, bbox_path, mapping_path in frames:
        split = split_for_frame[frame_id]
        with Image.open(image_path) as image:
            width, height = image.size
            image.verify()
        yolo_lines, counts, rejected, ignored_semantics = convert_frame(
            bbox_path,
            mapping_path,
            width,
            height,
            class_to_id,
            int(conversion_cfg["minimum_bbox_pixels"]),
            float(conversion_cfg["maximum_occlusion_ratio"]),
            bool(conversion_cfg.get("ignore_unmapped_semantics", False)),
            bool(conversion_cfg.get("require_asset_instance", False)),
            {
                str(value)
                for value in conversion_cfg.get("allow_missing_instance_classes", [])
            },
            (
                int(conversion_cfg["background_minimum_bbox_pixels"])
                if "background_minimum_bbox_pixels" in conversion_cfg
                else None
            ),
            bbox_path.with_name(
                bbox_path.name.replace(
                    "bounding_box_2d_tight_", "bounding_box_2d_loose_", 1
                )
            ),
            float(conversion_cfg.get("minimum_projected_visibility_ratio", 0.0)),
        )
        maximum_overlap = maximum_pairwise_intersection_over_smaller(yolo_lines)
        excessive_overlap = maximum_overlap > float(
            conversion_cfg.get("maximum_bbox_intersection_over_smaller", 1.0)
        )
        excessive_count = len(yolo_lines) > int(
            conversion_cfg.get("maximum_bbox_count", 1_000_000)
        )
        insufficient_count = len(yolo_lines) < int(
            conversion_cfg.get("minimum_bbox_count", 0)
        )
        implausible_top_crop = has_implausible_top_crop(
            yolo_lines,
            float(conversion_cfg.get("top_crop_edge_tolerance", 0.002)),
            float(conversion_cfg.get("top_crop_minimum_width", 0.60)),
            float(conversion_cfg.get("top_crop_minimum_height", 0.75)),
        )
        rejected_target = rejected > 0 and bool(
            conversion_cfg.get("drop_frames_with_rejected_target_bbox", False)
        )
        excessive_geometry = bool(
            conversion_cfg.get("drop_frames_with_excessive_overlap", False)
        ) and (excessive_overlap or excessive_count)
        rejected_top_crop = implausible_top_crop and bool(
            conversion_cfg.get("drop_frames_with_implausible_top_crop", False)
        )
        if rejected_target or excessive_geometry or rejected_top_crop or insufficient_count:
            total_ignored_semantics.update(ignored_semantics)
            dropped_rows.append(
                {
                    "frame_id": frame_id,
                    "source_image": str(image_path),
                    "bbox_count": len(yolo_lines),
                    "maximum_intersection_over_smaller": f"{maximum_overlap:.6f}",
                    "reason": (
                        "rejected_target_bbox"
                        if rejected_target
                        else (
                            "insufficient_bbox_count"
                            if insufficient_count
                            else (
                                "implausible_top_crop"
                                if rejected_top_crop
                                else (
                                    "excessive_bbox_count"
                                    if excessive_count
                                    else "excessive_overlap"
                                )
                            )
                        )
                    ),
                }
            )
            continue
        target_image = output / "images" / split / image_path.name
        mode = link_or_copy(image_path, target_image)
        target_label = output / "labels" / split / f"{image_path.stem}.txt"
        target_label.write_text(
            "\n".join(yolo_lines) + ("\n" if yolo_lines else ""), encoding="utf-8"
        )
        total_counts.update(counts)
        total_ignored_semantics.update(ignored_semantics)
        rows.append(
            {
                "frame_id": frame_id,
                "split": split,
                "source_image": str(image_path),
                "prepared_image": str(target_image),
                "width": width,
                "height": height,
                "bbox_count": sum(counts.values()),
                "rejected_bbox": rejected,
                "classes": ";".join(sorted(counts)),
                "file_mode": mode,
                "maximum_intersection_over_smaller": f"{maximum_overlap:.6f}",
            }
        )

    yaml_data = {
        "path": str(output),
        "train": str((output / "images/train").resolve()),
        "val": str((output / "images/audit").resolve()),
        "nc": len(classes),
        "names": classes,
    }
    (output / "data.yaml").write_text(
        yaml.safe_dump(yaml_data, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    if not rows:
        raise ConversionError("모든 frame이 품질 기준에서 제외됐습니다.")
    write_csv(output / "manifest.csv", rows)
    if dropped_rows:
        write_csv(output / "dropped_frames.csv", dropped_rows)
    summary = {
        "source": str(input_dir),
        "source_frames": len(frames),
        "frames": len(rows),
        "dropped_frames": len(dropped_rows),
        "splits": dict(Counter(row["split"] for row in rows)),
        "class_bbox_counts": dict(total_counts),
        "ignored_semantic_bbox_counts": dict(total_ignored_semantics),
        "rejected_bbox": sum(int(row["rejected_bbox"]) for row in rows),
        "seed": seed,
    }
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def main() -> int:
    args = parse_args()
    convert(args.input, args.output, args.config, args.seed)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
