"""AI-Hub 원본 4개 클래스만으로 YOLO11s를 학습하고 고정 Test를 평가한다.

이 실험은 현재 프로젝트의 통합 taxonomy를 적용하는 실험이 아니다. AI-Hub가
제공한 ``door``, ``fixed_object``, ``moving_object``, ``person`` 네 클래스를 그대로
학습해 데이터 자체의 라벨 일관성과 분할 간 일반화 성능을 확인한다. 공식 Training의
마지막 6개 시퀀스를 Validation으로, 공식 Validation 6개 시퀀스를 Test로 사용한다.
따라서 연속 프레임을 무작위로 섞었을 때보다 어렵지만 실제 성능에 가까운 평가다.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from ultralytics import YOLO


EXPERIMENT = "e5_aihub_only"
CLASS_NAMES = ["door", "fixed_object", "moving_object", "person"]


def parse_args() -> argparse.Namespace:
    """학습 재현에 필요한 옵션을 정의한다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="AI-Hub-only YOLO11s 학습")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument(
        "--data", type=Path, default=project_root / "data/processed/aihub_v1/data.yaml"
    )
    parser.add_argument(
        "--model", type=Path, default=project_root / "weights/pretrained/yolo11s.pt"
    )
    parser.add_argument("--epochs", type=int, default=30)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--device", default="0")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--patience", type=int, default=10)
    parser.add_argument("--name", default="yolo11s_aihub_only")
    parser.add_argument("--report-prefix", default="e5_aihub")
    parser.add_argument("--audit-report", type=Path)
    parser.add_argument("--resume", action="store_true")
    return parser.parse_args()


def metric(value: Any) -> float:
    """PyTorch/NumPy scalar를 JSON에 저장 가능한 실수로 바꾼다."""

    return round(float(value), 6)


def count_split(data_root: Path, split: str) -> tuple[int, int, int]:
    """학습 전에 실제 이미지·bbox·빈 라벨 수를 다시 확인한다."""

    image_root = data_root / split / "images"
    label_root = data_root / split / "labels"
    images = sorted(image_root.rglob("*.jpg"))
    bbox_count = 0
    empty_count = 0
    for image in images:
        relative = image.relative_to(image_root).with_suffix(".txt")
        label = label_root / relative
        if not label.is_file():
            raise FileNotFoundError(f"이미지에 대응하는 label이 없습니다: {image}")
        lines = [line for line in label.read_text(encoding="utf-8").splitlines() if line.strip()]
        if not lines:
            empty_count += 1
        bbox_count += len(lines)
        for line in lines:
            values = line.split()
            if len(values) != 5 or int(values[0]) not in range(len(CLASS_NAMES)):
                raise ValueError(f"유효하지 않은 YOLO label: {label}: {line}")
            if not all(0.0 <= float(value) <= 1.0 for value in values[1:]):
                raise ValueError(f"좌표 범위 오류: {label}: {line}")
    return len(images), bbox_count, empty_count


def evaluate(model: YOLO, data: Path, split: str, args: argparse.Namespace, run_dir: Path) -> dict[str, Any]:
    """Validation 또는 Test 전체·클래스별 지표를 계산한다."""

    result = model.val(
        data=str(data.resolve()),
        split=split,
        imgsz=args.imgsz,
        batch=args.batch,
        workers=args.workers,
        device=args.device,
        plots=True,
        project=str(run_dir / "evaluation"),
        name=split,
        exist_ok=True,
        verbose=True,
    )
    names = result.names
    class_rows = []
    for index, class_id in enumerate(result.box.ap_class_index.tolist()):
        class_id = int(class_id)
        class_rows.append(
            {
                "split": split,
                "class_id": class_id,
                "class_name": str(names[class_id]),
                "precision": metric(result.box.p[index]),
                "recall": metric(result.box.r[index]),
                "map50": metric(result.box.ap50[index]),
                "map50_95": metric(result.box.ap[index]),
            }
        )
    return {
        "precision": metric(result.box.mp),
        "recall": metric(result.box.mr),
        "map50": metric(result.box.map50),
        "map50_95": metric(result.box.map),
        "classes": class_rows,
    }


def best_epoch(results_csv: Path) -> tuple[int, float]:
    """학습 중 Validation mAP@50-95가 가장 높았던 epoch를 찾는다."""

    with results_csv.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    key = next(name for name in rows[0] if name.strip() == "metrics/mAP50-95(B)")
    best = max(rows, key=lambda row: float(row[key]))
    return int(float(best["epoch"])), metric(best[key])


def write_outputs(summary: dict[str, Any], project_root: Path, prefix: str = "e5_aihub") -> None:
    """성능 CSV와 사람이 읽기 쉬운 Markdown 보고서를 생성한다."""

    reports = project_root / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    rows = summary["evaluations"]["val"]["classes"] + summary["evaluations"]["test"]["classes"]
    csv_path = reports / f"{prefix}_class_results.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    val = summary["evaluations"]["val"]
    test = summary["evaluations"]["test"]
    lines = [
        "# E5 AI-Hub 단독 학습 결과",
        "",
        "## 학습 조건",
        "",
        f"- 모델: YOLO11s, 입력 {summary['imgsz']}, batch {summary['batch']}",
        f"- Train/Validation/Test: {summary['split_counts']['train']['images']:,} / "
        f"{summary['split_counts']['valid']['images']:,} / {summary['split_counts']['test']['images']:,}장",
        f"- 최대 epoch: {summary['epochs_requested']}, 최고 epoch: {summary['best_epoch']}",
        "- 클래스: door, fixed_object, moving_object, person",
        "- 분할: 이미지 랜덤이 아닌 주행 시퀀스 단위",
        "",
        "## 전체 성능",
        "",
        "| 평가셋 | Precision | Recall | mAP@50 | mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: |",
        f"| Validation | {val['precision']:.4f} | {val['recall']:.4f} | {val['map50']:.4f} | {val['map50_95']:.4f} |",
        f"| Test | {test['precision']:.4f} | {test['recall']:.4f} | {test['map50']:.4f} | {test['map50_95']:.4f} |",
        "",
        "## Test 클래스별 성능",
        "",
        "| 클래스 | Precision | Recall | mAP@50 | mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in test["classes"]:
        lines.append(
            f"| {row['class_name']} | {row['precision']:.4f} | {row['recall']:.4f} | "
            f"{row['map50']:.4f} | {row['map50_95']:.4f} |"
        )
    gap = val["map50"] - test["map50"]
    lines.extend(
        [
            "",
            "## 해석 시 주의사항",
            "",
            f"- Validation-Test mAP@50 차이: {gap:+.4f}",
            "- fixed_object가 전체 bbox의 약 92%이므로 전체 평균만으로 데이터 품질을 판단하면 안 됨",
            "- moving_object는 지게차·운반 장비·박스가 섞인 coarse class임",
            "- 이 결과는 AI-Hub 원본 taxonomy의 학습 가능성 평가이며 프로젝트 통합 클래스 성능이 아님",
            "",
        ]
    )
    report_text = "\n".join(lines)
    (reports / f"{prefix}_training_report.md").write_text(report_text, encoding="utf-8")
    print(report_text)


def main() -> None:
    """학습을 실행하고 best weight로 Validation과 고정 Test를 평가한다."""

    args = parse_args()
    project_root = args.project_root.resolve()
    data = args.data.resolve()
    model_path = args.model.resolve()
    if not data.is_file() or not model_path.is_file():
        raise FileNotFoundError(f"data 또는 model이 없습니다: {data}, {model_path}")
    data_root = data.parent
    split_counts = {}
    if args.audit_report:
        audit = json.loads(args.audit_report.read_text(encoding="utf-8"))
        if (audit.get("passed") is not True
                or Path(audit["dataset"]).resolve() != data_root
                or audit["original_classes"] != {name: i for i, name in enumerate(CLASS_NAMES)}):
            raise ValueError("원본 라벨 Audit 결과가 현재 데이터셋과 일치하지 않습니다")
        split_counts = audit["split_counts"]
    else:
        for split in ("train", "valid", "test"):
            images, boxes, empty = count_split(data_root, split)
            split_counts[split] = {"images": images, "bboxes": boxes, "empty_images": empty}

    if Path(args.name).name != args.name or Path(args.report_prefix).name != args.report_prefix:
        raise ValueError("name 및 report-prefix는 경로 없이 이름만 지정해야 합니다")
    run_dir = project_root / "runs/e5_aihub" / args.name
    summary_path = run_dir / "e5_aihub_summary.json"
    if summary_path.is_file() and not args.resume:
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        write_outputs(summary, project_root, args.report_prefix)
        return

    if args.resume:
        last = run_dir / "weights/last.pt"
        if not last.is_file():
            raise FileNotFoundError(f"재개할 last.pt가 없습니다: {last}")
        model = YOLO(str(last))
        model.train(resume=True)
    else:
        if run_dir.exists():
            raise FileExistsError(f"미완료 run 폴더가 있습니다. --resume 여부를 확인하세요: {run_dir}")
        preflight = {
            "data": str(data), "initial_weight": str(model_path),
            "initial_weight_sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(),
            "classes": CLASS_NAMES, "split_counts": split_counts,
            "epochs": args.epochs, "imgsz": args.imgsz, "batch": args.batch,
            "patience": args.patience, "workers": args.workers, "seed": args.seed,
            "original_label_audit": str(args.audit_report.resolve()) if args.audit_report else None,
            "selection": "best Validation mAP@50-95; Test evaluated only after training",
            "save_period": -1, "run_dir": str(run_dir),
        }
        reports = project_root / "reports"
        reports.mkdir(parents=True, exist_ok=True)
        (reports / f"{args.report_prefix}_training_preflight.json").write_text(
            json.dumps(preflight, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(preflight, ensure_ascii=False, indent=2), flush=True)
        model = YOLO(str(model_path))
        model.train(
            data=str(data),
            epochs=args.epochs,
            imgsz=args.imgsz,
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
            save_period=-1,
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
            copy_paste=0.0,
            verbose=True,
        )

    best = run_dir / "weights/best.pt"
    if not best.is_file():
        raise FileNotFoundError(f"best.pt가 생성되지 않았습니다: {best}")
    trained = YOLO(str(best))
    evaluations = {
        "val": evaluate(trained, data, "val", args, run_dir),
        "test": evaluate(trained, data, "test", args, run_dir),
    }
    epoch, best_map = best_epoch(run_dir / "results.csv")
    summary = {
        "experiment": EXPERIMENT,
        "model": "yolo11s",
        "data": str(data),
        "classes": CLASS_NAMES,
        "split_counts": split_counts,
        "epochs_requested": args.epochs,
        "best_epoch": epoch,
        "best_validation_map50_95": best_map,
        "imgsz": args.imgsz,
        "batch": args.batch,
        "seed": args.seed,
        "original_label_audit": str(args.audit_report.resolve()) if args.audit_report else None,
        "evaluations": evaluations,
        "best_weight": str(best.resolve()),
        "run_dir": str(run_dir.resolve()),
        "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    write_outputs(summary, project_root, args.report_prefix)


if __name__ == "__main__":
    main()
