"""LOCO cart/person 모델을 기존·균형 Test 양쪽에서 교차 평가한다.

새 split에서 재학습한 결과만 기존 수치와 비교하면 모델 checkpoint 변화와 Test 구성
변화를 구분할 수 없다. 따라서 v1·v2·v3 세 모델을 두 Test에 모두 평가해 같은 모델의
평가셋 변화와 같은 평가셋의 모델 변화를 따로 확인한다.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

from ultralytics import YOLO


ROOT = Path(__file__).resolve().parents[1]
MODELS = {
    "v1_reviewed_858": ROOT / "runs/loco_cart_person/yolo11s_loco_cart_person_v1/weights/best.pt",
    "v2_full_train": ROOT / "runs/loco_cart_person/yolo11s_loco_cart_person_v2/weights/best.pt",
    "v3_balanced_selection": ROOT
    / "runs/loco_cart_person/yolo11s_loco_cart_person_v3_balanced_eval/weights/best.pt",
}
DATASETS = {
    "original_test_230": ROOT / "data/processed/loco_cart_person_v2/data.yaml",
    "balanced_test_105": ROOT / "data/processed/loco_cart_person_v3_balanced_eval/data.yaml",
}
OUTPUT_DIR = ROOT / "runs/loco_cart_person/cross_eval_v3"
CSV_PATH = ROOT / "reports/loco_cart_person_cross_eval_v3.csv"
REPORT = ROOT / "reports/loco_cart_person_cross_eval_v3.md"


def main() -> None:
    rows: list[dict[str, object]] = []
    for model_name, weight in MODELS.items():
        model = YOLO(str(weight))
        for dataset_name, config in DATASETS.items():
            result = model.val(
                data=str(config),
                split="test",
                imgsz=640,
                batch=32,
                workers=4,
                device="0",
                project=str(OUTPUT_DIR),
                name=f"{model_name}_{dataset_name}",
                exist_ok=True,
                plots=False,
                verbose=False,
            )
            values = result.results_dict
            row: dict[str, object] = {
                "model": model_name,
                "test": dataset_name,
                "precision": round(float(values["metrics/precision(B)"]), 6),
                "recall": round(float(values["metrics/recall(B)"]), 6),
                "map50": round(float(values["metrics/mAP50(B)"]), 6),
                "map50_95": round(float(values["metrics/mAP50-95(B)"]), 6),
            }
            for class_index, class_id_value in enumerate(result.box.ap_class_index):
                class_id = int(class_id_value)
                precision, recall, map50, map50_95 = result.box.class_result(class_index)
                class_name = result.names[class_id]
                row[f"{class_name}_precision"] = round(float(precision), 6)
                row[f"{class_name}_recall"] = round(float(recall), 6)
                row[f"{class_name}_map50"] = round(float(map50), 6)
                row[f"{class_name}_map50_95"] = round(float(map50_95), 6)
            rows.append(row)

    fields = sorted({key for row in rows for key in row})
    leading = ["model", "test", "precision", "recall", "map50", "map50_95"]
    fields = leading + [field for field in fields if field not in leading]
    with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    lines = [
        "# LOCO cart/person 평가셋 교차 비교",
        "",
        "| 모델 | 평가셋 | Precision | Recall | mAP@50 | mAP@50-95 | cart mAP@50 | person mAP@50 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        lines.append(
            f"| {row['model']} | {row['test']} | {float(row['precision']):.4f} | "
            f"{float(row['recall']):.4f} | {float(row['map50']):.4f} | "
            f"{float(row['map50_95']):.4f} | {float(row.get('cart_map50', 0)):.4f} | "
            f"{float(row.get('person_map50', 0)):.4f} |"
        )

    by_key = {(row["model"], row["test"]): row for row in rows}
    v2_original = by_key[("v2_full_train", "original_test_230")]
    v2_balanced = by_key[("v2_full_train", "balanced_test_105")]
    v3_original = by_key[("v3_balanced_selection", "original_test_230")]
    v3_balanced = by_key[("v3_balanced_selection", "balanced_test_105")]
    lines.extend(
        [
            "",
            "## 분리 해석",
            "",
            f"- 같은 v2 모델의 Test 변경: mAP@50 {float(v2_original['map50']):.4f} → "
            f"{float(v2_balanced['map50']):.4f}",
            f"- 같은 v3 모델의 Test 변경: mAP@50 {float(v3_original['map50']):.4f} → "
            f"{float(v3_balanced['map50']):.4f}",
            f"- 기존 Test에서 v2→v3: {float(v2_original['map50']):.4f} → "
            f"{float(v3_original['map50']):.4f}",
            f"- Balanced Test에서 v2→v3: {float(v2_balanced['map50']):.4f} → "
            f"{float(v3_balanced['map50']):.4f}",
            "",
            "Balanced Test는 촬영 그룹 비중을 완화했지만 105장으로 작아 보조 지표로 사용한다.",
            f"상세 CSV: `{CSV_PATH}`",
        ]
    )
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (OUTPUT_DIR / "summary.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"evaluations={len(rows)}")
    print(f"report={REPORT}")


if __name__ == "__main__":
    main()
