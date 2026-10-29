"""LOCO 전체 검수본 추가학습 checkpoint를 세 도메인 성능으로 선택한다.

학습기의 ``best.pt``는 통합 data.yaml의 Validation(AI-Hub 중심)만 보고 정해진다.
그러나 최종 모델은 Addverb, AI-Hub, LOCO 어디에서도 크게 무너지지 않아야 한다.
따라서 Test를 전혀 보지 않은 상태에서 세 Validation mAP@50의 동일 가중 평균으로
checkpoint를 선택하고, 선택이 끝난 뒤 시작 모델과 선택 모델만 고정 Test에 평가한다.

LOCO는 기존 230장 Hard Test와 촬영 그룹 편중을 줄인 105장 Balanced Test를 모두
남긴다. 두 결과가 함께 좋아져야 실제 LOCO 개선이라고 판단할 수 있기 때문이다.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from pathlib import Path
from typing import Any

from ultralytics import YOLO


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_START_WEIGHT = (
    ROOT
    / "runs/final_five_no_pallet/"
    "yolo11s_final_five_loco_reviewed_continue_v2/weights/multidomain_best.pt"
)
CLASSES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}


def parse_args() -> argparse.Namespace:
    """run과 통합 데이터 경로를 받아 후속 균형 실험에도 같은 평가를 적용한다."""

    parser = argparse.ArgumentParser(description="5-class 다중 도메인 checkpoint 선택")
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--epochs", type=int, required=True)
    parser.add_argument("--start-weight", type=Path, default=DEFAULT_START_WEIGHT)
    parser.add_argument("--tag", default="v4")
    parser.add_argument("--report", type=Path, required=True)
    return parser.parse_args()


def resolve(path: Path) -> Path:
    """CLI 상대경로를 프로젝트 루트 기준 절대경로로 변환한다."""

    return path.resolve() if path.is_absolute() else (ROOT / path).resolve()


def dataset_specs(integrated_data: Path) -> tuple[dict[str, tuple[Path, str]], dict[str, tuple[Path, str]]]:
    """모델 선택용 Validation과 선택 후 공개할 고정 Test 구성을 반환한다."""

    validation = {
        "aihub": (integrated_data, "val"),
        "addverb": (ROOT / "data/processed/final_five_no_pallet/addverb_validation/data.yaml", "val"),
        # 기존 230장 평가셋의 촬영 그룹 편중을 줄인 split을 선택용으로 쓴다.
        "loco_balanced": (ROOT / "data/processed/final_five_class/loco_balanced_eval_v3/data.yaml", "val"),
    }
    tests = {
        "aihub_test": (integrated_data, "test"),
        "addverb_test": (ROOT / "data/processed/final_five_no_pallet/addverb/data.yaml", "test"),
        "loco_hard_test": (ROOT / "data/processed/final_five_class/loco_reviewed_v1/data.yaml", "test"),
        "loco_balanced_test": (ROOT / "data/processed/final_five_class/loco_balanced_eval_v3/data.yaml", "test"),
    }
    return validation, tests


def metrics(result: Any, model: YOLO) -> tuple[dict[str, float], list[dict[str, Any]]]:
    """Ultralytics 결과를 전체 지표와 실제 등장 클래스별 지표로 변환한다."""

    values = result.results_dict
    overall = {
        "precision": round(float(values["metrics/precision(B)"]), 6),
        "recall": round(float(values["metrics/recall(B)"]), 6),
        "map50": round(float(values["metrics/mAP50(B)"]), 6),
        "map50_95": round(float(values["metrics/mAP50-95(B)"]), 6),
    }
    per_class: list[dict[str, Any]] = []
    for result_index, class_value in enumerate(result.box.ap_class_index):
        class_id = int(class_value)
        precision, recall, map50, map50_95 = result.box.class_result(result_index)
        per_class.append(
            {
                "class_id": class_id,
                "class_name": str(model.names[class_id]),
                "precision": round(float(precision), 6),
                "recall": round(float(recall), 6),
                "map50": round(float(map50), 6),
                "map50_95": round(float(map50_95), 6),
            }
        )
    return overall, per_class


def evaluate(
    weight: Path,
    data: Path,
    split: str,
    output: Path,
    name: str,
    with_classes: bool = False,
) -> dict[str, Any]:
    """한 checkpoint를 지정한 데이터셋에서 같은 추론 조건으로 평가한다."""

    model = YOLO(str(weight))
    model_names = {int(key): str(value) for key, value in model.names.items()}
    if model_names != CLASSES:
        raise ValueError(f"5-class 순서가 다릅니다: {weight}: {model_names}")
    result = model.val(
        data=str(data),
        split=split,
        imgsz=640,
        batch=32,
        workers=4,
        device="0",
        project=str(output),
        name=name,
        exist_ok=True,
        plots=False,
        verbose=False,
    )
    overall, per_class = metrics(result, model)
    return {"overall": overall, "classes": per_class if with_classes else []}


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """표 계산 도구에서도 바로 열 수 있도록 UTF-8 BOM CSV로 저장한다."""

    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    """전 checkpoint Validation 비교와 선택 전후 고정 Test 비교를 수행한다."""

    args = parse_args()
    run_dir = resolve(args.run_dir)
    integrated_data = resolve(args.data)
    start_weight = resolve(args.start_weight)
    report_path = resolve(args.report)
    validation_sets, test_sets = dataset_specs(integrated_data)
    weights_dir = run_dir / "weights"
    if not start_weight.is_file() or not weights_dir.is_dir():
        raise FileNotFoundError(f"가중치 경로 누락: {start_weight}, {weights_dir}")
    for data, _ in (*validation_sets.values(), *test_sets.values()):
        if not data.is_file():
            raise FileNotFoundError(f"평가 data.yaml 누락: {data}")

    # epoch0.pt는 1번째 학습 epoch가 끝난 상태이고 epoch9.pt는 10번째다.
    epoch_weights = sorted(
        weights_dir.glob("epoch*.pt"),
        key=lambda path: int(path.stem.replace("epoch", "")),
    )
    candidates = [("start", start_weight)] + [
        (f"epoch_{int(path.stem.replace('epoch', '')) + 1}", path)
        for path in epoch_weights
    ]
    if len(epoch_weights) != args.epochs:
        raise ValueError(f"{args.epochs}개 epoch checkpoint가 필요합니다: {len(epoch_weights)}개")

    validation_root = run_dir / f"multidomain_validation_{args.tag}"
    validation_rows: list[dict[str, Any]] = []
    validation_detail: dict[str, dict[str, dict[str, float]]] = {}
    for checkpoint_name, weight in candidates:
        row: dict[str, Any] = {"checkpoint": checkpoint_name, "weight": str(weight)}
        validation_detail[checkpoint_name] = {}
        for domain, (data, split) in validation_sets.items():
            print(f"[{checkpoint_name}] {domain} Validation", flush=True)
            evaluated = evaluate(
                weight,
                data,
                split,
                validation_root,
                f"{checkpoint_name}_{domain}",
            )
            value = evaluated["overall"]
            validation_detail[checkpoint_name][domain] = value
            row[f"{domain}_map50"] = value["map50"]
            row[f"{domain}_map50_95"] = value["map50_95"]
        row["mean_map50"] = round(
            sum(float(row[f"{domain}_map50"]) for domain in validation_sets)
            / len(validation_sets),
            6,
        )
        row["mean_map50_95"] = round(
            sum(float(row[f"{domain}_map50_95"]) for domain in validation_sets)
            / len(validation_sets),
            6,
        )
        validation_rows.append(row)

    selected_row = max(
        validation_rows,
        key=lambda row: (float(row["mean_map50"]), float(row["mean_map50_95"])),
    )
    selected_source = Path(str(selected_row["weight"]))
    selected_weight = weights_dir / "multidomain_best.pt"
    shutil.copy2(selected_source, selected_weight)

    # 선택 후에만 Test를 열어 시작 모델과 최종 모델을 동일 조건으로 비교한다.
    test_results: dict[str, dict[str, dict[str, Any]]] = {"start": {}, "selected": {}}
    class_rows: list[dict[str, Any]] = []
    for model_name, weight in (("start", start_weight), ("selected", selected_weight)):
        for domain, (data, split) in test_sets.items():
            print(f"[{model_name}] {domain}", flush=True)
            evaluated = evaluate(
                weight,
                data,
                split,
                run_dir / f"multidomain_test_{args.tag}",
                f"{model_name}_{domain}",
                with_classes=True,
            )
            test_results[model_name][domain] = evaluated
            for class_metric in evaluated["classes"]:
                class_rows.append(
                    {"model": model_name, "domain": domain, **class_metric}
                )

    write_csv(run_dir / f"multidomain_validation_metrics_{args.tag}.csv", validation_rows)
    write_csv(run_dir / f"multidomain_test_class_metrics_{args.tag}.csv", class_rows)
    summary = {
        "selection_rule": "equal-weight mean mAP@50 across AI-Hub, Addverb, balanced LOCO validation",
        "selected_checkpoint": selected_row["checkpoint"],
        "selected_source": str(selected_source.resolve()),
        "selected_weight": str(selected_weight.resolve()),
        "validation_rows": validation_rows,
        "validation_detail": validation_detail,
        "tests": test_results,
    }
    (run_dir / f"multidomain_summary_{args.tag}.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    report = [
        "# LOCO 전체 검수본 5-class 다중 도메인 평가",
        "",
        "## Checkpoint 선택",
        "",
        "- 선택 기준: AI-Hub·Addverb·LOCO Balanced Validation mAP@50 동일 가중 평균",
        "- Test는 모델 선택에 사용하지 않고 선택 완료 후 시작/선택 모델 비교에만 사용",
        "",
        "| checkpoint | AI-Hub | Addverb | LOCO | 평균 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in validation_rows:
        marker = " **선택**" if row["checkpoint"] == selected_row["checkpoint"] else ""
        report.append(
            f"| {row['checkpoint']}{marker} | {row['aihub_map50']:.4f} | "
            f"{row['addverb_map50']:.4f} | {row['loco_balanced_map50']:.4f} | "
            f"{row['mean_map50']:.4f} |"
        )
    report.extend(
        [
            "",
            "## 고정 Test 비교",
            "",
            "| 평가셋 | 시작 mAP@50 | 선택 mAP@50 | 증감 | 시작 Recall | 선택 Recall |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for domain in test_sets:
        before = test_results["start"][domain]["overall"]
        after = test_results["selected"][domain]["overall"]
        report.append(
            f"| {domain} | {before['map50']:.4f} | {after['map50']:.4f} | "
            f"{after['map50'] - before['map50']:+.4f} | "
            f"{before['recall']:.4f} | {after['recall']:.4f} |"
        )
    report.extend(
        [
            "",
            f"- 선택 checkpoint: `{selected_row['checkpoint']}`",
            f"- 선택 가중치: `{selected_weight}`",
        ]
    )
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
