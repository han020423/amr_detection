"""팔레트 제외 5-class 학습 데이터에 Addverb Train 전체를 넣는다.

기존 Seed의 Addverb replay 138장은 Addverb Train 15,790장에 포함되어 있으므로 먼저
제거한 뒤 전체 Train으로 교체한다. AI-Hub 반복 노출과 LOCO 안전 표본은 그대로
유지해, 앞 실험과 비교할 때 바뀌는 조건을 Addverb 학습량 하나로 제한한다.

Addverb Validation/Test는 학습에 섞지 않는다. 원본과 기존 processed label도
수정하지 않고 새 폴더에 hard link 이미지와 재매핑 label을 만든다.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from prepare_final_five_no_pallet import (
    NEW_CLASSES,
    build_dataset,
    read_source_manifests,
)


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """학습 class 분포를 Excel 호환 CSV로 기록한다."""

    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    six_root = root / "data/processed/final_six_class"
    output_root = root / "data/processed/final_five_no_pallet_addverb_full"
    output = output_root / "seed_v1"
    if output_root.exists():
        raise FileExistsError(f"기존 결과를 덮어쓰지 않습니다: {output_root}")

    seed = read_source_manifests(six_root / "seed_v2", ("train", "valid", "test"))
    addverb = read_source_manifests(six_root / "addverb", ("train",))
    replay = [path for path in seed["train"] if "addverb" in {part.casefold() for part in path.parts}]
    non_addverb = [path for path in seed["train"] if path not in set(replay)]
    addverb_train = addverb["train"]

    if len(replay) != 138 or len(addverb_train) != 15_790:
        raise ValueError(
            f"예상과 다른 Addverb 구성: replay {len(replay)}, full {len(addverb_train)}"
        )
    if not set(replay).issubset(set(addverb_train)):
        raise ValueError("기존 Addverb replay가 Addverb Train 전체의 부분집합이 아닙니다.")

    manifests = {
        "train": non_addverb + addverb_train,
        "valid": seed["valid"],
        "test": seed["test"],
    }
    result = build_dataset(output, manifests)
    total = sum(result["after_exposure"].values())
    rows: list[dict[str, Any]] = []
    for class_id, class_name in NEW_CLASSES.items():
        count = result["after_exposure"][class_id]
        rows.append(
            {
                "class_id": class_id,
                "class_name": class_name,
                "train_bbox_exposure": count,
                "train_ratio": round(count / total, 6) if total else 0.0,
            }
        )
    write_csv(output_root / "train_class_statistics.csv", rows)

    report = [
        "# 팔레트 제외 + Addverb Train 전체 데이터 준비",
        "",
        "## 학습 구성",
        "",
        f"- 기존 Seed의 비 Addverb 항목: {len(non_addverb):,}개",
        f"- 기존 Addverb replay 제거: {len(replay):,}개",
        f"- Addverb Train 전체 추가: {len(addverb_train):,}장",
        f"- 최종 학습 항목: {len(manifests['train']):,}개",
        f"- 고유 이미지(Validation/Test 포함): {result['unique_images']:,}장",
        f"- 제거된 pallet bbox(학습 노출 기준): {result['before_exposure'][3]:,}개",
        "- Addverb Validation 2,069장과 Test 1,992장은 학습 미사용",
        "",
        "## 학습 annotation 분포",
        "",
        "| 클래스 | bbox | 비율 |",
        "| --- | ---: | ---: |",
    ]
    for row in rows:
        report.append(
            f"| {row['class_name']} | {row['train_bbox_exposure']:,} | {row['train_ratio']:.2%} |"
        )
    report_path = root / "reports/final_five_addverb_full_preparation.md"
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"train entries: {len(manifests['train']):,}")
    print(f"data: {output / 'data.yaml'}")
    print(f"report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
