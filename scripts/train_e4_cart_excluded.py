"""cart를 제외한 E4 8-class 데이터셋으로 YOLO11s를 학습·평가한다.

비교가 가능하도록 E3 ``selected_1000``과 같은 COCO 사전학습 weight, 입력 크기,
optimizer, augmentation, seed를 사용한다. 달라지는 것은 cart class와 cart 목적의
동일 이미지 반복을 제거한 데이터뿐이다. 평가는 기존 Addverb 촬영 구간 기반
test 이미지에 cart annotation만 제거한 고정 test로 수행한다.

전체 mAP 상승만으로 효과를 과장하지 않기 위해, 기존 E3 결과에서도 cart를 제외한
동일 6개 Addverb 평가 클래스의 macro 지표를 다시 계산해 비교한다. LOCO 전용
``stillage``와 ``small_load_carrier``는 test ground truth가 없어 Addverb 평균에는
들어가지 않지만 학습 ontology에는 그대로 남는다.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from ultralytics import YOLO

from train_e2_addverb import numeric_metric, pretrained_path, read_best_epoch, read_data_config


EXPERIMENT = "e4_cart_excluded"
EXPECTED_CLASSES = [
    "AMR",
    "forklift",
    "ladder",
    "pallet",
    "palletjack",
    "person",
    "stillage",
    "small_load_carrier",
]
REPORT_START = "<!-- E4_CART_EXCLUDED_START -->"
REPORT_END = "<!-- E4_CART_EXCLUDED_END -->"


def parse_args() -> argparse.Namespace:
    """E3와 동일한 기본 학습 조건과 안전한 재개 옵션을 제공한다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="E4 cart 제외 YOLO11s 학습")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument(
        "--data",
        type=Path,
        default=project_root / "data/processed/e4_cart_excluded/data.yaml",
    )
    parser.add_argument("--model", default="yolo11s.pt")
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--device", default="0")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--patience", type=int, default=10)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--report-only", action="store_true")
    return parser.parse_args()


def class_metric_rows(metrics: Any, class_names: list[str]) -> list[dict[str, Any]]:
    """실제 AP class ID를 사용해 클래스 이름이 밀리지 않도록 결과를 저장한다."""

    rows: list[dict[str, Any]] = []
    for result_index, class_id_value in enumerate(metrics.box.ap_class_index):
        class_id = int(class_id_value)
        precision, recall, map50, map50_95 = metrics.box.class_result(result_index)
        rows.append(
            {
                "experiment": EXPERIMENT,
                "model": "yolo11s",
                "evaluation_domain": "addverb_fixed_test_cart_excluded",
                "class_id": class_id,
                "class_name": class_names[class_id],
                "precision": round(float(precision), 6),
                "recall": round(float(recall), 6),
                "map50": round(float(map50), 6),
                "map50_95": round(float(map50_95), 6),
            }
        )
    return rows


def baseline_without_cart(project_root: Path) -> tuple[dict[str, float], list[dict[str, Any]]]:
    """E3 저장 결과에서 cart만 빼 E4와 같은 평가 클래스 평균을 계산한다."""

    path = project_root / "runs/e3_experiments/e3_selected_1000/e3_summary.json"
    if not path.is_file():
        raise FileNotFoundError(f"E3 비교 기준이 없습니다: {path}")
    stored = json.loads(path.read_text(encoding="utf-8"))
    rows = [
        row
        for row in stored["class_metrics"]
        if row["evaluation_domain"] == "addverb_fixed_test" and row["class_name"] != "cart"
    ]
    expected = {"AMR", "forklift", "ladder", "pallet", "palletjack", "person"}
    if {row["class_name"] for row in rows} != expected:
        raise ValueError("E3 cart 제외 비교 클래스가 예상과 다릅니다.")
    summary = {
        metric: round(sum(float(row[metric]) for row in rows) / len(rows), 6)
        for metric in ("precision", "recall", "map50", "map50_95")
    }
    return summary, rows


def evaluate(model: YOLO, config_path: Path, args: argparse.Namespace, run_dir: Path, class_names: list[str]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """cart가 제거된 고정 Addverb test에서 전체·클래스별 성능을 측정한다."""

    metrics = model.val(
        data=str(config_path),
        split="test",
        imgsz=args.image_size,
        batch=args.batch,
        workers=args.workers,
        device=args.device,
        project=str(run_dir),
        name="fixed_test",
        exist_ok=True,
        plots=True,
        verbose=True,
    )
    overall = {
        "precision": round(numeric_metric(metrics, "metrics/precision(B)"), 6),
        "recall": round(numeric_metric(metrics, "metrics/recall(B)"), 6),
        "map50": round(numeric_metric(metrics, "metrics/mAP50(B)"), 6),
        "map50_95": round(numeric_metric(metrics, "metrics/mAP50-95(B)"), 6),
        "speed": {key: round(float(value), 4) for key, value in metrics.speed.items()},
    }
    return overall, class_metric_rows(metrics, class_names)


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """한글 클래스명이 Excel에서도 유지되도록 UTF-8 BOM CSV를 쓴다."""

    fields = [
        "experiment", "model", "evaluation_domain", "class_id", "class_name",
        "precision", "recall", "map50", "map50_95",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def merge_experiment_results(path: Path, summary: dict[str, Any]) -> None:
    """기존 실험 이력을 보존하면서 같은 E4 행만 최신 값으로 교체한다."""

    rows: list[dict[str, Any]] = []
    fields: list[str] = []
    if path.is_file():
        with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            fields = list(reader.fieldnames or [])
            rows = [row for row in reader if row.get("experiment") != EXPERIMENT]
    test = summary["test"]
    new_row = {
        "experiment": EXPERIMENT,
        "model": "yolo11s",
        "pretrained_weight": summary["pretrained_weight"],
        "training_performed": True,
        "dataset": "e4_cart_excluded",
        "image_size": summary["image_size"],
        "device": summary["device"],
        "parameter_count": summary["parameter_count"],
        "train_images": summary["train_images"],
        "valid_images": summary["valid_images"],
        "test_images": summary["test_images"],
        "epochs_requested": summary["epochs_requested"],
        "epochs_completed": summary["epochs_completed"],
        "best_epoch": summary["best_epoch"],
        "best_validation_map50_95": summary["best_validation_map50_95"],
        "batch": summary["batch"],
        "optimizer": "AdamW",
        "seed": summary["seed"],
        "test_precision": test["precision"],
        "test_recall": test["recall"],
        "test_map50": test["map50"],
        "test_map50_95": test["map50_95"],
        "best_weight": summary["best_weight"],
        "run_dir": summary["run_dir"],
        "completed_at": summary["completed_at"],
        "evaluation_method": "Ultralytics fixed Addverb group test; cart annotations excluded",
    }
    for key in new_row:
        if key not in fields:
            fields.append(key)
    rows.append(new_row)
    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def build_report(summary: dict[str, Any], baseline: dict[str, float], baseline_rows: list[dict[str, Any]], rows: list[dict[str, Any]]) -> str:
    """cart 제외 전후를 같은 6개 Addverb 클래스 기준으로 비교한다."""

    test = summary["test"]
    baseline_by_name = {row["class_name"]: row for row in baseline_rows}
    current_by_name = {row["class_name"]: row for row in rows}
    lines = [
        "# E4 cart 제외 학습 결과",
        "",
        f"> 완료 시각: {summary['completed_at']}  ",
        "> 기준 모델: E3 selected_1000, 학습·평가에서 cart 제외",
        "",
        "## 학습 조건",
        "",
        f"- 클래스: {', '.join(EXPECTED_CLASSES)}",
        f"- train/valid/test: {summary['train_images']:,} / {summary['valid_images']:,} / {summary['test_images']:,}",
        f"- YOLO11s, 입력 {summary['image_size']}, 최대 {summary['epochs_requested']} epochs, AdamW, seed {summary['seed']}",
        "- 원본과 기존 E3 데이터는 수정하지 않음",
        "",
        "## 전체 비교",
        "",
        "| 기준 | Precision | Recall | mAP@50 | mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: |",
        f"| E3 저장 결과에서 cart만 계산 제외 | {baseline['precision']:.4f} | {baseline['recall']:.4f} | {baseline['map50']:.4f} | {baseline['map50_95']:.4f} |",
        f"| E4 cart 제외 재학습 | {test['precision']:.4f} | {test['recall']:.4f} | {test['map50']:.4f} | {test['map50_95']:.4f} |",
        "",
        "## 클래스별 mAP@50",
        "",
        "| 클래스 | E3 cart 계산 제외 | E4 재학습 | 증감 | E4 Recall |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for name in ("AMR", "forklift", "ladder", "pallet", "palletjack", "person"):
        before = float(baseline_by_name[name]["map50"])
        after = float(current_by_name[name]["map50"])
        lines.append(
            f"| {name} | {before:.4f} | {after:.4f} | {after - before:+.4f} | "
            f"{float(current_by_name[name]['recall']):.4f} |"
        )
    lines.extend(
        [
            "",
            "## 판단",
            "",
            f"- 동일 6-class 기준 mAP@50 변화: {test['map50'] - baseline['map50']:+.4f}",
            f"- 동일 6-class 기준 Recall 변화: {test['recall'] - baseline['recall']:+.4f}",
            "- AMR·forklift AP50은 개선됐지만 pallet·person 및 전체 Recall이 하락",
            "- 따라서 E4 재학습 weight를 현재 최종 모델로 채택하지 않음",
            "- 당장은 E3 selected_1000 모델에서 cart 예측만 출력 단계에서 거르는 방식이 더 우수",
            "",
            "## 해석 기준",
            "",
            "- 7-class E3 전체 mAP@50 0.6587과 직접 비교하지 않고 cart를 뺀 동일 6-class 평균과 비교",
            "- cart 제외로 숫자만 상승한 효과와 재학습으로 다른 클래스가 변한 효과를 분리",
            "- 실제 채택 여부는 AMR·person·forklift Recall과 클래스별 하락 여부를 함께 판단",
            "- E4는 cart 반복 manifest 906개도 함께 제거했으므로 하락 원인을 cart class 삭제 하나로 단정하지 않음",
        ]
    )
    return "\n".join(lines) + "\n"


def update_project_report(path: Path, report: str) -> None:
    """누적 프로젝트 보고서의 E4 구간만 추가하거나 교체한다."""

    existing = path.read_text(encoding="utf-8") if path.is_file() else "# 프로젝트 보고서\n"
    embedded = report.replace("# E4", "## E4", 1).rstrip()
    marked = f"{REPORT_START}\n{embedded}\n{REPORT_END}"
    if REPORT_START in existing and REPORT_END in existing:
        prefix, remainder = existing.split(REPORT_START, 1)
        _, suffix = remainder.split(REPORT_END, 1)
        updated = prefix.rstrip() + "\n\n" + marked + suffix
    else:
        updated = existing.rstrip() + "\n\n" + marked + "\n"
    path.write_text(updated, encoding="utf-8")


def train(args: argparse.Namespace, project_root: Path) -> dict[str, Any]:
    """E4를 새로 학습하거나 명시적으로 요청된 경우 중단 지점에서 재개한다."""

    config_path = args.data.resolve()
    class_names, split_counts = read_data_config(config_path)
    if class_names != EXPECTED_CLASSES:
        raise ValueError(f"E4 실제 클래스 순서가 예상과 다릅니다: {class_names}")

    run_dir = project_root / "runs/e4_cart_excluded/yolo11s_e4_cart_excluded"
    summary_path = run_dir / "e4_summary.json"
    if args.report_only:
        if not summary_path.is_file():
            raise FileNotFoundError(f"저장된 E4 결과가 없습니다: {summary_path}")
        return json.loads(summary_path.read_text(encoding="utf-8"))
    if summary_path.is_file() and not args.resume:
        print(f"[E4] 완료 결과 재사용: {summary_path}", flush=True)
        return json.loads(summary_path.read_text(encoding="utf-8"))

    last_weight = run_dir / "weights/last.pt"
    if args.resume:
        if not last_weight.is_file():
            raise FileNotFoundError(f"resume weight가 없습니다: {last_weight}")
        model = YOLO(str(last_weight))
        print("[E4] 중단 학습 재개", flush=True)
        model.train(resume=True)
    else:
        if run_dir.exists():
            raise FileExistsError(f"미완료 E4 run이 이미 있습니다: {run_dir}")
        weight = pretrained_path(project_root, args.model)
        model = YOLO(str(weight))
        print(f"[E4] 학습 시작: train={split_counts['train']:,}, classes={len(class_names)}", flush=True)
        model.train(
            data=str(config_path),
            epochs=args.epochs,
            imgsz=args.image_size,
            batch=args.batch,
            workers=args.workers,
            device=args.device,
            project=str(run_dir.parent),
            name=run_dir.name,
            exist_ok=False,
            pretrained=True,
            optimizer="AdamW",
            lr0=0.001,
            lrf=0.01,
            weight_decay=0.0005,
            cos_lr=True,
            patience=args.patience,
            seed=args.seed,
            deterministic=True,
            amp=True,
            cache=False,
            plots=True,
            val=True,
            close_mosaic=10,
            hsv_h=0.015,
            hsv_s=0.7,
            hsv_v=0.4,
            degrees=0.0,
            translate=0.1,
            scale=0.5,
            shear=0.0,
            perspective=0.0,
            flipud=0.0,
            fliplr=0.5,
            mosaic=1.0,
            mixup=0.0,
            verbose=True,
        )

    best_weight = run_dir / "weights/best.pt"
    if not best_weight.is_file():
        raise FileNotFoundError(f"best.pt가 없습니다: {best_weight}")
    best_model = YOLO(str(best_weight))
    test, rows = evaluate(best_model, config_path, args, run_dir, class_names)
    best_epoch, best_validation_map = read_best_epoch(run_dir / "results.csv")
    summary = {
        "experiment": EXPERIMENT,
        "model": "yolo11s",
        "pretrained_weight": str(pretrained_path(project_root, args.model)),
        "data": str(config_path),
        "class_names": class_names,
        "train_images": split_counts["train"],
        "valid_images": split_counts["valid"],
        "test_images": split_counts["test"],
        "epochs_requested": args.epochs,
        "epochs_completed": sum(1 for _ in (run_dir / "results.csv").open(encoding="utf-8-sig")) - 1,
        "best_epoch": best_epoch,
        "best_validation_map50_95": round(best_validation_map, 6),
        "image_size": args.image_size,
        "batch": args.batch,
        "device": args.device,
        "seed": args.seed,
        "parameter_count": sum(parameter.numel() for parameter in best_model.model.parameters()),
        "test": test,
        "class_metrics": rows,
        "best_weight": str(best_weight.resolve()),
        "run_dir": str(run_dir.resolve()),
        "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    """학습·평가 후 개별 및 누적 보고서를 갱신한다."""

    args = parse_args()
    project_root = args.project_root.resolve()
    baseline, baseline_rows = baseline_without_cart(project_root)
    summary = train(args, project_root)
    rows = summary["class_metrics"]
    reports = project_root / "reports"
    write_csv(reports / "e4_cart_excluded_class_results.csv", rows)
    merge_experiment_results(reports / "experiment_results.csv", summary)
    report = build_report(summary, baseline, baseline_rows, rows)
    (reports / "e4_cart_excluded_report.md").write_text(report, encoding="utf-8")
    update_project_report(reports / "project_report.md", report)
    print(f"[E4 완료] mAP@50={summary['test']['map50']:.4f}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"[E4 학습 오류] {error}", file=sys.stderr, flush=True)
        raise
