"""기존 모델과 LOCO 검수 추가학습 모델을 같은 LOCO 평가셋에서 비교한다.

LOCO 검수본의 train만 신규 모델 학습에 사용했고 valid/test는 촬영 group 단위로
분리했다. 따라서 두 모델을 같은 valid 207장, test 230장에 평가하면 수동 검수
데이터 추가의 실제 효과를 비교할 수 있다. 기존의 ``loco_safe`` 평가는 cart와
person 라벨이 없어서 이 두 클래스의 향상을 확인할 수 없으므로 본 평가가 필요하다.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from ultralytics import YOLO


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "processed" / "final_five_class" / "loco_reviewed_v1" / "data.yaml"
MODELS = {
    "baseline": ROOT
    / "runs"
    / "final_five_no_pallet"
    / "yolo11s_final_five_addverb_aihub400_v1"
    / "weights"
    / "best.pt",
    "loco_reviewed": ROOT
    / "runs"
    / "final_five_no_pallet"
    / "yolo11s_final_five_addverb_aihub400_loco_reviewed_v1"
    / "weights"
    / "best.pt",
}
RUN_ROOT = ROOT / "runs" / "loco_reviewed_evaluation"
REPORT = ROOT / "reports" / "loco_reviewed_model_comparison.md"
CSV_PATH = ROOT / "reports" / "loco_reviewed_model_class_metrics.csv"
EXPECTED_NAMES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}


def overall(result: Any) -> dict[str, float]:
    """Ultralytics 결과 객체에서 전체 지표를 일반 float로 꺼낸다."""

    values = result.results_dict
    return {
        "precision": round(float(values["metrics/precision(B)"]), 6),
        "recall": round(float(values["metrics/recall(B)"]), 6),
        "map50": round(float(values["metrics/mAP50(B)"]), 6),
        "map50_95": round(float(values["metrics/mAP50-95(B)"]), 6),
    }


def main() -> int:
    """두 모델을 valid/test에 평가하고 전체·클래스별 차이를 기록한다."""

    if not DATA.is_file():
        raise FileNotFoundError(f"LOCO 검수 data.yaml 누락: {DATA}")
    summaries: dict[str, dict[str, dict[str, float]]] = {}
    rows: list[dict[str, Any]] = []

    for model_name, weight in MODELS.items():
        if not weight.is_file():
            raise FileNotFoundError(f"모델 weight 누락: {weight}")
        model = YOLO(str(weight))
        names = {int(key): str(value) for key, value in model.names.items()}
        if names != EXPECTED_NAMES:
            raise ValueError(f"모델 class 순서가 다름: {weight}: {names}")
        summaries[model_name] = {}
        for split in ("val", "test"):
            result = model.val(
                data=str(DATA),
                split=split,
                imgsz=640,
                batch=32,
                workers=4,
                device="0",
                project=str(RUN_ROOT),
                name=f"{model_name}_{split}",
                exist_ok=True,
                plots=True,
                verbose=True,
            )
            summaries[model_name][split] = overall(result)
            for index, class_value in enumerate(result.box.ap_class_index):
                class_id = int(class_value)
                precision, recall, map50, map50_95 = result.box.class_result(index)
                rows.append(
                    {
                        "model": model_name,
                        "split": split,
                        "class_id": class_id,
                        "class_name": names[class_id],
                        "precision": round(float(precision), 6),
                        "recall": round(float(recall), 6),
                        "map50": round(float(map50), 6),
                        "map50_95": round(float(map50_95), 6),
                    }
                )

    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    report = [
        "# LOCO 수동 검수 데이터 모델 비교",
        "",
        "> 동일한 LOCO valid/test에 기존 모델과 신규 모델을 평가",
        "",
        "## 전체 지표",
        "",
        "| split | 모델 | Precision | Recall | mAP@50 | mAP@50-95 |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for split in ("val", "test"):
        for model_name in MODELS:
            values = summaries[model_name][split]
            report.append(
                f"| {split} | {model_name} | {values['precision']:.4f} | "
                f"{values['recall']:.4f} | {values['map50']:.4f} | "
                f"{values['map50_95']:.4f} |"
            )
        old = summaries["baseline"][split]
        new = summaries["loco_reviewed"][split]
        report.append(
            f"| {split} | 변화 | {new['precision'] - old['precision']:+.4f} | "
            f"{new['recall'] - old['recall']:+.4f} | "
            f"{new['map50'] - old['map50']:+.4f} | "
            f"{new['map50_95'] - old['map50_95']:+.4f} |"
        )

    report.extend(
        [
            "",
            "## Test 클래스별 mAP@50",
            "",
            "| 클래스 | 기존 | 신규 | 변화 |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    for class_name in ("cart", "forklift", "palletjack", "person"):
        old_row = next(
            row
            for row in rows
            if row["model"] == "baseline"
            and row["split"] == "test"
            and row["class_name"] == class_name
        )
        new_row = next(
            row
            for row in rows
            if row["model"] == "loco_reviewed"
            and row["split"] == "test"
            and row["class_name"] == class_name
        )
        report.append(
            f"| {class_name} | {old_row['map50']:.4f} | {new_row['map50']:.4f} | "
            f"{new_row['map50'] - old_row['map50']:+.4f} |"
        )
    report.extend(
        [
            "",
            "## 해석 기준",
            "",
            "- AMR은 LOCO에 양성 annotation이 없어 이 평가에 나타나지 않음",
            "- Test는 학습과 촬영 group이 겹치지 않으며 모델 선택에도 사용하지 않음",
            "- 신규 모델 채택은 LOCO 향상과 Addverb·AI-Hub 성능 손실을 함께 판단",
        ]
    )
    REPORT.write_text("\n".join(report) + "\n", encoding="utf-8")
    (RUN_ROOT / "summary.json").write_text(
        json.dumps(summaries, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summaries, ensure_ascii=False, indent=2))
    print(f"report={REPORT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
