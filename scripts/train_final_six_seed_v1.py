"""최종 6-class AI-Hub 자동 라벨링용 YOLO11s Seed v1을 학습한다.

기존 AI-Hub Seed v5는 Addverb의 7-class 순서를 사용한다. 이번 학습에서는 로컬
Ultralytics의 class-name remap 기능으로 이름이 같은 여섯 클래스의 detection head만
정확히 옮기고 ``ladder`` 행은 버린다. ID 위치만 바뀐 pallet·palletjack·person을
숫자로 복사하면 잘못된 클래스를 학습하게 되므로 반드시 이름 기반 remap을 사용한다.

학습 중 best checkpoint는 다음 자동 라벨링 대상인 AI-Hub 고정 validation 30장으로
선택한다. 학습 후 Addverb, AI-Hub, LOCO를 서로 섞지 않고 별도 평가해 도메인별
성능과 annotation 범위 차이를 숨기지 않는다. LOCO에는 AMR·cart·person 정답이
없으므로 LOCO 점수는 forklift·pallet·palletjack 보조 평가로만 해석한다.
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


FINAL_CLASSES = {
    0: "AMR",
    1: "cart",
    2: "forklift",
    3: "pallet",
    4: "palletjack",
    5: "person",
}
EXPECTED_SOURCE_CLASSES = {
    0: "AMR",
    1: "cart",
    2: "forklift",
    3: "ladder",
    4: "pallet",
    5: "palletjack",
    6: "person",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="최종 6-class Seed v1 학습 및 분리 평가")
    parser.add_argument(
        "--data",
        type=Path,
        default=Path("data/processed/final_six_class/seed_v1/data.yaml"),
    )
    parser.add_argument(
        "--initial-weight",
        type=Path,
        default=Path("runs/e6_aihub_seed/yolo11s_aihub_seed_v5/weights/best.pt"),
    )
    parser.add_argument("--epochs", type=int, default=25)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--device", default="0")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--patience", type=int, default=8)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--report", type=Path, default=Path("reports/final_six_seed_v1_training.md")
    )
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def overall_metrics(result: Any) -> dict[str, float]:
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
    """한 데이터셋의 한 split을 독립 디렉터리에 평가한다."""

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
    for result_index, class_id_value in enumerate(result.box.ap_class_index):
        class_id = int(class_id_value)
        precision, recall, map50, map50_95 = result.box.class_result(result_index)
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
    return overall_metrics(result), rows


def read_best_epoch(results_csv: Path) -> tuple[int, dict[str, float]]:
    """학습 로그에서 mAP@50-95가 가장 높은 epoch와 지표를 반환한다."""

    with results_csv.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = [{key.strip(): value for key, value in row.items()} for row in csv.DictReader(stream)]
    if not rows:
        raise ValueError(f"학습 결과가 비었습니다: {results_csv}")
    best = max(rows, key=lambda row: float(row["metrics/mAP50-95(B)"]))
    # 현재 Ultralytics results.csv의 epoch 값은 이미 1부터 시작한다. 다시 1을
    # 더하면 실제 best checkpoint보다 한 epoch 뒤로 잘못 보고되므로 그대로 쓴다.
    return int(float(best["epoch"])), {
        "precision": round(float(best["metrics/precision(B)"]), 6),
        "recall": round(float(best["metrics/recall(B)"]), 6),
        "map50": round(float(best["metrics/mAP50(B)"]), 6),
        "map50_95": round(float(best["metrics/mAP50-95(B)"]), 6),
    }


def write_class_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=[
                "evaluation_domain",
                "class_id",
                "class_name",
                "precision",
                "recall",
                "map50",
                "map50_95",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    args = parse_args()
    root = Path(__file__).resolve().parents[1]
    data_yaml = resolve(root, args.data)
    initial_weight = resolve(root, args.initial_weight)
    run_root = root / "runs" / "final_six_seed"
    run_dir = run_root / "yolo11s_final_six_seed_v1"
    summary_path = run_dir / "summary.json"
    if not data_yaml.is_file() or not initial_weight.is_file():
        raise FileNotFoundError(f"data 또는 초기 weight 누락: {data_yaml}, {initial_weight}")

    config = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    target_names = {int(key): str(value) for key, value in config["names"].items()}
    if target_names != FINAL_CLASSES:
        raise ValueError(f"최종 taxonomy가 예상과 다릅니다: {target_names}")
    source_model = YOLO(str(initial_weight))
    source_names = {int(key): str(value) for key, value in source_model.names.items()}
    if source_names != EXPECTED_SOURCE_CLASSES:
        raise ValueError(f"초기 Seed v5 taxonomy가 예상과 다릅니다: {source_names}")

    if summary_path.is_file() and not args.resume:
        print(f"완료된 결과를 재사용합니다: {summary_path}", flush=True)
        return 0
    if run_dir.exists() and not args.resume:
        raise FileExistsError(f"미완료 run을 덮어쓰지 않습니다: {run_dir}")

    if args.resume:
        last_weight = run_dir / "weights" / "last.pt"
        if not last_weight.is_file():
            raise FileNotFoundError(f"재개 weight가 없습니다: {last_weight}")
        model = YOLO(str(last_weight))
        print("[Final Seed v1] 중단 지점 재개", flush=True)
        model.train(resume=True)
    else:
        print(
            "[Final Seed v1] 이름 기반 head remap 후 학습 시작: "
            "AI-Hub 1,170 + Addverb 138 + LOCO 500",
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
            cls_remap=True,
            optimizer="AdamW",
            lr0=0.0002,
            lrf=0.1,
            weight_decay=0.0005,
            # pallet 노출이 약 79%라서 역빈도 가중치를 약하게 적용한다. 0.3은
            # 완전 역비례(1.0)보다 훨씬 완만해 희소 클래스 과보정을 피한다.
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
        raise FileNotFoundError(f"학습 후 best.pt가 없습니다: {best_weight}")
    best_model = YOLO(str(best_weight))
    trained_names = {int(key): str(value) for key, value in best_model.names.items()}
    if trained_names != FINAL_CLASSES:
        raise ValueError(f"학습 결과 taxonomy가 6-class와 다릅니다: {trained_names}")

    evaluation_specs = [
        (root / "data/processed/final_six_class/aihub_reviewed/data.yaml", "val", "aihub_valid"),
        (root / "data/processed/final_six_class/aihub_reviewed/data.yaml", "test", "aihub_test"),
        (root / "data/processed/final_six_class/addverb/data.yaml", "val", "addverb_valid"),
        (root / "data/processed/final_six_class/addverb/data.yaml", "test", "addverb_test"),
        (root / "data/processed/final_six_class/loco_safe/data.yaml", "val", "loco_valid"),
        (root / "data/processed/final_six_class/loco_safe/data.yaml", "test", "loco_test"),
    ]
    evaluations: dict[str, dict[str, float]] = {}
    class_rows: list[dict[str, Any]] = []
    for evaluation_yaml, split, domain in evaluation_specs:
        print(f"[Final Seed v1] {domain} 독립 평가", flush=True)
        overall, per_class = evaluate(
            best_model, evaluation_yaml.resolve(), split, domain, run_dir, args
        )
        evaluations[domain] = overall
        class_rows.extend(per_class)

    results_csv = run_dir / "results.csv"
    best_epoch, training_best = read_best_epoch(results_csv)
    with results_csv.open("r", encoding="utf-8-sig", newline="") as stream:
        epochs_completed = sum(1 for _ in csv.DictReader(stream))
    train_entries = len(Path(config["train"]).read_text(encoding="utf-8").splitlines())
    summary = {
        "experiment": "FINAL_SIX_SEED_V1",
        "purpose": "AI-Hub 미검수 이미지 자동 라벨 후보 생성",
        "initial_weight": str(initial_weight),
        "best_weight": str(best_weight.resolve()),
        "class_names": FINAL_CLASSES,
        "train_entries": train_entries,
        "epochs_requested": args.epochs,
        "epochs_completed": epochs_completed,
        "best_epoch": best_epoch,
        "training_best_aihub_validation": training_best,
        "class_weight_power": 0.3,
        "evaluations": evaluations,
        "class_metrics": class_rows,
        "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_class_csv(run_dir / "class_metrics.csv", class_rows)

    report_lines = [
        "# 최종 6-class Seed v1 학습 결과",
        "",
        f"> 완료: {summary['completed_at']}  ",
        "> 목적: AI-Hub 전체 자동 라벨 후보 생성, 최종 배포 모델 아님",
        "",
        "## 학습 조건",
        "",
        f"- 초기 가중치: AI-Hub Seed v5, 이름 기반으로 7-class → 6-class head 변환",
        f"- 학습 항목: {train_entries:,}개",
        f"- YOLO11s, 640 px, batch {args.batch}, AdamW, lr0 0.0002",
        f"- 완료/best epoch: {epochs_completed}/{best_epoch}",
        "- pallet 편향 완화를 위한 완만한 역빈도 class weight power 0.3",
        "",
        "## 데이터셋별 독립 평가",
        "",
        "| 평가 | Precision | Recall | mAP@50 | mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for domain, values in evaluations.items():
        report_lines.append(
            f"| {domain} | {values['precision']:.4f} | {values['recall']:.4f} | "
            f"{values['map50']:.4f} | {values['map50_95']:.4f} |"
        )
    report_lines.extend(
        [
            "",
            "## 해석 제한",
            "",
            "- AI-Hub validation/test는 각각 30장이라 최종 성능을 확정할 수 없음",
            "- LOCO에는 AMR·cart·person 정답이 없으므로 세 클래스 성능 평가에 사용하지 않음",
            "- 다음 단계에서 새 AI-Hub 이미지 후보를 사람이 검수해 실제 자동 라벨 precision/recall을 확인해야 함",
        ]
    )
    report_path = resolve(root, args.report)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    print(f"[Final Seed v1] best: {best_weight}")
    print(f"[Final Seed v1] report: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
