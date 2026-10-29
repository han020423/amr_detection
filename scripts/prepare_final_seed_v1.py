"""최종 6-class AI-Hub 자동 라벨링용 Seed v1 manifest를 만든다.

이 Seed의 목적은 최종 배포 성능이 아니라 AI-Hub 미검수 이미지의 검수 후보를
더 정확하게 만드는 것이다. 이미 AI-Hub 450장으로 적응된 7-class Seed v5의 학습
구성을 재사용하되, 실제 6-class 변환본 경로로 바꾸고 LOCO 안전 Train을 한 번
추가한다.

* AI-Hub Train 390장은 기존처럼 3회 노출해 새 촬영 도메인이 Addverb에 묻히지 않게 한다.
* Addverb replay 138장은 기존 일반 객체 성능의 급격한 망각을 줄이기 위해 유지한다.
* LOCO 안전 Train 500장은 forklift·pallet·palletjack 형태 다양성을 보완한다.
* Validation/Test는 학습과 촬영 시퀀스가 분리된 AI-Hub 고정 30/30장을 사용한다.
* 기존 이미지와 label을 복사하거나 수정하지 않고 manifest와 YAML만 새로 만든다.
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path

import yaml


FINAL_CLASSES = {
    0: "AMR",
    1: "cart",
    2: "forklift",
    3: "pallet",
    4: "palletjack",
    5: "person",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="최종 6-class Seed v1 데이터 준비")
    parser.add_argument(
        "--old-train",
        type=Path,
        default=Path("data/processed/aihub_seed_v5/train.txt"),
    )
    parser.add_argument(
        "--mapping",
        type=Path,
        default=Path("data/processed/final_six_class/source_mapping.csv"),
    )
    parser.add_argument(
        "--loco-train",
        type=Path,
        default=Path("data/processed/final_six_class/loco_safe/train.txt"),
    )
    parser.add_argument(
        "--aihub-valid",
        type=Path,
        default=Path("data/processed/final_six_class/aihub_reviewed/valid.txt"),
    )
    parser.add_argument(
        "--aihub-test",
        type=Path,
        default=Path("data/processed/final_six_class/aihub_reviewed/test.txt"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/final_six_class/seed_v1"),
    )
    parser.add_argument(
        "--report", type=Path, default=Path("reports/final_six_seed_v1_preparation.md")
    )
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def read_lines(path: Path) -> list[Path]:
    """빈 줄을 제외하고 manifest의 실제 이미지 경로를 검증한다."""

    rows = [Path(line.strip()).resolve() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    missing = [row for row in rows if not row.is_file()]
    if missing:
        raise FileNotFoundError(f"manifest 이미지 누락 {len(missing)}건: {missing[0]}")
    return rows


def label_path(image_path: Path) -> Path:
    """최종 데이터셋의 images 경로를 같은 split의 labels 경로로 바꾼다."""

    parts = list(image_path.parts)
    try:
        index = len(parts) - 1 - parts[::-1].index("images")
    except ValueError as error:
        raise ValueError(f"최종 이미지 경로에 images 폴더가 없습니다: {image_path}") from error
    parts[index] = "labels"
    return Path(*parts).with_suffix(".txt")


def count_classes(paths: list[Path]) -> Counter:
    """중복 manifest 노출을 포함한 실제 학습 bbox 수를 센다."""

    counts = Counter()
    for image_path in paths:
        path = label_path(image_path)
        if not path.is_file():
            raise FileNotFoundError(f"최종 label 누락: {path}")
        for line in path.read_text(encoding="utf-8").splitlines():
            class_id = int(line.split()[0])
            if class_id not in FINAL_CLASSES:
                raise ValueError(f"6-class 범위 밖 label: {path}: {class_id}")
            counts[class_id] += 1
    return counts


def main() -> int:
    args = parse_args()
    root = Path(__file__).resolve().parents[1]
    old_train = resolve(root, args.old_train)
    mapping_path = resolve(root, args.mapping)
    loco_train_path = resolve(root, args.loco_train)
    valid_path = resolve(root, args.aihub_valid)
    test_path = resolve(root, args.aihub_test)
    output = resolve(root, args.output)
    report_path = resolve(root, args.report)
    if output.exists():
        raise FileExistsError(f"기존 Seed 준비 결과를 덮어쓰지 않습니다: {output}")

    # 7-class Seed v5 manifest의 경로를 이름으로 추측하지 않고, 앞 단계가 기록한
    # source_mapping.csv를 통해 정확히 대응하는 6-class 출력 이미지로 바꾼다.
    source_to_final: dict[Path, Path] = {}
    source_dataset: dict[Path, str] = {}
    with mapping_path.open("r", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            source = Path(row["source_image_path"]).resolve()
            target = Path(row["output_image_path"]).resolve()
            if source in source_to_final:
                raise ValueError(f"source mapping 중복: {source}")
            source_to_final[source] = target
            source_dataset[source] = row["dataset"]

    old_entries = read_lines(old_train)
    missing_mapping = [path for path in old_entries if path not in source_to_final]
    if missing_mapping:
        raise ValueError(
            f"Seed v5 학습 이미지 중 6-class 변환본이 없는 경로 {len(missing_mapping)}건: {missing_mapping[0]}"
        )
    converted_old = [source_to_final[path] for path in old_entries]
    old_origins = Counter(source_dataset[path] for path in old_entries)
    if old_origins != Counter({"aihub_reviewed": 1170, "addverb": 138}):
        raise ValueError(f"기존 Seed v5 구성과 다릅니다: {old_origins}")

    loco_entries = read_lines(loco_train_path)
    train_entries = converted_old + loco_entries
    valid_entries = read_lines(valid_path)
    test_entries = read_lines(test_path)
    if len(loco_entries) != 500 or len(valid_entries) != 30 or len(test_entries) != 30:
        raise ValueError(
            f"고정 구성 수량 오류: LOCO={len(loco_entries)}, valid={len(valid_entries)}, test={len(test_entries)}"
        )

    # 중복은 AI-Hub 학습 노출을 위한 의도적 반복만 허용한다. 평가 이미지와의 누출은
    # 절대 허용하지 않으며 경로 집합 기준으로 한 번 더 검사한다.
    train_unique, valid_set, test_set = set(train_entries), set(valid_entries), set(test_entries)
    if train_unique & valid_set or train_unique & test_set or valid_set & test_set:
        raise ValueError("Seed train/validation/test 경로 누출이 있습니다.")

    output.mkdir(parents=True)
    train_manifest = output / "train.txt"
    valid_manifest = output / "valid.txt"
    test_manifest = output / "test.txt"
    train_manifest.write_text("\n".join(map(str, train_entries)) + "\n", encoding="utf-8")
    valid_manifest.write_text("\n".join(map(str, valid_entries)) + "\n", encoding="utf-8")
    test_manifest.write_text("\n".join(map(str, test_entries)) + "\n", encoding="utf-8")
    data_yaml = {
        "path": str(output),
        "train": str(train_manifest),
        "val": str(valid_manifest),
        "test": str(test_manifest),
        "nc": len(FINAL_CLASSES),
        "names": FINAL_CLASSES,
    }
    (output / "data.yaml").write_text(
        yaml.safe_dump(data_yaml, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )

    class_counts = count_classes(train_entries)
    class_total = sum(class_counts.values())
    lines = [
        "# 최종 6-class Seed v1 데이터 준비",
        "",
        "> 목적: AI-Hub 미검수 이미지 자동 라벨 후보 생성용, 최종 배포 모델 아님",
        "",
        "## 학습 구성",
        "",
        f"- 전체 학습 항목: {len(train_entries):,}개, 실제 고유 이미지: {len(train_unique):,}장",
        "- AI-Hub 검수 Train: 390장 × 3회 = 1,170개 항목",
        "- Addverb replay: 138장",
        "- LOCO 안전 Train: 500장",
        "- 고정 AI-Hub validation/test: 30/30장",
        "- split 사이 동일 이미지 경로 중복: 0건",
        "",
        "## 학습 노출 기준 클래스 분포",
        "",
        "| ID | 클래스 | bbox | 비율 |",
        "| ---: | --- | ---: | ---: |",
    ]
    for class_id, class_name in FINAL_CLASSES.items():
        count = class_counts[class_id]
        lines.append(f"| {class_id} | {class_name} | {count:,} | {count / class_total:.2%} |")
    lines.extend(
        [
            "",
            "## 해석 주의",
            "",
            "- AI-Hub 반복은 원본 증강이 아니라 학습 sampler에서의 의도적 반복 노출임",
            "- LOCO에는 person·AMR·cart annotation이 없으므로 해당 클래스 평가에는 사용하지 않음",
            "- 이 Seed의 채택 기준은 최종 mAP보다 다음 AI-Hub 후보의 검수 precision/recall 개선임",
        ]
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"train entries/unique: {len(train_entries):,}/{len(train_unique):,}")
    print(f"AI-Hub/Addverb/LOCO: 1,170/138/500")
    print(f"data: {output / 'data.yaml'}")
    print(f"report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
