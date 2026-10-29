"""Addverb cart oversampling 실험 E2B를 YOLO11s로 학습하고 E2와 비교한다.

E2B의 목적은 희소 클래스 ``cart``의 학습 노출을 제한적으로 늘렸을 때 Recall과
AP가 개선되는지 확인하는 것이다. 추가 학습 효과와 oversampling 효과가 섞이지
않도록 E2의 ``best.pt``에서 이어 학습하지 않고, E2와 동일한 공식 YOLO11s COCO
사전학습 weight에서 새로 시작한다. 두 실험의 차이는 train manifest뿐이다.

원본 이미지와 label은 읽기만 한다. oversampling manifest에는 동일 이미지 경로가
반복되지만 원본 파일을 복사하거나 수정하지 않는다. 학습 결과는 E2와 겹치지 않는
``runs/e2b_addverb``에 저장하고 validation으로 선택한 best weight를 test에서 한
번 평가한다.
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

from train_e2_addverb import (
    numeric_metric,
    pretrained_path,
    read_best_epoch,
    read_data_config,
    write_csv,
)


REPORT_MARKER_START = "<!-- E2B_ADDVERB_TRAINING_START -->"
REPORT_MARKER_END = "<!-- E2B_ADDVERB_TRAINING_END -->"


def parse_args() -> argparse.Namespace:
    """E2와 같은 학습 조건 및 E2B 전용 경로를 구성한다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="E2B Addverb cart oversampling 학습")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument(
        "--data",
        type=Path,
        default=project_root / "data/processed/addverb_v2_balanced/data.yaml",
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
    return parser.parse_args()


def class_metrics_rows(metrics: Any, class_names: list[str]) -> list[dict[str, Any]]:
    """test 결과를 클래스별 Precision·Recall·AP 행으로 변환한다."""

    rows: list[dict[str, Any]] = []
    for class_id, class_name in enumerate(class_names):
        precision, recall, ap50, map50_95 = metrics.box.class_result(class_id)
        rows.append(
            {
                "experiment": "E2B",
                "model": "yolo11s",
                "split": "test",
                "class_id": class_id,
                "class_name": class_name,
                "precision": round(float(precision), 6),
                "recall": round(float(recall), 6),
                "map50": round(float(ap50), 6),
                "map50_95": round(float(map50_95), 6),
            }
        )
    return rows


def train_and_evaluate(
    args: argparse.Namespace,
    project_root: Path,
    data_path: Path,
    class_names: list[str],
    split_counts: dict[str, int],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """YOLO11s를 새로 학습하고 validation best weight로 test를 평가한다."""

    run_root = project_root / "runs/e2b_addverb"
    run_name = "yolo11s_e2b_addverb"
    run_dir = run_root / run_name
    last_weight = run_dir / "weights/last.pt"

    if run_dir.exists() and not args.resume:
        raise FileExistsError(
            f"E2B run이 이미 있습니다: {run_dir}\n"
            "중단된 학습이면 --resume을 사용하세요. 기존 결과는 자동으로 덮어쓰지 않습니다."
        )

    if args.resume:
        if not last_weight.is_file():
            raise FileNotFoundError(f"resume용 last.pt가 없습니다: {last_weight}")
        model = YOLO(str(last_weight))
        print(f"[E2B] 학습 재개: {last_weight}", flush=True)
        model.train(resume=True)
    else:
        initial_weight = pretrained_path(project_root, args.model)
        model = YOLO(str(initial_weight))
        print(
            f"[E2B] 학습 시작: train={split_counts['train']}, "
            f"epochs={args.epochs}, batch={args.batch}, imgsz={args.image_size}",
            flush=True,
        )
        # E2와 공정하게 비교하기 위해 data 경로 외의 optimizer, augmentation,
        # seed와 early stopping 조건을 모두 동일하게 유지한다.
        model.train(
            data=str(data_path),
            epochs=args.epochs,
            imgsz=args.image_size,
            batch=args.batch,
            workers=args.workers,
            device=args.device,
            project=str(run_root),
            name=run_name,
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
        raise FileNotFoundError(f"학습 후 best.pt가 생성되지 않았습니다: {best_weight}")

    best_model = YOLO(str(best_weight))
    test_metrics = best_model.val(
        data=str(data_path),
        split="test",
        imgsz=args.image_size,
        batch=args.batch,
        workers=args.workers,
        device=args.device,
        project=str(run_dir),
        name="test_evaluation",
        exist_ok=True,
        plots=True,
        verbose=True,
    )
    best_epoch, best_validation_map = read_best_epoch(run_dir / "results.csv")
    class_rows = class_metrics_rows(test_metrics, class_names)
    speed = test_metrics.speed
    summary: dict[str, Any] = {
        "experiment": "E2B",
        "model": "yolo11s",
        "pretrained_weight": str(pretrained_path(project_root, args.model)),
        "training_performed": True,
        "dataset": "addverb_v2_balanced",
        "train_images": split_counts["train"],
        "valid_images": split_counts["valid"],
        "test_images": split_counts["test"],
        "epochs_requested": args.epochs,
        "epochs_completed": sum(1 for _ in (run_dir / "results.csv").open(encoding="utf-8-sig")) - 1,
        "best_epoch": best_epoch,
        "best_validation_map50_95": round(best_validation_map, 6),
        "image_size": args.image_size,
        "batch": args.batch,
        "optimizer": "AdamW",
        "seed": args.seed,
        "device": args.device,
        "parameter_count": sum(parameter.numel() for parameter in best_model.model.parameters()),
        "test_precision": round(numeric_metric(test_metrics, "metrics/precision(B)"), 6),
        "test_recall": round(numeric_metric(test_metrics, "metrics/recall(B)"), 6),
        "test_map50": round(numeric_metric(test_metrics, "metrics/mAP50(B)"), 6),
        "test_map50_95": round(numeric_metric(test_metrics, "metrics/mAP50-95(B)"), 6),
        "avg_preprocess_ms": round(float(speed.get("preprocess", 0.0)), 4),
        "avg_inference_ms": round(float(speed.get("inference", 0.0)), 4),
        "avg_postprocess_ms": round(float(speed.get("postprocess", 0.0)), 4),
        "best_weight": str(best_weight.resolve()),
        "run_dir": str(run_dir.resolve()),
        "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    serializable = dict(summary)
    serializable["class_metrics"] = class_rows
    (run_dir / "e2b_summary.json").write_text(
        json.dumps(serializable, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return summary, class_rows


def load_e2_baseline(project_root: Path) -> dict[str, Any]:
    """동일 YOLO11s E2 기준선 결과를 비교용으로 읽는다."""

    path = project_root / "runs/e2_addverb/yolo11s_e2_addverb/e2_summary.json"
    if not path.is_file():
        raise FileNotFoundError(f"비교할 E2 YOLO11s 결과가 없습니다: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def build_report(
    summary: dict[str, Any],
    class_rows: list[dict[str, Any]],
    baseline: dict[str, Any],
) -> str:
    """E2와 E2B의 전체 및 클래스별 test 차이를 Markdown으로 정리한다."""

    baseline_classes = {row["class_name"]: row for row in baseline["class_metrics"]}
    lines = [
        "# E2B Addverb cart oversampling 결과",
        "",
        f"> 완료 시각: {summary['completed_at']}  ",
        "> 비교 모델: YOLO11s, E2와 동일 학습 조건  ",
        "> 차이: E2B train manifest의 cart 양성 이미지 제한 반복",
        "",
        "## 학습 조건",
        "",
        f"- split: train {summary['train_images']:,} / valid {summary['valid_images']:,} / test {summary['test_images']:,}",
        f"- 완료 epoch / best epoch: {summary['epochs_completed']} / {summary['best_epoch']}",
        "- 입력 크기 / batch: 640 / 16",
        "- optimizer: AdamW, seed 42, E2와 동일 augmentation",
        "- E2 train 15,790개 항목, E2B train 16,696개 항목",
        "- validation/test 이미지와 원본 이미지·label 변경 없음",
        "",
        "## 전체 test 비교",
        "",
        "| 실험 | Precision | Recall | mAP50 | mAP50-95 |",
        "| --- | ---: | ---: | ---: | ---: |",
        f"| E2 | {baseline['test_precision']:.4f} | {baseline['test_recall']:.4f} | {baseline['test_map50']:.4f} | {baseline['test_map50_95']:.4f} |",
        f"| E2B | {summary['test_precision']:.4f} | {summary['test_recall']:.4f} | {summary['test_map50']:.4f} | {summary['test_map50_95']:.4f} |",
        "",
        "## 클래스별 test 비교",
        "",
        "| 클래스 | E2 Recall | E2B Recall | 변화 | E2 AP50-95 | E2B AP50-95 | 변화 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row in class_rows:
        base = baseline_classes[row["class_name"]]
        recall_delta = float(row["recall"]) - float(base["recall"])
        ap_delta = float(row["map50_95"]) - float(base["map50_95"])
        lines.append(
            f"| {row['class_name']} | {base['recall']:.4f} | {row['recall']:.4f} | "
            f"{recall_delta:+.4f} | {base['map50_95']:.4f} | {row['map50_95']:.4f} | {ap_delta:+.4f} |"
        )

    cart = next(row for row in class_rows if row["class_name"] == "cart")
    base_cart = baseline_classes["cart"]
    lines.extend(
        [
            "",
            "## 판단",
            "",
            f"- cart Recall: {base_cart['recall']:.4f} → {cart['recall']:.4f}",
            f"- cart AP50-95: {base_cart['map50_95']:.4f} → {cart['map50_95']:.4f}",
            "- oversampling은 새로운 cart 장면을 추가하지 않으므로 개선 시에도 동일 장면 암기 가능성을 고려해야 함",
            "- 다른 클래스 성능 하락이 크면 E2B를 채택하지 않고 실제 cart 데이터 추가를 우선함",
        ]
    )
    return "\n".join(lines) + "\n"


def merge_experiment_result(path: Path, summary: dict[str, Any]) -> None:
    """기존 실험 행을 보존하고 같은 E2B YOLO11s 행만 교체한다."""

    rows: list[dict[str, Any]] = []
    fields: list[str] = []
    if path.is_file():
        with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            fields = list(reader.fieldnames or [])
            rows = list(reader)
    rows = [
        row
        for row in rows
        if not (row.get("experiment") == "E2B" and row.get("model") == "yolo11s")
    ]
    for key in summary:
        if key not in fields:
            fields.append(key)
    write_csv(path, fields, [*rows, summary])


def update_project_report(path: Path, report: str) -> None:
    """누적 보고서의 E2B 학습 결과 구간만 추가하거나 교체한다."""

    existing = path.read_text(encoding="utf-8") if path.is_file() else "# 프로젝트 보고서\n"
    embedded = report.replace("# E2B", "## E2B", 1)
    marked = f"{REPORT_MARKER_START}\n{embedded.rstrip()}\n{REPORT_MARKER_END}"
    if REPORT_MARKER_START in existing and REPORT_MARKER_END in existing:
        prefix, remainder = existing.split(REPORT_MARKER_START, 1)
        _, suffix = remainder.split(REPORT_MARKER_END, 1)
        updated = prefix.rstrip() + "\n\n" + marked + suffix
    else:
        updated = existing.rstrip() + "\n\n" + marked + "\n"
    path.write_text(updated, encoding="utf-8")


def main() -> None:
    """E2B 학습·test 평가·E2 비교 보고서 생성을 순서대로 실행한다."""

    args = parse_args()
    project_root = args.project_root.resolve()
    data_path = args.data.resolve()
    class_names, split_counts = read_data_config(data_path)
    baseline = load_e2_baseline(project_root)
    summary, class_rows = train_and_evaluate(
        args,
        project_root,
        data_path,
        class_names,
        split_counts,
    )
    reports_dir = project_root / "reports"
    write_csv(
        reports_dir / "e2b_class_results.csv",
        [
            "experiment",
            "model",
            "split",
            "class_id",
            "class_name",
            "precision",
            "recall",
            "map50",
            "map50_95",
        ],
        class_rows,
    )
    merge_experiment_result(reports_dir / "experiment_results.csv", summary)
    report = build_report(summary, class_rows, baseline)
    (reports_dir / "e2b_addverb_report.md").write_text(report, encoding="utf-8")
    update_project_report(reports_dir / "project_report.md", report)
    print(
        f"[E2B] 완료: test mAP50={summary['test_map50']}, "
        f"mAP50-95={summary['test_map50_95']}",
        flush=True,
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"[E2B 오류] {error}", file=sys.stderr, flush=True)
        raise
