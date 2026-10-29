"""검수한 AI-Hub seed로 Addverb YOLO11s를 짧게 domain adaptation한다.

이 모델의 목적은 최종 배포가 아니라 다음 AI-Hub 라벨링 후보의 품질을 높이는
것이다. Addverb E2B best weight에서 낮은 학습률로 시작하고, AI-Hub seed를 반복
노출하면서 Addverb replay로 7개 클래스 head가 급격히 무너지는 것을 막는다.

학습 전 Addverb E2B 모델과 학습 후 seed 모델을 동일한 AI-Hub validation/test에
평가한다. AI-Hub 검수본에 존재하지 않는 클래스는 평가 수치에도 나타나지 않으므로
작은 seed 평가는 최종 7-class 성능이 아니라 도메인 적응 신호로 해석해야 한다.
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from ultralytics import YOLO


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="AI-Hub 검수 seed domain adaptation")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--data", type=Path, default=Path("data/processed/aihub_seed_v1/data.yaml")
    )
    parser.add_argument(
        "--weight", type=Path,
        default=Path("runs/e2b_addverb/yolo11s_e2b_addverb/weights/best.pt"),
    )
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--device", default="0")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--patience", type=int, default=6)
    parser.add_argument("--run-name", default="yolo11s_aihub_seed_v1")
    parser.add_argument(
        "--report", type=Path, default=Path("reports/e6_aihub_seed_report.md")
    )
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def metric(results: Any, key: str) -> float:
    value = results.results_dict.get(key)
    return float(value) if value is not None else 0.0


def evaluate(
    model: YOLO,
    data_yaml: Path,
    output_root: Path,
    name: str,
    args: argparse.Namespace,
    split: str = "val",
) -> dict[str, Any]:
    """지정한 seed split을 고정 조건으로 평가한다."""

    results = model.val(
        data=str(data_yaml),
        split=split,
        imgsz=args.image_size,
        batch=args.batch,
        workers=args.workers,
        device=args.device,
        project=str(output_root),
        name=name,
        exist_ok=True,
        plots=True,
        verbose=True,
    )
    per_class: dict[str, dict[str, float]] = {}
    present_ids = [int(value) for value in results.box.ap_class_index]
    for result_index, class_id in enumerate(present_ids):
        precision, recall, ap50, map50_95 = results.box.class_result(result_index)
        per_class[str(model.names[class_id])] = {
            "precision": float(precision),
            "recall": float(recall),
            "map50": float(ap50),
            "map50_95": float(map50_95),
        }
    return {
        "precision": metric(results, "metrics/precision(B)"),
        "recall": metric(results, "metrics/recall(B)"),
        "map50": metric(results, "metrics/mAP50(B)"),
        "map50_95": metric(results, "metrics/mAP50-95(B)"),
        "per_class": per_class,
    }


def read_best_epoch(path: Path) -> tuple[int, float]:
    """Ultralytics results.csv에서 mAP50-95가 가장 높은 1-based epoch를 찾는다."""

    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    key = next(name for name in rows[0] if name.strip() == "metrics/mAP50-95(B)")
    best_index = max(range(len(rows)), key=lambda index: float(rows[index][key]))
    return best_index + 1, float(rows[best_index][key])


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    data_yaml = resolve(root, args.data)
    initial_weight = resolve(root, args.weight)
    run_root = root / "runs" / "e6_aihub_seed"
    run_name = args.run_name
    run_dir = run_root / run_name
    if not data_yaml.is_file() or not initial_weight.is_file():
        raise FileNotFoundError(f"data 또는 weight 누락: {data_yaml}, {initial_weight}")

    config = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    expected_names = {int(key): str(value) for key, value in config["names"].items()}
    initial_model = YOLO(str(initial_weight))
    actual_names = {int(key): str(value) for key, value in initial_model.names.items()}
    if actual_names != expected_names:
        raise ValueError(f"가중치와 seed taxonomy가 다릅니다: {actual_names} != {expected_names}")

    if run_dir.exists() and not args.resume:
        raise FileExistsError(
            f"기존 run을 덮어쓰지 않습니다: {run_dir}\n중단 재개는 --resume을 사용하세요."
        )

    baseline = evaluate(
        initial_model, data_yaml, run_root, f"{run_name}_e2b_baseline_val", args
    )
    baseline_test = (
        evaluate(
            initial_model, data_yaml, run_root,
            f"{run_name}_e2b_baseline_test", args, split="test"
        )
        if config.get("test") else None
    )
    if args.resume:
        last_weight = run_dir / "weights" / "last.pt"
        if not last_weight.is_file():
            raise FileNotFoundError(f"resume weight 누락: {last_weight}")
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
            name=run_name,
            exist_ok=False,
            pretrained=True,
            optimizer="AdamW",
            lr0=0.0002,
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
        raise FileNotFoundError(f"best weight가 없습니다: {best_weight}")
    trained_model = YOLO(str(best_weight))
    adapted = evaluate(trained_model, data_yaml, run_dir, "seed_validation", args)
    adapted_test = (
        evaluate(
            trained_model, data_yaml, run_dir, "seed_test", args, split="test"
        )
        if config.get("test") else None
    )
    best_epoch, best_val_map = read_best_epoch(run_dir / "results.csv")
    epochs_completed = sum(1 for _ in (run_dir / "results.csv").open(encoding="utf-8-sig")) - 1

    summary = {
        "experiment": "E6_AIHUB_SEED_ADAPTATION",
        "initial_weight": str(initial_weight),
        "best_weight": str(best_weight.resolve()),
        "train_entries": len(Path(config["train"]).read_text(encoding="utf-8").splitlines()),
        "validation_images": len(Path(config["val"]).read_text(encoding="utf-8").splitlines()),
        "epochs_requested": args.epochs,
        "epochs_completed": epochs_completed,
        "best_epoch": best_epoch,
        "best_training_val_map50_95": best_val_map,
        "baseline_validation": baseline,
        "adapted_validation": adapted,
        "baseline_test": baseline_test,
        "adapted_test": adapted_test,
        "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    (run_dir / "seed_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    validation_images = len(Path(config["val"]).read_text(encoding="utf-8").splitlines())
    test_images = (
        len(Path(config["test"]).read_text(encoding="utf-8").splitlines())
        if config.get("test") else 0
    )
    lines = [
        f"# E6 AI-Hub {run_name} domain adaptation 결과",
        "",
        f"> 완료: {summary['completed_at']}  ",
        "> 목적: 최종 모델이 아닌 다음 반자동 라벨 후보 개선",
        "",
        "## 데이터와 학습",
        "",
        f"- AI-Hub validation/test: {validation_images}/{test_images}장",
        f"- 통합 train manifest: {summary['train_entries']}개 항목",
        f"- YOLO11s, 낮은 학습률 0.0002, 완료/best epoch: {epochs_completed}/{best_epoch}",
        "- 검수본에 없는 클래스는 평가할 수 있으나 0점으로 임의 해석하지 않음",
        "",
        "## 동일 AI-Hub validation 비교",
        "",
        "| 모델 | Precision | Recall | mAP@50 | mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: |",
        f"| 기존 Addverb E2B | {baseline['precision']:.4f} | {baseline['recall']:.4f} | {baseline['map50']:.4f} | {baseline['map50_95']:.4f} |",
        f"| AI-Hub seed 적응 | {adapted['precision']:.4f} | {adapted['recall']:.4f} | {adapted['map50']:.4f} | {adapted['map50_95']:.4f} |",
    ]
    if baseline_test is not None and adapted_test is not None:
        lines.extend([
            "",
            "## 고정 test 비교",
            "",
            "| 모델 | Precision | Recall | mAP@50 | mAP@50-95 |",
            "| --- | ---: | ---: | ---: | ---: |",
            f"| 기존 Addverb E2B | {baseline_test['precision']:.4f} | {baseline_test['recall']:.4f} | {baseline_test['map50']:.4f} | {baseline_test['map50_95']:.4f} |",
            f"| AI-Hub seed 적응 | {adapted_test['precision']:.4f} | {adapted_test['recall']:.4f} | {adapted_test['map50']:.4f} | {adapted_test['map50_95']:.4f} |",
        ])
    lines.extend([
        "",
        "## 해석 제한",
        "",
        "- 작은 seed validation은 모델 선택용 내부 확인이며 최종 성능 지표가 아님",
        "- 실제 자동 라벨 개선 여부는 학습 시퀀스에서 새로 뽑은 다음 batch를 사람이 검수해 판단",
        "- 기존 검수 후보 precision/recall 0.529/0.685보다 개선되는지가 핵심",
    ])
    report = resolve(root, args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"baseline/adapted mAP50: {baseline['map50']:.4f}/{adapted['map50']:.4f}")
    print(f"best weight: {best_weight}")
    print(f"report: {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
