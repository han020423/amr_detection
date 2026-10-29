"""Addverb train/valid/test의 원본 프레임 및 시각적 유사성 누출을 감사한다.

정확히 같은 파일은 앞 단계에서 제거했지만, Roboflow가 같은 원본 프레임에 밝기나
색상 augmentation을 적용한 뒤 서로 다른 split에 배치했다면 byte hash는 달라진다.
이 스크립트는 다음 세 근거를 서로 분리해 기록한다.

1. 파일명에서 ``.rf.<hash>``를 제거한 source key의 split 중복
2. 64-bit perceptual hash(pHash)로 찾은 교차 split 시각 유사 후보
3. timestamp/frame 번호가 가까운 교차 split 연속 프레임 후보

timestamp/frame 접두사가 있는 동일 source key는 강한 근거지만, 순수 숫자 이름은
여러 촬영본에서 번호가 재사용되어 동일 원본의 증거가 아니다. 이 둘을 분리해
보고한다. pHash와 인접 프레임도 사람이 확인해야 하는 후보이므로 이 스크립트가
자동으로 split을 이동하거나 삭제하지 않는다.
원본 및 정제 데이터는 읽기만 하고 보고서와 비교 그림만 ``reports``에 생성한다.
"""

from __future__ import annotations

import argparse
import csv
import math
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from audit_datasets import AuditError, IMAGE_EXTENSIONS, parse_data_yaml_names


SPLITS = ("train", "valid", "test")
REPORT_START = "<!-- ADDVERB_SPLIT_AUDIT_START -->"
REPORT_END = "<!-- ADDVERB_SPLIT_AUDIT_END -->"
PHASH_DISTANCE_LIMIT = 8


def parse_args() -> argparse.Namespace:
    """프로젝트 위치와 분석 대상 정제본 경로를 읽는다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Addverb split 누출 Audit")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument("--dataset-root", type=Path)
    parser.add_argument("--reports-dir", type=Path)
    parser.add_argument("--comparison-count", type=int, default=12)
    return parser.parse_args()


def source_frame_key(image_path: Path) -> str:
    """Roboflow 출력명에서 augmentation별 hash를 제거한 source key를 만든다.

    예를 들어 ``1011_jpg.rf.abc123.jpg``와 ``1011_jpg.rf.def456.jpg``는 둘 다
    ``1011_jpg``가 된다. 다만 순수 숫자 source key는 서로 다른 촬영본에서도
    충돌하므로 동일 원본으로 확정하지 않는다. 이 규칙은 실제 파일명에서 확인한
    ``.rf.<hex>`` 구조만 제거하며 timestamp나 frame 번호를 임의로 바꾸지 않는다.
    """

    return re.sub(r"\.rf\.[0-9a-f]+$", "", image_path.stem, flags=re.IGNORECASE)


def parse_sequence(key: str) -> tuple[str, str, int | None]:
    """실제 파일명 패턴을 sequence family와 정렬 가능한 값으로 나눈다.

    timestamp-camera 파일은 nanosecond timestamp와 camera 번호를, ``frame`` 및
    ``pframe``은 번호를 사용한다. 단순 숫자 이름은 출처가 여러 개 섞였을 가능성이
    있어 같은 key 비교에는 쓰지만 인접 프레임 판정에는 사용하지 않는다.
    """

    timestamp_match = re.match(r"^(\d{15,})_camera(\d+)", key, flags=re.IGNORECASE)
    if timestamp_match:
        return "timestamp", f"camera{timestamp_match.group(2)}", int(timestamp_match.group(1))
    pframe_match = re.match(r"^pframe[_-]?(\d+)", key, flags=re.IGNORECASE)
    if pframe_match:
        return "pframe", "pframe", int(pframe_match.group(1))
    frame_match = re.match(r"^frame[_-]?(\d+)", key, flags=re.IGNORECASE)
    if frame_match:
        return "frame", "frame", int(frame_match.group(1))
    if re.match(r"^\d+", key):
        return "numeric_ambiguous", "numeric_ambiguous", None
    return "other", "other", None


def read_label_classes(label_path: Path, class_names: list[str]) -> tuple[str, ...]:
    """이미지에 등장하는 원본 class 이름 집합을 읽고 class_id를 검증한다."""

    found = set()
    for line_number, raw_line in enumerate(label_path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        if not raw_line.strip():
            continue
        fields = raw_line.split()
        if len(fields) != 5:
            raise AuditError(f"YOLO label 필드 오류: {label_path}:{line_number}")
        try:
            class_id = int(fields[0])
        except ValueError as error:
            raise AuditError(f"YOLO class_id 오류: {label_path}:{line_number}") from error
        if not 0 <= class_id < len(class_names):
            raise AuditError(f"정의되지 않은 class_id={class_id}: {label_path}:{line_number}")
        found.add(class_names[class_id])
    return tuple(sorted(found))


def collect_records(dataset_root: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """정제본의 모든 이미지와 label을 연결해 split Audit 레코드를 만든다."""

    yaml_files = sorted((*dataset_root.glob("*.yaml"), *dataset_root.glob("*.yml")))
    if len(yaml_files) != 1:
        raise AuditError(f"data.yaml을 하나로 결정할 수 없습니다: {dataset_root}")
    class_names = parse_data_yaml_names(yaml_files[0])
    records = []
    for split in SPLITS:
        image_dir = dataset_root / split / "images"
        label_dir = dataset_root / split / "labels"
        if not image_dir.is_dir() or not label_dir.is_dir():
            raise AuditError(f"split 폴더가 없습니다: {split}")
        for image_path in sorted(image_dir.iterdir()):
            if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            label_path = label_dir / f"{image_path.stem}.txt"
            if not label_path.is_file():
                raise AuditError(f"이미지에 대응하는 label이 없습니다: {image_path}")
            source_key = source_frame_key(image_path)
            family, sequence_group, sequence_value = parse_sequence(source_key)
            records.append(
                {
                    "split": split,
                    "image_path": image_path,
                    "label_path": label_path,
                    "source_key": source_key,
                    "family": family,
                    "sequence_group": sequence_group,
                    "sequence_value": sequence_value,
                    "classes": read_label_classes(label_path, class_names),
                }
            )
    return records, class_names


def perceptual_hash(image_path: Path) -> int:
    """밝기·압축 변화에 비교적 강한 64-bit pHash를 계산한다.

    이미지를 32x32 회색조로 줄이고 2차원 DCT의 저주파 8x8 성분을 중앙값과
    비교한다. 완전히 같은 hash만 중복으로 확정하지 않고 Hamming distance와 함께
    후보로 보고하는 이유는 서로 다른 장면도 우연히 비슷한 hash를 가질 수 있어서다.
    """

    size = 32
    with Image.open(image_path) as image:
        pixels = np.asarray(image.convert("L").resize((size, size), Image.Resampling.LANCZOS), dtype=np.float64)
    positions = np.arange(size)
    frequencies = positions.reshape(-1, 1)
    dct_matrix = np.cos(math.pi * (2 * positions + 1) * frequencies / (2 * size))
    dct_matrix[0, :] *= math.sqrt(1 / size)
    dct_matrix[1:, :] *= math.sqrt(2 / size)
    low_frequency = (dct_matrix @ pixels @ dct_matrix.T)[:8, :8]
    threshold = np.median(low_frequency.flatten()[1:])
    bits = low_frequency.flatten() >= threshold
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return value


class BKTree:
    """64-bit Hamming distance 이웃만 빠르게 찾기 위한 작은 검색 트리."""

    def __init__(self) -> None:
        self.root: tuple[int, list[dict[str, Any]], dict[int, Any]] | None = None

    def add(self, record: dict[str, Any]) -> None:
        """같은 pHash는 한 node의 레코드 목록에 함께 보관한다."""

        value = record["phash"]
        if self.root is None:
            self.root = (value, [record], {})
            return
        node = self.root
        while True:
            node_value, node_records, children = node
            distance = (value ^ node_value).bit_count()
            if distance == 0:
                node_records.append(record)
                return
            child = children.get(distance)
            if child is None:
                children[distance] = (value, [record], {})
                return
            node = child

    def search(self, value: int, maximum_distance: int) -> list[tuple[int, dict[str, Any]]]:
        """주어진 Hamming 거리 안에 있는 레코드를 모두 반환한다."""

        if self.root is None:
            return []
        matches = []
        stack = [self.root]
        while stack:
            node_value, node_records, children = stack.pop()
            distance = (value ^ node_value).bit_count()
            if distance <= maximum_distance:
                matches.extend((distance, record) for record in node_records)
            lower, upper = distance - maximum_distance, distance + maximum_distance
            stack.extend(child for edge, child in children.items() if lower <= edge <= upper)
        return matches


def add_perceptual_hashes(records: list[dict[str, Any]]) -> None:
    """진행 대상의 pHash를 순차 계산한다."""

    for record in records:
        record["phash"] = perceptual_hash(record["image_path"])


def audit_source_keys(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """교차 split source key를 신뢰 가능 계보와 숫자 이름 충돌로 나눠 집계한다."""

    by_key: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        by_key[record["source_key"]].append(record)
    rows = []
    involved_paths = set()
    reliable_involved_paths = set()
    combination_counts = Counter()
    reliable_combination_counts = Counter()
    evidence_counts = Counter()
    for source_key, group in sorted(by_key.items()):
        splits = sorted({record["split"] for record in group})
        if len(splits) < 2:
            continue
        combination = "+".join(splits)
        combination_counts[combination] += 1
        involved_paths.update(record["image_path"] for record in group)
        reliable = group[0]["family"] not in {"numeric_ambiguous", "other"}
        evidence = "reliable_source_key" if reliable else "ambiguous_filename_collision"
        evidence_counts[evidence] += 1
        if reliable:
            reliable_combination_counts[combination] += 1
            reliable_involved_paths.update(record["image_path"] for record in group)
        rows.append(
            {
                "source_key": source_key,
                "family": group[0]["family"],
                "evidence": evidence,
                "split_combination": combination,
                "train_images": sum(record["split"] == "train" for record in group),
                "valid_images": sum(record["split"] == "valid" for record in group),
                "test_images": sum(record["split"] == "test" for record in group),
                "total_images": len(group),
                "classes": ";".join(sorted({name for record in group for name in record["classes"]})),
                "image_paths": " | ".join(str(record["image_path"]) for record in group),
            }
        )
    involved_by_split = Counter(
        record["split"] for record in records if record["image_path"] in involved_paths
    )
    reliable_involved_by_split = Counter(
        record["split"] for record in records if record["image_path"] in reliable_involved_paths
    )
    summary = {
        "group_count": len(rows),
        "image_count": len(involved_paths),
        "combination_counts": combination_counts,
        "involved_by_split": involved_by_split,
        "reliable_group_count": evidence_counts["reliable_source_key"],
        "ambiguous_group_count": evidence_counts["ambiguous_filename_collision"],
        "reliable_image_count": len(reliable_involved_paths),
        "reliable_combination_counts": reliable_combination_counts,
        "reliable_involved_by_split": reliable_involved_by_split,
    }
    return rows, summary


def audit_phash_pairs(records: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], Counter[str]]:
    """split 조합마다 pHash 거리 8 이하인 가장 가까운 후보 한 쌍을 기록한다.

    후보 폭증을 막기 위해 각 query 이미지가 상대 split에서 만나는 최소 거리의 첫
    레코드만 남긴다. 동일 source key 여부를 함께 적어 확정 누출과 추가 유사 후보를
    구분할 수 있게 한다.
    """

    records_by_split = {split: [record for record in records if record["split"] == split] for split in SPLITS}
    rows = []
    distance_counts = Counter()
    for left_split, right_split in (("train", "valid"), ("train", "test"), ("valid", "test")):
        tree = BKTree()
        for record in records_by_split[left_split]:
            tree.add(record)
        for right in records_by_split[right_split]:
            matches = tree.search(right["phash"], PHASH_DISTANCE_LIMIT)
            if not matches:
                continue
            distance, left = min(
                matches,
                key=lambda match: (match[0], match[1]["image_path"].as_posix().lower()),
            )
            same_source = left["source_key"] == right["source_key"]
            same_reliable_source = (
                same_source
                and left["family"] not in {"numeric_ambiguous", "other"}
                and right["family"] not in {"numeric_ambiguous", "other"}
            )
            bucket = "0-2" if distance <= 2 else "3-4" if distance <= 4 else "5-8"
            distance_counts[f"{left_split}-{right_split}:{bucket}"] += 1
            rows.append(
                {
                    "left_split": left_split,
                    "right_split": right_split,
                    "phash_distance": distance,
                    "same_source_key": "yes" if same_source else "no",
                    "same_reliable_source_key": "yes" if same_reliable_source else "no",
                    "left_source_key": left["source_key"],
                    "right_source_key": right["source_key"],
                    "left_classes": ";".join(left["classes"]),
                    "right_classes": ";".join(right["classes"]),
                    "left_image": str(left["image_path"]),
                    "right_image": str(right["image_path"]),
                }
            )
    return rows, distance_counts


def nearest_value_distance(value: int, sorted_values: list[int]) -> int | None:
    """정렬 값 목록에서 이진 탐색으로 가장 가까운 차이를 구한다."""

    if not sorted_values:
        return None
    import bisect

    index = bisect.bisect_left(sorted_values, value)
    candidates = []
    if index < len(sorted_values):
        candidates.append(abs(sorted_values[index] - value))
    if index > 0:
        candidates.append(abs(sorted_values[index - 1] - value))
    return min(candidates)


def audit_sequence_proximity(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """held-out 프레임과 train 사이의 timestamp/frame 번호 근접도를 요약한다."""

    rows = []
    for family in ("timestamp", "frame", "pframe"):
        groups = sorted({record["sequence_group"] for record in records if record["family"] == family})
        for sequence_group in groups:
            train_values = sorted(
                {
                    int(record["sequence_value"])
                    for record in records
                    if record["family"] == family
                    and record["sequence_group"] == sequence_group
                    and record["split"] == "train"
                }
            )
            for heldout_split in ("valid", "test"):
                heldout_records = [
                    record
                    for record in records
                    if record["family"] == family
                    and record["sequence_group"] == sequence_group
                    and record["split"] == heldout_split
                ]
                distances = [
                    nearest_value_distance(int(record["sequence_value"]), train_values)
                    for record in heldout_records
                ]
                distances = [distance for distance in distances if distance is not None]
                if not distances:
                    continue
                if family == "timestamp":
                    # timestamp는 실제 파일명 값이 nanosecond 단위다.
                    thresholds = (("same_timestamp", 0), ("within_0.1s", 100_000_000), ("within_1s", 1_000_000_000), ("within_5s", 5_000_000_000))
                    median_distance = float(np.median(distances)) / 1_000_000_000
                    unit = "seconds"
                else:
                    thresholds = (("same_index", 0), ("within_1_frame", 1), ("within_5_frames", 5), ("within_10_frames", 10))
                    median_distance = float(np.median(distances))
                    unit = "frames"
                row = {
                    "family": family,
                    "sequence_group": sequence_group,
                    "heldout_split": heldout_split,
                    "heldout_image_count": len(heldout_records),
                    "compared_image_count": len(distances),
                    "median_nearest_distance": round(median_distance, 6),
                    "distance_unit": unit,
                }
                row.update({label: sum(distance <= threshold for distance in distances) for label, threshold in thresholds})
                rows.append(row)
    return rows


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    """Excel에서도 한글이 깨지지 않도록 UTF-8 BOM CSV로 저장한다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    selected_fields = fieldnames or (list(rows[0]) if rows else [])
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=selected_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def render_comparisons(
    leakage_rows: list[dict[str, Any]],
    records: list[dict[str, Any]],
    output_dir: Path,
    count: int,
) -> list[dict[str, str]]:
    """동일 source key의 서로 다른 split 이미지를 좌우 비교 그림으로 만든다."""

    output_dir.mkdir(parents=True, exist_ok=True)
    for old_path in output_dir.glob("source_leak_*.jpg"):
        old_path.unlink()
    by_key: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        by_key[record["source_key"]].append(record)
    # test가 포함된 그룹을 먼저 보여주고 그다음 valid 누출을 보여준다.
    ordered_rows = sorted(
        (row for row in leakage_rows if row["evidence"] == "reliable_source_key"),
        key=lambda row: ("test" not in row["split_combination"], row["source_key"]),
    )[:count]
    manifest = []
    font = ImageFont.load_default(size=15)
    for index, row in enumerate(ordered_rows, start=1):
        group = by_key[row["source_key"]]
        heldout = next((record for record in group if record["split"] == "test"), None)
        if heldout is None:
            heldout = next(record for record in group if record["split"] == "valid")
        comparison = next(
            record
            for record in group
            if record["split"] != heldout["split"]
        )
        canvas = Image.new("RGB", (840, 450), "white")
        draw = ImageDraw.Draw(canvas)
        for column, record in enumerate((comparison, heldout)):
            with Image.open(record["image_path"]) as source:
                image = source.convert("RGB")
                image.thumbnail((400, 400), Image.Resampling.LANCZOS)
            x = 10 + column * 420
            y = 42 + (400 - image.height) // 2
            canvas.paste(image, (x + (400 - image.width) // 2, y))
            draw.text((x, 12), f"{record['split']}: {record['image_path'].name}", fill="#111827", font=font)
        safe_key = re.sub(r"[^0-9A-Za-z_.-]+", "_", row["source_key"])[:70]
        output_path = output_dir / f"source_leak_{index:02d}_{safe_key}.jpg"
        canvas.save(output_path, quality=92)
        manifest.append(
            {
                "source_key": row["source_key"],
                "comparison_path": str(output_path),
                "left_split": comparison["split"],
                "left_image": str(comparison["image_path"]),
                "right_split": heldout["split"],
                "right_image": str(heldout["image_path"]),
            }
        )
    return manifest


def render_phash_comparisons(
    phash_rows: list[dict[str, Any]],
    output_dir: Path,
    count: int,
) -> list[dict[str, str]]:
    """source key가 다른 pHash 근접 후보를 좌우 비교 그림으로 만든다.

    distance가 작은 후보를 먼저 선택하되 비슷한 파일명 한 종류에만 몰리지 않도록
    source key 쌍을 한 번씩만 사용한다. 이 그림은 자동 중복 확정이 아니라 연속 프레임
    또는 유사 장면인지 사람이 확인하기 위한 자료다.
    """

    output_dir.mkdir(parents=True, exist_ok=True)
    for old_path in output_dir.glob("phash_candidate_*.jpg"):
        old_path.unlink()
    candidates = sorted(
        (row for row in phash_rows if row["same_source_key"] == "no"),
        key=lambda row: (int(row["phash_distance"]), row["right_image"]),
    )
    chosen = []
    seen_pairs = set()
    for row in candidates:
        key_pair = tuple(sorted((row["left_source_key"], row["right_source_key"])))
        if key_pair in seen_pairs:
            continue
        seen_pairs.add(key_pair)
        chosen.append(row)
        if len(chosen) >= count:
            break

    font = ImageFont.load_default(size=15)
    manifest = []
    for index, row in enumerate(chosen, start=1):
        canvas = Image.new("RGB", (840, 450), "white")
        draw = ImageDraw.Draw(canvas)
        for column, (split_key, image_key) in enumerate(
            (("left_split", "left_image"), ("right_split", "right_image"))
        ):
            image_path = Path(row[image_key])
            with Image.open(image_path) as source:
                image = source.convert("RGB")
                image.thumbnail((400, 400), Image.Resampling.LANCZOS)
            x = 10 + column * 420
            y = 42 + (400 - image.height) // 2
            canvas.paste(image, (x + (400 - image.width) // 2, y))
            draw.text((x, 12), f"{row[split_key]}: {image_path.name}", fill="#111827", font=font)
        output_path = output_dir / f"phash_candidate_{index:02d}_d{row['phash_distance']}.jpg"
        canvas.save(output_path, quality=92)
        manifest.append(
            {
                "phash_distance": str(row["phash_distance"]),
                "comparison_path": str(output_path),
                "left_split": row["left_split"],
                "left_image": row["left_image"],
                "right_split": row["right_split"],
                "right_image": row["right_image"],
            }
        )
    return manifest


def markdown_table(headers: list[str], rows: list[list[Any]]) -> str:
    """split Audit 보고서에 사용할 Markdown 표를 만든다."""

    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines.extend("| " + " | ".join(str(value) for value in row) + " |" for row in rows)
    return "\n".join(lines)


def build_report(
    dataset_root: Path,
    records: list[dict[str, Any]],
    leakage_rows: list[dict[str, Any]],
    source_summary: dict[str, Any],
    phash_rows: list[dict[str, Any]],
    distance_counts: Counter[str],
    sequence_rows: list[dict[str, Any]],
    comparison_manifest: list[dict[str, str]],
    phash_comparison_manifest: list[dict[str, str]],
) -> str:
    """수치, 판단 근거와 다음 split 재구성 원칙을 한 절로 정리한다."""

    split_counts = Counter(record["split"] for record in records)
    involvement_table = markdown_table(
        ["split", "전체 이미지", "신뢰 가능한 동일 key 이미지", "비율"],
        [
            [
                split,
                split_counts[split],
                source_summary["reliable_involved_by_split"][split],
                f"{100 * source_summary['reliable_involved_by_split'][split] / split_counts[split]:.2f}%",
            ]
            for split in SPLITS
        ],
    )
    combination_table = markdown_table(
        ["split 조합", "원본 frame key 그룹"],
        [[combination, count] for combination, count in sorted(source_summary["reliable_combination_counts"].items())],
    )
    phash_table = markdown_table(
        ["split/거리 구간", "가장 가까운 후보 이미지 수"],
        [[bucket, count] for bucket, count in sorted(distance_counts.items())],
    )
    sequence_table = markdown_table(
        ["형식", "그룹", "대상 split", "이미지", "중앙 최근접 거리", "동일 값", "매우 근접"],
        [
            [
                row["family"],
                row["sequence_group"],
                row["heldout_split"],
                row["heldout_image_count"],
                f"{row['median_nearest_distance']} {row['distance_unit']}",
                row.get("same_timestamp", row.get("same_index", 0)),
                row.get("within_1s", row.get("within_1_frame", 0)),
            ]
            for row in sequence_rows
        ],
    )
    same_source_phash = sum(row["same_reliable_source_key"] == "yes" for row in phash_rows)
    ambiguous_same_key_phash = sum(
        row["same_source_key"] == "yes" and row["same_reliable_source_key"] == "no" for row in phash_rows
    )
    additional_phash = len(phash_rows) - same_source_phash - ambiguous_same_key_phash
    return f"""{REPORT_START}
## Addverb split 품질 Audit

> 갱신 시각: {datetime.now().astimezone().isoformat(timespec='seconds')}  
> 대상: `{dataset_root}`  
> 상태: 현재 split은 학습/공식 평가에 사용하기 전에 재구성 필요

### source key 누출과 숫자 파일명 오탐 정정

Roboflow 파일명의 `.rf.<hash>` 앞부분이 여러 split에 나타난 그룹은 총 **{source_summary['group_count']:,}개**다. 이 중 timestamp/frame 계보가 있는 **{source_summary['reliable_group_count']:,}개, {source_summary['reliable_image_count']:,}장**만 신뢰 가능한 동일 source key로 분류한다. 순수 숫자 파일명의 **{source_summary['ambiguous_group_count']:,}개 그룹**은 서로 다른 촬영본에서 번호가 재사용된 충돌이며 동일 사진으로 확정하지 않는다.

{involvement_table}

{combination_table}

신뢰 가능한 key 기준으로 valid 이미지의 {100 * source_summary['reliable_involved_by_split']['valid'] / split_counts['valid']:.2f}%가 train과 같은 timestamp+camera key에 연결된다. 숫자 이름 오탐은 이 비율에 포함하지 않았다.

### Perceptual hash 후보

64-bit pHash Hamming distance {PHASH_DISTANCE_LIMIT} 이하인 교차 split 최근접 후보는 {len(phash_rows):,}장이다. 이 중 신뢰 가능한 동일 source key 후보는 {same_source_phash:,}장, 숫자 이름이 우연히 같은 후보는 {ambiguous_same_key_phash:,}장, key가 다른 추가 시각 유사 후보는 {additional_phash:,}장이다. pHash가 같아도 다른 사진일 수 있으므로 모두 확정 중복이 아닌 검수 후보로만 취급한다.

{phash_table}

### 연속 프레임 근접도

{sequence_table}

timestamp와 frame 번호가 인접한 이미지는 byte나 source key가 달라도 거의 같은 촬영 장면일 수 있다. 파일명만으로 촬영 장소 경계를 완전히 복원할 수 없으므로, 같은 카메라의 연속 구간을 하나의 group으로 묶은 뒤 group 단위로 split해야 한다.

### 결론과 재구성 원칙

- exact duplicate 285장을 제거한 현재 `addverb_v1`에도 timestamp 및 연속 촬영 구간 누출이 남아 있다.
- timestamp/frame 계보가 분명한 같은 source key의 augmentation만 같은 split에 둔다.
- 순수 숫자 파일명은 같은 숫자라는 이유로 합치지 않고 평가 split에서 제외한다.
- timestamp-camera 연속 구간, `frame_*`, `pframe_*` 연속 구간도 가능한 한 같은 split에 둔다.
- test와 valid를 우선 고정한 뒤 같은 source/sequence의 train 이미지를 이동 또는 제외해 평가 오염을 막는다.
- `cart`, `ladder`, `AMR`의 test 표본이 이미 적으므로 단순 삭제보다 group 기반 80/10/10 재분할안을 먼저 산출해야 한다.
- 이 Audit에서는 split 이동·삭제, taxonomy 변환, 학습을 수행하지 않았다.
- 상세 그룹은 `reports/addverb_split_source_leakage.csv`, pHash 후보는 `reports/addverb_near_duplicate_pairs.csv`에 있다. 동일 source 비교 {len(comparison_manifest)}장과 source가 다른 pHash 후보 비교 {len(phash_comparison_manifest)}장은 `reports/figures/addverb_split_leakage`에 있다.
{REPORT_END}"""


def update_project_report(path: Path, section: str) -> None:
    """project_report.md의 동일 marker 절을 교체하거나 끝에 추가한다."""

    if not path.is_file():
        raise AuditError(f"project_report.md가 없습니다: {path}")
    text = path.read_text(encoding="utf-8")
    if REPORT_START in text and REPORT_END in text:
        before = text.split(REPORT_START, 1)[0].rstrip()
        after = text.split(REPORT_END, 1)[1].lstrip()
        updated = before + "\n\n" + section + "\n\n" + after
    else:
        updated = text.rstrip() + "\n\n" + section + "\n"
    path.write_text(updated, encoding="utf-8")


def main() -> int:
    """파일명, pHash, sequence 근거를 계산하고 split Audit 보고서를 만든다."""

    args = parse_args()
    if args.comparison_count < 0:
        raise AuditError("--comparison-count는 0 이상이어야 합니다.")
    project_root = args.project_root.expanduser().resolve()
    dataset_root = (
        args.dataset_root or project_root / "data" / "processed" / "addverb_v1"
    ).expanduser().resolve()
    reports_dir = (args.reports_dir or project_root / "reports").expanduser().resolve()
    if not dataset_root.is_dir():
        raise AuditError(f"Addverb 정제본이 없습니다: {dataset_root}")

    records, _ = collect_records(dataset_root)
    leakage_rows, source_summary = audit_source_keys(records)
    add_perceptual_hashes(records)
    phash_rows, distance_counts = audit_phash_pairs(records)
    sequence_rows = audit_sequence_proximity(records)
    comparison_manifest = render_comparisons(
        leakage_rows,
        records,
        reports_dir / "figures" / "addverb_split_leakage",
        args.comparison_count,
    )
    phash_comparison_manifest = render_phash_comparisons(
        phash_rows,
        reports_dir / "figures" / "addverb_split_leakage",
        args.comparison_count,
    )

    write_csv(
        reports_dir / "addverb_split_source_leakage.csv",
        leakage_rows,
        ["source_key", "family", "evidence", "split_combination", "train_images", "valid_images", "test_images", "total_images", "classes", "image_paths"],
    )
    write_csv(
        reports_dir / "addverb_near_duplicate_pairs.csv",
        phash_rows,
        ["left_split", "right_split", "phash_distance", "same_source_key", "same_reliable_source_key", "left_source_key", "right_source_key", "left_classes", "right_classes", "left_image", "right_image"],
    )
    sequence_fields = sorted({key for row in sequence_rows for key in row})
    write_csv(reports_dir / "addverb_sequence_proximity.csv", sequence_rows, sequence_fields)
    write_csv(
        reports_dir / "addverb_split_comparison_manifest.csv",
        comparison_manifest,
        ["source_key", "comparison_path", "left_split", "left_image", "right_split", "right_image"],
    )
    write_csv(
        reports_dir / "addverb_phash_comparison_manifest.csv",
        phash_comparison_manifest,
        ["phash_distance", "comparison_path", "left_split", "left_image", "right_split", "right_image"],
    )
    report_section = build_report(
        dataset_root,
        records,
        leakage_rows,
        source_summary,
        phash_rows,
        distance_counts,
        sequence_rows,
        comparison_manifest,
        phash_comparison_manifest,
    )
    (reports_dir / "addverb_split_audit.md").write_text(
        "# Addverb split 품질 Audit 보고서\n\n" + report_section + "\n",
        encoding="utf-8",
    )
    update_project_report(reports_dir / "project_report.md", report_section)

    split_counts = Counter(record["split"] for record in records)
    print(f"신뢰 가능한 동일 source key 교차 split 그룹: {source_summary['reliable_group_count']:,}")
    for split in SPLITS:
        involved = source_summary["reliable_involved_by_split"][split]
        print(f"  {split}: {involved:,}/{split_counts[split]:,} ({100 * involved / split_counts[split]:.2f}%)")
    print(f"pHash 거리 <= {PHASH_DISTANCE_LIMIT} 교차 split 최근접 후보: {len(phash_rows):,}")
    print("split 변경 및 학습은 수행하지 않았습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
