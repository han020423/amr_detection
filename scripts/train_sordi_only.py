"""SORDI 4-class만 사용해 YOLO11s를 학습하고 독립 test 성능을 기록한다."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from ultralytics import YOLO


CLASSES = {0: "dolly", 1: "jack", 2: "electrical_jack", 3: "forklift"}


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="SORDI-only 4-class YOLO11s 학습")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--data",
        type=Path,
        default=Path("data/processed/sordi_four_class/data.yaml"),
    )
    parser.add_argument(
        "--initial-weight",
        type=Path,
        default=Path("weights/pretrained/yolo11s.pt"),
    )
    parser.add_argument("--epochs", type=int, default=15)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--device", default="0")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--patience", type=int, default=5)
    parser.add_argument("--learning-rate", type=float, default=0.001)
    parser.add_argument("--run-name", default="yolo11s_sordi_four_class_v1")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("reports/sordi_only_training.md"),
    )
    return parser.parse_args()


def resolve(root: Path, value: Path) -> Path:
    return value.resolve() if value.is_absolute() else (root / value).resolve()


def overall(result: Any) -> dict[str, float]:
    values = result.results_dict
    return {
        "precision": round(float(values.get("metrics/precision(B)", 0.0)), 6),
        "recall": round(float(values.get("metrics/recall(B)", 0.0)), 6),
        "map50": round(float(values.get("metrics/mAP50(B)", 0.0)), 6),
        "map50_95": round(float(values.get("metrics/mAP50-95(B)", 0.0)), 6),
        "preprocess_ms": round(float(result.speed.get("preprocess", 0.0)), 4),
        "inference_ms": round(float(result.speed.get("inference", 0.0)), 4),
        "postprocess_ms": round(float(result.speed.get("postprocess", 0.0)), 4),
    }


def evaluate(
    model: YOLO,
    data_yaml: Path,
    domain: str,
    run_dir: Path,
    args: argparse.Namespace,
) -> tuple[dict[str, float], list[dict[str, Any]]]:
    result = model.val(
        data=str(data_yaml),
        split="test",
        imgsz=args.image_size,
        batch=args.batch,
        workers=args.workers,
        device=args.device,
        project=str(run_dir),
        name=domain,
        exist_ok=True,
        plots=True,
        verbose=True,
    )
    rows: list[dict[str, Any]] = []
    for index, class_value in enumerate(result.box.ap_class_index):
        class_id = int(class_value)
        precision, recall, map50, map50_95 = result.box.class_result(index)
        rows.append(
            {
                "evaluation_domain": domain,
                "class_id": class_id,
                "class_name": model.names[class_id],
                "precision": round(float(precision), 6),
                "recall": round(float(recall), 6),
                "map50": round(float(map50), 6),
                "map50_95": round(float(map50_95), 6),
            }
        )
    return overall(result), rows


def read_training_best(path: Path) -> tuple[int, int, dict[str, float]]:
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = [
            {key.strip(): value for key, value in row.items()}
            for row in csv.DictReader(stream)
        ]
    best = max(rows, key=lambda row: float(row["metrics/mAP50-95(B)"]))
    return len(rows), int(float(best["epoch"])), {
        "precision": round(float(best["metrics/precision(B)"]), 6),
        "recall": round(float(best["metrics/recall(B)"]), 6),
        "map50": round(float(best["metrics/mAP50(B)"]), 6),
        "map50_95": round(float(best["metrics/mAP50-95(B)"]), 6),
    }


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    data_yaml = resolve(root, args.data)
    initial_weight = resolve(root, args.initial_weight)
    report_path = resolve(root, args.report)
    prepared_root = data_yaml.parent
    prepared_summary_path = prepared_root / "summary.json"
    run_root = root / "runs" / "sordi_only"
    run_dir = run_root / args.run_name
    summary_path = run_dir / "summary.json"

    for required in (data_yaml, initial_weight, prepared_summary_path):
        if not required.is_file():
            raise FileNotFoundError(f"필수 파일 누락: {required}")
    config = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    names = {int(key): str(value) for key, value in config["names"].items()}
    if names != CLASSES:
        raise ValueError(f"SORDI 4-class taxonomy 불일치: {names}")

    if summary_path.is_file() and not args.resume:
        print(f"완료 결과를 재사용합니다: {summary_path}")
        return 0
    if run_dir.exists() and not args.resume:
        raise FileExistsError(f"미완료 run을 덮어쓰지 않습니다: {run_dir}")

    prepared = json.loads(prepared_summary_path.read_text(encoding="utf-8"))
    train_entries = int(prepared["images"]["train"]["total"])
    print(
        f"[SORDI-only] 학습 시작: {train_entries:,}장, "
        f"classes={list(CLASSES.values())}",
        flush=True,
    )
    if args.resume:
        last_weight = run_dir / "weights" / "last.pt"
        if not last_weight.is_file():
            raise FileNotFoundError(f"재개 checkpoint 누락: {last_weight}")
        model = YOLO(str(last_weight))
        model.train(resume=True)
    else:
        model = YOLO(str(initial_weight))
        model.train(
            data=str(data_yaml),
            epochs=args.epochs,
            imgsz=args.image_size,
            batch=args.batch,
            workers=args.workers,
            device=args.device,
            project=str(run_root),
            name=run_dir.name,
            exist_ok=False,
            pretrained=True,
            optimizer="AdamW",
            lr0=args.learning_rate,
            lrf=0.1,
            weight_decay=0.0005,
            cos_lr=True,
            patience=args.patience,
            seed=args.seed,
            deterministic=True,
            amp=True,
            cache=False,
            plots=True,
            val=True,
            close_mosaic=5,
            hsv_h=0.015,
            hsv_s=0.5,
            hsv_v=0.3,
            degrees=0.0,
            translate=0.1,
            scale=0.3,
            shear=0.0,
            perspective=0.0,
            flipud=0.0,
            fliplr=0.5,
            mosaic=0.5,
            mixup=0.0,
            verbose=True,
        )

    best_weight = run_dir / "weights" / "best.pt"
    if not best_weight.is_file():
        raise FileNotFoundError(f"best checkpoint 누락: {best_weight}")
    best_model = YOLO(str(best_weight))
    best_names = {int(key): str(value) for key, value in best_model.names.items()}
    if best_names != CLASSES:
        raise ValueError(f"학습 결과 taxonomy 불일치: {best_names}")

    evaluations: dict[str, dict[str, float]] = {}
    class_rows: list[dict[str, Any]] = []
    for domain, eval_yaml in (
        ("sordi_test_all", data_yaml),
        ("sordi_test_dr1", prepared_root / "data_dr-1.yaml"),
        ("sordi_test_dr2", prepared_root / "data_dr-2.yaml"),
    ):
        print(f"[SORDI-only] {domain} 평가", flush=True)
        metrics, rows = evaluate(best_model, eval_yaml, domain, run_dir, args)
        evaluations[domain] = metrics
        class_rows.extend(rows)

    epochs_completed, best_epoch, training_best = read_training_best(
        run_dir / "results.csv"
    )
    summary = {
        "experiment": args.run_name,
        "initial_weight": str(initial_weight),
        "best_weight": str(best_weight.resolve()),
        "classes": CLASSES,
        "dataset": prepared,
        "epochs_requested": args.epochs,
        "epochs_completed": epochs_completed,
        "best_epoch": best_epoch,
        "image_size": args.image_size,
        "batch": args.batch,
        "training_best": training_best,
        "evaluations": evaluations,
        "class_metrics": class_rows,
        "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    write_csv(run_dir / "class_metrics.csv", class_rows)

    report = [
        "# SORDI-only 4-class YOLO11s 성능",
        "",
        f"> 완료: {summary['completed_at']}  ",
        "> 합성 SORDI Industrial Scene 01 외 학습 이미지 미사용",
        "",
        "## 조건",
        "",
        f"- 클래스: {', '.join(CLASSES.values())}",
        f"- split 이미지: train {prepared['images']['train']['total']:,} / "
        f"val {prepared['images']['val']['total']:,} / test {prepared['images']['test']['total']:,}",
        f"- split group: 연속 번호 {prepared['group_size']}장 단위, seed {prepared['seed']}",
        f"- YOLO11s, {args.image_size}px, batch {args.batch}, AdamW, lr0 {args.learning_rate}",
        f"- 완료/best epoch: {epochs_completed}/{best_epoch}",
        "- trolley와 tugger_cart는 annotation 0개라 제외",
        "",
        "## 전체 성능",
        "",
        "| 평가 | Precision | Recall | mAP@50 | mAP@50-95 | 추론 ms/img |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for domain, metrics in evaluations.items():
        report.append(
            f"| {domain} | {metrics['precision']:.4f} | {metrics['recall']:.4f} | "
            f"{metrics['map50']:.4f} | {metrics['map50_95']:.4f} | "
            f"{metrics['inference_ms']:.2f} |"
        )
    report.extend(
        [
            "",
            "## 클래스별 test_all",
            "",
            "| 클래스 | Precision | Recall | mAP@50 | mAP@50-95 |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in class_rows:
        if row["evaluation_domain"] == "sordi_test_all":
            report.append(
                f"| {row['class_name']} | {row['precision']:.4f} | "
                f"{row['recall']:.4f} | {row['map50']:.4f} | "
                f"{row['map50_95']:.4f} |"
            )
    report.extend(
        [
            "",
            "## 해석 제한",
            "",
            "- 이 점수는 합성 SORDI test에 대한 in-domain 성능이다.",
            "- 실사 창고 성능은 실사 test set에서 별도로 평가해야 한다.",
            "- 다른 32개 SORDI 클래스는 비대상으로 처리했다.",
        ]
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"best: {best_weight}")
    print(f"report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
