"""검수 확정 AI-Hub 1,050장으로 YOLO11s Seed v2를 미세조정한다.

처음부터 다시 학습하지 않고 최종 6-class Seed v1의 best checkpoint에서 이어서
학습한다. 신규 600장 중 Train 400장만 gradient 계산에 사용하며 Validation 100장과
Test 100장은 기존 30/30장에 합쳐 각각 130장으로 유지한다. Test는 best checkpoint
선택이나 early stopping에 사용하지 않는다.

학습 후 Seed v1과 Seed v2를 동일한 확장 AI-Hub 130장 Test에서 평가한다. 또한
Addverb와 LOCO를 별도로 평가해 AI-Hub 적응 과정에서 기존 물류 객체 성능이 크게
무너졌는지 확인한다. 데이터셋별 annotation 범위가 다르므로 점수를 합치지 않는다.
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


CLASSES = {
    0: "AMR",
    1: "cart",
    2: "forklift",
    3: "pallet",
    4: "palletjack",
    5: "person",
}


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="최종 6-class Seed v2 학습 및 평가")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--data",
        type=Path,
        default=Path("data/processed/final_six_class/seed_v2/data.yaml"),
    )
    parser.add_argument(
        "--initial-weight",
        type=Path,
        default=Path(
            "runs/final_six_seed/yolo11s_final_six_seed_v1/weights/best.pt"
        ),
    )
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--device", default="0")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--patience", type=int, default=10)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--report", type=Path, default=Path("reports/final_six_seed_v2_training.md")
    )
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    """상대경로를 프로젝트 루트 기준 절대경로로 고정한다."""

    return path.resolve() if path.is_absolute() else (root / path).resolve()


def overall(result: Any) -> dict[str, float]:
    """Ultralytics 결과에서 bbox 전체 지표만 숫자로 추출한다."""

    values = result.results_dict
    return {
        "precision": round(float(values.get("metrics/precision(B)", 0.0)), 6),
        "recall": round(float(values.get("metrics/recall(B)", 0.0)), 6),
        "map50": round(float(values.get("metrics/mAP50(B)", 0.0)), 6),
        "map50_95": round(float(values.get("metrics/mAP50-95(B)", 0.0)), 6),
    }


def evaluate(
    model: YOLO,
    model_name: str,
    data_yaml: Path,
    split: str,
    domain: str,
    run_dir: Path,
    args: argparse.Namespace,
) -> tuple[dict[str, float], list[dict[str, Any]]]:
    """한 checkpoint를 한 데이터셋 split에서 독립적으로 평가한다."""

    result = model.val(
        data=str(data_yaml),
        split=split,
        imgsz=args.image_size,
        batch=args.batch,
        workers=args.workers,
        device=args.device,
        project=str(run_dir),
        name=f"{model_name}_{domain}",
        exist_ok=True,
        plots=True,
        verbose=True,
    )
    rows: list[dict[str, Any]] = []
    for result_index, class_id_value in enumerate(result.box.ap_class_index):
        class_id = int(class_id_value)
        precision, recall, map50, map50_95 = result.box.class_result(result_index)
        rows.append(
            {
                "model": model_name,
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
    """학습 CSV에서 완료 epoch 수와 mAP@50-95 기준 best epoch를 찾는다."""

    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = [
            {key.strip(): value for key, value in row.items()}
            for row in csv.DictReader(stream)
        ]
    if not rows:
        raise ValueError(f"학습 결과가 비었습니다: {path}")
    best = max(rows, key=lambda row: float(row["metrics/mAP50-95(B)"]))
    return len(rows), int(float(best["epoch"])), {
        "precision": round(float(best["metrics/precision(B)"]), 6),
        "recall": round(float(best["metrics/recall(B)"]), 6),
        "map50": round(float(best["metrics/mAP50(B)"]), 6),
        "map50_95": round(float(best["metrics/mAP50-95(B)"]), 6),
    }


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """동일 Test의 모델·클래스별 지표를 Excel 호환 CSV로 저장한다."""

    if not rows:
        raise ValueError("class metric이 비었습니다.")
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
    run_root = root / "runs" / "final_six_seed"
    run_dir = run_root / "yolo11s_final_six_seed_v2"
    summary_path = run_dir / "summary.json"
    if not data_yaml.is_file() or not initial_weight.is_file():
        raise FileNotFoundError(f"data 또는 Seed v1 weight 누락: {data_yaml}, {initial_weight}")
    config = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    names = {int(key): str(value) for key, value in config["names"].items()}
    if names != CLASSES:
        raise ValueError(f"Seed v2 taxonomy가 다릅니다: {names}")
    initial_model = YOLO(str(initial_weight))
    initial_names = {int(key): str(value) for key, value in initial_model.names.items()}
    if initial_names != CLASSES:
        raise ValueError(f"Seed v1 taxonomy가 다릅니다: {initial_names}")

    if summary_path.is_file() and not args.resume:
        print(f"완료된 Seed v2 결과를 재사용합니다: {summary_path}")
        return 0
    if run_dir.exists() and not args.resume:
        raise FileExistsError(f"미완료 run을 덮어쓰지 않습니다: {run_dir}")

    if args.resume:
        last_weight = run_dir / "weights" / "last.pt"
        if not last_weight.is_file():
            raise FileNotFoundError(f"재개 checkpoint가 없습니다: {last_weight}")
        model = YOLO(str(last_weight))
        print("[Seed v2] 중단 지점부터 재개", flush=True)
        model.train(resume=True)
    else:
        train_entries = len(
            [
                line
                for line in Path(config["train"]).read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
        )
        print(
            f"[Seed v2] Seed v1에서 미세조정 시작: 학습 항목 {train_entries:,}개",
            flush=True,
        )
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
            # 이미 물류 도메인에 적응된 Seed v1을 망가뜨리지 않도록 v1의 절반
            # learning rate로 미세조정한다.
            lr0=0.0001,
            lrf=0.1,
            weight_decay=0.0005,
            cls_pw=0.3,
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
        raise FileNotFoundError(f"Seed v2 best checkpoint 누락: {best_weight}")
    best_model = YOLO(str(best_weight))
    best_names = {int(key): str(value) for key, value in best_model.names.items()}
    if best_names != CLASSES:
        raise ValueError(f"Seed v2 결과 taxonomy가 다릅니다: {best_names}")

    expanded_aihub = root / "data/processed/final_six_class/aihub_reviewed_v2/data.yaml"
    legacy_aihub = root / "data/processed/final_six_class/aihub_reviewed/data.yaml"
    addverb = root / "data/processed/final_six_class/addverb/data.yaml"
    loco = root / "data/processed/final_six_class/loco_safe/data.yaml"
    evaluations: dict[str, dict[str, dict[str, float]]] = {"seed_v1": {}, "seed_v2": {}}
    class_rows: list[dict[str, Any]] = []

    # 두 모델을 동일한 130장 확장 Validation/Test에서 먼저 비교한다. 모델을
    # 바꾸면서 평가셋도 바뀌는 오류를 막기 위한 핵심 비교다.
    for model_name, evaluated_model in (
        ("seed_v1", initial_model),
        ("seed_v2", best_model),
    ):
        for split, domain in (("val", "aihub_expanded_val"), ("test", "aihub_expanded_test")):
            print(f"[{model_name}] {domain} 평가", flush=True)
            metrics, rows = evaluate(
                evaluated_model,
                model_name,
                expanded_aihub,
                split,
                domain,
                run_dir,
                args,
            )
            evaluations[model_name][domain] = metrics
            class_rows.extend(rows)

    # Seed v2는 과거 30장 지표와 연속 비교하고 Addverb·LOCO 망각도 확인한다.
    for data, split, domain in (
        (legacy_aihub, "test", "aihub_legacy_test30"),
        (addverb, "test", "addverb_test"),
        (loco, "test", "loco_test"),
    ):
        print(f"[seed_v2] {domain} 평가", flush=True)
        metrics, rows = evaluate(
            best_model, "seed_v2", data, split, domain, run_dir, args
        )
        evaluations["seed_v2"][domain] = metrics
        class_rows.extend(rows)

    epochs_completed, best_epoch, training_best = read_training_best(
        run_dir / "results.csv"
    )
    train_entries = len(
        [
            line
            for line in Path(config["train"]).read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    )
    summary = {
        "experiment": "FINAL_SIX_SEED_V2",
        "purpose": "검수 1,050장 기반 다음 자동 라벨 후보 개선",
        "initial_weight": str(initial_weight),
        "best_weight": str(best_weight.resolve()),
        "train_entries": train_entries,
        "epochs_requested": args.epochs,
        "epochs_completed": epochs_completed,
        "best_epoch": best_epoch,
        "training_best": training_best,
        "evaluations": evaluations,
        "class_metrics": class_rows,
        "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_csv(run_dir / "class_metrics.csv", class_rows)

    baseline = evaluations["seed_v1"]["aihub_expanded_test"]
    current = evaluations["seed_v2"]["aihub_expanded_test"]
    report_lines = [
        "# 최종 6-class Seed v2 학습 결과",
        "",
        f"> 완료: {summary['completed_at']}  ",
        "> Seed v1 checkpoint에서 검수 확정 AI-Hub 1,050장으로 미세조정",
        "",
        "## 학습 조건",
        "",
        f"- 학습 항목: {train_entries:,}개",
        f"- YOLO11s, 640 px, batch {args.batch}, AdamW, lr0 0.0001",
        f"- 완료/best epoch: {epochs_completed}/{best_epoch}",
        "- Validation 130장으로 best 선택, Test 130장은 최종 평가에만 사용",
        "",
        "## 동일 확장 AI-Hub Test 130장 비교",
        "",
        "| 모델 | Precision | Recall | mAP@50 | mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: |",
        f"| Seed v1 | {baseline['precision']:.4f} | {baseline['recall']:.4f} | {baseline['map50']:.4f} | {baseline['map50_95']:.4f} |",
        f"| Seed v2 | {current['precision']:.4f} | {current['recall']:.4f} | {current['map50']:.4f} | {current['map50_95']:.4f} |",
        f"| 변화 | {current['precision'] - baseline['precision']:+.4f} | {current['recall'] - baseline['recall']:+.4f} | {current['map50'] - baseline['map50']:+.4f} | {current['map50_95'] - baseline['map50_95']:+.4f} |",
        "",
        "## Seed v2 독립 평가",
        "",
        "| 평가 | Precision | Recall | mAP@50 | mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for domain, metrics in evaluations["seed_v2"].items():
        report_lines.append(
            f"| {domain} | {metrics['precision']:.4f} | {metrics['recall']:.4f} | "
            f"{metrics['map50']:.4f} | {metrics['map50_95']:.4f} |"
        )
    report_lines.extend(
        [
            "",
            "## 해석 제한",
            "",
            "- 신규 600장은 active-learning 선별 표본이므로 무작위 현장 Test가 아님",
            "- AI-Hub 확장 Test에 AMR 양성이 없어 AMR 성능은 Addverb 결과로만 해석",
            "- LOCO는 AMR·cart·person을 라벨링하지 않아 해당 클래스 통합 평가에 사용하지 않음",
        ]
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    print(f"[Seed v2] best: {best_weight}")
    print(f"[Seed v2] report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
