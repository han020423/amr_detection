"""CVAT 검수 완료본과 반자동 후보를 비교해 실제 후보 품질을 계산한다.

후보 박스와 검수 박스를 normalized YOLO 좌표에서 IoU 0.5로 일대일 대응한다.
같은 클래스가 대응되면 승인, 다른 클래스면 클래스 수정, 대응되지 않은 후보는
삭제, 대응되지 않은 검수 박스는 모델이 놓쳐 사람이 추가한 객체로 집계한다.

이 비교는 후보가 만들어진 모델 출처까지 metadata에서 복원하므로 Addverb YOLO와
Grounding DINO 중 어느 쪽이 실제 검수 시간을 줄였는지도 분리해서 볼 수 있다.
원본·후보·CVAT 내보내기는 모두 읽기만 하고 reports에 분석 결과만 저장한다.
"""

from __future__ import annotations

import argparse
import csv
import json
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class Box:
    """YOLO normalized 좌표와 후보 출처를 함께 보관한다."""

    class_id: int
    cx: float
    cy: float
    width: float
    height: float
    source: str = "reviewed"
    score: float = 1.0

    @property
    def xyxy(self) -> tuple[float, float, float, float]:
        return (
            self.cx - self.width / 2,
            self.cy - self.height / 2,
            self.cx + self.width / 2,
            self.cy + self.height / 2,
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="CVAT 검수 전후 후보 품질 분석")
    parser.add_argument(
        "--project-root", type=Path, default=Path(__file__).resolve().parents[1]
    )
    parser.add_argument(
        "--mapping",
        type=Path,
        default=Path("data/processed/cvat_relabel_quickcheck_v2/aihub_review_mapping.csv"),
    )
    parser.add_argument(
        "--reviewed",
        type=Path,
        default=Path("data/processed/cvat_exports/aihub_pilot_reviewed.zip"),
    )
    parser.add_argument(
        "--config", type=Path, default=Path("configs/taxonomy_addverb_v1.yaml")
    )
    parser.add_argument("--iou", type=float, default=0.5)
    parser.add_argument("--unchanged-iou", type=float, default=0.95)
    parser.add_argument(
        "--report-prefix", type=Path, default=Path("reports/aihub_relabel_quickcheck")
    )
    return parser.parse_args()


def resolve_path(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def parse_yolo(
    text: str,
    sources: list[str] | None = None,
    scores: list[float] | None = None,
) -> list[Box]:
    """빈 txt도 정상적인 background 이미지로 받아들인다."""

    boxes: list[Box] = []
    lines = [line for line in text.splitlines() if line.strip()]
    if sources is not None and len(sources) != len(lines):
        raise ValueError(f"후보 txt와 metadata 박스 수가 다릅니다: {len(lines)} != {len(sources)}")
    if scores is not None and len(scores) != len(lines):
        raise ValueError(f"후보 txt와 metadata score 수가 다릅니다: {len(lines)} != {len(scores)}")
    for index, line in enumerate(lines):
        values = line.split()
        if len(values) < 5:
            raise ValueError(f"잘못된 YOLO 행: {line}")
        class_id = int(values[0])
        cx, cy, width, height = map(float, values[1:5])
        source = sources[index] if sources is not None else "reviewed"
        score = scores[index] if scores is not None else 1.0
        boxes.append(Box(class_id, cx, cy, width, height, source, score))
    return boxes


def iou(left: Box, right: Box) -> float:
    lx1, ly1, lx2, ly2 = left.xyxy
    rx1, ry1, rx2, ry2 = right.xyxy
    x1, y1, x2, y2 = max(lx1, rx1), max(ly1, ry1), min(lx2, rx2), min(ly2, ry2)
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    left_area, right_area = left.width * left.height, right.width * right.height
    union = left_area + right_area - intersection
    return intersection / union if union > 0 else 0.0


def match_boxes(
    candidates: list[Box], reviewed: list[Box], threshold: float
) -> tuple[list[tuple[int, int, float]], set[int], set[int]]:
    """가장 많이 겹치는 조합부터 선택하는 일대일 greedy matching을 수행한다."""

    pairs: list[tuple[float, int, int]] = []
    for candidate_index, candidate in enumerate(candidates):
        for reviewed_index, final_box in enumerate(reviewed):
            overlap = iou(candidate, final_box)
            if overlap >= threshold:
                pairs.append((overlap, candidate_index, reviewed_index))
    pairs.sort(reverse=True)

    matched_candidates: set[int] = set()
    matched_reviewed: set[int] = set()
    matches: list[tuple[int, int, float]] = []
    for overlap, candidate_index, reviewed_index in pairs:
        if candidate_index in matched_candidates or reviewed_index in matched_reviewed:
            continue
        matched_candidates.add(candidate_index)
        matched_reviewed.add(reviewed_index)
        matches.append((candidate_index, reviewed_index, overlap))
    return matches, matched_candidates, matched_reviewed


def metadata_path_from_candidate(path: Path) -> Path:
    """후보 txt와 동일 상대경로에 있는 provenance JSON을 찾는다."""

    parts = list(path.parts)
    try:
        index = parts.index("candidate_labels")
    except ValueError as error:
        raise ValueError(f"candidate_labels 경로가 아닙니다: {path}") from error
    parts[index] = "metadata"
    return Path(*parts).with_suffix(".json")


def candidate_root_from_label(path: Path) -> Path:
    """``candidate_labels``와 같은 단계의 후보 데이터 루트를 반환한다.

    초기 소규모 후보는 이미지마다 metadata JSON을 만들었지만, 31,970장 전체
    후보는 파일 수와 용량을 줄이기 위해 출처를 하나의 ``candidate_details.csv``에
    저장했다. 두 구조 모두 분석할 수 있도록 공통 루트를 실제 경로에서 찾는다.
    """

    parts = list(path.parts)
    try:
        index = parts.index("candidate_labels")
    except ValueError as error:
        raise ValueError(f"candidate_labels 경로가 아닙니다: {path}") from error
    return Path(*parts[:index])


def load_detail_index(path: Path) -> dict[str, tuple[list[str], list[float]]]:
    """전체 후보 CSV를 이미지별 출처·confidence 순서로 묶는다.

    ``generate_aihub_full_candidates.py``는 candidate label과 detail CSV를 같은
    박스 순서로 기록한다. 따라서 이미지 key별 CSV 행 순서를 유지하면 개별 JSON
    없이도 CVAT에서 승인·삭제된 후보의 모델 출처를 정확히 복원할 수 있다.
    """

    grouped: dict[str, tuple[list[str], list[float]]] = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            key = str(row["image_key"])
            if key not in grouped:
                grouped[key] = ([], [])
            grouped[key][0].append(str(row["source"]))
            grouped[key][1].append(float(row["confidence"]))
    return grouped


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def detect_export_layout(
    archive: zipfile.ZipFile, classes: dict[int, str]
) -> str:
    """CVAT YOLO 내보내기 종류를 확인하고 라벨 경로 형식을 반환한다.

    CVAT에는 이름이 비슷한 YOLO 형식이 두 가지 있다. ``Ultralytics YOLO
    Detection 1.0``은 ``data.yaml``과 ``labels/train``을 만들고, 구형
    ``YOLO 1.1``은 ``obj.names``와 ``obj_train_data``를 만든다. 두 형식의
    박스 좌표는 동일한 normalized YOLO 형식이므로, 클래스 순서를 실제 export
    파일에서 검증한 뒤 라벨 폴더만 다르게 읽는다.
    """

    names = set(archive.namelist())
    if "data.yaml" in names:
        exported = yaml.safe_load(archive.read("data.yaml"))
        raw_names = exported["names"]
        if isinstance(raw_names, list):
            exported_names = {index: str(name) for index, name in enumerate(raw_names)}
        else:
            exported_names = {int(key): str(value) for key, value in raw_names.items()}
        label_template = "labels/train/{stem}.txt"
    elif "obj.names" in names:
        exported_names = {
            index: name.strip()
            for index, name in enumerate(
                archive.read("obj.names").decode("utf-8-sig").splitlines()
            )
            if name.strip()
        }
        label_template = "obj_train_data/{stem}.txt"
    else:
        raise ValueError("지원하는 CVAT YOLO export 구조를 찾지 못했습니다.")

    if exported_names != classes:
        raise ValueError(f"CVAT export 클래스 순서가 다릅니다: {exported_names} != {classes}")
    return label_template


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    mapping_path = resolve_path(root, args.mapping)
    reviewed_path = resolve_path(root, args.reviewed)
    config_path = resolve_path(root, args.config)
    report_prefix = resolve_path(root, args.report_prefix)

    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    classes = {int(key): str(value) for key, value in config["classes"].items()}
    with mapping_path.open(encoding="utf-8-sig", newline="") as stream:
        mapping_rows = list(csv.DictReader(stream))

    frame_rows: list[dict[str, Any]] = []
    source_stats: dict[str, Counter[str]] = defaultdict(Counter)
    class_stats: dict[str, Counter[str]] = defaultdict(Counter)
    final_classes: Counter[str] = Counter()
    totals: Counter[str] = Counter()
    threshold_items: dict[tuple[str, str], list[tuple[float, bool]]] = defaultdict(list)
    detail_indexes: dict[Path, dict[str, tuple[list[str], list[float]]]] = {}

    with zipfile.ZipFile(reviewed_path) as archive:
        label_template = detect_export_layout(archive, classes)
        archive_names = set(archive.namelist())

        for row in mapping_rows:
            frame_name = row["cvat_frame_name"]
            stem = Path(frame_name).stem
            candidate_path = Path(row["source_candidate_label_path"])
            metadata_path = metadata_path_from_candidate(candidate_path)
            if metadata_path.is_file():
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                sources = [str(box["source"]) for box in metadata["merged_candidates"]]
                scores = [float(box["score"]) for box in metadata["merged_candidates"]]
            else:
                # 전체 31,970장 후보는 이미지별 JSON 대신 하나의 detail CSV에
                # provenance를 기록한다. candidate label 경로의 sequence와 stem을
                # 합치면 생성 당시 image_key를 손실 없이 복원할 수 있다.
                candidate_root = candidate_root_from_label(candidate_path)
                details_path = candidate_root / "candidate_details.csv"
                if not details_path.is_file():
                    raise FileNotFoundError(
                        "후보 출처 metadata와 candidate_details.csv가 모두 없습니다: "
                        f"{metadata_path}, {details_path}"
                    )
                if details_path not in detail_indexes:
                    detail_indexes[details_path] = load_detail_index(details_path)
                image_key = f"{candidate_path.parent.name}_{candidate_path.stem}"
                sources, scores = detail_indexes[details_path].get(image_key, ([], []))
            candidates = parse_yolo(candidate_path.read_text(encoding="utf-8"), sources, scores)

            reviewed_name = label_template.format(stem=stem)
            reviewed_text = archive.read(reviewed_name).decode("utf-8") if reviewed_name in archive_names else ""
            reviewed = parse_yolo(reviewed_text)
            for box in reviewed:
                final_classes[classes[box.class_id]] += 1

            matches, matched_candidates, matched_reviewed = match_boxes(
                candidates, reviewed, args.iou
            )
            same_class_matches = {
                candidate_index
                for candidate_index, reviewed_index, _ in matches
                if candidates[candidate_index].class_id == reviewed[reviewed_index].class_id
            }
            for candidate_index, candidate in enumerate(candidates):
                if candidate.source.startswith("original_"):
                    continue
                threshold_items[(classes[candidate.class_id], candidate.source)].append(
                    (candidate.score, candidate_index in same_class_matches)
                )
            unchanged = adjusted = class_changed = 0
            for candidate_index, reviewed_index, overlap in matches:
                candidate, final_box = candidates[candidate_index], reviewed[reviewed_index]
                source = candidate.source
                candidate_class = classes[candidate.class_id]
                source_stats[source]["candidates"] += 1
                class_stats[candidate_class]["candidates"] += 1
                if candidate.class_id != final_box.class_id:
                    class_changed += 1
                    source_stats[source]["class_changed"] += 1
                    class_stats[candidate_class]["class_changed"] += 1
                elif overlap >= args.unchanged_iou:
                    unchanged += 1
                    source_stats[source]["unchanged"] += 1
                    class_stats[candidate_class]["unchanged"] += 1
                else:
                    adjusted += 1
                    source_stats[source]["box_adjusted"] += 1
                    class_stats[candidate_class]["box_adjusted"] += 1

            deleted = 0
            for candidate_index, candidate in enumerate(candidates):
                if candidate_index in matched_candidates:
                    continue
                deleted += 1
                source_stats[candidate.source]["candidates"] += 1
                source_stats[candidate.source]["deleted"] += 1
                candidate_class = classes[candidate.class_id]
                class_stats[candidate_class]["candidates"] += 1
                class_stats[candidate_class]["deleted"] += 1

            added = len(reviewed) - len(matched_reviewed)
            totals.update({
                "candidate": len(candidates),
                "reviewed": len(reviewed),
                "unchanged": unchanged,
                "box_adjusted": adjusted,
                "class_changed": class_changed,
                "deleted": deleted,
                "added": added,
            })
            frame_rows.append({
                "frame_name": frame_name,
                "candidate_boxes": len(candidates),
                "reviewed_boxes": len(reviewed),
                "unchanged": unchanged,
                "box_adjusted": adjusted,
                "class_changed": class_changed,
                "deleted": deleted,
                "added": added,
            })

    source_rows: list[dict[str, Any]] = []
    for source, stats in sorted(source_stats.items()):
        accepted = stats["unchanged"] + stats["box_adjusted"]
        source_rows.append({
            "source": source,
            "candidate_boxes": stats["candidates"],
            "same_class_accepted": accepted,
            "unchanged": stats["unchanged"],
            "box_adjusted": stats["box_adjusted"],
            "class_changed": stats["class_changed"],
            "deleted": stats["deleted"],
            "strict_precision": round(ratio(accepted, stats["candidates"]), 6),
        })

    class_rows: list[dict[str, Any]] = []
    for class_name in classes.values():
        stats = class_stats[class_name]
        accepted = stats["unchanged"] + stats["box_adjusted"]
        class_rows.append({
            "candidate_class": class_name,
            "candidate_boxes": stats["candidates"],
            "same_class_accepted": accepted,
            "unchanged": stats["unchanged"],
            "box_adjusted": stats["box_adjusted"],
            "class_changed": stats["class_changed"],
            "deleted": stats["deleted"],
            "strict_precision": round(ratio(accepted, stats["candidates"]), 6),
            "reviewed_final_boxes": final_classes[class_name],
        })

    write_csv(report_prefix.with_name(report_prefix.name + "_frames.csv"), frame_rows)
    write_csv(report_prefix.with_name(report_prefix.name + "_sources.csv"), source_rows)
    write_csv(report_prefix.with_name(report_prefix.name + "_classes.csv"), class_rows)
    threshold_rows: list[dict[str, Any]] = []
    for (class_name, source), items in sorted(threshold_items.items()):
        for threshold in (0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.50, 0.60):
            remaining = [correct for score, correct in items if score >= threshold]
            correct = sum(remaining)
            threshold_rows.append({
                "candidate_class": class_name,
                "source": source,
                "confidence": threshold,
                "candidate_boxes": len(remaining),
                "same_class_accepted": correct,
                "precision": round(ratio(correct, len(remaining)), 6),
                "recall_vs_reviewed_class": round(ratio(correct, final_classes[class_name]), 6),
            })
    write_csv(
        report_prefix.with_name(report_prefix.name + "_thresholds.csv"), threshold_rows
    )

    accepted = totals["unchanged"] + totals["box_adjusted"]
    strict_precision = ratio(accepted, totals["candidate"])
    strict_recall = ratio(accepted, totals["reviewed"])
    report_path = report_prefix.with_suffix(".md")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_lines = [
        f"# AI-Hub 반자동 라벨 후보 {len(mapping_rows)}장 검수 결과",
        "",
        "## 전체 비교",
        "",
        "| 항목 | 수량 |",
        "| --- | ---: |",
        f"| 검수 이미지 | {len(mapping_rows):,} |",
        f"| 최초 후보 박스 | {totals['candidate']:,} |",
        f"| 검수 완료 박스 | {totals['reviewed']:,} |",
        f"| 그대로 승인 | {totals['unchanged']:,} |",
        f"| 클래스 유지·박스 수정 | {totals['box_adjusted']:,} |",
        f"| 클래스 변경 | {totals['class_changed']:,} |",
        f"| 후보 삭제 | {totals['deleted']:,} |",
        f"| 사람이 새로 추가 | {totals['added']:,} |",
        f"| 후보 strict precision | {strict_precision:.3f} |",
        f"| 후보 strict recall | {strict_recall:.3f} |",
        "",
        "## 모델 출처별 후보",
        "",
        "| 출처 | 후보 | 같은 클래스 승인 | 클래스 변경 | 삭제 | strict precision |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in source_rows:
        report_lines.append(
            f"| {row['source']} | {row['candidate_boxes']} | {row['same_class_accepted']} | "
            f"{row['class_changed']} | {row['deleted']} | {row['strict_precision']:.3f} |"
        )
    report_lines.extend([
        "",
        "## 검수 완료 클래스 분포",
        "",
        "| 클래스 | 박스 |",
        "| --- | ---: |",
    ])
    for class_name in classes.values():
        report_lines.append(f"| {class_name} | {final_classes[class_name]:,} |")
    report_lines.extend([
        "",
        "## 판단",
        "",
    ])
    if strict_precision < 0.8 or strict_recall < 0.7:
        report_lines.append(
            "- 현재 후보는 자동 확장 기준(precision 0.8, recall 0.7)에 미달하므로 "
            "나머지 이미지에 그대로 적용하지 않는다."
        )
    else:
        report_lines.append("- 현재 후보는 자동 확장 검토 기준을 충족했다.")
    report_lines.append(
        "- 이 수치는 CVAT 검수본을 정답으로 간주한 파일럿 비교이며 학습 성능 지표가 아니다."
    )
    report_path.write_text("\n".join(report_lines) + "\n", encoding="utf-8")

    print(f"검수 이미지: {len(mapping_rows):,}")
    print(f"후보/최종 박스: {totals['candidate']:,}/{totals['reviewed']:,}")
    print(f"승인/수정/변경/삭제/추가: {totals['unchanged']:,}/{totals['box_adjusted']:,}/"
          f"{totals['class_changed']:,}/{totals['deleted']:,}/{totals['added']:,}")
    print(f"strict precision/recall: {strict_precision:.3f}/{strict_recall:.3f}")
    print(f"보고서: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
