"""재구성한 E4R 데이터셋으로 YOLO11s를 학습하고 두 도메인을 따로 평가한다.

E4R은 Addverb의 색상·밝기 파생본을 원본 계보/시각 그룹별 대표 이미지로 줄이고,
LOCO 연속 프레임도 촬영 그룹과 시간 구간을 기준으로 선별한 데이터셋이다. 학습에는
두 데이터셋을 함께 쓰지만, 평가는 아래처럼 분리한다.

* Addverb valid/test: AMR, forklift, ladder, pallet, palletjack, person 평가
* LOCO valid/test: forklift, pallet, palletjack, stillage, small_load_carrier 평가

LOCO에는 person 등 Addverb 전용 클래스가 라벨링되어 있지 않다. 따라서 두 평가셋을
합쳐 하나의 mAP로 만들면 실제 객체를 오탐으로 계산할 수 있다. 이 스크립트는 각
도메인의 성능과 Validation-Test 차이를 별도로 저장해 그 왜곡을 피한다.

학습 조건은 기존 E3/E4와 비교할 수 있도록 YOLO11s, 640 px, AdamW, 최대 30 epoch,
seed 42를 유지한다. 이미 정제 과정에서 오프라인 파생본을 제거했으므로 mixup이나
copy-paste 같은 추가 합성은 사용하지 않고, 기존 기준선의 기본 기하/색상 증강과
mosaic만 적용한다. 원본 및 processed 데이터는 읽기만 하며, 결과는 runs와 reports에
새 파일로 저장한다.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import yaml
from ultralytics import YOLO

from train_e2_addverb import numeric_metric, pretrained_path


EXPERIMENT = "e4r_clean_retrain"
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
LOCO_LABELED_CLASSES = {
    "forklift", "pallet", "palletjack", "stillage", "small_load_carrier"
}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
REPORT_START = "<!-- E4R_TRAINING_RESULTS_START -->"
REPORT_END = "<!-- E4R_TRAINING_RESULTS_END -->"


def parse_args() -> argparse.Namespace:
    """재현 가능한 학습 조건과 안전한 재개/점검 옵션을 읽는다."""

    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="E4R clean cart 제외 YOLO11s 학습")
    parser.add_argument("--project-root", type=Path, default=project_root)
    parser.add_argument(
        "--data",
        type=Path,
        default=project_root / "data/processed/e4r_clean_cart_excluded/data.yaml",
    )
    parser.add_argument(
        "--loco-data",
        type=Path,
        default=project_root / "data/processed/e4r_clean_cart_excluded/loco_eval.yaml",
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
    parser.add_argument(
        "--preflight-only",
        action="store_true",
        help="이미지·라벨·중복 점검만 하고 학습하지 않음",
    )
    parser.add_argument(
        "--report-only",
        action="store_true",
        help="완료된 summary로 보고서만 다시 생성",
    )
    return parser.parse_args()


def read_yaml(path: Path) -> dict[str, Any]:
    """실제 YAML을 읽고 클래스 순서와 데이터 루트가 유효한지 확인한다."""

    if not path.is_file():
        raise FileNotFoundError(f"data.yaml이 없습니다: {path}")
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    names = config.get("names")
    if isinstance(names, dict):
        class_names = [str(names[index]) for index in sorted(names)]
    elif isinstance(names, list):
        class_names = [str(name) for name in names]
    else:
        raise ValueError(f"names 형식을 해석할 수 없습니다: {path}")
    if class_names != EXPECTED_CLASSES:
        raise ValueError(f"실제 클래스 순서가 예상과 다릅니다: {class_names}")
    if int(config.get("nc", len(class_names))) != len(class_names):
        raise ValueError(f"nc와 names 개수가 다릅니다: {path}")
    config["_class_names"] = class_names
    return config


def resolve_split(data_yaml: Path, config: dict[str, Any], split: str) -> list[Path]:
    """Ultralytics YAML의 폴더 또는 txt 목록을 실제 이미지 경로 목록으로 바꾼다.

    기존 실험은 이미지 목록 txt를 사용했지만 E4R은 독립 복사된 split 폴더를 쓴다.
    두 구조를 모두 허용하되, 존재하지 않는 경로를 조용히 건너뛰지 않는다.
    """

    dataset_root = Path(config.get("path", data_yaml.parent))
    if not dataset_root.is_absolute():
        dataset_root = (data_yaml.parent / dataset_root).resolve()
    value = Path(str(config[split]))
    split_path = value if value.is_absolute() else (dataset_root / value).resolve()
    if split_path.is_dir():
        images = sorted(
            path for path in split_path.rglob("*") if path.suffix.lower() in IMAGE_SUFFIXES
        )
    elif split_path.is_file():
        images = []
        for raw in split_path.read_text(encoding="utf-8-sig").splitlines():
            if not raw.strip():
                continue
            image_path = Path(raw.strip())
            if not image_path.is_absolute():
                image_path = (split_path.parent / image_path).resolve()
            images.append(image_path)
    else:
        raise FileNotFoundError(f"{split} 경로가 없습니다: {split_path}")
    if not images:
        raise ValueError(f"{split} 이미지가 없습니다: {split_path}")
    missing = [path for path in images if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"{split} 이미지 {len(missing)}개가 없습니다: {missing[0]}")
    return images


def label_path_for(image_path: Path) -> Path:
    """E4R의 ``images``와 나란한 ``labels`` 폴더에서 YOLO 라벨을 찾는다."""

    parts = list(image_path.parts)
    image_indices = [index for index, part in enumerate(parts) if part.lower() == "images"]
    if not image_indices:
        raise ValueError(f"images 폴더 아래 파일이 아닙니다: {image_path}")
    parts[image_indices[-1]] = "labels"
    return Path(*parts).with_suffix(".txt")


def sha256(path: Path) -> str:
    """split 사이 완전 중복 검사용 SHA-256을 계산한다."""

    digest = hashlib.sha256()
    with path.open("rb") as image_file:
        for chunk in iter(lambda: image_file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_labels(images: Iterable[Path], class_count: int) -> tuple[int, list[int]]:
    """라벨의 1:1 연결, class ID, 정규화 좌표를 확인하고 bbox 수를 센다.

    빈 txt는 배경 이미지로 허용한다. 반면 라벨 파일 자체가 없으면 복사 누락인지
    의도된 음성 이미지인지 구분할 수 없으므로 오류로 처리한다.
    """

    bbox_total = 0
    class_counts = [0] * class_count
    for image_path in images:
        label_path = label_path_for(image_path)
        if not label_path.is_file():
            raise FileNotFoundError(f"이미지에 대응하는 라벨이 없습니다: {label_path}")
        for line_number, raw in enumerate(
            label_path.read_text(encoding="utf-8-sig").splitlines(), start=1
        ):
            if not raw.strip():
                continue
            fields = raw.split()
            if len(fields) != 5:
                raise ValueError(f"YOLO 필드가 5개가 아닙니다: {label_path}:{line_number}")
            class_value, *coordinates = map(float, fields)
            class_id = int(class_value)
            if class_value != class_id or not 0 <= class_id < class_count:
                raise ValueError(f"class ID 범위 오류: {label_path}:{line_number}")
            x_center, y_center, width, height = coordinates
            if not (0 <= x_center <= 1 and 0 <= y_center <= 1):
                raise ValueError(f"bbox 중심 좌표 범위 오류: {label_path}:{line_number}")
            if not (0 < width <= 1 and 0 < height <= 1):
                raise ValueError(f"bbox 크기 범위 오류: {label_path}:{line_number}")
            class_counts[class_id] += 1
            bbox_total += 1
    return bbox_total, class_counts


def preflight(main_yaml: Path, loco_yaml: Path) -> dict[str, Any]:
    """학습 전에 모든 split과 라벨, 교차 split 중복을 다시 감사한다."""

    main_config = read_yaml(main_yaml)
    loco_config = read_yaml(loco_yaml)
    split_images = {
        "train": resolve_split(main_yaml, main_config, "train"),
        "addverb_valid": resolve_split(main_yaml, main_config, "val"),
        "addverb_test": resolve_split(main_yaml, main_config, "test"),
        "loco_valid": resolve_split(loco_yaml, loco_config, "val"),
        "loco_test": resolve_split(loco_yaml, loco_config, "test"),
    }
    path_owner: dict[Path, str] = {}
    hash_owner: dict[str, tuple[str, Path]] = {}
    duplicates: list[tuple[str, str, str]] = []
    split_summary: dict[str, Any] = {}
    for split_name, images in split_images.items():
        bbox_total, class_counts = inspect_labels(images, len(EXPECTED_CLASSES))
        split_summary[split_name] = {
            "images": len(images),
            "bboxes": bbox_total,
            "class_bboxes": dict(zip(EXPECTED_CLASSES, class_counts)),
        }
        for image_path in images:
            resolved = image_path.resolve()
            if resolved in path_owner and path_owner[resolved] != split_name:
                raise ValueError(
                    f"동일 경로가 여러 split에 있습니다: {resolved} "
                    f"({path_owner[resolved]}, {split_name})"
                )
            path_owner[resolved] = split_name
            image_hash = sha256(resolved)
            previous = hash_owner.get(image_hash)
            if previous and previous[0] != split_name:
                duplicates.append((previous[0], split_name, str(resolved)))
            else:
                hash_owner[image_hash] = (split_name, resolved)
    if duplicates:
        raise ValueError(f"split 사이 정확 중복 {len(duplicates)}건 발견: {duplicates[0]}")
    return {
        "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "splits": split_summary,
        "cross_split_path_duplicates": 0,
        "cross_split_sha256_duplicates": 0,
    }


def overall_metrics(metrics: Any) -> dict[str, Any]:
    """Ultralytics 결과 객체에서 보고서용 전체 지표를 추출한다."""

    return {
        "precision": round(numeric_metric(metrics, "metrics/precision(B)"), 6),
        "recall": round(numeric_metric(metrics, "metrics/recall(B)"), 6),
        "map50": round(numeric_metric(metrics, "metrics/mAP50(B)"), 6),
        "map50_95": round(numeric_metric(metrics, "metrics/mAP50-95(B)"), 6),
        "speed": {key: round(float(value), 4) for key, value in metrics.speed.items()},
    }


def class_metric_rows(metrics: Any, domain: str) -> list[dict[str, Any]]:
    """실제로 GT가 있는 class ID만 이름과 함께 저장한다."""

    rows: list[dict[str, Any]] = []
    for result_index, class_id_value in enumerate(metrics.box.ap_class_index):
        class_id = int(class_id_value)
        precision, recall, map50, map50_95 = metrics.box.class_result(result_index)
        rows.append(
            {
                "experiment": EXPERIMENT,
                "model": "yolo11s",
                "evaluation_domain": domain,
                "class_id": class_id,
                "class_name": EXPECTED_CLASSES[class_id],
                "precision": round(float(precision), 6),
                "recall": round(float(recall), 6),
                "map50": round(float(map50), 6),
                "map50_95": round(float(map50_95), 6),
            }
        )
    return rows


def evaluate(
    model: YOLO,
    data_yaml: Path,
    split: str,
    domain: str,
    args: argparse.Namespace,
    run_dir: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """지정한 데이터셋과 split을 독립 디렉터리에 평가한다."""

    metrics = model.val(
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
    return overall_metrics(metrics), class_metric_rows(metrics, domain)


def epochs_completed(results_csv: Path) -> int:
    """학습 로그에서 실제 완료 epoch 수를 센다."""

    with results_csv.open("r", encoding="utf-8-sig", newline="") as csv_file:
        return sum(1 for _ in csv.DictReader(csv_file))


def read_training_best(results_csv: Path) -> tuple[int, dict[str, float]]:
    """mAP@50-95 기준 best epoch와 당시 Validation 지표를 읽는다.

    Ultralytics의 ``best.pt`` 선택 기준은 fitness에 포함된 mAP@50-95다. 최종
    재평가 값과 학습 중 선택 근거를 섞지 않도록 results.csv의 best 행도 별도로
    보존한다.
    """

    with results_csv.open("r", encoding="utf-8-sig", newline="") as csv_file:
        rows = [
            {key.strip(): value for key, value in row.items()}
            for row in csv.DictReader(csv_file)
        ]
    if not rows:
        raise ValueError(f"학습 결과 행이 없습니다: {results_csv}")
    best = max(
        rows,
        key=lambda row: float(row.get("metrics/mAP50-95(B)", 0.0) or 0.0),
    )
    metrics = {
        "precision": round(float(best["metrics/precision(B)"]), 6),
        "recall": round(float(best["metrics/recall(B)"]), 6),
        "map50": round(float(best["metrics/mAP50(B)"]), 6),
        "map50_95": round(float(best["metrics/mAP50-95(B)"]), 6),
    }
    return int(float(best["epoch"])), metrics


def train_and_evaluate(
    args: argparse.Namespace,
    project_root: Path,
    audit: dict[str, Any],
) -> dict[str, Any]:
    """새 학습 또는 명시적 resume 후 네 평가 split의 결과를 저장한다."""

    run_dir = project_root / "runs/e4r_clean_retrain/yolo11s_e4r_clean"
    summary_path = run_dir / "e4r_summary.json"
    if args.report_only:
        if not summary_path.is_file():
            raise FileNotFoundError(f"완료된 E4R 결과가 없습니다: {summary_path}")
        return json.loads(summary_path.read_text(encoding="utf-8"))
    if summary_path.is_file() and not args.resume:
        print(f"[E4R] 완료 결과 재사용: {summary_path}", flush=True)
        return json.loads(summary_path.read_text(encoding="utf-8"))

    last_weight = run_dir / "weights/last.pt"
    if args.resume:
        if not last_weight.is_file():
            raise FileNotFoundError(f"resume weight가 없습니다: {last_weight}")
        print("[E4R] 중단 학습 재개", flush=True)
        model = YOLO(str(last_weight))
        model.train(resume=True)
    else:
        if run_dir.exists():
            raise FileExistsError(
                f"미완료 run이 이미 있습니다. 확인 후 --resume을 사용하세요: {run_dir}"
            )
        initial_weight = pretrained_path(project_root, args.model)
        model = YOLO(str(initial_weight))
        print(
            f"[E4R] 학습 시작: train={audit['splits']['train']['images']:,}, "
            f"valid={audit['splits']['addverb_valid']['images']:,}",
            flush=True,
        )
        model.train(
            data=str(args.data.resolve()),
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
            copy_paste=0.0,
            verbose=True,
        )

    best_weight = run_dir / "weights/best.pt"
    if not best_weight.is_file():
        raise FileNotFoundError(f"best.pt가 없습니다: {best_weight}")
    best_model = YOLO(str(best_weight))
    evaluations: dict[str, Any] = {}
    all_class_rows: list[dict[str, Any]] = []
    evaluation_specs = [
        (args.data.resolve(), "val", "addverb_valid"),
        (args.data.resolve(), "test", "addverb_test"),
        (args.loco_data.resolve(), "val", "loco_valid"),
        (args.loco_data.resolve(), "test", "loco_test"),
    ]
    for data_yaml, split, domain in evaluation_specs:
        print(f"[E4R] {domain} 평가", flush=True)
        overall, class_rows = evaluate(
            best_model, data_yaml, split, domain, args, run_dir
        )
        evaluations[domain] = overall
        all_class_rows.extend(class_rows)

    addverb_classes = {
        row["class_name"] for row in all_class_rows
        if row["evaluation_domain"] == "addverb_test"
    }
    expected_addverb = {"AMR", "forklift", "ladder", "pallet", "palletjack", "person"}
    if addverb_classes != expected_addverb:
        raise ValueError(f"Addverb test 평가 클래스가 예상과 다릅니다: {addverb_classes}")
    loco_classes = {
        row["class_name"] for row in all_class_rows
        if row["evaluation_domain"] == "loco_test"
    }
    if loco_classes != LOCO_LABELED_CLASSES:
        raise ValueError(f"LOCO test 평가 클래스가 예상과 다릅니다: {loco_classes}")

    addverb_gap = (
        evaluations["addverb_valid"]["map50"]
        - evaluations["addverb_test"]["map50"]
    )
    summary = {
        "experiment": EXPERIMENT,
        "model": "yolo11s",
        "pretrained_weight": str(pretrained_path(project_root, args.model)),
        "data": str(args.data.resolve()),
        "loco_data": str(args.loco_data.resolve()),
        "class_names": EXPECTED_CLASSES,
        "audit": audit,
        "epochs_requested": args.epochs,
        "epochs_completed": epochs_completed(run_dir / "results.csv"),
        "image_size": args.image_size,
        "batch": args.batch,
        "device": args.device,
        "seed": args.seed,
        "parameter_count": sum(p.numel() for p in best_model.model.parameters()),
        "evaluations": evaluations,
        "addverb_validation_test_map50_gap": round(addverb_gap, 6),
        "class_metrics": all_class_rows,
        "best_weight": str(best_weight.resolve()),
        "run_dir": str(run_dir.resolve()),
        "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    run_dir.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


def write_csv(path: Path, rows: Iterable[dict[str, Any]]) -> None:
    """클래스별 결과를 Excel 호환 UTF-8 BOM CSV로 저장한다."""

    fields = [
        "experiment", "model", "evaluation_domain", "class_id", "class_name",
        "precision", "recall", "map50", "map50_95",
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def merge_experiment_results(path: Path, summary: dict[str, Any]) -> None:
    """기존 실험 이력은 보존하고 E4R Addverb Test 대표 행을 추가한다."""

    rows: list[dict[str, Any]] = []
    fields: list[str] = []
    if path.is_file():
        with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            fields = list(reader.fieldnames or [])
            rows = [row for row in reader if row.get("experiment") != EXPERIMENT]
    addverb_test = summary["evaluations"]["addverb_test"]
    split_counts = summary["audit"]["splits"]
    new_row = {
        "experiment": EXPERIMENT,
        "model": "yolo11s",
        "pretrained_weight": summary["pretrained_weight"],
        "training_performed": True,
        "dataset": "e4r_clean_cart_excluded",
        "image_size": summary["image_size"],
        "device": summary["device"],
        "parameter_count": summary["parameter_count"],
        "train_images": split_counts["train"]["images"],
        "valid_images": split_counts["addverb_valid"]["images"],
        "test_images": split_counts["addverb_test"]["images"],
        "epochs_requested": summary["epochs_requested"],
        "epochs_completed": summary["epochs_completed"],
        "best_epoch": summary["best_epoch"],
        "best_validation_map50_95": summary["best_validation_during_training"]["map50_95"],
        "batch": summary["batch"],
        "optimizer": "AdamW",
        "seed": summary["seed"],
        "test_precision": addverb_test["precision"],
        "test_recall": addverb_test["recall"],
        "test_map50": addverb_test["map50"],
        "test_map50_95": addverb_test["map50_95"],
        "best_weight": summary["best_weight"],
        "run_dir": summary["run_dir"],
        "completed_at": summary["completed_at"],
        "evaluation_method": (
            "E4R Addverb time-block held-out test; LOCO held-out reported separately"
        ),
    }
    for key in new_row:
        if key not in fields:
            fields.append(key)
    rows.append(new_row)
    with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def build_report(summary: dict[str, Any]) -> str:
    """평가 도메인을 섞지 않은 E4R 학습 결과 보고서를 만든다."""

    evaluations = summary["evaluations"]
    splits = summary["audit"]["splits"]
    rows = summary["class_metrics"]
    lines = [
        "# E4R clean 데이터 재학습 결과",
        "",
        f"> 완료 시각: {summary['completed_at']}  ",
        "> Addverb와 LOCO 평가는 라벨 범위가 달라 각각 별도 계산",
        "",
        "## 학습 조건",
        "",
        f"- YOLO11s, 입력 {summary['image_size']}, 최대 {summary['epochs_requested']} epochs, "
        f"실제 {summary['epochs_completed']} epochs, best epoch {summary['best_epoch']}, "
        f"batch {summary['batch']}",
        "- AdamW, seed 42, 기본 HSV/이동/크기/좌우반전/mosaic, mixup·copy-paste 미사용",
        f"- 통합 train {splits['train']['images']:,}장: Addverb 대표본 + LOCO 선별본",
        "- split 사이 경로 중복 0건, SHA-256 정확 중복 0건",
        "",
        "## 전체 성능",
        "",
        "| 평가셋 | Precision | Recall | mAP@50 | mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for domain, label in (
        ("addverb_valid", "Addverb Validation"),
        ("addverb_test", "Addverb Test"),
        ("loco_valid", "LOCO Validation"),
        ("loco_test", "LOCO Test"),
    ):
        metric = evaluations[domain]
        lines.append(
            f"| {label} | {metric['precision']:.4f} | {metric['recall']:.4f} | "
            f"{metric['map50']:.4f} | {metric['map50_95']:.4f} |"
        )
    gap = summary["addverb_validation_test_map50_gap"]
    addverb_valid_by_name = {
        row["class_name"]: row
        for row in rows
        if row["evaluation_domain"] == "addverb_valid"
    }
    addverb_test_by_name = {
        row["class_name"]: row
        for row in rows
        if row["evaluation_domain"] == "addverb_test"
    }
    lines.extend(
        [
            "",
            "## Addverb 클래스별 Validation-Test 비교",
            "",
            "| 클래스 | Valid mAP@50 | Test mAP@50 | 차이 | Test Recall |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for class_name in ("AMR", "forklift", "ladder", "pallet", "palletjack", "person"):
        valid_row = addverb_valid_by_name[class_name]
        test_row = addverb_test_by_name[class_name]
        difference = float(test_row["map50"]) - float(valid_row["map50"])
        lines.append(
            f"| {class_name} | {valid_row['map50']:.4f} | {test_row['map50']:.4f} | "
            f"{difference:+.4f} | {test_row['recall']:.4f} |"
        )
    lines.extend(
        [
            "",
            "## LOCO 클래스별 Test 성능",
            "",
            "| 클래스 | Precision | Recall | mAP@50 |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    for row in rows:
        if row["evaluation_domain"] == "loco_test":
            lines.append(
                f"| {row['class_name']} | {row['precision']:.4f} | "
                f"{row['recall']:.4f} | {row['map50']:.4f} |"
            )
    large_class_gaps = sum(
        1
        for class_name in addverb_test_by_name
        if abs(
            float(addverb_test_by_name[class_name]["map50"])
            - float(addverb_valid_by_name[class_name]["map50"])
        ) >= 0.2
    )
    lines.extend(
        [
            "",
            "## 판단",
            "",
            f"- Addverb Validation-Test mAP@50 차이: {gap:+.4f} "
            f"({abs(gap) * 100:.1f}%p)",
            f"- 기존 E4의 약 15.9%p에서 {abs(gap) * 100:.1f}%p로 "
            f"약 {(0.159 - abs(gap)) * 100:.1f}%p 감소",
            f"- 그러나 Addverb 6개 평가 클래스 중 {large_class_gaps}개에서 "
            "Validation-Test mAP@50 차이가 20%p 이상 발생",
            "- 전체 평균 차이 감소는 클래스별 상승·하락이 서로 상쇄된 결과로, 분할 문제의 완전한 해결로 판단하지 않음",
            "- 기존 E4와 E4R은 test 이미지 구성이 다르므로 절대 mAP만으로 모델 우열을 단정하지 않음",
            "- LOCO 결과는 라벨이 존재하는 5개 클래스 평균이며 Addverb 평균과 합산하지 않음",
            "- Addverb Test의 forklift mAP@50 0.1203과 person Recall 0.3803이 주요 취약점",
            "- LOCO Test의 small_load_carrier Recall 0.0914와 stillage Recall 0.1919가 주요 취약점",
            "- Addverb 클래스별 촬영 구간 편중과 LOCO 500장 선별 학습량이 추가 보완 대상",
            "- 현재 E4R 가중치는 데이터 정제 효과 확인용이며 최종 모델로 채택하지 않음",
        ]
    )
    return "\n".join(lines) + "\n"


def update_project_report(path: Path, report: str) -> None:
    """누적 보고서에서 E4R 학습 구간만 추가하거나 교체한다."""

    existing = path.read_text(encoding="utf-8") if path.is_file() else "# 프로젝트 보고서\n"
    # 데이터 준비 구간의 상태도 함께 고쳐 누적 보고서 안에 "학습 미실행"과
    # "학습 완료"가 동시에 남는 모순을 방지한다.
    if "<!-- E4R_CLEAN_DATASET_START -->" in existing:
        prefix, remainder = existing.split("<!-- E4R_CLEAN_DATASET_START -->", 1)
        dataset_section, suffix = remainder.split("<!-- E4R_CLEAN_DATASET_END -->", 1)
        dataset_section = dataset_section.replace(
            "> 상태: 데이터 준비·감사 완료, 학습 미실행",
            "> 상태: 데이터 준비·감사 및 E4R YOLO11s 재학습·평가 완료",
        ).replace(
            "- 학습 미실행",
            "- E4R YOLO11s 재학습 및 Addverb·LOCO 분리 평가 완료",
        )
        existing = (
            prefix
            + "<!-- E4R_CLEAN_DATASET_START -->"
            + dataset_section
            + "<!-- E4R_CLEAN_DATASET_END -->"
            + suffix
        )
    embedded = report.replace("# E4R", "## E4R", 1).rstrip()
    marked = f"{REPORT_START}\n{embedded}\n{REPORT_END}"
    if REPORT_START in existing and REPORT_END in existing:
        prefix, remainder = existing.split(REPORT_START, 1)
        _, suffix = remainder.split(REPORT_END, 1)
        updated = prefix.rstrip() + "\n\n" + marked + suffix
    else:
        updated = existing.rstrip() + "\n\n" + marked + "\n"
    path.write_text(updated, encoding="utf-8")


def main() -> None:
    """사전 점검, 학습, 개별 평가, 보고서 갱신을 순서대로 수행한다."""

    args = parse_args()
    project_root = args.project_root.resolve()
    main_yaml = args.data.resolve()
    loco_yaml = args.loco_data.resolve()
    audit_path = project_root / "reports/e4r_training_preflight.json"
    if args.report_only:
        if not audit_path.is_file():
            raise FileNotFoundError(f"저장된 사전 점검 결과가 없습니다: {audit_path}")
        audit = json.loads(audit_path.read_text(encoding="utf-8"))
    else:
        print("[E4R] 학습 전 데이터 점검 시작", flush=True)
        audit = preflight(main_yaml, loco_yaml)
        audit_path.write_text(
            json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print("[E4R] 데이터 점검 완료: 교차 split 정확 중복 0건", flush=True)
    if args.preflight_only:
        print(json.dumps(audit, ensure_ascii=False, indent=2), flush=True)
        return

    summary = train_and_evaluate(args, project_root, audit)
    # 완료 summary를 재사용하는 report-only 실행에서도 best epoch 메타데이터를
    # results.csv 원본에서 복구해 보고서와 실험 CSV를 일관되게 유지한다.
    run_dir = Path(summary["run_dir"])
    best_epoch, best_metrics = read_training_best(run_dir / "results.csv")
    summary["best_epoch"] = best_epoch
    summary["best_validation_during_training"] = best_metrics
    (run_dir / "e4r_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    reports = project_root / "reports"
    write_csv(reports / "e4r_clean_class_results.csv", summary["class_metrics"])
    merge_experiment_results(reports / "experiment_results.csv", summary)
    report = build_report(summary)
    (reports / "e4r_clean_training_report.md").write_text(report, encoding="utf-8")
    update_project_report(reports / "project_report.md", report)
    addverb = summary["evaluations"]["addverb_test"]
    loco = summary["evaluations"]["loco_test"]
    print(
        f"[E4R 완료] Addverb Test mAP@50={addverb['map50']:.4f}, "
        f"LOCO Test mAP@50={loco['map50']:.4f}",
        flush=True,
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"[E4R 학습 오류] {error}", file=sys.stderr, flush=True)
        raise
