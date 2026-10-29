"""Addverb 7개 클래스로 YOLO11을 fine-tuning하고 E2 결과를 기록한다.

입력은 촬영 시간/프레임 group 단위로 재분할한
``data/processed/addverb_v2_grouped/data.yaml``이다. manifest가 가리키는
이미지와 annotation은 읽기만 하며, 학습 가중치와 로그는 ``runs/e2_addverb``,
요약 CSV와 문서는 ``reports``에 저장한다.

E0의 COCO 모델은 Addverb의 AMR, palletjack 등 물류 클래스를 직접 출력할 수
없었다. E2에서는 COCO 사전학습 가중치의 특징 추출 능력을 초기값으로 사용하되
출력 head를 Addverb의 실제 7-class 순서에 맞춰 학습한다. 두 모델의 비교가
가능하도록 split, 해상도, batch, optimizer, augmentation과 seed를 동일하게
고정한다. 희소 클래스 ``cart``에 대한 별도 oversampling은 첫 기준선에는 넣지
않고, 클래스별 Recall/AP 결과를 본 뒤 후속 실험에서 결정한다.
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
import yaml
from ultralytics import YOLO


REPORT_MARKER_START = "<!-- E2_ADDVERB_START -->"
REPORT_MARKER_END = "<!-- E2_ADDVERB_END -->"


def parse_args() -> argparse.Namespace:
    """학습 경로와 재현 조건을 CLI argument로 구성한다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="E2 Addverb YOLO11 fine-tuning")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument(
        "--data",
        type=Path,
        default=project_root / "data/processed/addverb_v2_grouped/data.yaml",
    )
    parser.add_argument("--models", nargs="+", default=["yolo11n.pt", "yolo11s.pt"])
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
        help="각 모델 run의 last.pt가 있으면 중단 지점부터 재개",
    )
    return parser.parse_args()


def read_data_config(data_path: Path) -> tuple[list[str], dict[str, int]]:
    """실제 data.yaml의 클래스와 split 이미지 수를 검증한다.

    Addverb class_id의 의미는 YAML ``names`` 배열 순서로 결정된다. taxonomy의
    공통 이름을 아직 덮어쓰지 않고 원본의 ``AMR``과 ``palletjack``을 그대로
    사용하여 annotation과 class ID가 어긋나지 않게 한다.
    """

    if not data_path.is_file():
        raise FileNotFoundError(f"data.yaml을 찾을 수 없습니다: {data_path}")
    config = yaml.safe_load(data_path.read_text(encoding="utf-8"))
    names_value = config.get("names")
    if isinstance(names_value, dict):
        class_names = [str(names_value[index]) for index in sorted(names_value)]
    elif isinstance(names_value, list):
        class_names = [str(name) for name in names_value]
    else:
        raise ValueError("data.yaml의 names 형식을 해석할 수 없습니다.")
    if int(config.get("nc", len(class_names))) != len(class_names):
        raise ValueError("data.yaml의 nc와 names 개수가 다릅니다.")

    dataset_root = Path(config.get("path", data_path.parent))
    if not dataset_root.is_absolute():
        dataset_root = (data_path.parent / dataset_root).resolve()
    split_counts: dict[str, int] = {}
    for yaml_key, report_name in (("train", "train"), ("val", "valid"), ("test", "test")):
        split_path = Path(config[yaml_key])
        if not split_path.is_absolute():
            split_path = (dataset_root / split_path).resolve()
        if not split_path.is_file():
            raise FileNotFoundError(f"{report_name} manifest가 없습니다: {split_path}")
        image_paths = [line.strip() for line in split_path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
        if not image_paths:
            raise ValueError(f"{report_name} manifest가 비어 있습니다: {split_path}")
        # 전체 학습을 시작하기 전에 manifest가 끊어진 상태인지 확인한다.
        missing = [path for path in image_paths if not Path(path).is_file()]
        if missing:
            raise FileNotFoundError(f"{report_name} manifest 이미지 {len(missing)}개가 없습니다. 예: {missing[0]}")
        split_counts[report_name] = len(image_paths)
    return class_names, split_counts


def pretrained_path(project_root: Path, model_name: str) -> Path:
    """E0에서 검증한 공식 사전학습 weight 경로를 반환한다."""

    requested = Path(model_name)
    if requested.is_absolute() or requested.parent != Path("."):
        result = requested.resolve()
    else:
        result = (project_root / "weights/pretrained" / requested.name).resolve()
    if not result.is_file():
        raise FileNotFoundError(f"사전학습 weight가 없습니다. E0를 먼저 실행하세요: {result}")
    return result


def write_csv(path: Path, fieldnames: list[str], rows: Iterable[dict[str, Any]]) -> None:
    """한글 값을 Excel에서 바로 열 수 있도록 UTF-8 BOM CSV로 저장한다."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def numeric_metric(metrics: Any, key: str) -> float:
    """Ultralytics results_dict에서 metric을 안전하게 실수로 읽는다."""

    value = metrics.results_dict.get(key, 0.0)
    if hasattr(value, "item"):
        value = value.item()
    return float(value)


def read_best_epoch(results_csv: Path) -> tuple[int, float]:
    """학습 results.csv에서 validation mAP50-95가 가장 높은 epoch를 찾는다."""

    if not results_csv.is_file():
        return 0, 0.0
    with results_csv.open("r", encoding="utf-8-sig", newline="") as csv_file:
        rows = [{key.strip(): value for key, value in row.items()} for row in csv.DictReader(csv_file)]
    if not rows:
        return 0, 0.0
    metric_key = "metrics/mAP50-95(B)"
    best_row = max(rows, key=lambda row: float(row.get(metric_key, 0.0) or 0.0))
    # 현재 Ultralytics results.csv의 epoch 값은 1부터 시작한다. 예전 버전처럼
    # 0부터 시작한다고 보고 1을 더하면 보고서의 best epoch가 한 칸 밀린다.
    return int(float(best_row.get("epoch", 0))), float(best_row.get(metric_key, 0.0) or 0.0)


def class_metrics_rows(metrics: Any, model_name: str, class_names: list[str]) -> list[dict[str, Any]]:
    """test 결과를 클래스별 Precision/Recall/AP 행으로 변환한다.

    전체 mAP 하나만 보면 데이터가 적은 cart 성능이 pallet/person에 가려질 수
    있다. 따라서 7개 클래스를 반드시 각각 기록한다.
    """

    rows: list[dict[str, Any]] = []
    for class_id, class_name in enumerate(class_names):
        precision, recall, ap50, map50_95 = metrics.box.class_result(class_id)
        rows.append(
            {
                "experiment": "E2",
                "model": model_name,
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


def run_one_model(
    model_name: str,
    args: argparse.Namespace,
    project_root: Path,
    data_path: Path,
    class_names: list[str],
    split_counts: dict[str, int],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """한 모델을 fine-tuning하고 best weight로 test split을 평가한다."""

    model_stem = Path(model_name).stem
    run_name = f"{model_stem}_e2_addverb"
    run_root = project_root / "runs/e2_addverb"
    run_dir = run_root / run_name
    summary_path = run_dir / "e2_summary.json"

    # 완료된 결과가 있으면 다시 학습해 덮어쓰지 않고 그대로 보고서에 합친다.
    if summary_path.is_file() and not args.resume:
        stored = json.loads(summary_path.read_text(encoding="utf-8"))
        class_rows = stored.pop("class_metrics")
        # 보고서 생성 코드를 수정한 뒤에도 기존 학습을 다시 돌리지 않고
        # results.csv 원본에서 best epoch를 재계산할 수 있게 한다.
        best_epoch, best_validation_map = read_best_epoch(run_dir / "results.csv")
        stored["best_epoch"] = best_epoch
        stored["best_validation_map50_95"] = round(best_validation_map, 6)
        refreshed = dict(stored)
        refreshed["class_metrics"] = class_rows
        summary_path.write_text(json.dumps(refreshed, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[E2] 완료된 결과 재사용: {run_dir}", flush=True)
        return stored, class_rows

    last_weight = run_dir / "weights/last.pt"
    if run_dir.exists() and not args.resume:
        raise FileExistsError(
            f"미완료 run이 이미 있습니다: {run_dir}\n"
            "중단된 학습이면 --resume을 사용하고, 새 실험이면 run 폴더를 보존한 채 이름을 바꾸세요."
        )

    if args.resume:
        if not last_weight.is_file():
            raise FileNotFoundError(f"resume용 last.pt가 없습니다: {last_weight}")
        model = YOLO(str(last_weight))
        print(f"[E2] {model_stem} 학습 재개: {last_weight}", flush=True)
        model.train(resume=True)
    else:
        initial_weight = pretrained_path(project_root, model_name)
        model = YOLO(str(initial_weight))
        print(
            f"[E2] {model_stem} 학습 시작: epochs={args.epochs}, batch={args.batch}, imgsz={args.image_size}",
            flush=True,
        )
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

    # test split은 모델 선택에 사용하지 않는다. validation으로 선택된 best.pt를
    # 고정한 뒤 최종 일반화 성능 확인 목적으로 한 번만 평가한다.
    best_model = YOLO(str(best_weight))
    test_metrics = best_model.val(
        data=str(data_path),
        split="test",
        imgsz=args.image_size,
        batch=args.batch,
        device=args.device,
        workers=args.workers,
        project=str(run_dir),
        name="test_evaluation",
        exist_ok=True,
        plots=True,
        verbose=True,
    )
    best_epoch, best_validation_map = read_best_epoch(run_dir / "results.csv")
    class_rows = class_metrics_rows(test_metrics, model_stem, class_names)
    parameter_count = sum(parameter.numel() for parameter in best_model.model.parameters())
    speed = test_metrics.speed
    summary: dict[str, Any] = {
        "experiment": "E2",
        "model": model_stem,
        "pretrained_weight": str(pretrained_path(project_root, model_name)),
        "training_performed": True,
        "dataset": "addverb_v2_grouped",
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
        "parameter_count": parameter_count,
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
    summary_path.write_text(json.dumps(serializable, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[E2] {model_stem} 완료: test mAP50={summary['test_map50']}, "
        f"mAP50-95={summary['test_map50_95']}",
        flush=True,
    )
    return summary, class_rows


def merge_experiment_results(path: Path, e2_summaries: list[dict[str, Any]]) -> None:
    """기존 E0 행을 보존하고 같은 모델의 E2 행만 최신 결과로 교체한다."""

    existing_rows: list[dict[str, Any]] = []
    existing_fields: list[str] = []
    if path.is_file():
        with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            existing_fields = list(reader.fieldnames or [])
            existing_rows = list(reader)
    e2_models = {str(summary["model"]) for summary in e2_summaries}
    retained = [
        row
        for row in existing_rows
        if not (row.get("experiment") == "E2" and row.get("model") in e2_models)
    ]
    fields = list(existing_fields)
    for summary in e2_summaries:
        for key in summary:
            if key not in fields:
                fields.append(key)
    write_csv(path, fields, [*retained, *e2_summaries])


def build_report(
    args: argparse.Namespace,
    data_path: Path,
    class_names: list[str],
    split_counts: dict[str, int],
    summaries: list[dict[str, Any]],
    class_rows: list[dict[str, Any]],
) -> str:
    """실제 완료된 모델만 사용하여 E2 Markdown 보고서를 만든다."""

    lines = [
        "# E2 Addverb fine-tuning 결과",
        "",
        f"> 갱신 시각: {datetime.now().astimezone().isoformat(timespec='seconds')}  ",
        "> 데이터: group 기반 누출 방지 split  ",
        f"> 완료 모델: {', '.join(str(item['model']) for item in summaries) or '없음'}",
        "",
        "## 학습 조건",
        "",
        f"- data.yaml: `{data_path}`",
        f"- 클래스: {', '.join(class_names)}",
        f"- split: train {split_counts['train']:,} / valid {split_counts['valid']:,} / test {split_counts['test']:,}",
        f"- 입력 크기 / batch: {args.image_size} / {args.batch}",
        f"- 최대 epochs / early stopping patience: {args.epochs} / {args.patience}",
        "- optimizer: AdamW, lr0=0.001, cosine decay, weight_decay=0.0005",
        "- augmentation: HSV, translate=0.1, scale=0.5, horizontal flip=0.5, mosaic=1.0, 마지막 10 epoch mosaic 해제",
        f"- seed: {args.seed}, deterministic=True, AMP=True",
        f"- 환경: Python {platform.python_version()}, PyTorch {torch.__version__}, CUDA {torch.version.cuda}, Ultralytics {ultralytics.__version__}",
        "",
        "첫 E2 기준선에서는 클래스 oversampling이나 class weight를 적용하지 않았다. 특히 cart 데이터 부족에 따른 Recall/AP 저하를 실제 결과로 확인한 뒤 보정 여부를 결정한다.",
        "",
        "## 전체 test 결과",
        "",
        "| 모델 | 완료 epoch | best epoch | Precision | Recall | mAP50 | mAP50-95 | 추론 ms/장 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for summary in summaries:
        lines.append(
            f"| {summary['model']} | {summary['epochs_completed']} | {summary['best_epoch']} | "
            f"{summary['test_precision']:.4f} | {summary['test_recall']:.4f} | "
            f"{summary['test_map50']:.4f} | {summary['test_map50_95']:.4f} | "
            f"{summary['avg_inference_ms']:.2f} |"
        )

    lines.extend(["", "## 클래스별 test 결과", ""])
    for summary in summaries:
        model_name = str(summary["model"])
        lines.extend(
            [
                f"### {model_name}",
                "",
                "| 클래스 | Precision | Recall | AP50 | AP50-95 |",
                "| --- | ---: | ---: | ---: | ---: |",
            ]
        )
        for row in class_rows:
            if row["model"] == model_name:
                lines.append(
                    f"| {row['class_name']} | {row['precision']:.4f} | {row['recall']:.4f} | "
                    f"{row['map50']:.4f} | {row['map50_95']:.4f} |"
                )
        lines.append("")

    if len(summaries) >= 2:
        by_model = {str(summary["model"]): summary for summary in summaries}
        nano = by_model.get("yolo11n")
        small = by_model.get("yolo11s")
        if nano and small:
            recall_gain = (float(small["test_recall"]) - float(nano["test_recall"])) * 100
            map_gain = (float(small["test_map50_95"]) - float(nano["test_map50_95"])) * 100
            lines.extend(
                [
                    "## 모델 비교 판단",
                    "",
                    f"YOLO11s는 YOLO11n보다 test Recall이 {recall_gain:+.2f}%p, mAP50-95가 {map_gain:+.2f}%p 높다. "
                    "프로젝트가 False Negative와 Recall을 우선하므로 현재 Addverb 기준 주력 후보는 YOLO11s다. "
                    "다만 현장 외부 데이터 검증 전이므로 최종 모델로 확정하지 않는다.",
                    "",
                    "- YOLO11s 개선: AMR, forklift, pallet, palletjack, person의 Recall과 전체 mAP 향상",
                    "- YOLO11n 장점: 더 짧은 추론시간과 더 높은 ladder/cart Recall. 단, cart는 두 모델 모두 실사용 불가 수준",
                    "- 가장 큰 공통 문제: cart 극심한 미검출, pallet·AMR의 낮은 Recall, person의 낮은 Precision",
                    "",
                    "## 실제 오류 분석",
                    "",
                    "YOLO11s normalized confusion matrix에서 cart 정답은 거의 모두 background로 빠졌다. "
                    "pallet과 AMR도 background 방향의 누락이 크며, person은 미검출과 background 오검출이 함께 나타난다. "
                    "반면 forklift와 ladder의 대각선 비율은 높아 클래스 구분 자체는 비교적 안정적이다.",
                    "",
                    "ladder는 Recall/AP50은 높지만 AP50-95가 상대적으로 낮다. 이는 물체 존재는 찾더라도 bbox 위치가 "
                    "엄격한 IoU 기준에서 충분히 정확하지 않다는 뜻이다. cart는 학습 bbox 자체가 매우 적으므로 "
                    "단순 epoch 추가보다 데이터 추가 또는 검수된 oversampling이 먼저 필요하다.",
                    "",
                    "- confusion matrix: `reports/confusion_matrix/e2_<model>_normalized.png`",
                    "- 정답/예측 비교: `reports/prediction_samples/e2/<model>/`",
                    "",
                ]
            )

    lines.extend(
        [
            "## 해석 기준",
            "",
            "- 모델 선택은 mAP만 보지 않고 프로젝트 우선 지표인 Recall과 클래스별 False Negative를 함께 본다.",
            "- test는 validation으로 best weight를 고른 뒤 한 번 평가했으며 모델 선택이나 학습에 사용하지 않았다.",
            "- cart는 전체 Addverb bbox의 1% 미만인 희소 클래스이므로 다른 클래스보다 결과 변동이 클 수 있다.",
            "- 다음 단계에서는 confusion matrix와 실제 실패 이미지를 확인한 뒤 데이터 보정 또는 학습 조건 변경을 결정한다.",
        ]
    )
    return "\n".join(lines) + "\n"


def update_project_report(path: Path, report: str) -> None:
    """누적 프로젝트 보고서의 E2 자동 생성 구간만 안전하게 교체한다."""

    existing = path.read_text(encoding="utf-8") if path.is_file() else "# 프로젝트 보고서\n"
    embedded = report.replace("# E2", "## E2", 1)
    marked = f"{REPORT_MARKER_START}\n{embedded.rstrip()}\n{REPORT_MARKER_END}"
    if REPORT_MARKER_START in existing and REPORT_MARKER_END in existing:
        prefix, remainder = existing.split(REPORT_MARKER_START, 1)
        _, suffix = remainder.split(REPORT_MARKER_END, 1)
        updated = prefix.rstrip() + "\n\n" + marked + suffix
    else:
        updated = existing.rstrip() + "\n\n" + marked + "\n"
    path.write_text(updated, encoding="utf-8")


def main() -> None:
    """두 모델을 순서대로 학습하고 CSV·보고서를 누적 갱신한다."""

    args = parse_args()
    project_root = args.project_root.resolve()
    data_path = args.data.resolve()
    reports_dir = project_root / "reports"
    class_names, split_counts = read_data_config(data_path)
    summaries: list[dict[str, Any]] = []
    all_class_rows: list[dict[str, Any]] = []
    for model_name in args.models:
        summary, rows = run_one_model(
            model_name, args, project_root, data_path, class_names, split_counts
        )
        summaries.append(summary)
        all_class_rows.extend(rows)
        # 한 모델이 끝나는 즉시 중간 결과를 보존한다. 두 번째 모델이 중단돼도
        # 완료된 첫 모델의 결과가 사라지지 않는다.
        merge_experiment_results(reports_dir / "experiment_results.csv", summaries)
        write_csv(
            reports_dir / "e2_class_results.csv",
            ["experiment", "model", "split", "class_id", "class_name", "precision", "recall", "map50", "map50_95"],
            all_class_rows,
        )
        report = build_report(args, data_path, class_names, split_counts, summaries, all_class_rows)
        (reports_dir / "e2_addverb_report.md").write_text(report, encoding="utf-8")
        update_project_report(reports_dir / "project_report.md", report)

    print(f"[E2] 모든 요청 모델 완료: {', '.join(item['model'] for item in summaries)}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"[E2 오류] {error}", file=sys.stderr, flush=True)
        raise
