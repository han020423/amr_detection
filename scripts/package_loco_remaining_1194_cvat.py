"""LOCO 정제본에 아직 포함되지 않은 1,194장을 CVAT 검수 묶음으로 만든다.

기존 LOCO 정제본은 촬영 그룹 누수를 막기 위해 Train 그룹 3,962장과 사람이
검수한 Validation/Test 대표본 437장만 사용했다. 그 결과 Validation/Test 촬영
그룹에 속하지만 대표본으로 선택되지 않은 1,194장이 원본에 남아 있다.

이 스크립트는 새 모델 추론을 하지 않는다. 이미 LOCO 전용 모델로 생성해 둔
``loco_cart_person_candidates_v2``의 5-class 후보를 재사용한다. 후보가 없던
이미지도 빠짐없이 포함하며, 후보 박스는 정답이 아니라 CVAT 검수 시작점이다.
원본 LOCO 이미지와 기존 검수 결과는 수정하지 않는다.
"""

from __future__ import annotations

import argparse
from collections import Counter
from pathlib import Path

from package_loco_person_cart_cvat import (
    CLASSES,
    package_batch,
    read_csv,
    resolve,
    write_csv,
)


EXPECTED_REMAINING = 1_194


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="LOCO 잔여 1,194장 CVAT 패키지 생성")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("data/processed/loco_cart_person_candidates_v2"),
    )
    parser.add_argument(
        "--reviewed-dataset",
        type=Path,
        default=Path("data/processed/final_five_class/loco_full_train_v2"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/cvat_loco_remaining_1194"),
    )
    parser.add_argument(
        "--report", type=Path, default=Path("reports/cvat_loco_remaining_1194.md")
    )
    parser.add_argument("--images-per-package", type=int, default=500)
    return parser.parse_args()


def reviewed_names(dataset: Path) -> set[str]:
    """현재 Train/Validation/Test 정제본에 들어간 이미지 파일명을 모은다."""

    return {
        path.name
        for split in ("train", "valid", "test")
        for path in (dataset / "images" / split).glob("*")
        if path.is_file()
    }


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    input_root = resolve(root, args.input)
    reviewed_root = resolve(root, args.reviewed_dataset)
    output = resolve(root, args.output)
    report = resolve(root, args.report)

    if output.exists():
        raise FileExistsError(f"기존 CVAT 패키지를 덮어쓰지 않습니다: {output}")

    manifest = read_csv(input_root / "manifest.csv")
    # v2 후보의 train 3,104장은 기존 정제 Train에 이미 반영됐다. 여기서는 당시
    # 누수 방지를 위해 보류했던 valid/test 촬영 그룹의 전체 잔여 프레임만 고른다.
    remaining = [row for row in manifest if row["split"] in {"valid", "test"}]
    if len(remaining) != EXPECTED_REMAINING:
        raise ValueError(
            f"예상한 잔여 이미지 {EXPECTED_REMAINING:,}장과 다릅니다: {len(remaining):,}"
        )

    current_names = reviewed_names(reviewed_root)
    overlap = [row for row in remaining if Path(row["pool_image_path"]).name in current_names]
    if overlap:
        raise ValueError(f"기존 정제본과 중복된 이미지가 있습니다: {len(overlap):,}장")

    selected: list[dict[str, str]] = []
    for row in remaining:
        item = dict(row)
        item.update(
            {
                "normalized_group": row["group"],
                "selection_reason": f"remaining_{row['review_tier']}",
                "candidate_cart": row["final_cart"],
                "candidate_person": row["final_person"],
                "preserved_forklift": "",
                "preserved_palletjack": "",
            }
        )
        selected.append(item)
    selected.sort(key=lambda row: (row["split"], row["group"], int(row["sequence"])))

    output.mkdir(parents=True)
    write_csv(output / "selected_manifest.csv", selected, list(selected[0]))
    (output / "cvat_labels_raw.json").write_text(
        "[\n"
        + ",\n".join(
            f'  {{"name": "{name}", "type": "rectangle", "attributes": []}}'
            for name in CLASSES
        )
        + "\n]\n",
        encoding="utf-8",
    )

    packages: list[dict[str, object]] = []
    for start in range(0, len(selected), args.images_per_package):
        packages.append(
            package_batch(
                len(packages) + 1,
                selected[start : start + args.images_per_package],
                output,
            )
        )
    write_csv(output / "package_summary.csv", packages, list(packages[0]))

    split_counts = Counter(row["split"] for row in selected)
    tier_counts = Counter(row["review_tier"] for row in selected)
    candidate_boxes = sum(int(package["candidate_boxes"]) for package in packages)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        "\n".join(
            [
                "# LOCO 잔여 1,194장 CVAT 검수 패키지",
                "",
                "> 기존 정제본과 중복 없음, 원본 수정 없음, 모든 자동 박스는 검수 후보",
                "",
                f"- 전체 이미지: {len(selected):,}장",
                f"- 기존 split 기준 Validation 그룹: {split_counts['valid']:,}장",
                f"- 기존 split 기준 Test 그룹: {split_counts['test']:,}장",
                f"- 수동 확인 우선 후보: {tier_counts['manual']:,}장",
                f"- 고신뢰 후보: {tier_counts['auto_accept']:,}장",
                f"- 후보 없는 이미지: {tier_counts['none']:,}장",
                f"- 초기 후보 박스: {candidate_boxes:,}개",
                f"- CVAT Task 패키지: {len(packages)}개",
                "- 검수 클래스: AMR, cart, forklift, palletjack, person",
                "- 기존 Validation/Test 그룹 표시는 출처 기록이며, 전량 검수 후 새 데이터 분할을 다시 결정해야 함",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"remaining={len(selected):,}, packages={len(packages)}, boxes={candidate_boxes:,}")
    for package in packages:
        print(package)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
