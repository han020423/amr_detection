"""LOCO 활용 방식 3가지의 YOLO11s E3 실험을 같은 조건으로 학습·비교한다.

비교 대상

* ``e3_loco_only``: LOCO만 학습하고 LOCO group-held-out test로 자체 성능 평가
* ``e3_selected_1000``: Addverb E2B + 사람 후보 제외 LOCO 선별 1,000장
* ``e3_full_safe``: Addverb E2B + 사람 후보 제외 LOCO 전체 3,531장

세 모델은 모두 같은 COCO 사전학습 YOLO11s에서 새로 시작한다. 이전 E2B best
weight를 이어 학습하면 기존 Addverb 학습량이 추가로 들어가 LOCO 데이터 사용량만의
차이를 비교할 수 없기 때문이다. optimizer, augmentation, seed도 E2B와 동일하게
고정한다.

통합 두 모델은 기존 Addverb validation/test를 그대로 사용한다. LOCO 단독 모델은
LOCO validation으로 best epoch를 선택하되, 학습하지 않은 Addverb의 같은 test에도
별도 평가해 공통 클래스의 도메인 이동 성능을 확인한다. 보고 대표 지표는 mAP@50과
클래스별 Recall이며 mAP@50-95는 원본 결과 JSON/CSV에만 함께 보존한다.
"""

from __future__ import annotations

import argparse
import csv
import json
import platform
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import torch
import ultralytics
from ultralytics import YOLO

from train_e2_addverb import (
    numeric_metric,
    pretrained_path,
    read_best_epoch,
    read_data_config,
    write_csv,
)


EXPERIMENTS = ("e3_loco_only", "e3_selected_1000", "e3_full_safe")
REPORT_MARKER_START = "<!-- E3_TRAINING_RESULTS_START -->"
REPORT_MARKER_END = "<!-- E3_TRAINING_RESULTS_END -->"


def parse_args() -> argparse.Namespace:
    """세 실험의 공통 학습 조건과 선택 실행 인자를 구성한다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="E3 LOCO 활용 방식 3종 학습·비교")
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="이미 완료된 e3_summary.json만 읽어 보고서와 통계 CSV를 다시 생성합니다.",
    )
    parser.add_argument(
        "--cross-eval-only",
        action="store_true",
        help="학습 없이 통합 모델을 LOCO test에서 추가 평가하고 보고서를 갱신합니다.",
    )
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument("--experiments", nargs="+", choices=EXPERIMENTS, default=list(EXPERIMENTS))
    parser.add_argument("--model", default="yolo11s.pt")
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--device", default="0")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--patience", type=int, default=10)
    parser.add_argument(
        "--resume",
        action="store_true",
        help="선택 실험의 last.pt가 있으면 중단 지점부터 재개",
    )
    return parser.parse_args()


def data_path(project_root: Path, experiment: str) -> Path:
    """실험 이름을 준비 스크립트가 만든 실제 data.yaml에 연결한다."""

    return project_root / f"data/processed/e3_experiments/configs/{experiment}.yaml"


def class_metric_rows(
    metrics: Any,
    experiment: str,
    evaluation_domain: str,
    class_names: list[str],
) -> list[dict[str, Any]]:
    """Ultralytics 결과를 실제 class ID가 보존된 클래스별 행으로 변환한다.

    LOCO에는 9개 공통 ontology 중 2, 4, 5, 7, 8번 클래스만 존재한다.
    ``class_result``의 인자는 class ID가 아니라 결과 배열의 위치이므로
    ``ap_class_index``를 사용하지 않고 0부터 순회하면 이름이 어긋난다.
    """

    ap_class_ids = [int(value) for value in metrics.box.ap_class_index]
    rows: list[dict[str, Any]] = []
    for result_index, class_id in enumerate(ap_class_ids):
        precision, recall, ap50, map50_95 = metrics.box.class_result(result_index)
        rows.append(
            {
                "experiment": experiment,
                "model": "yolo11s",
                "evaluation_domain": evaluation_domain,
                "class_id": class_id,
                "class_name": class_names[class_id],
                "precision": round(float(precision), 6),
                "recall": round(float(recall), 6),
                "map50": round(float(ap50), 6),
                "map50_95": round(float(map50_95), 6),
            }
        )
    return rows


def evaluate(
    model: YOLO,
    config_path: Path,
    args: argparse.Namespace,
    run_dir: Path,
    name: str,
    experiment: str,
    domain: str,
    class_names: list[str],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """고정 test split을 평가하고 전체·클래스별 지표를 반환한다."""

    metrics = model.val(
        data=str(config_path),
        split="test",
        imgsz=args.image_size,
        batch=args.batch,
        workers=args.workers,
        device=args.device,
        project=str(run_dir),
        name=name,
        exist_ok=True,
        plots=True,
        verbose=True,
    )
    overall = {
        "evaluation_domain": domain,
        "precision": round(numeric_metric(metrics, "metrics/precision(B)"), 6),
        "recall": round(numeric_metric(metrics, "metrics/recall(B)"), 6),
        "map50": round(numeric_metric(metrics, "metrics/mAP50(B)"), 6),
        "map50_95": round(numeric_metric(metrics, "metrics/mAP50-95(B)"), 6),
        "speed": {key: round(float(value), 4) for key, value in metrics.speed.items()},
    }
    return overall, class_metric_rows(metrics, experiment, domain, class_names)


def train_one(
    experiment: str,
    args: argparse.Namespace,
    project_root: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """한 E3 모델을 학습하고 해당 test 및 Addverb 공통 test를 평가한다."""

    config_path = data_path(project_root, experiment).resolve()
    class_names, split_counts = read_data_config(config_path)
    if len(class_names) != 9:
        raise ValueError(f"E3 공통 ontology가 9개 클래스가 아닙니다: {class_names}")
    run_root = project_root / "runs/e3_experiments"
    run_dir = run_root / experiment
    summary_path = run_dir / "e3_summary.json"
    last_weight = run_dir / "weights/last.pt"

    if summary_path.is_file() and not args.resume:
        stored = json.loads(summary_path.read_text(encoding="utf-8"))
        rows = stored.pop("class_metrics")
        print(f"[E3] 완료 결과 재사용: {experiment}", flush=True)
        return stored, rows
    if run_dir.exists() and not args.resume:
        raise FileExistsError(
            f"미완료 E3 run이 이미 있습니다: {run_dir}\n"
            "중단된 학습이면 --resume을 사용하세요. 기존 결과는 덮어쓰지 않습니다."
        )

    if args.resume:
        if not last_weight.is_file():
            raise FileNotFoundError(f"resume용 last.pt가 없습니다: {last_weight}")
        model = YOLO(str(last_weight))
        print(f"[E3] {experiment} 학습 재개", flush=True)
        model.train(resume=True)
    else:
        initial_weight = pretrained_path(project_root, args.model)
        model = YOLO(str(initial_weight))
        print(
            f"[E3] {experiment} 학습 시작: train={split_counts['train']:,}, "
            f"epochs={args.epochs}, imgsz={args.image_size}",
            flush=True,
        )
        model.train(
            data=str(config_path),
            epochs=args.epochs,
            imgsz=args.image_size,
            batch=args.batch,
            workers=args.workers,
            device=args.device,
            project=str(run_root),
            name=experiment,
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
        raise FileNotFoundError(f"학습 후 best.pt가 없습니다: {best_weight}")
    best_model = YOLO(str(best_weight))

    if experiment == "e3_loco_only":
        primary_domain = "loco_group_test"
        primary_config = config_path
    else:
        primary_domain = "addverb_fixed_test"
        primary_config = config_path
    primary, rows = evaluate(
        best_model,
        primary_config,
        args,
        run_dir,
        "primary_test",
        experiment,
        primary_domain,
        class_names,
    )

    # LOCO 단독은 자체 test만 잘 맞아도 Addverb 현장에 전이된다고 볼 수 없다.
    # 동일 9-class ontology의 선별 통합 YAML을 이용해 Addverb 고정 test도 평가한다.
    addverb_test: dict[str, Any]
    if experiment == "e3_loco_only":
        addverb_config = data_path(project_root, "e3_selected_1000").resolve()
        addverb_test, addverb_rows = evaluate(
            best_model,
            addverb_config,
            args,
            run_dir,
            "addverb_cross_domain_test",
            experiment,
            "addverb_fixed_test",
            class_names,
        )
        rows.extend(addverb_rows)
    else:
        addverb_test = primary

    best_epoch, best_validation_map = read_best_epoch(run_dir / "results.csv")
    summary: dict[str, Any] = {
        "experiment": experiment,
        "model": "yolo11s",
        "pretrained_weight": str(pretrained_path(project_root, args.model)),
        "dataset": config_path.stem,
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
        "parameter_count": sum(parameter.numel() for parameter in best_model.model.parameters()),
        "primary_test": primary,
        "addverb_test": addverb_test,
        "best_weight": str(best_weight.resolve()),
        "run_dir": str(run_dir.resolve()),
        "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    serializable = dict(summary)
    serializable["class_metrics"] = rows
    summary_path.write_text(json.dumps(serializable, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[E3] {experiment} 완료: Addverb mAP@50={addverb_test['map50']:.4f}",
        flush=True,
    )
    return summary, rows


def load_e2b(project_root: Path) -> dict[str, Any]:
    """고정 Addverb test 비교 기준인 E2B 결과를 읽는다."""

    path = project_root / "runs/e2b_addverb/yolo11s_e2b_addverb/e2b_summary.json"
    if not path.is_file():
        raise FileNotFoundError(f"E2B 비교 결과가 없습니다: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def evaluate_merged_models_on_loco(project_root: Path, args: argparse.Namespace) -> None:
    """두 통합 모델을 LOCO의 독립 test split에서 추가 평가한다.

    LOCO 단독 모델의 Addverb 전체 mAP에는 학습한 적 없는 AMR·cart·ladder·person의
    0점이 포함되어 직접 비교에 적합하지 않다. 반대로 통합 모델은 9개 공통 ontology를
    모두 사용하므로 LOCO의 실제 5개 클래스를 그대로 평가할 수 있다. 이 함수는 학습을
    재개하지 않고 저장된 ``best.pt``만 읽으며, 기존 요약 JSON에 LOCO 결과를 추가한다.
    """

    loco_config = data_path(project_root, "e3_loco_only").resolve()
    class_names, _ = read_data_config(loco_config)
    run_root = project_root / "runs/e3_experiments"
    for experiment in ("e3_selected_1000", "e3_full_safe"):
        run_dir = run_root / experiment
        summary_path = run_dir / "e3_summary.json"
        if not summary_path.is_file():
            raise FileNotFoundError(f"완료된 E3 요약이 없습니다: {summary_path}")
        stored = json.loads(summary_path.read_text(encoding="utf-8"))
        model = YOLO(stored["best_weight"])
        loco_test, loco_rows = evaluate(
            model,
            loco_config,
            args,
            run_dir,
            "loco_cross_domain_test",
            experiment,
            "loco_group_test",
            class_names,
        )
        # 같은 교차평가를 다시 실행할 때 중복 행이 쌓이지 않도록 기존 LOCO 행만 교체한다.
        rows = [
            row for row in stored["class_metrics"]
            if row["evaluation_domain"] != "loco_group_test"
        ]
        rows.extend(loco_rows)
        stored["loco_test"] = loco_test
        stored["class_metrics"] = rows
        summary_path.write_text(
            json.dumps(stored, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"[E3 교차평가] {experiment}: LOCO mAP@50={loco_test['map50']:.4f}", flush=True)


def build_report(
    summaries: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    baseline: dict[str, Any],
) -> str:
    """세 E3 결과를 E2B와 mAP@50·클래스별 성능 중심으로 비교한다.

    전체 평균만 보면 특정 클래스의 큰 하락이 가려질 수 있다. 예를 들어 cart가
    좋아진 만큼 AMR이나 pallet이 나빠져도 평균 mAP는 상승할 수 있으므로,
    클래스별 AP50과 Recall을 함께 기록하고 기준 모델 대비 증감도 표시한다.
    """

    summary_by_name = {summary["experiment"]: summary for summary in summaries}
    addverb_rows = {
        (row["experiment"], row["class_name"]): row
        for row in rows if row["evaluation_domain"] == "addverb_fixed_test"
    }
    loco_rows = {
        (row["experiment"], row["class_name"]): row
        for row in rows if row["evaluation_domain"] == "loco_group_test"
    }
    baseline_rows = {row["class_name"]: row for row in baseline["class_metrics"]}
    lines = [
        "# E3 LOCO 활용 방식 비교 결과",
        "",
        f"> 완료 시각: {datetime.now().astimezone().isoformat(timespec='seconds')}  ",
        "> 모델: YOLO11s, 세 실험 모두 같은 COCO 사전학습 weight에서 시작",
        "",
        "## 학습 조건",
        "",
        "- 최대 30 epochs, patience 10, 입력 640, batch 16",
        "- AdamW, seed 42, E2B와 동일 augmentation",
        "- 통합 모델 validation/test는 기존 Addverb 고정 split",
        "- 원본 LOCO·Addverb 데이터 변경 없음",
        "",
        "## 주평가 1: Addverb 고정 test",
        "",
        "| 실험 | 학습 데이터 | 완료 epoch | Precision | Recall | mAP@50 | E2B 대비 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
        f"| E2B | Addverb | {baseline['epochs_completed']} | {baseline['test_precision']:.4f} | {baseline['test_recall']:.4f} | {baseline['test_map50']:.4f} | 기준 |",
    ]
    labels = {
        "e3_loco_only": "LOCO만",
        "e3_selected_1000": "Addverb + LOCO 선별 1,000장",
        "e3_full_safe": "Addverb + LOCO 안전본 전체",
    }
    # LOCO 단독 모델의 Addverb 전체 점수는 미학습 클래스 4개의 0점을 포함하므로
    # 같은 표에서 순위를 매기지 않는다. 통합 모델 둘만 Addverb 기준선과 비교한다.
    for name in ("e3_selected_1000", "e3_full_safe"):
        if name not in summary_by_name:
            continue
        test = summary_by_name[name]["addverb_test"]
        delta = test["map50"] - baseline["test_map50"]
        lines.append(
            f"| {name} | {labels[name]} | {summary_by_name[name]['epochs_completed']} | "
            f"{test['precision']:.4f} | {test['recall']:.4f} | {test['map50']:.4f} | {delta:+.4f} |"
        )

    lines.extend(
        [
            "",
            "## 주평가 2: LOCO group-held-out test",
            "",
            "| 실험 | 학습 데이터 | Precision | Recall | mAP@50 |",
            "| --- | --- | ---: | ---: | ---: |",
        ]
    )
    for name in EXPERIMENTS:
        summary = summary_by_name.get(name)
        if not summary:
            continue
        loco_test = summary["primary_test"] if name == "e3_loco_only" else summary.get("loco_test")
        if not loco_test:
            continue
        lines.append(
            f"| {name} | {labels[name]} | {loco_test['precision']:.4f} | "
            f"{loco_test['recall']:.4f} | {loco_test['map50']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## LOCO 클래스별 mAP@50 비교",
            "",
            "| 클래스 | LOCO 단독 | 선별 1,000장 | 전체 안전본 |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    for class_name in ("forklift", "pallet", "palletjack", "stillage", "small_load_carrier"):
        values = [loco_rows[(name, class_name)]["map50"] for name in EXPERIMENTS]
        lines.append(
            f"| {class_name} | {values[0]:.4f} | {values[1]:.4f} | {values[2]:.4f} |"
        )

    lines.extend(
        [
            "",
            "## Addverb 클래스별 mAP@50 비교",
            "",
            "| 클래스 | E2B | 선별 1,000장 | 증감 | 전체 안전본 | 증감 |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for class_name in ("AMR", "cart", "forklift", "ladder", "pallet", "palletjack", "person"):
        baseline_value = baseline_rows[class_name]["map50"]
        selected = addverb_rows[("e3_selected_1000", class_name)]["map50"]
        full = addverb_rows[("e3_full_safe", class_name)]["map50"]
        lines.append(
            f"| {class_name} | {baseline_value:.4f} | {selected:.4f} | "
            f"{selected - baseline_value:+.4f} | {full:.4f} | {full - baseline_value:+.4f} |"
        )

    lines.extend(
        [
            "",
            "## Addverb 클래스별 Recall 비교",
            "",
            "| 클래스 | E2B | 선별 1,000장 | 전체 안전본 |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    for class_name in ("AMR", "cart", "forklift", "ladder", "pallet", "palletjack", "person"):
        values = []
        for name in ("e3_selected_1000", "e3_full_safe"):
            row = addverb_rows.get((name, class_name))
            values.append(f"{row['recall']:.4f}" if row else "-")
        lines.append(
            f"| {class_name} | {baseline_rows[class_name]['recall']:.4f} | "
            f"{values[0]} | {values[1]} |"
        )

    loco_summary = summary_by_name.get("e3_loco_only")
    if loco_summary:
        shared_names = ("forklift", "pallet", "palletjack")
        shared_rows = [addverb_rows[("e3_loco_only", name)] for name in shared_names]
        shared_map50 = sum(row["map50"] for row in shared_rows) / len(shared_rows)
        lines.extend(
            [
                "",
                "## 보조 교차평가: LOCO 단독 모델 → Addverb",
                "",
                f"- 공통 클래스 3개(forklift·pallet·palletjack) 평균 mAP@50: {shared_map50:.4f}",
                "- Addverb 전체 7-class mAP@50 0.1890은 미학습 클래스 4개의 0점을 포함하므로 직접 비교에서 제외",
                "- LOCO 자체 test와 Addverb 교차 test 차이는 촬영 환경·객체 형태의 도메인 차이 확인용",
            ]
        )

    lines.extend(
        [
            "",
            "## 결과 해석",
            "",
            "- **선별 1,000장 모델 우세:** Addverb test mAP@50 0.6587로 E2B보다 0.0291, 전체 안전본보다 0.0261 높음",
            "- **전체 안전본의 LOCO 우세:** LOCO test mAP@50 0.5913으로 LOCO 단독 0.5507과 선별본 0.4240보다 높음",
            "- **선별 효과:** cart와 ladder AP50은 크게 개선됐으나 AMR·pallet·palletjack AP50은 E2B보다 하락해 최종 배포 모델로 확정하기에는 부족함",
            "- **전체 투입의 한계:** 전체 안전본은 pallet이 train annotation의 약 65%라 cart Recall 0.0000, pallet Recall 0.3515로 악화됨",
            "- **도메인 차이:** LOCO 단독→Addverb는 전체 평균이 아닌 공통 클래스 3개 평균 mAP@50으로만 참고",
            "- **용도별 기준:** Addverb 현장 성능은 e3_selected_1000, LOCO 장면 일반화는 e3_full_safe가 우세하며 하나의 전체 평균으로 순위를 합치지 않음",
            "- **다음 개발 기준:** 실제 현장과 가까운 Addverb 기준 e3_selected_1000을 유지하고, AMR·pallet·palletjack 보강 및 클래스 균형 조정 후 재검증 권장",
        ]
    )
    return "\n".join(lines) + "\n"


def load_completed_experiments(
    project_root: Path,
    experiments: list[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """완료된 실험 요약을 읽어 학습 없이 보고서만 다시 만든다.

    보고서 문구나 표 형식만 고칠 때 수십 분짜리 학습을 반복하지 않도록 하는
    기능이다. 각 JSON은 실제 최종 평가 때 저장된 수치를 그대로 사용한다.
    """

    summaries: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for experiment in experiments:
        summary_path = project_root / "runs/e3_experiments" / experiment / "e3_summary.json"
        if not summary_path.is_file():
            raise FileNotFoundError(f"완료된 E3 요약이 없습니다: {summary_path}")
        loaded = json.loads(summary_path.read_text(encoding="utf-8"))
        experiment_rows = loaded.pop("class_metrics")
        summaries.append(loaded)
        rows.extend(experiment_rows)
    return summaries, rows


def merge_experiment_results(path: Path, summaries: list[dict[str, Any]]) -> None:
    """기존 실험 CSV를 보존하고 같은 E3 행만 최신 Addverb test 값으로 교체한다."""

    existing: list[dict[str, Any]] = []
    fields: list[str] = []
    if path.is_file():
        with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            fields = list(reader.fieldnames or [])
            existing = list(reader)
    names = {summary["experiment"] for summary in summaries}
    existing = [row for row in existing if row.get("experiment") not in names]
    new_rows = []
    for summary in summaries:
        test = summary["addverb_test"]
        row = {
            "experiment": summary["experiment"],
            "model": "yolo11s",
            "dataset": summary["dataset"],
            "train_images": summary["train_images"],
            "valid_images": summary["valid_images"],
            "test_images": 1992,
            "epochs_completed": summary["epochs_completed"],
            "best_epoch": summary["best_epoch"],
            "test_precision": test["precision"],
            "test_recall": test["recall"],
            "test_map50": test["map50"],
            "test_map50_95": test["map50_95"],
            "best_weight": summary["best_weight"],
            "run_dir": summary["run_dir"],
            "completed_at": summary["completed_at"],
        }
        new_rows.append(row)
        for key in row:
            if key not in fields:
                fields.append(key)
    write_csv(path, fields, [*existing, *new_rows])


def update_project_report(path: Path, report: str) -> None:
    """누적 보고서의 E3 학습 결과 구간만 추가하거나 교체한다."""

    existing = path.read_text(encoding="utf-8") if path.is_file() else "# 프로젝트 보고서\n"
    embedded = report.replace("# E3", "## E3", 1).rstrip()
    marked = f"{REPORT_MARKER_START}\n{embedded}\n{REPORT_MARKER_END}"
    if REPORT_MARKER_START in existing and REPORT_MARKER_END in existing:
        prefix, remainder = existing.split(REPORT_MARKER_START, 1)
        _, suffix = remainder.split(REPORT_MARKER_END, 1)
        updated = prefix.rstrip() + "\n\n" + marked + suffix
    else:
        updated = existing.rstrip() + "\n\n" + marked + "\n"
    path.write_text(updated, encoding="utf-8")


def main() -> None:
    """선택한 E3 실험을 순서대로 학습한 뒤 비교 보고서를 갱신한다."""

    args = parse_args()
    project_root = args.project_root.resolve()
    baseline = load_e2b(project_root)
    if args.cross_eval_only:
        evaluate_merged_models_on_loco(project_root, args)
        summaries, rows = load_completed_experiments(project_root, list(EXPERIMENTS))
    elif args.report_only:
        # 보고서 수정은 저장된 평가 결과만 다시 읽는다. 원본 데이터나 가중치는
        # 열기만 하며 학습을 재개하거나 변경하지 않는다.
        summaries, rows = load_completed_experiments(project_root, args.experiments)
    else:
        summaries = []
        rows = []
        for experiment in args.experiments:
            summary, experiment_rows = train_one(experiment, args, project_root)
            summaries.append(summary)
            rows.extend(experiment_rows)

    reports_dir = project_root / "reports"
    write_csv(
        reports_dir / "e3_class_results.csv",
        [
            "experiment", "model", "evaluation_domain", "class_id", "class_name",
            "precision", "recall", "map50", "map50_95",
        ],
        rows,
    )
    merge_experiment_results(reports_dir / "experiment_results.csv", summaries)
    report = build_report(summaries, rows, baseline)
    (reports_dir / "e3_experiment_report.md").write_text(report, encoding="utf-8")
    update_project_report(reports_dir / "project_report.md", report)
    print(f"[E3] 선택 실험 완료: {', '.join(args.experiments)}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"[E3 학습 오류] {error}", file=sys.stderr, flush=True)
        raise
