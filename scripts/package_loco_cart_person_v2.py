"""LOCO 전용 모델 v2 후보 중 필요한 Train 이미지만 CVAT 묶음으로 만든다.

낮거나 중간 confidence 후보는 전부 검수하고, 고신뢰 자동 채택 후보와 후보 없는
이미지는 일부만 무작위 감사한다. 따라서 남은 Train 3,104장을 모두 눈으로 보는
대신 오류 가능성이 높은 장면에 검수 시간을 집중할 수 있다.
"""

from __future__ import annotations

import argparse
import random
from pathlib import Path

from package_loco_person_cart_cvat import package_batch, read_csv, resolve, write_csv


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="LOCO cart/person v2 CVAT 패키지")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--input", type=Path, default=Path("data/processed/loco_cart_person_candidates_v2")
    )
    parser.add_argument(
        "--output", type=Path, default=Path("data/processed/cvat_loco_cart_person_v2")
    )
    parser.add_argument(
        "--report", type=Path, default=Path("reports/cvat_loco_cart_person_v2.md")
    )
    parser.add_argument("--auto-audit", type=int, default=20)
    parser.add_argument("--negative-audit", type=int, default=150)
    parser.add_argument("--images-per-package", type=int, default=500)
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    input_root = resolve(root, args.input)
    output = resolve(root, args.output)
    report = resolve(root, args.report)
    if output.exists():
        raise FileExistsError(f"기존 CVAT 패키지를 덮어쓰지 않습니다: {output}")

    rows = [row for row in read_csv(input_root / "manifest.csv") if row["split"] == "train"]
    manual = [row for row in rows if row["review_tier"] == "manual"]
    automatic = [row for row in rows if row["review_tier"] == "auto_accept"]
    negative = [row for row in rows if row["review_tier"] == "none"]
    rng = random.Random(args.seed)
    automatic_audit = rng.sample(automatic, min(args.auto_audit, len(automatic)))
    negative_audit = rng.sample(negative, min(args.negative_audit, len(negative)))

    selected = []
    for source_rows, reason in (
        (manual, "manual_candidate"),
        (automatic_audit, "auto_accept_audit"),
        (negative_audit, "candidate_empty_audit"),
    ):
        for row in source_rows:
            item = dict(row)
            item.update(
                {
                    "normalized_group": row["group"],
                    "selection_reason": reason,
                    "candidate_cart": row["final_cart"],
                    "candidate_person": row["final_person"],
                    # 기존 패키지 기록 형식과 맞추기 위한 표시용 값이다. 실제 박스는
                    # candidate_label_path에서 그대로 COCO로 변환한다.
                    "preserved_forklift": "",
                    "preserved_palletjack": "",
                }
            )
            selected.append(item)
    selected.sort(key=lambda row: (row["selection_reason"], row["group"], int(row["sequence"])))

    output.mkdir(parents=True)
    write_csv(output / "selected_manifest.csv", selected, list(selected[0]))
    packages = []
    for start in range(0, len(selected), args.images_per_package):
        packages.append(
            package_batch(
                len(packages) + 1,
                selected[start : start + args.images_per_package],
                output,
            )
        )
    write_csv(output / "package_summary.csv", packages, list(packages[0]))
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        "\n".join(
            [
                "# LOCO cart·person v2 CVAT 검수 묶음",
                "",
                f"- 남은 Train 전체: {len(rows):,}장",
                f"- 수동 검수 후보 전체: {len(manual):,}장",
                f"- 고신뢰 자동 채택 감사 표본: {len(automatic_audit):,}/{len(automatic):,}장",
                f"- 후보 없음 미탐 감사 표본: {len(negative_audit):,}/{len(negative):,}장",
                f"- CVAT 등록 이미지: {len(selected):,}장, {len(packages)}개 Task",
                "- 검수 결과가 양호할 때만 미검수 고신뢰·후보 없음 이미지를 학습에 포함",
            ]
        ) + "\n",
        encoding="utf-8",
    )
    print(f"selected={len(selected):,}, packages={len(packages)}")
    for package in packages:
        print(package)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
