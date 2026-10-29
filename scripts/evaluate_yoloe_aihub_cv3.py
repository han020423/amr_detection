"""YOLOE-26S visual prompt를 AI-Hub 검수본 450장으로 3-fold 재평가한다.

기존 평가는 Test가 30장뿐이라 cart 3개, forklift 2개, palletjack 1개처럼
클래스별 표본이 지나치게 작았다. 이번 평가는 사람이 확정한 AI-Hub 450장을
촬영 시퀀스 단위로 세 fold에 나눈다. 각 회차의 Test 시퀀스는 visual prompt
참조에서 완전히 제외하고, 모든 이미지가 정확히 한 번씩 Test가 되게 한다.

AI-Hub에는 AMR 양성이 없으므로 AMR visual prompt만 Addverb Train에서 보완한다.
다른 다섯 클래스는 해당 fold의 AI-Hub 참조 이미지와 Addverb의 균형 표본을 함께
사용한다. 미검수 Active Learning 600장과 원본 데이터는 사용하거나 수정하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import re
import statistics
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from ultralytics import YOLOE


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
    parser = argparse.ArgumentParser(description="YOLOE-26S AI-Hub 3-fold visual prompt 평가")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--aihub-data",
        type=Path,
        default=Path("data/processed/final_six_class/aihub_reviewed/data.yaml"),
    )
    parser.add_argument(
        "--addverb-train",
        type=Path,
        default=Path("data/processed/final_six_class/addverb/train.txt"),
    )
    parser.add_argument(
        "--weight", type=Path, default=Path("weights/pretrained/yoloe-26s-seg.pt")
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/yoloe_aihub_cv3"),
    )
    parser.add_argument(
        "--report", type=Path, default=Path("reports/yoloe_aihub_cv3_report.md")
    )
    parser.add_argument("--addverb-per-class", type=int, default=20)
    parser.add_argument("--image-size", type=int, default=640)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--device", default="0")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--prepare-only", action="store_true")
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    return path.resolve() if path.is_absolute() else (root / path).resolve()


def read_manifest(path: Path) -> list[Path]:
    return [
        Path(line.strip()).resolve()
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]


def yolo_label_path(image_path: Path) -> Path:
    """실제 processed 구조에서 images를 labels로 바꿔 대응 라벨을 찾는다."""

    parts = list(image_path.parts)
    image_index = max(index for index, value in enumerate(parts) if value == "images")
    parts[image_index] = "labels"
    return Path(*parts).with_suffix(".txt")


def read_boxes(image_path: Path) -> list[tuple[int, float, float, float, float]]:
    boxes = []
    label_path = yolo_label_path(image_path)
    for line_number, line in enumerate(
        label_path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        values = line.split()
        if len(values) != 5:
            raise ValueError(f"잘못된 YOLO 라벨: {label_path}:{line_number}")
        class_id = int(values[0])
        if class_id not in CLASSES:
            raise ValueError(f"6-class 범위를 벗어난 ID: {label_path}:{line_number}")
        boxes.append((class_id, *map(float, values[1:])))
    return boxes


def sequence_name(path: Path) -> str:
    match = re.search(r"S_I_\d{3}", path.name)
    if not match:
        raise ValueError(f"AI-Hub 시퀀스를 파일명에서 찾지 못했습니다: {path}")
    return match.group(0)


def collect_aihub(data_yaml: Path) -> tuple[list[Path], dict[int, str]]:
    """기존 train/valid/test 450장을 합치고 중복과 클래스 순서를 검사한다."""

    config = yaml.safe_load(data_yaml.read_text(encoding="utf-8"))
    names = {int(key): str(value) for key, value in config["names"].items()}
    if names != CLASSES:
        raise ValueError(f"최종 6-class 순서와 다릅니다: {names}")
    paths: list[Path] = []
    for key in ("train", "val", "test"):
        paths.extend(read_manifest(Path(config[key])))
    unique = list(dict.fromkeys(paths))
    if len(paths) != 450 or len(unique) != 450:
        raise ValueError(f"AI-Hub 검수본은 고유 450장이어야 합니다: {len(paths)}/{len(unique)}")
    return unique, names


def class_counts(paths: list[Path]) -> list[int]:
    counts = [0] * len(CLASSES)
    for path in paths:
        for class_id, *_ in read_boxes(path):
            counts[class_id] += 1
    return counts


def build_sequence_folds(paths: list[Path], seed: int) -> list[list[Path]]:
    """시퀀스를 쪼개지 않고 이미지 수와 희소 클래스 수를 동시에 균형화한다."""

    groups: dict[str, list[Path]] = defaultdict(list)
    for path in paths:
        groups[sequence_name(path)].append(path)
    group_counts = {name: class_counts(images) for name, images in groups.items()}
    totals = class_counts(paths)
    image_target = len(paths) / 3
    class_targets = [count / 3 for count in totals]

    # palletjack·forklift처럼 희소한 클래스가 있는 큰 시퀀스를 먼저 배치해야
    # 마지막 fold에 양성이 하나도 남지 않는 상황을 피할 수 있다.
    names = list(groups)
    random.Random(seed).shuffle(names)
    names.sort(
        key=lambda name: (
            group_counts[name][4] > 0,
            group_counts[name][2] > 0,
            group_counts[name][1] > 0,
            group_counts[name][5] > 0,
            len(groups[name]),
        ),
        reverse=True,
    )

    fold_groups: list[list[str]] = [[], [], []]
    fold_images = [0, 0, 0]
    fold_counts = [[0] * len(CLASSES) for _ in range(3)]

    def global_cost(candidate_fold: int, group: str) -> float:
        test_images = list(fold_images)
        test_counts = [list(values) for values in fold_counts]
        test_images[candidate_fold] += len(groups[group])
        for class_id, count in enumerate(group_counts[group]):
            test_counts[candidate_fold][class_id] += count
        cost = sum(((value - image_target) / max(image_target, 1)) ** 2 for value in test_images)
        # AMR은 전체가 0이므로 비용에서 제외한다. 희소 클래스일수록 분모가 작아
        # 한 fold에 몰릴 때 더 큰 벌점을 받는다.
        for class_id in range(1, len(CLASSES)):
            target = max(class_targets[class_id], 1)
            cost += 1.5 * sum(
                ((test_counts[fold][class_id] - target) / target) ** 2
                for fold in range(3)
            )
        return cost

    for name in names:
        fold = min(range(3), key=lambda index: (global_cost(index, name), fold_images[index], index))
        fold_groups[fold].append(name)
        fold_images[fold] += len(groups[name])
        for class_id, count in enumerate(group_counts[name]):
            fold_counts[fold][class_id] += count

    folds = [
        [path for name in fold_groups[index] for path in groups[name]]
        for index in range(3)
    ]
    for index, fold in enumerate(folds, start=1):
        counts = class_counts(fold)
        missing = [CLASSES[class_id] for class_id in range(1, 6) if counts[class_id] == 0]
        if missing:
            raise ValueError(f"fold {index}에 평가 양성이 없는 클래스: {missing}")
    if set().union(*(set(fold) for fold in folds)) != set(paths):
        raise ValueError("3-fold가 전체 450장을 정확히 한 번씩 포함하지 않습니다.")
    if sum(len(fold) for fold in folds) != len(paths):
        raise ValueError("fold 사이 이미지 중복이 있습니다.")
    return folds


def addverb_source_key(path: Path) -> str:
    """Roboflow 증강 hash와 출력 순번을 제거해 같은 원본 중복 선택을 막는다."""

    stem = re.sub(r"^\d+_", "", path.stem)
    return stem.split(".rf.", 1)[0]


def select_addverb_prompts(manifest: Path, per_class: int, seed: int) -> list[Path]:
    """클래스별로 화면에서 충분히 보이는 서로 다른 원본 예시를 고른다.

    각 target 클래스 박스가 화면의 약 8%를 차지하는 예시를 우선한다. 지나치게
    작거나 화면 전체를 채운 극단 예시보다 형태 특징을 안정적으로 추출하기 쉽다.
    """

    paths = list(dict.fromkeys(read_manifest(manifest)))
    candidates: dict[int, list[tuple[float, str, Path]]] = defaultdict(list)
    rng = random.Random(seed)
    rng.shuffle(paths)
    for path in paths:
        areas: dict[int, float] = defaultdict(float)
        for class_id, _, _, width, height in read_boxes(path):
            areas[class_id] = max(areas[class_id], width * height)
        for class_id, area in areas.items():
            if 0.001 <= area <= 0.70:
                # 0.08에 가까울수록 우선하되 동일 점수는 고정 shuffle 순서를 쓴다.
                candidates[class_id].append((abs(math.log(area / 0.08)), addverb_source_key(path), path))

    selected: list[Path] = []
    selected_paths: set[Path] = set()
    for class_id in range(len(CLASSES)):
        used_sources: set[str] = set()
        class_selected = 0
        for _, source_key, path in sorted(candidates[class_id], key=lambda item: item[0]):
            if source_key in used_sources:
                continue
            used_sources.add(source_key)
            if path not in selected_paths:
                selected.append(path)
                selected_paths.add(path)
            class_selected += 1
            if class_selected >= per_class:
                break
        if class_selected < per_class:
            raise ValueError(
                f"Addverb {CLASSES[class_id]} prompt가 부족합니다: {class_selected}/{per_class}"
            )
    return selected


def write_manifest(path: Path, images: list[Path]) -> None:
    path.write_text("\n".join(str(item) for item in images) + "\n", encoding="utf-8")


def write_yaml(path: Path, manifest: Path, names: dict[int, str]) -> None:
    config = {
        "path": str(path.parent.resolve()),
        "train": str(manifest.resolve()),
        "val": str(manifest.resolve()),
        "test": str(manifest.resolve()),
        "nc": len(names),
        "names": names,
    }
    path.write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )


def prepare(
    output: Path,
    folds: list[list[Path]],
    addverb: list[Path],
    names: dict[int, str],
) -> list[dict[str, Any]]:
    """각 fold의 Test와 완전히 분리된 reference/test YAML을 만든다."""

    output.mkdir(parents=True, exist_ok=True)
    fold_rows: list[dict[str, Any]] = []
    all_aihub = set().union(*(set(fold) for fold in folds))
    for fold_index, test in enumerate(folds, start=1):
        fold_dir = output / f"fold_{fold_index}"
        fold_dir.mkdir(parents=True, exist_ok=True)
        reference_aihub = sorted(all_aihub - set(test))
        reference = reference_aihub + addverb
        if set(reference) & set(test):
            raise ValueError(f"fold {fold_index} reference/test 경로 중복")
        reference_manifest = fold_dir / "reference.txt"
        test_manifest = fold_dir / "test.txt"
        write_manifest(reference_manifest, reference)
        write_manifest(test_manifest, test)
        write_yaml(fold_dir / "reference.yaml", reference_manifest, names)
        write_yaml(fold_dir / "test.yaml", test_manifest, names)
        test_counts = class_counts(test)
        reference_counts = class_counts(reference)
        fold_rows.append(
            {
                "fold": fold_index,
                "test_images": len(test),
                "test_sequences": len({sequence_name(path) for path in test}),
                "reference_aihub_images": len(reference_aihub),
                "reference_addverb_images": len(addverb),
                "reference_images": len(reference),
                "test_counts": test_counts,
                "reference_counts": reference_counts,
            }
        )

    fields = ["fold", "test_images", "test_sequences", "reference_aihub_images", "reference_addverb_images", "reference_images"]
    for name in CLASSES.values():
        fields.append(f"test_{name}")
    rows = []
    for row in fold_rows:
        flat = {key: row[key] for key in fields[:6]}
        flat.update({f"test_{CLASSES[i]}": row["test_counts"][i] for i in CLASSES})
        rows.append(flat)
    with (output / "fold_statistics.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return fold_rows


def result_summary(result: Any) -> dict[str, Any]:
    values = result.results_dict
    summary: dict[str, Any] = {
        "precision": float(values.get("metrics/precision(B)", 0.0)),
        "recall": float(values.get("metrics/recall(B)", 0.0)),
        "map50": float(values.get("metrics/mAP50(B)", 0.0)),
        "map50_95": float(values.get("metrics/mAP50-95(B)", 0.0)),
        "per_class": {},
    }
    for result_index, class_id_value in enumerate(result.box.ap_class_index):
        class_id = int(class_id_value)
        precision, recall, map50, map50_95 = result.box.class_result(result_index)
        summary["per_class"][CLASSES[class_id]] = {
            "precision": float(precision),
            "recall": float(recall),
            "map50": float(map50),
            "map50_95": float(map50_95),
        }
    return summary


def evaluate_fold(
    fold_dir: Path, weight: Path, run_root: Path, args: argparse.Namespace
) -> dict[str, Any]:
    """한 fold마다 새 YOLOE 인스턴스를 사용해 prompt 상태 누적을 막는다."""

    model = YOLOE("yoloe-26s.yaml").load(str(weight))
    result = model.val(
        data=str(fold_dir / "test.yaml"),
        split="test",
        load_vp=True,
        refer_data=str(fold_dir / "reference.yaml"),
        imgsz=args.image_size,
        batch=args.batch,
        workers=args.workers,
        device=args.device,
        conf=0.001,
        iou=0.7,
        project=str(run_root),
        name=f"fold_{fold_dir.name.split('_')[-1]}",
        exist_ok=True,
        plots=True,
        verbose=True,
    )
    return result_summary(result)


def mean_std(values: list[float]) -> tuple[float, float]:
    return statistics.mean(values), statistics.pstdev(values)


def write_report(
    path: Path,
    fold_rows: list[dict[str, Any]],
    results: list[dict[str, Any]],
    addverb_count: int,
    completed_at: str,
) -> None:
    overall = {
        key: mean_std([result[key] for result in results])
        for key in ("precision", "recall", "map50", "map50_95")
    }
    total_counts = [sum(row["test_counts"][i] for row in fold_rows) for i in CLASSES]
    lines = [
        "# YOLOE-26S AI-Hub 3-fold visual prompt 재평가",
        "",
        f"> 완료: {completed_at}  ",
        "> 학습 없음, AI-Hub 사람 검수 450장만 Test에 사용",
        "",
        "## 평가 설계",
        "",
        "- 54개 촬영 시퀀스를 3개 fold로 분리해 같은 시퀀스 reference/test 중복 0건",
        "- 각 이미지가 한 번씩 Test가 되어 총 450장 out-of-fold 평가",
        f"- 각 fold reference: 나머지 AI-Hub 약 300장 + Addverb 균형 prompt {addverb_count}장",
        "- 미검수 Active Learning 600장은 평가에서 제외",
        "- AMR은 AI-Hub 확정 양성이 0개라 평가 불가",
        "",
        "## Fold별 결과",
        "",
        "| Fold | Test 이미지 | 시퀀스 | Precision | Recall | mAP@50 | mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for row, result in zip(fold_rows, results):
        lines.append(
            f"| {row['fold']} | {row['test_images']} | {row['test_sequences']} | "
            f"{result['precision']:.4f} | {result['recall']:.4f} | "
            f"{result['map50']:.4f} | {result['map50_95']:.4f} |"
        )
    lines.extend(
        [
            f"| 평균 | 150 | 18 | {overall['precision'][0]:.4f}±{overall['precision'][1]:.4f} | "
            f"{overall['recall'][0]:.4f}±{overall['recall'][1]:.4f} | "
            f"{overall['map50'][0]:.4f}±{overall['map50'][1]:.4f} | "
            f"{overall['map50_95'][0]:.4f}±{overall['map50_95'][1]:.4f} |",
            "",
            "## 클래스별 3-fold 평균",
            "",
            "| 클래스 | 총 정답 박스 | Precision | Recall | mAP@50 | mAP@50-95 |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for class_id, class_name in CLASSES.items():
        values = [result["per_class"].get(class_name) for result in results]
        present = [value for value in values if value is not None]
        if not present:
            lines.append(f"| {class_name} | {total_counts[class_id]} | - | - | - | - |")
            continue
        metrics = {
            key: mean_std([value[key] for value in present])
            for key in ("precision", "recall", "map50", "map50_95")
        }
        lines.append(
            f"| {class_name} | {total_counts[class_id]} | "
            f"{metrics['precision'][0]:.4f}±{metrics['precision'][1]:.4f} | "
            f"{metrics['recall'][0]:.4f}±{metrics['recall'][1]:.4f} | "
            f"{metrics['map50'][0]:.4f}±{metrics['map50'][1]:.4f} | "
            f"{metrics['map50_95'][0]:.4f}±{metrics['map50_95'][1]:.4f} |"
        )
    lines.extend(
        [
            "",
            "## 해석 주의",
            "",
            "- 수치는 세 fold AP의 평균이며 450장을 한 번에 계산한 단일 AP와는 다름",
            "- visual prompt는 fine-tuning이 아니며 reference bbox 특징만 사용",
            "- AI-Hub에 AMR 정답이 없어 AMR 성능은 별도 데이터셋으로 평가해야 함",
            "- 이전 30장 결과보다 표본은 커졌지만 실제 현장 데이터 성능을 의미하지 않음",
            "",
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    output = resolve(root, args.output)
    report = resolve(root, args.report)
    weight = resolve(root, args.weight)
    aihub, names = collect_aihub(resolve(root, args.aihub_data))
    folds = build_sequence_folds(aihub, args.seed)
    addverb = select_addverb_prompts(
        resolve(root, args.addverb_train), args.addverb_per_class, args.seed
    )
    fold_rows = prepare(output, folds, addverb, names)

    print(f"AI-Hub 평가 이미지: {sum(len(fold) for fold in folds):,}장")
    print(f"Addverb prompt 이미지: {len(addverb):,}장")
    for row in fold_rows:
        counts = ", ".join(
            f"{CLASSES[i]}={row['test_counts'][i]}" for i in range(len(CLASSES))
        )
        print(
            f"fold {row['fold']}: test={row['test_images']}장/"
            f"{row['test_sequences']}시퀀스, {counts}"
        )
    if args.prepare_only:
        print(f"준비 완료: {output}")
        return 0

    results = []
    run_root = root / "runs" / "yoloe_aihub_cv3"
    for row in fold_rows:
        fold_index = row["fold"]
        print(f"\n=== YOLOE fold {fold_index}/3 평가 시작 ===", flush=True)
        result = evaluate_fold(output / f"fold_{fold_index}", weight, run_root, args)
        results.append(result)
        (output / f"fold_{fold_index}" / "metrics.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            f"fold {fold_index}: mAP@50={result['map50']:.4f}, "
            f"Recall={result['recall']:.4f}",
            flush=True,
        )

    completed_at = datetime.now().astimezone().isoformat(timespec="seconds")
    summary = {
        "experiment": "YOLOE26S_AIHUB_VISUAL_PROMPT_CV3",
        "weight": str(weight),
        "aihub_images": len(aihub),
        "folds": fold_rows,
        "addverb_prompt_images": len(addverb),
        "results": results,
        "completed_at": completed_at,
    }
    (output / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_report(report, fold_rows, results, len(addverb), completed_at)
    print(f"완료: {report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
