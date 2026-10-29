"""추가학습 checkpoint를 세 데이터 도메인의 Validation 평균으로 선택한다.

기존 학습기는 AI-Hub Validation 하나만 보고 ``best.pt``를 고르므로 Addverb와
LOCO가 계속 개선되는 epoch를 놓칠 수 있었다. 이 스크립트는 Test를 모델 선택에
사용하지 않고, AI-Hub·Addverb·LOCO Validation의 mAP@50 산술평균이 가장 높은
checkpoint를 선택한다. 선택이 끝난 뒤에만 세 도메인의 Test를 각 1회 평가한다.

Addverb 5-class Validation 정제본이 없으면 기존 6-class Validation에서 pallet
박스만 제외한 파생 데이터셋을 생성한다. 원본 이미지와 기존 label은 수정하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from pathlib import Path
from typing import Any

from ultralytics import YOLO

from prepare_final_five_no_pallet import build_dataset, read_source_manifests


CLASSES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}


def parse_args() -> argparse.Namespace:
    """학습 run과 시작 checkpoint를 명시적으로 받아 다른 실험에도 재사용한다."""

    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="3-domain Validation checkpoint 선택")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--start-weight", type=Path, required=True)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--device", default="0")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("reports/final_five_multidomain_selection.md"),
    )
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    """상대경로를 프로젝트 루트 기준 절대경로로 고정한다."""

    return path.resolve() if path.is_absolute() else (root / path).resolve()


def metric_dict(result: Any) -> dict[str, float]:
    """Ultralytics 결과에서 전체 bbox 지표를 직렬화 가능한 값으로 꺼낸다."""

    values = result.results_dict
    return {
        "precision": round(float(values["metrics/precision(B)"]), 6),
        "recall": round(float(values["metrics/recall(B)"]), 6),
        "map50": round(float(values["metrics/mAP50(B)"]), 6),
        "map50_95": round(float(values["metrics/mAP50-95(B)"]), 6),
    }


def prepare_addverb_validation(root: Path) -> Path:
    """Addverb Validation을 pallet 제외 5-class 형식으로 한 번만 변환한다."""

    output = root / "data/processed/final_five_no_pallet/addverb_validation"
    if not output.exists():
        source = root / "data/processed/final_six_class/addverb"
        manifests = read_source_manifests(source, ("valid",))
        build_dataset(output, manifests)
    return output / "data.yaml"


def evaluate(
    weight: Path,
    data: Path,
    split: str,
    output_root: Path,
    name: str,
    args: argparse.Namespace,
) -> dict[str, float]:
    """한 checkpoint를 한 도메인에 평가하되 불필요한 plot은 생성하지 않는다."""

    model = YOLO(str(weight))
    names = {int(key): str(value) for key, value in model.names.items()}
    if names != CLASSES:
        raise ValueError(f"checkpoint class 순서가 다름: {weight}: {names}")
    result = model.val(
        data=str(data),
        split=split,
        imgsz=args.image_size,
        batch=args.batch,
        workers=args.workers,
        device=args.device,
        project=str(output_root),
        name=name,
        exist_ok=True,
        plots=False,
        verbose=False,
    )
    return metric_dict(result)


def checkpoint_order(path: Path) -> tuple[int, str]:
    """시작 모델을 0, epoch 파일을 학습 순서대로 정렬한다."""

    if path.name == "start.pt":
        return (0, path.name)
    digits = "".join(character for character in path.stem if character.isdigit())
    return (int(digits) + 1 if digits else 10_000, path.name)


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """Validation 전 epoch 결과를 Excel 호환 CSV로 저장한다."""

    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    """전 checkpoint 검증, 균형 checkpoint 선택, 고정 Test 평가를 수행한다."""

    args = parse_args()
    root = args.project_root.resolve()
    run_dir = resolve(root, args.run_dir)
    start_weight = resolve(root, args.start_weight)
    report_path = resolve(root, args.report)
    weights_dir = run_dir / "weights"
    if not start_weight.is_file() or not weights_dir.is_dir():
        raise FileNotFoundError(f"checkpoint 경로 누락: {start_weight}, {weights_dir}")

    # 시작 모델도 후보에 포함해 추가학습이 모두 나쁜 경우 성능 퇴행을 막는다.
    candidates: list[tuple[str, Path]] = [("start", start_weight)]
    epoch_weights = sorted(weights_dir.glob("epoch*.pt"), key=checkpoint_order)
    if not epoch_weights:
        raise FileNotFoundError(f"epoch checkpoint가 없습니다: {weights_dir}")
    candidates.extend((path.stem, path) for path in epoch_weights)

    validation_sets = {
        "aihub": (
            root / "data/processed/final_five_addverb_aihub400_loco_reviewed/seed_v3/data.yaml",
            "val",
        ),
        "addverb": (prepare_addverb_validation(root), "val"),
        "loco": (
            root / "data/processed/final_five_class/loco_reviewed_v1/data.yaml",
            "val",
        ),
    }
    evaluation_root = run_dir / "multidomain_validation"
    rows: list[dict[str, Any]] = []
    details: dict[str, dict[str, dict[str, float]]] = {}

    for checkpoint_name, weight in candidates:
        details[checkpoint_name] = {}
        row: dict[str, Any] = {
            "checkpoint": checkpoint_name,
            "weight": str(weight.resolve()),
        }
        for domain, (data, split) in validation_sets.items():
            print(f"[{checkpoint_name}] {domain} Validation", flush=True)
            metrics = evaluate(
                weight,
                data,
                split,
                evaluation_root,
                f"{checkpoint_name}_{domain}",
                args,
            )
            details[checkpoint_name][domain] = metrics
            row[f"{domain}_map50"] = metrics["map50"]
            row[f"{domain}_map50_95"] = metrics["map50_95"]
        row["mean_map50"] = round(
            sum(float(row[f"{domain}_map50"]) for domain in validation_sets)
            / len(validation_sets),
            6,
        )
        row["mean_map50_95"] = round(
            sum(float(row[f"{domain}_map50_95"]) for domain in validation_sets)
            / len(validation_sets),
            6,
        )
        rows.append(row)

    selected = max(
        rows,
        key=lambda row: (float(row["mean_map50"]), float(row["mean_map50_95"])),
    )
    selected_source = Path(str(selected["weight"]))
    selected_weight = weights_dir / "multidomain_best.pt"
    shutil.copy2(selected_source, selected_weight)

    # Test는 checkpoint 선택에 관여하지 않으며 최종 선택 모델에만 한 번 수행한다.
    test_sets = {
        "aihub_expanded_test": (
            root / "data/processed/final_five_addverb_aihub400_loco_reviewed/seed_v3/data.yaml",
            "test",
        ),
        "addverb_test": (
            root / "data/processed/final_five_no_pallet/addverb/data.yaml",
            "test",
        ),
        "loco_reviewed_test": (
            root / "data/processed/final_five_class/loco_reviewed_v1/data.yaml",
            "test",
        ),
    }
    tests: dict[str, dict[str, float]] = {}
    for domain, (data, split) in test_sets.items():
        print(f"[selected={selected['checkpoint']}] {domain}", flush=True)
        tests[domain] = evaluate(
            selected_weight,
            data,
            split,
            run_dir / "multidomain_test",
            domain,
            args,
        )

    csv_path = run_dir / "multidomain_validation_metrics.csv"
    write_csv(csv_path, rows)
    summary = {
        "selection_rule": "maximum mean mAP@50 across AI-Hub/Addverb/LOCO validation",
        "selected_checkpoint": selected["checkpoint"],
        "selected_source": str(selected_source),
        "selected_weight": str(selected_weight.resolve()),
        "validation": details,
        "validation_rows": rows,
        "tests": tests,
    }
    (run_dir / "multidomain_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    report = [
        "# 추가학습 다중 도메인 checkpoint 선택",
        "",
        "## 선택 원칙",
        "",
        "- 모델 선택: AI-Hub·Addverb·LOCO Validation mAP@50의 동일 가중 평균",
        "- Test: 선택 완료 후 최종 checkpoint에만 1회 사용",
        "- 시작 checkpoint도 후보에 포함해 추가학습 성능 퇴행 방지",
        "",
        "## Validation 결과",
        "",
        "| checkpoint | AI-Hub | Addverb | LOCO | 평균 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for row in rows:
        marker = " **선택**" if row["checkpoint"] == selected["checkpoint"] else ""
        report.append(
            f"| {row['checkpoint']}{marker} | {row['aihub_map50']:.4f} | "
            f"{row['addverb_map50']:.4f} | {row['loco_map50']:.4f} | "
            f"{row['mean_map50']:.4f} |"
        )
    report.extend(
        [
            "",
            "## 선택 모델 Test 결과",
            "",
            "| 평가 | Precision | Recall | mAP@50 | mAP@50-95 |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for domain, metrics in tests.items():
        report.append(
            f"| {domain} | {metrics['precision']:.4f} | {metrics['recall']:.4f} | "
            f"{metrics['map50']:.4f} | {metrics['map50_95']:.4f} |"
        )
    report.extend(
        [
            "",
            f"- 선택 checkpoint: `{selected['checkpoint']}`",
            f"- 최종 weight: `{selected_weight.resolve()}`",
            f"- 전체 수치 CSV: `{csv_path.resolve()}`",
        ]
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    print(json.dumps({"selected": selected, "tests": tests}, ensure_ascii=False, indent=2))
    print(f"report={report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
