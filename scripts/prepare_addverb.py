"""Addverb 원본을 수정하지 않고 정확 중복을 제외한 정제본을 만든다.

현재 Addverb의 원본 ``data.yaml``은 실제 split 폴더와 맞지 않는 상대 경로를
가지므로 그대로 학습 설정으로 사용하지 않는다. 이 스크립트는 실제
``train|valid|test/images``와 ``labels``를 1:1로 확인하고 다음을 수행한다.

1. 이미지 byte의 SHA-256이 같은 정확 중복 그룹을 찾는다.
2. 같은 이미지들의 YOLO annotation 의미가 같은지 확인한다.
3. 그룹마다 한 쌍만 남겨 ``data/processed/addverb_v1``에 독립 복사한다.
4. 정제본의 실제 절대 경로를 사용한 전용 ``data.yaml``을 생성한다.
5. 제거 내역과 전후 통계를 ``reports``에 기록한다.

복사본을 만드는 이유는 hard link나 원본 내 삭제보다 저장 공간은 더 사용하지만,
향후 정제본을 편집하더라도 원본 파일이 함께 바뀌지 않게 보장하기 위해서다.
이 단계에서는 클래스 이름/ID와 bbox 값을 변경하지 않으며 학습도 실행하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import shutil
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from audit_datasets import AuditError, IMAGE_EXTENSIONS, parse_data_yaml_names, validate_yolo_values


SPLITS = ("train", "valid", "test")
# 같은 이미지가 서로 다른 split에 있을 경우 평가 오염을 막기 위해 test, valid를
# train보다 우선 보존한다. 현재 실제 데이터의 285개 중복 그룹은 모두 train 내부다.
KEEP_PRIORITY = {"test": 0, "valid": 1, "train": 2}


def parse_args() -> argparse.Namespace:
    """프로젝트 기준 기본 경로와 선택적 CLI 경로를 읽는다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Addverb 정확 중복 제거 정제본 생성")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument("--source-root", type=Path)
    parser.add_argument("--output-root", type=Path)
    parser.add_argument("--reports-dir", type=Path)
    return parser.parse_args()


def resolve_paths(args: argparse.Namespace) -> dict[str, Path]:
    """모든 작업 경로를 명시적으로 결정한다.

    경로를 코드에 고정하지 않고 프로젝트 위치 또는 CLI 인자로 계산한다. 정제본은
    반드시 프로젝트의 ``data/processed`` 아래를 기본값으로 사용한다.
    """

    project_root = args.project_root.expanduser().resolve()
    source_root = (args.source_root or project_root / "Warehouse_v1i").expanduser().resolve()
    output_root = (args.output_root or project_root / "data" / "processed" / "addverb_v1").expanduser().resolve()
    reports_dir = (args.reports_dir or project_root / "reports").expanduser().resolve()
    return {
        "project_root": project_root,
        "source_root": source_root,
        "output_root": output_root,
        "reports_dir": reports_dir,
    }


def normalized_label_signature(label_path: Path, class_count: int) -> tuple[str, ...]:
    """YOLO label을 검증하고 순서와 공백에 독립적인 비교 표현을 반환한다.

    객체 행의 순서는 annotation 의미에 영향을 주지 않으므로 정렬해 비교한다.
    동일 이미지의 label 의미가 다르면 어느 쪽이 맞는지 자동 판단하지 않고 즉시
    중단한다. 잘못된 annotation을 조용히 버리는 것보다 사람 검수가 안전하다.
    """

    normalized_lines = []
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
        bbox_error = validate_yolo_values(values)
        if bbox_error:
            raise AuditError(f"{bbox_error}: {label_path}:{line_number}")
        # float 문자열의 표현을 임의로 바꾸지 않고, 비교할 때만 연속 공백을 하나로 줄인다.
        normalized_lines.append(" ".join(fields))
    return tuple(sorted(normalized_lines))


def collect_records(source_root: Path, class_names: list[str]) -> list[dict[str, Any]]:
    """split마다 이미지와 label이 정확히 1:1인지 확인하고 파일 레코드를 만든다."""

    records = []
    for split in SPLITS:
        image_dir = source_root / split / "images"
        label_dir = source_root / split / "labels"
        if not image_dir.is_dir() or not label_dir.is_dir():
            raise AuditError(f"Addverb split 폴더가 없습니다: {split}")
        image_paths = sorted(
            path for path in image_dir.iterdir() if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
        )
        label_paths = sorted(path for path in label_dir.glob("*.txt") if path.is_file())
        images_by_stem = {path.stem: path for path in image_paths}
        labels_by_stem = {path.stem: path for path in label_paths}
        if len(images_by_stem) != len(image_paths):
            raise AuditError(f"{split}/images 안에 stem이 같은 이미지가 있습니다.")
        if len(labels_by_stem) != len(label_paths):
            raise AuditError(f"{split}/labels 안에 stem이 같은 txt가 있습니다.")
        missing_labels = sorted(set(images_by_stem) - set(labels_by_stem))
        orphan_labels = sorted(set(labels_by_stem) - set(images_by_stem))
        if missing_labels or orphan_labels:
            raise AuditError(
                f"{split} 이미지-label 1:1 연결 실패: missing={len(missing_labels)}, orphan={len(orphan_labels)}"
            )
        for stem in sorted(images_by_stem):
            image_path = images_by_stem[stem]
            label_path = labels_by_stem[stem]
            signature = normalized_label_signature(label_path, len(class_names))
            records.append(
                {
                    "split": split,
                    "image_path": image_path,
                    "label_path": label_path,
                    "label_signature": signature,
                    "bbox_count": len(signature),
                    "file_size": image_path.stat().st_size,
                }
            )
    return records


def add_image_hashes(records: list[dict[str, Any]]) -> None:
    """파일 크기가 같은 후보만 읽어 SHA-256을 계산한다.

    유일한 크기의 파일은 그 자체가 중복일 수 없지만, 통계 보고서에 모든 보존 파일의
    digest가 필요하지 않으므로 중복 가능 그룹에만 해시를 계산해 실행 시간을 줄인다.
    """

    records_by_size: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        records_by_size[record["file_size"]].append(record)
    for same_size_records in records_by_size.values():
        if len(same_size_records) < 2:
            continue
        for record in same_size_records:
            digest = hashlib.sha256()
            with record["image_path"].open("rb") as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
            record["sha256"] = digest.hexdigest()


def decide_duplicates(
    records: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """정확 중복 그룹에서 보존/제외 파일을 결정한다.

    반환값은 보존 레코드, 제외 레코드, CSV용 제거 상세다. SHA-256이 같아도 label이
    다르면 자동 제거하지 않는다. 현재와 달리 향후 split을 가로지르는 중복이 생기면
    test > valid > train 순으로 한 장만 보존해 평가 데이터가 train에 노출되지 않게 한다.
    """

    by_digest: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        digest = record.get("sha256")
        if digest:
            by_digest[digest].append(record)
    duplicate_groups = [group for group in by_digest.values() if len(group) > 1]

    removed_ids: set[int] = set()
    removal_rows = []
    removed_records = []
    for group_number, group in enumerate(sorted(duplicate_groups, key=lambda group: group[0]["sha256"]), start=1):
        signatures = {record["label_signature"] for record in group}
        if len(signatures) != 1:
            paths = " | ".join(str(record["image_path"]) for record in group)
            raise AuditError(f"동일 이미지의 label 내용이 서로 다릅니다. 사람 검수가 필요합니다: {paths}")
        ordered = sorted(
            group,
            key=lambda record: (KEEP_PRIORITY[record["split"]], record["image_path"].as_posix().lower()),
        )
        kept = ordered[0]
        for removed in ordered[1:]:
            removed_ids.add(id(removed))
            removed_records.append(removed)
            removal_rows.append(
                {
                    "group_id": group_number,
                    "sha256": removed["sha256"],
                    "kept_split": kept["split"],
                    "kept_image": str(kept["image_path"]),
                    "removed_split": removed["split"],
                    "removed_image": str(removed["image_path"]),
                    "kept_label": str(kept["label_path"]),
                    "removed_label": str(removed["label_path"]),
                    "bbox_count": removed["bbox_count"],
                    "labels_equal": "yes",
                }
            )
    kept_records = [record for record in records if id(record) not in removed_ids]
    return kept_records, removed_records, removal_rows


def copy_processed_dataset(
    kept_records: list[dict[str, Any]],
    output_root: Path,
    class_names: list[str],
) -> None:
    """정제본을 staging 폴더에 독립 복사한 뒤 한 번에 최종 경로로 이동한다."""

    if output_root.exists():
        raise AuditError(
            f"출력 폴더가 이미 있어 덮어쓰지 않았습니다: {output_root}. "
            "기존 결과를 검토한 뒤 다른 --output-root를 지정하세요."
        )
    output_root.parent.mkdir(parents=True, exist_ok=True)
    staging_root = output_root.with_name(f".{output_root.name}.building")
    if staging_root.exists():
        raise AuditError(f"이전 미완료 staging 폴더가 있습니다: {staging_root}")
    for split in SPLITS:
        (staging_root / split / "images").mkdir(parents=True, exist_ok=True)
        (staging_root / split / "labels").mkdir(parents=True, exist_ok=True)

    # copy2는 실제 데이터를 분리 복사하면서 원본 수정 시간도 보존해 추적성을 높인다.
    for record in kept_records:
        split = record["split"]
        shutil.copy2(record["image_path"], staging_root / split / "images" / record["image_path"].name)
        shutil.copy2(record["label_path"], staging_root / split / "labels" / record["label_path"].name)

    # 최종 위치를 기준으로 절대 path를 생성한다. 경로가 코드에 고정된 것이 아니라
    # 실행 시 output-root에서 만들어지므로 프로젝트를 옮긴 뒤 재실행하면 자동 갱신된다.
    final_path = output_root.as_posix()
    yaml_text = (
        "# prepare_addverb.py가 생성한 정제본 전용 설정입니다. 원본 data.yaml은 수정하지 않았습니다.\n"
        f"path: '{final_path}'\n"
        "train: train/images\n"
        "val: valid/images\n"
        "test: test/images\n\n"
        f"nc: {len(class_names)}\n"
        f"names: {class_names!r}\n"
    )
    (staging_root / "data.yaml").write_text(yaml_text, encoding="utf-8")
    (staging_root / ".prepared_by_addverb_script").write_text(
        "원본 수정 없이 exact duplicate을 제외해 생성한 정제본입니다.\n",
        encoding="utf-8",
    )
    staging_root.rename(output_root)


def validate_processed_dataset(
    output_root: Path,
    expected_records: list[dict[str, Any]],
    class_names: list[str],
) -> dict[str, Any]:
    """복사 완료 후 파일 수, label, bbox와 YAML 경로를 처음부터 다시 검증한다."""

    expected_by_split = Counter(record["split"] for record in expected_records)
    expected_bbox_by_split = Counter()
    expected_bbox_by_class = Counter()
    for record in expected_records:
        expected_bbox_by_split[record["split"]] += record["bbox_count"]
        for line in record["label_signature"]:
            expected_bbox_by_class[int(line.split()[0])] += 1

    actual_by_split = Counter()
    actual_bbox_by_split = Counter()
    actual_bbox_by_class = Counter()
    for split in SPLITS:
        image_dir = output_root / split / "images"
        label_dir = output_root / split / "labels"
        images = sorted(path for path in image_dir.iterdir() if path.suffix.lower() in IMAGE_EXTENSIONS)
        labels = sorted(label_dir.glob("*.txt"))
        if {path.stem for path in images} != {path.stem for path in labels}:
            raise AuditError(f"정제본 {split}의 이미지-label stem이 일치하지 않습니다.")
        actual_by_split[split] = len(images)
        for label_path in labels:
            signature = normalized_label_signature(label_path, len(class_names))
            actual_bbox_by_split[split] += len(signature)
            for line in signature:
                actual_bbox_by_class[int(line.split()[0])] += 1
    if actual_by_split != expected_by_split:
        raise AuditError(f"정제본 이미지 수가 예상과 다릅니다: {actual_by_split} != {expected_by_split}")
    if actual_bbox_by_split != expected_bbox_by_split or actual_bbox_by_class != expected_bbox_by_class:
        raise AuditError("정제본 bbox 통계가 보존 대상 통계와 다릅니다.")

    yaml_path = output_root / "data.yaml"
    yaml_text = yaml_path.read_text(encoding="utf-8")
    expected_path_line = f"path: '{output_root.as_posix()}'"
    if expected_path_line not in yaml_text:
        raise AuditError("정제본 data.yaml의 path가 실제 output 경로와 다릅니다.")
    for split in SPLITS:
        if not (output_root / split / "images").is_dir():
            raise AuditError(f"정제본 split 경로가 없습니다: {split}")
    return {
        "images_by_split": actual_by_split,
        "bbox_by_split": actual_bbox_by_split,
        "bbox_by_class": actual_bbox_by_class,
    }


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    """한글 보고서가 Excel에서도 깨지지 않도록 UTF-8 BOM CSV로 저장한다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def build_statistics_rows(
    source_records: list[dict[str, Any]],
    kept_records: list[dict[str, Any]],
    class_names: list[str],
) -> list[dict[str, Any]]:
    """split 및 클래스별 정제 전후 이미지/bbox 통계를 만든다."""

    rows = []
    for split in (*SPLITS, "total"):
        before = [record for record in source_records if split == "total" or record["split"] == split]
        after = [record for record in kept_records if split == "total" or record["split"] == split]
        rows.append(
            {
                "row_type": "split",
                "split_or_class_id": split,
                "class_name": "",
                "source_image_count": len(before),
                "processed_image_count": len(after),
                "removed_image_count": len(before) - len(after),
                "source_bbox_count": sum(record["bbox_count"] for record in before),
                "processed_bbox_count": sum(record["bbox_count"] for record in after),
                "removed_bbox_count": sum(record["bbox_count"] for record in before) - sum(record["bbox_count"] for record in after),
            }
        )
    before_by_class = Counter()
    after_by_class = Counter()
    for record in source_records:
        before_by_class.update(int(line.split()[0]) for line in record["label_signature"])
    for record in kept_records:
        after_by_class.update(int(line.split()[0]) for line in record["label_signature"])
    for class_id, class_name in enumerate(class_names):
        rows.append(
            {
                "row_type": "class",
                "split_or_class_id": class_id,
                "class_name": class_name,
                "source_image_count": "",
                "processed_image_count": "",
                "removed_image_count": "",
                "source_bbox_count": before_by_class[class_id],
                "processed_bbox_count": after_by_class[class_id],
                "removed_bbox_count": before_by_class[class_id] - after_by_class[class_id],
            }
        )
    return rows


def markdown_table(headers: list[str], rows: list[list[Any]]) -> str:
    """정제 보고서에 사용할 작은 Markdown 표를 만든다."""

    lines = ["| " + " | ".join(headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    lines.extend("| " + " | ".join(str(value) for value in row) + " |" for row in rows)
    return "\n".join(lines)


def write_reports(
    reports_dir: Path,
    project_report_path: Path,
    source_root: Path,
    output_root: Path,
    source_records: list[dict[str, Any]],
    kept_records: list[dict[str, Any]],
    removal_rows: list[dict[str, Any]],
    class_names: list[str],
    statistics_rows: list[dict[str, Any]],
) -> None:
    """제거 상세/통계/설명을 저장하고 project_report.md를 누적 갱신한다."""

    reports_dir.mkdir(parents=True, exist_ok=True)
    write_csv(
        reports_dir / "addverb_duplicate_report.csv",
        removal_rows,
        [
            "group_id",
            "sha256",
            "kept_split",
            "kept_image",
            "removed_split",
            "removed_image",
            "kept_label",
            "removed_label",
            "bbox_count",
            "labels_equal",
        ],
    )
    write_csv(
        reports_dir / "addverb_processed_statistics.csv",
        statistics_rows,
        [
            "row_type",
            "split_or_class_id",
            "class_name",
            "source_image_count",
            "processed_image_count",
            "removed_image_count",
            "source_bbox_count",
            "processed_bbox_count",
            "removed_bbox_count",
        ],
    )

    split_rows = [row for row in statistics_rows if row["row_type"] == "split"]
    class_rows = [row for row in statistics_rows if row["row_type"] == "class"]
    split_table = markdown_table(
        ["split", "원본 이미지", "정제 이미지", "제외", "원본 bbox", "정제 bbox"],
        [
            [
                row["split_or_class_id"],
                row["source_image_count"],
                row["processed_image_count"],
                row["removed_image_count"],
                row["source_bbox_count"],
                row["processed_bbox_count"],
            ]
            for row in split_rows
        ],
    )
    class_table = markdown_table(
        ["원본 ID", "클래스", "원본 bbox", "정제 bbox", "제외 bbox"],
        [
            [
                row["split_or_class_id"],
                row["class_name"],
                row["source_bbox_count"],
                row["processed_bbox_count"],
                row["removed_bbox_count"],
            ]
            for row in class_rows
        ],
    )
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    section = f"""<!-- ADDVERB_PREPARATION_START -->
## Addverb-only 정제본 준비 결과

> 갱신 시각: {generated_at}  
> 학습 상태: 시작하지 않음

- 원본: `{source_root}`
- 정제본: `{output_root}`
- 정제본 설정: `{output_root / 'data.yaml'}`
- 중복 판정: 이미지 byte SHA-256 완전 일치
- 보존 정책: 그룹당 한 이미지-label 쌍, 교차 split 중복이면 test > valid > train 우선
- 클래스 처리: 원본 7개 class ID와 이름을 그대로 보존, mapping/변환 없음
- 원본 수정: 없음. 정제본은 독립 파일 복사본이다.

{split_table}

{class_table}

제외한 이미지와 대응 label은 {len(removal_rows):,}쌍이다. 모든 중복 그룹에서 label 의미가 같음을 확인했다. 제거 상세와 SHA-256은 `reports/addverb_duplicate_report.csv`, 전후 통계는 `reports/addverb_processed_statistics.csv`에 기록했다.
<!-- ADDVERB_PREPARATION_END -->"""
    (reports_dir / "addverb_preparation_report.md").write_text(
        "# Addverb 정제본 준비 보고서\n\n" + section.replace("## Addverb-only", "## Addverb-only", 1) + "\n",
        encoding="utf-8",
    )

    if project_report_path.is_file():
        project_text = project_report_path.read_text(encoding="utf-8")
        start_marker = "<!-- ADDVERB_PREPARATION_START -->"
        end_marker = "<!-- ADDVERB_PREPARATION_END -->"
        if start_marker in project_text and end_marker in project_text:
            before = project_text.split(start_marker, 1)[0].rstrip()
            after = project_text.split(end_marker, 1)[1].lstrip()
            updated = before + "\n\n" + section + "\n\n" + after
        else:
            updated = project_text.rstrip() + "\n\n" + section + "\n"
        project_report_path.write_text(updated, encoding="utf-8")


def main() -> int:
    """Addverb 정제본 생성 전체 흐름을 실행하고 검증 결과를 출력한다."""

    args = parse_args()
    paths = resolve_paths(args)
    source_root = paths["source_root"]
    output_root = paths["output_root"]
    if not source_root.is_dir():
        raise AuditError(f"Addverb 원본 폴더가 없습니다: {source_root}")
    yaml_files = sorted((*source_root.glob("*.yaml"), *source_root.glob("*.yml")))
    if len(yaml_files) != 1:
        raise AuditError(f"원본 data.yaml을 하나로 결정할 수 없습니다: {yaml_files}")
    class_names = parse_data_yaml_names(yaml_files[0])

    source_records = collect_records(source_root, class_names)
    add_image_hashes(source_records)
    kept_records, removed_records, removal_rows = decide_duplicates(source_records)
    copy_processed_dataset(kept_records, output_root, class_names)
    validation = validate_processed_dataset(output_root, kept_records, class_names)
    statistics_rows = build_statistics_rows(source_records, kept_records, class_names)
    write_reports(
        paths["reports_dir"],
        paths["reports_dir"] / "project_report.md",
        source_root,
        output_root,
        source_records,
        kept_records,
        removal_rows,
        class_names,
        statistics_rows,
    )

    removed_by_split = Counter(record["split"] for record in removed_records)
    print(f"정제본 생성 완료: {output_root}")
    print(f"원본 이미지: {len(source_records):,}")
    print(f"정제 이미지: {len(kept_records):,}")
    print(f"제외한 정확 중복: {len(removed_records):,} ({dict(removed_by_split)})")
    print(f"정제 bbox: {sum(validation['bbox_by_split'].values()):,}")
    print(f"클래스: {class_names}")
    print("원본 수정 및 학습은 수행하지 않았습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
