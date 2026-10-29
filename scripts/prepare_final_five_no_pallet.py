"""검수 완료 데이터에서 ``pallet``만 제외한 5-class 실험 데이터를 만든다.

원본 이미지와 기존 6-class label은 절대 수정하지 않는다. 이미지에는 hard link를
만들고 label은 새 폴더에 다시 작성한다. ``pallet``(기존 class 3) bbox만 삭제하며,
뒤 class ID는 연속된 5-class 체계가 되도록 ``palletjack: 4 -> 3``,
``person: 5 -> 4``로 재매핑한다.

팔레트만 있던 이미지도 삭제하지 않고 빈 label로 남긴다. 이런 이미지는 팔레트가
없는 배경을 학습시키는 음성 표본이 되어, 단순히 파일을 제외하는 것보다 비교
조건을 공정하게 유지한다. 아직 사람이 검수하지 않은 Active Batch2 600장은 기존
Seed v2 manifest에 없으므로 이 단계에 포함되지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import os
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

import yaml


OLD_CLASSES = {
    0: "AMR",
    1: "cart",
    2: "forklift",
    3: "pallet",
    4: "palletjack",
    5: "person",
}
NEW_CLASSES = {
    0: "AMR",
    1: "cart",
    2: "forklift",
    3: "palletjack",
    4: "person",
}
CLASS_REMAP = {0: 0, 1: 1, 2: 2, 4: 3, 5: 4}


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="팔레트 제외 5-class 데이터 준비")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--source-root",
        type=Path,
        default=Path("data/processed/final_six_class"),
    )
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path("data/processed/final_five_no_pallet"),
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("reports/final_five_no_pallet_preparation.md"),
    )
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    """CLI 상대경로를 프로젝트 루트 기준 절대경로로 바꾼다."""

    return path.resolve() if path.is_absolute() else (root / path).resolve()


def label_path(image: Path) -> Path:
    """이미지 경로에서 가장 뒤의 ``images``만 ``labels``로 바꾼다."""

    parts = list(image.parts)
    try:
        index = len(parts) - 1 - parts[::-1].index("images")
    except ValueError as error:
        raise ValueError(f"images 폴더가 없는 경로입니다: {image}") from error
    parts[index] = "labels"
    return Path(*parts).with_suffix(".txt")


def read_manifest(path: Path) -> list[Path]:
    """manifest를 읽고 실제 이미지와 label이 모두 있는지 확인한다."""

    images = [
        Path(line.strip()).resolve()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    for image in images:
        if not image.is_file() or not label_path(image).is_file():
            raise FileNotFoundError(f"이미지 또는 label 누락: {image}")
    return images


def read_source_manifests(dataset: Path, splits: tuple[str, ...]) -> dict[str, list[Path]]:
    """기존 data.yaml의 실제 manifest 경로를 사용해 split을 읽는다."""

    config = yaml.safe_load((dataset / "data.yaml").read_text(encoding="utf-8"))
    names = {int(key): str(value) for key, value in config["names"].items()}
    if names != OLD_CLASSES:
        raise ValueError(f"6-class taxonomy가 예상과 다릅니다: {dataset}: {names}")
    key_by_split = {"train": "train", "valid": "val", "test": "test"}
    manifests: dict[str, list[Path]] = {}
    for split in splits:
        manifest = Path(config[key_by_split[split]])
        if not manifest.is_absolute():
            manifest = (dataset / manifest).resolve()
        manifests[split] = read_manifest(manifest)
    return manifests


def validate_and_remap(source_label: Path) -> tuple[list[str], Counter[int], Counter[int]]:
    """YOLO bbox를 검증하고 팔레트 삭제 및 class ID 재매핑을 수행한다."""

    output: list[str] = []
    before: Counter[int] = Counter()
    after: Counter[int] = Counter()
    for line_number, line in enumerate(
        source_label.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        values = line.split()
        if len(values) != 5:
            raise ValueError(f"잘못된 YOLO 행: {source_label}:{line_number}: {line}")
        class_id = int(values[0])
        coords = [float(value) for value in values[1:]]
        if class_id not in OLD_CLASSES or not all(0.0 <= value <= 1.0 for value in coords):
            raise ValueError(f"YOLO 값 범위 오류: {source_label}:{line_number}: {line}")
        if coords[2] <= 0.0 or coords[3] <= 0.0:
            raise ValueError(f"폭/높이가 0인 bbox: {source_label}:{line_number}: {line}")
        before[class_id] += 1
        if class_id == 3:
            continue
        new_id = CLASS_REMAP[class_id]
        output.append(" ".join([str(new_id), *values[1:]]))
        after[new_id] += 1
    return output, before, after


def link_or_copy(source: Path, target: Path) -> str:
    """용량을 늘리지 않는 hard link를 우선하고 불가능할 때만 복사한다."""

    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, target)
        return "hardlink"
    except OSError:
        shutil.copy2(source, target)
        return "copy"


def output_name(source: Path) -> str:
    """서로 다른 원본의 동명 파일이 충돌하지 않도록 짧은 경로 hash를 붙인다."""

    digest = hashlib.sha1(str(source).casefold().encode("utf-8")).hexdigest()[:12]
    return f"{digest}_{source.stem[:60]}{source.suffix.lower()}"


def build_dataset(
    output: Path,
    source_manifests: dict[str, list[Path]],
) -> dict[str, Any]:
    """한 데이터셋의 이미지를 연결하고 5-class label 및 manifest를 생성한다."""

    if output.exists():
        raise FileExistsError(f"기존 결과를 덮어쓰지 않습니다: {output}")
    output.mkdir(parents=True)
    converted: dict[Path, Path] = {}
    storage: Counter[str] = Counter()
    before_unique: Counter[int] = Counter()
    after_unique: Counter[int] = Counter()
    before_exposure: Counter[int] = Counter()
    after_exposure: Counter[int] = Counter()
    pallet_only = 0
    originally_empty = 0
    output_manifests: dict[str, list[Path]] = {}

    for split, sources in source_manifests.items():
        output_entries: list[Path] = []
        for source in sources:
            if source not in converted:
                name = output_name(source)
                image_target = output / "images" / name
                label_target = output / "labels" / f"{Path(name).stem}.txt"
                storage[link_or_copy(source, image_target)] += 1
                lines, before, after = validate_and_remap(label_path(source))
                before_unique.update(before)
                after_unique.update(after)
                if not before:
                    originally_empty += 1
                elif not after:
                    pallet_only += 1
                label_target.parent.mkdir(parents=True, exist_ok=True)
                label_target.write_text(
                    "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8"
                )
                converted[source] = image_target.resolve()
            # 학습 manifest의 반복 경로는 의도적인 replay이므로 그대로 유지한다.
            _, before, after = validate_and_remap(label_path(source))
            before_exposure.update(before)
            after_exposure.update(after)
            output_entries.append(converted[source])
        output_manifests[split] = output_entries
        (output / f"{split}.txt").write_text(
            "\n".join(map(str, output_entries)) + "\n", encoding="utf-8"
        )

    # 평가 전용 데이터도 Ultralytics가 요구하는 train/val key를 갖도록 같은
    # manifest를 가리킨다. 실제 평가에서는 반드시 split='test'만 사용한다.
    fallback = next(iter(output_manifests.values()))
    yaml_data = {
        "path": str(output.resolve()),
        "train": str((output / ("train.txt" if "train" in output_manifests else "test.txt")).resolve()),
        "val": str((output / ("valid.txt" if "valid" in output_manifests else "test.txt")).resolve()),
        "test": str((output / ("test.txt" if "test" in output_manifests else next(iter(output_manifests)) + ".txt")).resolve()),
        "nc": len(NEW_CLASSES),
        "names": NEW_CLASSES,
    }
    if not fallback:
        raise ValueError(f"빈 manifest입니다: {output}")
    (output / "data.yaml").write_text(
        yaml.safe_dump(yaml_data, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    return {
        "entries": {split: len(paths) for split, paths in output_manifests.items()},
        "unique_images": len(converted),
        "storage": storage,
        "before_unique": before_unique,
        "after_unique": after_unique,
        "before_exposure": before_exposure,
        "after_exposure": after_exposure,
        "pallet_only_to_background": pallet_only,
        "originally_empty": originally_empty,
    }


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """후속 분석이 쉬운 Excel 호환 통계 CSV를 저장한다."""

    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    source_root = resolve(root, args.source_root)
    output_root = resolve(root, args.output_root)
    report_path = resolve(root, args.report)
    if output_root.exists():
        raise FileExistsError(f"기존 결과를 덮어쓰지 않습니다: {output_root}")

    sources = {
        "seed_v1": (source_root / "seed_v2", ("train", "valid", "test")),
        "addverb": (source_root / "addverb", ("test",)),
        "loco_safe": (source_root / "loco_safe", ("test",)),
    }
    results: dict[str, dict[str, Any]] = {}
    for name, (dataset, splits) in sources.items():
        results[name] = build_dataset(
            output_root / name, read_source_manifests(dataset, splits)
        )

    rows: list[dict[str, Any]] = []
    train_result = results["seed_v1"]
    total_after = sum(train_result["after_exposure"].values())
    for class_id, class_name in NEW_CLASSES.items():
        count = train_result["after_exposure"][class_id]
        rows.append(
            {
                "class_id": class_id,
                "class_name": class_name,
                "train_bbox_exposure": count,
                "train_ratio": round(count / total_after, 6) if total_after else 0.0,
            }
        )
    write_csv(output_root / "train_class_statistics.csv", rows)

    report = [
        "# 팔레트 제외 5-class 데이터 준비",
        "",
        "> 기존 원본 및 6-class 데이터 무수정, 미검수 Batch2 제외",
        "",
        "## 클래스 재매핑",
        "",
        "- 유지: AMR(0), cart(1), forklift(2)",
        "- 제거: pallet(기존 3)",
        "- 변경: palletjack(기존 4 → 3), person(기존 5 → 4)",
        "- 팔레트만 있던 이미지는 빈 label의 배경 이미지로 유지",
        "",
        "## 데이터 구성",
        "",
        "| 데이터 | split 항목 | 고유 이미지 | 팔레트-only→배경 | 원래 빈 label |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for name, result in results.items():
        entries = ", ".join(f"{key} {value:,}" for key, value in result["entries"].items())
        report.append(
            f"| {name} | {entries} | {result['unique_images']:,} | "
            f"{result['pallet_only_to_background']:,} | {result['originally_empty']:,} |"
        )
    report.extend(
        [
            "",
            "## Seed 학습 노출 기준 annotation",
            "",
            "| 클래스 | bbox | 비율 |",
            "| --- | ---: | ---: |",
        ]
    )
    for row in rows:
        report.append(
            f"| {row['class_name']} | {row['train_bbox_exposure']:,} | {row['train_ratio']:.2%} |"
        )
    report.extend(
        [
            "",
            f"- 제거된 pallet bbox(학습 노출 기준): {train_result['before_exposure'][3]:,}개",
            "- 검증·테스트에서도 pallet 정답만 제거해 5-class 조건을 동일하게 적용",
        ]
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"5-class data: {output_root}")
    print(f"report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
