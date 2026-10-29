"""팔레트를 제외한 최종 5-class YOLO11s 모델을 학습하고 교차 평가한다.

초기 가중치는 검수 완료 AI-Hub 1,050장으로 학습한 6-class Seed v2를 사용한다.
데이터의 ``nc``가 6에서 5로 바뀌므로 Ultralytics가 출력부를 5-class로 다시
구성한다. 이 프로젝트의 Ultralytics는 class 이름이 같은 5개 출력 행을 이름으로
재매핑하고 pallet 출력 행만 버린다. 따라서 기존 class ID 3의 pallet 예측이 새
class ID 3인 palletjack으로 잘못 복사되지 않으며, 나머지 class 지식은 유지된다.

Validation은 best checkpoint 선택에만 사용하고 Test는 학습 종료 후 한 번 평가한다.
AI-Hub, Addverb, LOCO는 라벨 범위와 촬영 환경이 다르므로 점수를 합치지 않는다.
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


CLASSES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="팔레트 제외 5-class 학습 및 평가")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--data",
        type=Path,
        default=Path("data/processed/final_five_no_pallet/seed_v1/data.yaml"),
    )
    parser.add_argument(
        "--initial-weight",
        type=Path,
        default=Path("runs/final_six_seed/yolo11s_final_six_seed_v2/weights/best.pt"),
    )
    parser.add_argument(
        "--legacy-aihub-data",
        type=Path,
        default=None,
        help="이전 모델과 같은 AI-Hub Test를 추가 평가할 선택적 data.yaml",
    )
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--device", default="0")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--patience", type=int, default=10)
    parser.add_argument("--learning-rate", type=float, default=0.0005)
    parser.add_argument(
        "--warmup-epochs",
        type=float,
        default=3.0,
        help="미세조정 초반 learning-rate 증가 구간. 짧은 추가학습은 1 이하 권장",
    )
    parser.add_argument(
        "--warmup-bias-learning-rate",
        type=float,
        default=0.1,
        help="warmup 동안 detection head bias에 적용할 시작 learning rate",
    )
    parser.add_argument(
        "--save-period",
        type=int,
        default=-1,
        help="중간 checkpoint 저장 간격. 다중 도메인 Validation 선택 시 1 사용",
    )
    parser.add_argument("--run-name", default="yolo11s_final_five_no_pallet_v1")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("reports/final_five_no_pallet_training.md"),
    )
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    """상대경로를 프로젝트 루트 기준 절대경로로 고정한다."""

    return path.resolve() if path.is_absolute() else (root / path).resolve()


def overall(result: Any) -> dict[str, float]:
    """Ultralytics 결과에서 bbox 전체 지표를 일반 숫자로 추출한다."""

    values = result.results_dict
    return {
        "precision": round(float(values.get("metrics/precision(B)", 0.0)), 6),
        "recall": round(float(values.get("metrics/recall(B)", 0.0)), 6),
        "map50": round(float(values.get("metrics/mAP50(B)", 0.0)), 6),
        "map50_95": round(float(values.get("metrics/mAP50-95(B)", 0.0)), 6),
    }


def evaluate(
    model: YOLO,
    data_yaml: Path,
    split: str,
    domain: str,
    run_dir: Path,
    args: argparse.Namespace,
) -> tuple[dict[str, float], list[dict[str, Any]]]:
    """한 데이터셋의 한 split을 독립 평가해 전체·클래스 지표를 반환한다."""

    result = model.val(
        data=str(data_yaml),
        split=split,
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
    """학습 CSV에서 완료 epoch와 mAP@50-95 기준 best epoch를 찾는다."""

    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = [
            {key.strip(): value for key, value in row.items()}
            for row in csv.DictReader(stream)
        ]
    best = max(rows, key=lambda row: float(row["metrics/mAP50-95(B)"]))
    # 현재 Ultralytics results.csv의 epoch 열은 1부터 시작한다. 여기에 1을
    # 다시 더하면 실제 best checkpoint보다 한 epoch 뒤로 보고되는 문제가
    # 생기므로 CSV에 기록된 값을 그대로 사용한다.
    return len(rows), int(float(best["epoch"])), {
        "precision": round(float(best["metrics/precision(B)"]), 6),
        "recall": round(float(best["metrics/recall(B)"]), 6),
        "map50": round(float(best["metrics/mAP50(B)"]), 6),
        "map50_95": round(float(best["metrics/mAP50-95(B)"]), 6),
    }


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """클래스별 지표를 Excel 호환 CSV로 저장한다."""

    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def baseline_non_pallet(root: Path, domain: str, present: set[str]) -> float:
    """기존 6-class Seed v2에서 같은 평가셋·같은 비팔레트 class 평균을 구한다."""

    summary_path = root / "runs/final_six_seed/yolo11s_final_six_seed_v2/summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    values = [
        float(row["map50"])
        for row in summary["class_metrics"]
        if row["model"] == "seed_v2"
        and row["evaluation_domain"] == domain
        and row["class_name"] in present
        and row["class_name"] != "pallet"
    ]
    return round(sum(values) / len(values), 6) if values else 0.0


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    data_yaml = resolve(root, args.data)
    legacy_aihub_data = (
        resolve(root, args.legacy_aihub_data) if args.legacy_aihub_data else None
    )
    initial_weight = resolve(root, args.initial_weight)
    report_path = resolve(root, args.report)
    run_root = root / "runs" / "final_five_no_pallet"
    run_dir = run_root / args.run_name
    summary_path = run_dir / "summary.json"
    if not data_yaml.is_file() or not initial_weight.is_file():
        raise FileNotFoundError(f"data 또는 초기 weight 누락: {data_yaml}, {initial_weight}")
    config = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    names = {int(key): str(value) for key, value in config["names"].items()}
    if names != CLASSES:
        raise ValueError(f"5-class taxonomy가 예상과 다릅니다: {names}")

    if summary_path.is_file() and not args.resume:
        print(f"완료 결과를 재사용합니다: {summary_path}")
        return 0
    if run_dir.exists() and not args.resume:
        raise FileExistsError(f"미완료 run을 덮어쓰지 않습니다: {run_dir}")

    train_entries = len(
        [line for line in Path(config["train"]).read_text(encoding="utf-8").splitlines() if line.strip()]
    )
    if args.resume:
        last_weight = run_dir / "weights" / "last.pt"
        if not last_weight.is_file():
            raise FileNotFoundError(f"재개 checkpoint 누락: {last_weight}")
        model = YOLO(str(last_weight))
        model.train(resume=True)
    else:
        print(f"[5-class] 학습 시작: {train_entries:,}개 항목, pallet 제외", flush=True)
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
            # 출력부 크기는 다시 구성되지만 같은 이름의 class 행은 이름 기준으로
            # 재매핑된다. backbone도 물류 도메인에 적응되어 있어 일반 사전학습보다
            # 빠르게 수렴하므로 과도하지 않은 중간 학습률을 사용한다.
            lr0=args.learning_rate,
            lrf=0.1,
            # 이미 수렴한 모델을 짧게 미세조정할 때 기본 3 epoch warmup은 전체
            # 학습의 큰 비중을 차지한다. 실험별로 짧게 줄일 수 있도록 CLI로 노출한다.
            warmup_epochs=args.warmup_epochs,
            warmup_bias_lr=args.warmup_bias_learning_rate,
            weight_decay=0.0005,
            cls_pw=0.3,
            cos_lr=True,
            patience=args.patience,
            seed=args.seed,
            deterministic=True,
            amp=True,
            cache=False,
            save_period=args.save_period,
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
        raise ValueError(f"학습 결과 taxonomy가 예상과 다릅니다: {best_names}")

    evaluations: dict[str, dict[str, float]] = {}
    class_rows: list[dict[str, Any]] = []
    eval_specs = (
        (data_yaml, "val", "aihub_expanded_val"),
        (data_yaml, "test", "aihub_expanded_test"),
        (root / "data/processed/final_five_no_pallet/addverb/data.yaml", "test", "addverb_test"),
        (root / "data/processed/final_five_no_pallet/loco_safe/data.yaml", "test", "loco_test"),
    )
    if legacy_aihub_data is not None:
        if not legacy_aihub_data.is_file():
            raise FileNotFoundError(f"이전 AI-Hub 평가 YAML 누락: {legacy_aihub_data}")
        eval_specs = (
            (legacy_aihub_data, "test", "aihub_legacy_test130"),
            *eval_specs,
        )
    for eval_yaml, split, domain in eval_specs:
        print(f"[5-class] {domain} 평가", flush=True)
        metrics, rows = evaluate(best_model, eval_yaml, split, domain, run_dir, args)
        evaluations[domain] = metrics
        class_rows.extend(rows)

    epochs_completed, best_epoch, training_best = read_training_best(run_dir / "results.csv")
    comparisons: dict[str, dict[str, float]] = {}
    for domain in ("aihub_expanded_test", "addverb_test", "loco_test"):
        rows = [row for row in class_rows if row["evaluation_domain"] == domain]
        present = {str(row["class_name"]) for row in rows}
        old_map50 = baseline_non_pallet(root, domain, present)
        new_map50 = round(sum(float(row["map50"]) for row in rows) / len(rows), 6)
        comparisons[domain] = {
            "seed_v2_non_pallet_map50": old_map50,
            "five_class_map50": new_map50,
            "difference": round(new_map50 - old_map50, 6),
        }

    summary = {
        "experiment": args.run_name,
        "initial_weight": str(initial_weight),
        "best_weight": str(best_weight.resolve()),
        "classes": CLASSES,
        "train_entries": train_entries,
        "epochs_requested": args.epochs,
        "epochs_completed": epochs_completed,
        "best_epoch": best_epoch,
        "training_best": training_best,
        "evaluations": evaluations,
        "same_class_map50_comparisons": comparisons,
        "class_metrics": class_rows,
        "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_csv(run_dir / "class_metrics.csv", class_rows)

    report = [
        "# 팔레트 제외 5-class 모델 학습 결과",
        "",
        f"> 완료: {summary['completed_at']}  ",
        "> 검수 완료 데이터만 사용, 미검수 데이터 제외",
        "",
        "## 학습 조건",
        "",
        f"- 클래스: {', '.join(CLASSES.values())}",
        f"- 학습 항목: {train_entries:,}개",
        f"- YOLO11s, 640 px, batch {args.batch}, AdamW, lr0 {args.learning_rate}",
        f"- 완료/best epoch: {epochs_completed}/{best_epoch}",
        "- 팔레트 bbox만 삭제하고 팔레트-only 이미지는 배경으로 유지",
        "",
        "## 평가 결과",
        "",
        "| 평가 | Precision | Recall | mAP@50 | mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for domain, metrics in evaluations.items():
        report.append(
            f"| {domain} | {metrics['precision']:.4f} | {metrics['recall']:.4f} | "
            f"{metrics['map50']:.4f} | {metrics['map50_95']:.4f} |"
        )
    report.extend(
        [
            "",
            "## 기존 Seed v2와 동일 비팔레트 클래스 mAP@50 비교",
            "",
            "| 평가 | 기존 6-class의 비팔레트 평균 | 신규 5-class | 변화 |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    for domain, values in comparisons.items():
        report.append(
            f"| {domain} | {values['seed_v2_non_pallet_map50']:.4f} | "
            f"{values['five_class_map50']:.4f} | {values['difference']:+.4f} |"
        )
    report.extend(
        [
            "",
            "## 해석 제한",
            "",
            "- AI-Hub Test에는 AMR 양성이 없어 AMR은 Addverb 결과로 판단",
            "- LOCO는 forklift·palletjack만 공정하게 평가 가능",
            "- 전체 mAP 평균은 클래스 수가 달라 기존 6-class 전체 mAP와 직접 비교하지 않음",
        ]
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"best: {best_weight}")
    print(f"report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
