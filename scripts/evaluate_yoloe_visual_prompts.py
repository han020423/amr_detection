"""검수한 학습 라벨을 visual prompt로 사용해 YOLOE-26S를 평가한다.

YOLOE의 visual prompt는 단순히 클래스 이름을 입력하는 text prompt와 달리,
사람이 박스로 표시한 실제 객체의 영상 특징을 클래스별 대표값으로 만든다. 따라서
AI-Hub처럼 공개 모델의 촬영 환경과 다른 영상에서 반자동 라벨 후보를 보완할 수
있는지 확인하는 용도다. 이 단계에서는 YOLOE 가중치를 학습하지 않는다.

Ultralytics의 YOLOE validator는 ``split=val``이면 참조 YAML의 ``val``을,
``split=test``이면 참조 YAML의 ``test``를 읽는다. 평가 YAML을 그대로 참조하면
정답 라벨로 프롬프트를 만든 뒤 같은 영상을 평가하는 데이터 누수가 발생한다.
이를 막기 위해 이 스크립트는 다음 안전장치를 둔다.

1. Seed v3의 train manifest만 중복 제거해 visual prompt 참조 목록을 만든다.
2. 참조 YAML의 train/val/test를 모두 그 학습 목록으로 고정한다.
3. 참조 이미지와 고정 validation/test 이미지의 경로 중복을 검사한다.

원본 이미지와 라벨은 읽기만 하며, 생성되는 manifest·YAML·평가 보고서는 모두
processed/reports 아래에 별도로 저장한다.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from ultralytics import YOLOE
from ultralytics.models.yolo.yoloe import YOLOEDetectValidator


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="YOLOE visual prompt 고정 평가")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--data", type=Path, default=Path("data/processed/aihub_seed_v3/data.yaml")
    )
    parser.add_argument(
        "--weight", type=Path,
        default=Path("weights/pretrained/yoloe-26s-seg.pt"),
    )
    parser.add_argument(
        "--report", type=Path,
        default=Path("reports/e6_yoloe26s_visual_prompt_report.md"),
    )
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--device", default="0")
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def read_manifest(path: Path) -> list[Path]:
    """빈 줄을 제외하고 manifest 경로를 절대경로로 읽는다."""

    return [Path(line).resolve() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def deduplicate(paths: list[Path]) -> list[Path]:
    """AI-Hub 반복 노출 항목을 제거하되 최초 등장 순서는 유지한다."""

    seen: set[Path] = set()
    unique: list[Path] = []
    for path in paths:
        if path not in seen:
            unique.append(path)
            seen.add(path)
    return unique


def metric(results: Any, key: str) -> float:
    value = results.results_dict.get(key)
    return float(value) if value is not None else 0.0


def summarize(results: Any) -> dict[str, Any]:
    """Ultralytics 결과를 JSON과 Markdown에 쓰기 쉬운 구조로 바꾼다."""

    per_class: dict[str, dict[str, float]] = {}
    for result_index, class_id in enumerate(int(v) for v in results.box.ap_class_index):
        precision, recall, ap50, map50_95 = results.box.class_result(result_index)
        per_class[str(results.names[class_id])] = {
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


def evaluate(
    model: YOLOE,
    data_yaml: Path,
    reference_yaml: Path,
    split: str,
    run_root: Path,
    args: argparse.Namespace,
) -> dict[str, Any]:
    """학습 split에서 만든 visual prompt로 지정 split을 평가한다."""

    results = model.val(
        data=str(data_yaml),
        split=split,
        load_vp=True,
        refer_data=str(reference_yaml),
        imgsz=args.image_size,
        batch=args.batch,
        workers=args.workers,
        device=args.device,
        conf=0.001,
        iou=0.7,
        project=str(run_root),
        name=f"yoloe26s_visual_prompt_v3_{split}",
        exist_ok=True,
        plots=True,
        verbose=True,
    )
    return summarize(results)


def save_train_prompt_embeddings(
    model: YOLOE,
    data_yaml: Path,
    reference_yaml: Path,
    destination: Path,
    args: argparse.Namespace,
) -> None:
    """validator의 복사본에서 만든 visual prompt 특징을 안전하게 저장한다.

    ``model.val()``은 원본 모델을 내부에서 복사하므로 평가가 끝난 뒤 원본에는
    추출 특징이 남지 않는다. 같은 공식 validator로 train-only 특징을 만든 뒤
    원본 wrapper에 설정해 공개 ``save_prompt_embeddings`` API로 저장한다.
    """

    validator = YOLOEDetectValidator(args={
        "data": str(data_yaml),
        "split": "val",
        "imgsz": args.image_size,
        "batch": args.batch,
        "workers": args.workers,
        "device": args.device,
    })
    prepared = validator.get_model(
        model.model, refer_data=str(reference_yaml), load_vp=True
    )
    class_names = [str(prepared.names[index]) for index in range(len(prepared.names))]
    model.set_classes(class_names, prepared.pe)
    model.save_prompt_embeddings(destination)


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    data_yaml = resolve(root, args.data)
    weight = resolve(root, args.weight)
    report_path = resolve(root, args.report)
    config = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    names = {int(key): str(value) for key, value in config["names"].items()}

    train = read_manifest(Path(config["train"]))
    reference = deduplicate(train)
    validation = read_manifest(Path(config["val"]))
    test = read_manifest(Path(config["test"]))
    overlap_val = set(reference) & set(validation)
    overlap_test = set(reference) & set(test)
    if overlap_val or overlap_test:
        raise ValueError(
            f"visual prompt 참조와 평가 split 중복: val={len(overlap_val)}, test={len(overlap_test)}"
        )
    missing = [path for path in reference + validation + test if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"manifest 이미지 누락: {missing[:3]}")

    # Validator가 평가 split 이름으로 참조 경로를 선택하므로 val과 test 모두
    # 동일한 train-only manifest를 가리키게 해야 한다.
    reference_manifest = data_yaml.parent / "visual_prompt_reference_train_unique.txt"
    reference_manifest.write_text(
        "\n".join(str(path) for path in reference) + "\n", encoding="utf-8"
    )
    reference_yaml = data_yaml.parent / "visual_prompt_reference.yaml"
    reference_config = {
        "path": str(data_yaml.parent.resolve()),
        "train": str(reference_manifest.resolve()),
        "val": str(reference_manifest.resolve()),
        "test": str(reference_manifest.resolve()),
        "nc": len(names),
        "names": names,
    }
    reference_yaml.write_text(
        yaml.safe_dump(reference_config, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )

    # 공개 checkpoint는 segmentation 가중치지만 평가 데이터는 bbox만 있다.
    # detection 구조를 만든 뒤 호환되는 가중치를 로드해 box 지표만 계산한다.
    model = YOLOE("yoloe-26s.yaml").load(str(weight))
    run_root = root / "runs" / "e6_aihub_seed"
    validation_result = evaluate(
        model, data_yaml, reference_yaml, "val", run_root, args
    )
    # 같은 train-only 특징을 다음 후보 생성에서도 정확히 재사용한다. NPZ에는
    # 클래스명과 특징 벡터만 들어가며 이미지나 원본 annotation은 포함하지 않는다.
    embedding_path = data_yaml.parent / "yoloe26s_visual_prompt_train_unique.npz"
    save_train_prompt_embeddings(
        model, data_yaml, reference_yaml, embedding_path, args
    )
    test_result = evaluate(model, data_yaml, reference_yaml, "test", run_root, args)

    summary = {
        "experiment": "E6_YOLOE26S_VISUAL_PROMPT",
        "weight": str(weight),
        "prompt_embeddings": str(embedding_path.resolve()),
        "reference_images": len(reference),
        "reference_train_entries_before_dedup": len(train),
        "validation_images": len(validation),
        "test_images": len(test),
        "reference_validation_overlap": len(overlap_val),
        "reference_test_overlap": len(overlap_test),
        "validation": validation_result,
        "test": test_result,
        "completed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    summary_path = report_path.with_suffix(".json")
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    lines = [
        "# YOLOE-26S AI-Hub visual prompt 평가",
        "",
        f"> 완료: {summary['completed_at']}  ",
        "> 학습 없음: 검수한 train bbox에서 클래스별 영상 특징만 추출",
        "",
        "## 누수 방지 조건",
        "",
        f"- train manifest {len(train)}개 항목 중 중복 제거한 참조 이미지: {len(reference)}장",
        f"- 고정 validation/test: {len(validation)}/{len(test)}장",
        "- 참조와 validation/test 경로 중복: 0/0",
        "- 평가 split 라벨은 visual prompt 생성에 사용하지 않음",
        f"- 재사용할 train-only prompt 특징: `{embedding_path.resolve()}`",
        "",
        "## 전체 결과",
        "",
        "| Split | Precision | Recall | mAP@50 | mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: |",
        f"| Validation | {validation_result['precision']:.4f} | {validation_result['recall']:.4f} | {validation_result['map50']:.4f} | {validation_result['map50_95']:.4f} |",
        f"| Test | {test_result['precision']:.4f} | {test_result['recall']:.4f} | {test_result['map50']:.4f} | {test_result['map50_95']:.4f} |",
        "",
        "## Test 클래스별 결과",
        "",
        "| 클래스 | Precision | Recall | mAP@50 | mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for class_name in names.values():
        values = test_result["per_class"].get(class_name)
        if values is None:
            lines.append(f"| {class_name} | - | - | - | - |")
        else:
            lines.append(
                f"| {class_name} | {values['precision']:.4f} | {values['recall']:.4f} | "
                f"{values['map50']:.4f} | {values['map50_95']:.4f} |"
            )
    lines.extend([
        "",
        "## 해석 기준",
        "",
        "- 이 수치는 YOLOE를 재학습한 결과가 아니라 검수 예시를 보고 찾은 결과다.",
        "- 고정 test는 30장뿐이므로 최종 모델 성능이 아니라 다음 라벨 후보 생성 방식 선택에 사용한다.",
        "- 클래스별 결과가 Seed v3보다 나은 경우에만 후보를 합치고, 모든 박스는 계속 사람이 확정한다.",
        "",
    ])
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"visual prompt 참조: {len(reference)}장 (평가 overlap 0)")
    print(f"Validation mAP@50: {validation_result['map50']:.4f}")
    print(f"Test mAP@50: {test_result['map50']:.4f}")
    print(f"보고서: {report_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
