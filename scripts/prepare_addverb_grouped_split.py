"""Addverb 정제본을 촬영 시간/프레임 그룹 단위로 다시 분할한다.

이 스크립트는 ``data/processed/addverb_v1``의 이미지나 label을 이동·복사·수정하지
않는다. 대신 학습 도구가 읽을 수 있는 절대 이미지 경로 목록(``train.txt`` 등)을
새 폴더에 만든다. 같은 데이터를 한 번 더 복사하지 않으면서 기존 split도 보존하기
위해서다.

Roboflow export 설명에는 한 원본 이미지마다 노출을 달리한 3개 버전을 만들었다고
적혀 있다. 따라서 파일 단위 무작위 분할은 연속 장면이나 augmentation 변형을
train과 평가 split에 동시에 넣을 수 있다. 실제 파일명에서 확실히 복원 가능한
정보만 다음과 같이 사용한다.

* ``<nanosecond>_cameraN``: 모든 카메라를 같은 30초 시간 block으로 묶는다.
* ``frame_``, ``pframe_``, ``pframe``, ``fframe_``: 100 frame block으로 묶는다.
* 순수 숫자 파일명: 여러 촬영본에서 번호가 재사용된 사실이 확인되어 train 전용으로
  둔다. 숫자가 같다는 이유만으로 같은 원본이라고 추측하지 않는다.
* 서로 다른 block 사이에는 각각 2초/5 frame의 guard band를 제외한다. 인접 프레임이
  block 경계 양쪽에서 train과 평가 데이터로 갈라지는 것을 막기 위한 의도적인 제외다.

그룹을 80/10/10에 가깝게 배치할 때 이미지 수와 7개 클래스의 bbox 수를 함께
최적화한다. 결과는 언제나 같은 seed에서 재현되며, 학습은 시작하지 않는다.
"""

from __future__ import annotations

import argparse
import ast
import csv
import math
import random
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

SPLITS = ("train", "valid", "test")
SPLIT_INDEX = {name: index for index, name in enumerate(SPLITS)}
TARGET_RATIOS = (0.80, 0.10, 0.10)
REPORT_START = "<!-- ADDVERB_GROUPED_SPLIT_START -->"
REPORT_END = "<!-- ADDVERB_GROUPED_SPLIT_END -->"

# 약 0.6초 간격으로 촬영된 timestamp 데이터에서 2초는 최소 3개 안팎의 원본
# frame을 건너뛰게 한다. frame 번호 데이터는 동일 목적의 5 frame 간격을 둔다.
TIME_BLOCK_SECONDS = 30
TIME_GUARD_SECONDS = 2
FRAME_BLOCK_SIZE = 100
FRAME_GUARD_SIZE = 5
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}


class AuditError(RuntimeError):
    """데이터 정합성이 깨졌을 때 부분 결과 생성을 막기 위한 예외다."""


def parse_data_yaml_names(path: Path) -> list[str]:
    """현재 Addverb data.yaml의 한 줄 ``names: [...]`` 클래스 목록을 읽는다.

    이 스크립트는 split manifest만 만들므로 범용 YAML 패키지를 추가하지 않는다.
    실제 v1 파일에서 확인한 Python-list 형식만 허용하고, 다른 구조가 들어오면 조용히
    추측하지 않고 오류로 중단한다.
    """

    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        if raw_line.strip().startswith("names:"):
            value = raw_line.split(":", 1)[1].strip()
            try:
                names = ast.literal_eval(value)
            except (SyntaxError, ValueError) as error:
                raise AuditError(f"data.yaml names 목록을 해석할 수 없습니다: {path}") from error
            if not isinstance(names, list) or not names or not all(isinstance(name, str) for name in names):
                raise AuditError(f"data.yaml names가 문자열 목록이 아닙니다: {path}")
            return names
    raise AuditError(f"data.yaml에 names 항목이 없습니다: {path}")


@dataclass
class Record:
    """이미지 하나와 대응 label, 파일명에서 확인한 계보 정보를 보관한다."""

    image_path: Path
    label_path: Path
    original_split: str
    source_key: str
    family: str
    sequence_value: int | None
    bbox_by_class: Counter[int]
    group_id: str = ""
    new_split: str = ""
    exclusion_reason: str = ""

    @property
    def bbox_count(self) -> int:
        return sum(self.bbox_by_class.values())


@dataclass
class Group:
    """절대로 서로 다른 split으로 나누지 않을 이미지 묶음이다."""

    group_id: str
    family: str
    records: list[Record] = field(default_factory=list)
    bbox_by_class: Counter[int] = field(default_factory=Counter)

    def add(self, record: Record) -> None:
        self.records.append(record)
        self.bbox_by_class.update(record.bbox_by_class)

    @property
    def image_count(self) -> int:
        return len(self.records)


def parse_args() -> argparse.Namespace:
    """프로젝트 기준 경로와 재현성 seed를 CLI 인자로 받는다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Addverb 누출 방지 group split 생성")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--output-root", type=Path)
    parser.add_argument("--reports-dir", type=Path)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--random-trials", type=int, default=20000)
    parser.add_argument("--local-steps", type=int, default=50000)
    return parser.parse_args()


def resolve_paths(args: argparse.Namespace) -> dict[str, Path]:
    """입력·출력 경로를 명시적으로 결정하고 원본 덮어쓰기를 막는다."""

    project_root = args.project_root.expanduser().resolve()
    source_root = (args.source_root or project_root / "data" / "processed" / "addverb_v1").expanduser().resolve()
    output_root = (
        args.output_root or project_root / "data" / "processed" / "addverb_v2_grouped"
    ).expanduser().resolve()
    reports_dir = (args.reports_dir or project_root / "reports").expanduser().resolve()
    if source_root == output_root:
        raise AuditError("source-root와 output-root가 같아 기존 데이터를 덮어쓸 수 있습니다.")
    return {
        "project_root": project_root,
        "source_root": source_root,
        "output_root": output_root,
        "reports_dir": reports_dir,
    }


def source_frame_key(image_path: Path) -> str:
    """Roboflow가 덧붙인 augmentation hash만 제거한다."""

    return re.sub(r"\.rf\.[0-9a-f]+$", "", image_path.stem, flags=re.IGNORECASE)


def classify_source_key(source_key: str) -> tuple[str, int | None]:
    """실제 관찰된 파일명만 timestamp/연속 frame/불명 형식으로 분류한다.

    순수 숫자는 frame처럼 보여도 여러 영상의 ``0``, ``1`` 등이 충돌하므로 연속
    번호로 취급하지 않는다. 이 구분이 기존 Audit의 오탐을 바로잡는 핵심이다.
    """

    timestamp = re.fullmatch(r"(\d{15,20})_camera\d+_png_jpg", source_key, flags=re.IGNORECASE)
    if timestamp:
        return "timestamp", int(timestamp.group(1))
    patterns = (
        ("frame", r"frame_(\d+)_jpg"),
        ("pframe_us", r"pframe_(\d+)_jpg"),
        ("pframe", r"pframe(\d+)_jpg"),
        ("fframe", r"fframe_(\d+)_jpg"),
    )
    for family, pattern in patterns:
        match = re.fullmatch(pattern, source_key, flags=re.IGNORECASE)
        if match:
            return family, int(match.group(1))
    if re.fullmatch(r"\d+_jpg", source_key):
        return "numeric_ambiguous", None
    return "other_ambiguous", None


def read_bbox_counts(label_path: Path, class_count: int) -> Counter[int]:
    """YOLO label의 class_id를 검증하면서 클래스별 bbox 수를 센다."""

    counts: Counter[int] = Counter()
    for line_number, raw_line in enumerate(label_path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        if not raw_line.strip():
            continue
        fields = raw_line.split()
        if len(fields) != 5:
            raise AuditError(f"YOLO 필드가 5개가 아닙니다: {label_path}:{line_number}")
        try:
            class_id = int(fields[0])
            values = [float(value) for value in fields[1:]]
        except ValueError as error:
            raise AuditError(f"YOLO 숫자 해석 실패: {label_path}:{line_number}") from error
        if not 0 <= class_id < class_count:
            raise AuditError(f"정의되지 않은 class_id={class_id}: {label_path}:{line_number}")
        if any(not math.isfinite(value) for value in values):
            raise AuditError(f"bbox에 유한하지 않은 값이 있습니다: {label_path}:{line_number}")
        counts[class_id] += 1
    return counts


def collect_records(source_root: Path) -> tuple[list[Record], list[str]]:
    """v1의 이미지-label 1:1 대응을 다시 확인하고 전체 레코드를 읽는다."""

    yaml_files = sorted((*source_root.glob("*.yaml"), *source_root.glob("*.yml")))
    if len(yaml_files) != 1:
        raise AuditError(f"data.yaml을 하나로 결정할 수 없습니다: {source_root}")
    class_names = parse_data_yaml_names(yaml_files[0])
    records: list[Record] = []
    seen_paths: set[Path] = set()
    for split in SPLITS:
        image_dir = source_root / split / "images"
        label_dir = source_root / split / "labels"
        if not image_dir.is_dir() or not label_dir.is_dir():
            raise AuditError(f"split 폴더가 없습니다: {split}")
        for image_path in sorted(image_dir.iterdir()):
            if not image_path.is_file() or image_path.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            resolved_image = image_path.resolve()
            if resolved_image in seen_paths:
                raise AuditError(f"같은 이미지 경로가 두 번 발견됐습니다: {resolved_image}")
            seen_paths.add(resolved_image)
            label_path = label_dir / f"{image_path.stem}.txt"
            if not label_path.is_file():
                raise AuditError(f"이미지에 대응하는 label이 없습니다: {image_path}")
            key = source_frame_key(image_path)
            family, value = classify_source_key(key)
            records.append(
                Record(
                    image_path=resolved_image,
                    label_path=label_path.resolve(),
                    original_split=split,
                    source_key=key,
                    family=family,
                    sequence_value=value,
                    bbox_by_class=read_bbox_counts(label_path, len(class_names)),
                )
            )
    return records, class_names


def assign_group_ids(records: list[Record]) -> None:
    """확실한 시간/프레임 정보로 group ID 또는 제외 사유를 지정한다."""

    timestamp_values = [record.sequence_value for record in records if record.family == "timestamp"]
    if not timestamp_values:
        raise AuditError("timestamp 형식 이미지가 없어 기준 block을 만들 수 없습니다.")
    timestamp_anchor = min(value for value in timestamp_values if value is not None)
    time_keep_ns = TIME_BLOCK_SECONDS * 1_000_000_000
    time_cycle_ns = (TIME_BLOCK_SECONDS + TIME_GUARD_SECONDS) * 1_000_000_000
    frame_cycle = FRAME_BLOCK_SIZE + FRAME_GUARD_SIZE

    for record in records:
        if record.family == "timestamp":
            assert record.sequence_value is not None
            offset = record.sequence_value - timestamp_anchor
            block, position = divmod(offset, time_cycle_ns)
            if position >= time_keep_ns:
                record.exclusion_reason = f"timestamp_guard_{TIME_GUARD_SECONDS}s"
            else:
                # camera 번호를 group ID에 넣지 않아 같은 시간대의 모든 카메라가
                # 반드시 같은 split으로 이동한다.
                record.group_id = f"timestamp_block_{block:04d}"
        elif record.family in {"frame", "pframe_us", "pframe", "fframe"}:
            assert record.sequence_value is not None
            block, position = divmod(record.sequence_value, frame_cycle)
            if position >= FRAME_BLOCK_SIZE:
                record.exclusion_reason = f"frame_guard_{FRAME_GUARD_SIZE}frames"
            else:
                record.group_id = f"{record.family}_block_{block:04d}"
        elif record.family == "numeric_ambiguous":
            record.group_id = "numeric_ambiguous_train_only"
        else:
            record.group_id = "other_ambiguous_train_only"


def build_groups(records: list[Record]) -> tuple[list[Group], list[Record]]:
    """guard 제외 레코드와 유지할 그룹 목록을 분리한다."""

    by_id: dict[str, Group] = {}
    excluded = []
    for record in records:
        if record.exclusion_reason:
            excluded.append(record)
            continue
        group = by_id.setdefault(record.group_id, Group(record.group_id, record.family))
        group.add(record)
    return sorted(by_id.values(), key=lambda group: group.group_id), excluded


def split_totals(
    groups: list[Group], assignment: list[int], class_count: int
) -> tuple[list[int], list[list[int]]]:
    """현재 group 배치의 split별 이미지 수와 bbox 벡터를 계산한다."""

    images = [0, 0, 0]
    boxes = [[0] * class_count for _ in SPLITS]
    for group, split_index in zip(groups, assignment):
        images[split_index] += group.image_count
        for class_id, count in group.bbox_by_class.items():
            boxes[split_index][class_id] += count
    return images, boxes


def assignment_score(groups: list[Group], assignment: list[int], class_count: int) -> float:
    """이미지 비율과 모든 클래스 bbox 비율이 80/10/10에 가까운지 점수화한다."""

    images, boxes = split_totals(groups, assignment, class_count)
    total_images = sum(images)
    total_boxes = [sum(boxes[split][class_id] for split in range(3)) for class_id in range(class_count)]
    score = 0.0
    for split_index, ratio in enumerate(TARGET_RATIOS):
        image_target = total_images * ratio
        score += 4.0 * ((images[split_index] - image_target) / max(image_target, 1.0)) ** 2
        for class_id, class_total in enumerate(total_boxes):
            target = class_total * ratio
            score += ((boxes[split_index][class_id] - target) / max(target, 10.0)) ** 2 / class_count
    # 평가 split에 클래스가 하나도 없으면 좋은 일반화 평가가 불가능하므로 큰 벌점을 준다.
    for split_index in (1, 2):
        score += 100.0 * sum(boxes[split_index][class_id] == 0 for class_id in range(class_count))
    return score


def optimize_assignment(groups: list[Group], class_count: int, seed: int, trials: int, steps: int) -> list[int]:
    """고정 train 그룹을 지키면서 deterministic random/local search로 배치한다."""

    fixed_train = {
        index
        for index, group in enumerate(groups)
        if group.group_id in {"numeric_ambiguous_train_only", "other_ambiguous_train_only"}
    }
    movable = [index for index in range(len(groups)) if index not in fixed_train]
    if len(movable) < 3:
        raise AuditError("group 수가 너무 적어 train/valid/test를 만들 수 없습니다.")
    rng = random.Random(seed)
    best_assignment: list[int] | None = None
    best_score = float("inf")

    # 많은 무작위 시작점 중 희소 클래스와 전체 크기가 함께 맞는 후보를 먼저 찾는다.
    for _ in range(trials):
        assignment = [0] * len(groups)
        for index in movable:
            value = rng.random()
            assignment[index] = 0 if value < 0.80 else 1 if value < 0.90 else 2
        if 1 not in assignment or 2 not in assignment:
            continue
        score = assignment_score(groups, assignment, class_count)
        if score < best_score:
            best_score = score
            best_assignment = assignment
    if best_assignment is None:
        raise AuditError("유효한 초기 group split을 찾지 못했습니다.")

    # 가장 좋은 시작점에서 한 group 이동과 두 group 교환을 반복해 미세 조정한다.
    assignment = best_assignment[:]
    for step in range(steps):
        candidate = assignment[:]
        if step % 3:
            index = rng.choice(movable)
            candidate[index] = rng.randrange(3)
        else:
            left, right = rng.sample(movable, 2)
            candidate[left], candidate[right] = candidate[right], candidate[left]
        score = assignment_score(groups, candidate, class_count)
        if score < best_score:
            assignment, best_assignment, best_score = candidate, candidate[:], score
    return best_assignment


def apply_assignment(groups: list[Group], assignment: list[int]) -> None:
    """선택한 split을 그룹 안의 모든 이미지에 동일하게 기록한다."""

    for group, split_index in zip(groups, assignment):
        for record in group.records:
            record.new_split = SPLITS[split_index]


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    """Excel에서도 한글이 보이는 UTF-8 BOM CSV를 쓴다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_split_package(output_root: Path, records: list[Record], class_names: list[str]) -> None:
    """이미지 복사 없이 경로 목록과 전용 data.yaml을 staging 후 생성한다."""

    if output_root.exists():
        raise AuditError(f"출력 폴더가 이미 있어 덮어쓰지 않았습니다: {output_root}")
    output_root.parent.mkdir(parents=True, exist_ok=True)
    staging = output_root.with_name(f".{output_root.name}.building")
    if staging.exists():
        raise AuditError(f"이전 미완료 staging 폴더가 있습니다: {staging}")
    staging.mkdir(parents=True)
    for split in SPLITS:
        paths = sorted(
            record.image_path.as_posix() for record in records if record.new_split == split
        )
        (staging / f"{split}.txt").write_text("\n".join(paths) + "\n", encoding="utf-8")
    yaml_text = (
        "# 촬영 시간/프레임 group 기반 split. 이미지와 label은 addverb_v1을 읽기만 합니다.\n"
        f"path: '{output_root.as_posix()}'\n"
        "train: train.txt\n"
        "val: valid.txt\n"
        "test: test.txt\n\n"
        f"nc: {len(class_names)}\n"
        f"names: {class_names!r}\n"
    )
    (staging / "data.yaml").write_text(yaml_text, encoding="utf-8")
    (staging / ".prepared_by_grouped_split_script").write_text(
        "addverb_v1을 수정하지 않는 group split 경로 목록입니다.\n", encoding="utf-8"
    )
    staging.rename(output_root)


def nearest_cross_split_distance(records: list[Record], family: str) -> float | None:
    """한 sequence family에서 서로 다른 split 사이의 최소 번호/시간 거리를 구한다."""

    values_by_split = {
        split: sorted({record.sequence_value for record in records if record.family == family and record.new_split == split})
        for split in SPLITS
    }
    minimum: int | None = None
    for left_index, left_split in enumerate(SPLITS):
        for right_split in SPLITS[left_index + 1 :]:
            left_values = values_by_split[left_split]
            right_values = values_by_split[right_split]
            right_position = 0
            for left_value in left_values:
                assert left_value is not None
                while right_position + 1 < len(right_values) and abs(right_values[right_position + 1] - left_value) <= abs(right_values[right_position] - left_value):
                    right_position += 1
                if right_values:
                    distance = abs(right_values[right_position] - left_value)
                    minimum = distance if minimum is None else min(minimum, distance)
    if minimum is None:
        return None
    return minimum / 1_000_000_000 if family == "timestamp" else float(minimum)


def validate_result(records: list[Record], output_root: Path) -> dict[str, Any]:
    """경로 중복, label 존재, source key 누출, guard 거리를 최종 검증한다."""

    selected = [record for record in records if record.new_split]
    selected_paths = [record.image_path for record in selected]
    if len(selected_paths) != len(set(selected_paths)):
        raise AuditError("새 split 목록 안에 이미지 경로 중복이 있습니다.")
    if any(not record.image_path.is_file() or not record.label_path.is_file() for record in selected):
        raise AuditError("새 split이 가리키는 이미지 또는 label이 없습니다.")
    for split in SPLITS:
        listed = {
            Path(line.strip()).resolve()
            for line in (output_root / f"{split}.txt").read_text(encoding="utf-8").splitlines()
            if line.strip()
        }
        expected = {record.image_path for record in selected if record.new_split == split}
        if listed != expected:
            raise AuditError(f"{split}.txt 내용과 계산 결과가 다릅니다.")

    # 순수 숫자를 제외한 신뢰 가능한 key는 모든 augmentation이 한 split에 있어야 한다.
    splits_by_key: dict[tuple[str, str], set[str]] = defaultdict(set)
    for record in selected:
        if record.family not in {"numeric_ambiguous", "other_ambiguous"}:
            splits_by_key[(record.family, record.source_key)].add(record.new_split)
    leaked_keys = [key for key, splits in splits_by_key.items() if len(splits) > 1]
    if leaked_keys:
        raise AuditError(f"신뢰 가능한 source key가 split을 가로지릅니다: {len(leaked_keys)}개")

    timestamp_gap = nearest_cross_split_distance(selected, "timestamp")
    frame_gaps = {
        family: nearest_cross_split_distance(selected, family)
        for family in ("frame", "pframe_us", "pframe", "fframe")
    }
    return {
        "selected_images": len(selected),
        "excluded_images": len(records) - len(selected),
        "reliable_source_key_leaks": len(leaked_keys),
        "timestamp_min_cross_split_seconds": timestamp_gap,
        "frame_min_cross_split_distances": frame_gaps,
    }


def build_report(
    source_root: Path,
    output_root: Path,
    records: list[Record],
    groups: list[Group],
    excluded: list[Record],
    class_names: list[str],
    validation: dict[str, Any],
    seed: int,
) -> str:
    """재분할 정책, 통계, 검증 결과를 한국어 Markdown으로 만든다."""

    selected = [record for record in records if record.new_split]
    image_counts = Counter(record.new_split for record in selected)
    bbox_counts = {split: Counter() for split in SPLITS}
    for record in selected:
        bbox_counts[record.new_split].update(record.bbox_by_class)
    total_images = len(selected)
    lines = [
        "# Addverb group 기반 재분할 보고서",
        "",
        REPORT_START,
        "## Addverb group 기반 재분할",
        "",
        f"> 생성 시각: {datetime.now().astimezone().isoformat(timespec='seconds')}  ",
        f"> 입력: `{source_root}`  ",
        f"> 출력: `{output_root}`  ",
        "> 상태: split manifest 생성 및 검증 완료, 학습 미실행",
        "",
        "### 정정한 Audit 판단",
        "",
        "순수 숫자 파일명은 서로 다른 촬영본에서 번호가 재사용되므로 같은 숫자를 동일 원본으로 판단하지 않았다. "
        "이전 305개 동일-key 후보 중 numeric 계열 41개는 확정 누출에서 제외하고, timestamp+camera가 같은 264개만 신뢰 가능한 key 누출로 분류한다.",
        "",
        "### 분할 정책",
        "",
        f"- timestamp 데이터: 모든 카메라를 합친 {TIME_BLOCK_SECONDS}초 block, block 사이 {TIME_GUARD_SECONDS}초 제외",
        f"- 명시적 frame 데이터: {FRAME_BLOCK_SIZE} frame block, block 사이 {FRAME_GUARD_SIZE} frame 제외",
        "- 순수 숫자/해석 불가 파일: 출처 오판을 피하기 위해 train 전용",
        f"- group 배치: seed={seed}, 이미지 수와 클래스별 bbox 수를 함께 고려한 80/10/10 최적화",
        "- 저장 방식: 이미지를 복사하지 않고 addverb_v1의 절대 경로 manifest 사용",
        "",
        "### 결과 이미지 수",
        "",
        "| split | 이미지 | 비율 | bbox |",
        "| --- | ---: | ---: | ---: |",
    ]
    for split in SPLITS:
        lines.append(
            f"| {split} | {image_counts[split]} | {image_counts[split] / total_images * 100:.2f}% | {sum(bbox_counts[split].values())} |"
        )
    lines.extend(
        [
            f"| guard 제외 | {len(excluded)} | {len(excluded) / len(records) * 100:.2f}% (v1 기준) | {sum(record.bbox_count for record in excluded)} |",
            "",
            "### 클래스별 bbox",
            "",
            "| class | train | valid | test | 전체 |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for class_id, class_name in enumerate(class_names):
        values = [bbox_counts[split][class_id] for split in SPLITS]
        lines.append(f"| {class_name} | {values[0]} | {values[1]} | {values[2]} | {sum(values)} |")
    lines.extend(
        [
            "",
            "### 검증",
            "",
            f"- 유지 이미지: {validation['selected_images']:,}장",
            f"- 제외 이미지: {validation['excluded_images']:,}장",
            f"- 신뢰 가능한 source key의 교차 split 누출: {validation['reliable_source_key_leaks']}개",
            f"- timestamp 교차 split 최소 간격: {validation['timestamp_min_cross_split_seconds']}초",
            f"- frame 계열 교차 split 최소 간격: {validation['frame_min_cross_split_distances']}",
            f"- 유지 group: {len(groups)}개",
            "- 각 manifest 경로의 이미지와 대응 label 존재 및 split 간 경로 중복 없음",
            "- 원본, addverb_v1, annotation, taxonomy는 수정하지 않았으며 학습도 실행하지 않음",
            "",
            REPORT_END,
            "",
        ]
    )
    return "\n".join(lines)


def update_project_report(path: Path, section: str) -> None:
    """통합 보고서에서 이 스크립트 소유 구간만 교체한다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text(encoding="utf-8") if path.exists() else "# Project Report\n"
    start = existing.find(REPORT_START)
    end = existing.find(REPORT_END)
    body_start = section.find(REPORT_START)
    body = section[body_start:].strip()
    if start >= 0 and end >= start:
        end += len(REPORT_END)
        updated = existing[:start].rstrip() + "\n\n" + body + "\n" + existing[end:].lstrip("\n")
    else:
        updated = existing.rstrip() + "\n\n" + body + "\n"
    path.write_text(updated, encoding="utf-8")


def main() -> int:
    """group split을 생성하고 CSV/Markdown 보고서와 검증 결과를 남긴다."""

    args = parse_args()
    paths = resolve_paths(args)
    records, class_names = collect_records(paths["source_root"])
    assign_group_ids(records)
    groups, excluded = build_groups(records)
    assignment = optimize_assignment(groups, len(class_names), args.seed, args.random_trials, args.local_steps)
    apply_assignment(groups, assignment)
    write_split_package(paths["output_root"], records, class_names)
    validation = validate_result(records, paths["output_root"])

    manifest_rows = []
    for record in sorted(records, key=lambda item: item.image_path.as_posix().lower()):
        manifest_rows.append(
            {
                "image_path": str(record.image_path),
                "label_path": str(record.label_path),
                "original_split": record.original_split,
                "new_split": record.new_split or "excluded",
                "family": record.family,
                "source_key": record.source_key,
                "sequence_value": record.sequence_value if record.sequence_value is not None else "",
                "group_id": record.group_id,
                "bbox_count": record.bbox_count,
                "classes": ";".join(class_names[index] for index in sorted(record.bbox_by_class)),
                "exclusion_reason": record.exclusion_reason,
            }
        )
    write_csv(
        paths["reports_dir"] / "addverb_grouped_split_manifest.csv",
        manifest_rows,
        list(manifest_rows[0]),
    )
    group_rows = []
    for group in groups:
        split = group.records[0].new_split
        row: dict[str, Any] = {
            "group_id": group.group_id,
            "family": group.family,
            "new_split": split,
            "image_count": group.image_count,
            "bbox_count": sum(group.bbox_by_class.values()),
        }
        row.update({f"bbox_{name}": group.bbox_by_class[index] for index, name in enumerate(class_names)})
        group_rows.append(row)
    write_csv(
        paths["reports_dir"] / "addverb_grouped_split_groups.csv",
        group_rows,
        list(group_rows[0]),
    )
    report = build_report(
        paths["source_root"],
        paths["output_root"],
        records,
        groups,
        excluded,
        class_names,
        validation,
        args.seed,
    )
    (paths["reports_dir"] / "addverb_grouped_split_report.md").write_text(report, encoding="utf-8")
    update_project_report(paths["reports_dir"] / "project_report.md", report)

    print(f"Addverb group split 완료: {paths['output_root']}")
    print(
        "이미지 수: "
        + ", ".join(f"{split}={sum(record.new_split == split for record in records)}" for split in SPLITS)
        + f", excluded={len(excluded)}"
    )
    print(f"신뢰 가능한 source key 누출: {validation['reliable_source_key_leaks']}")
    print("학습은 실행하지 않았습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
