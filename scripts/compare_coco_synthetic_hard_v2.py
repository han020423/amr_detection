"""장면 균형 실사+기존 합성에 고난도 Isaac Sim v2를 추가해 비교한다.

기준 실험의 27,165회 노출과 실사 Validation/Test는 그대로 두고, 품질
검사를 통과한 고난도 합성 3,138장을 Train에만 추가한다. 합성 audit은
성능 평가셋이 아니라 생성 품질 확인용이므로 기존 실험과 동일하게 Train에
포함한다. 모델 선택은 세 실사 Validation mAP@50 평균으로만 수행한다.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import Counter
from pathlib import Path

import yaml

import compare_coco_synthetic_mixed_v1 as trainer
import compare_coco_synthetic_real_v3 as evaluator


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/processed/final_five_coco_synthetic_scene_balanced_v1"
HARD = ROOT / "data/processed/isaac_sdg_hard_v2_3300"
OUT = ROOT / "data/processed/final_five_coco_synthetic_hard_v2"
RUNS = ROOT / "runs/coco_synthetic_hard_v2"
RUN_NAME = "yolo11s_coco_scene_balanced_hard_v2_30"
REPORT = ROOT / "reports/coco_synthetic_hard_v2.md"
BASELINE_RUN = (
    ROOT
    / "runs/coco_synthetic_scene_balanced_v1"
    / "yolo11s_coco_scene_balanced30"
)
SEED = 42
NAMES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}


def read_lines(path: Path) -> list[str]:
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def read_names(path: Path) -> dict[int, str]:
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw = config["names"]
    if isinstance(raw, list):
        return {index: str(name) for index, name in enumerate(raw)}
    return {int(index): str(name) for index, name in raw.items()}


def collect_hard_images() -> tuple[list[str], dict[str, int], Counter[str]]:
    """두 품질 분할을 모두 검증하고 Train용 절대경로 목록으로 반환한다."""
    if read_names(HARD / "data.yaml") != NAMES:
        raise ValueError("고난도 합성 클래스 순서가 기준과 다릅니다")
    images: list[str] = []
    split_counts: dict[str, int] = {}
    class_counts: Counter[str] = Counter()
    for split in ("train", "audit"):
        image_dir = HARD / "images" / split
        label_dir = HARD / "labels" / split
        if not image_dir.is_dir() or not label_dir.is_dir():
            raise FileNotFoundError(f"고난도 합성 split 누락: {split}")
        split_images = sorted(
            path for path in image_dir.iterdir() if path.suffix.lower() in IMAGE_SUFFIXES
        )
        split_counts[split] = len(split_images)
        for image in split_images:
            label = label_dir / f"{image.stem}.txt"
            if not label.is_file():
                raise FileNotFoundError(label)
            for line_number, line in enumerate(
                label.read_text(encoding="utf-8").splitlines(), 1
            ):
                if not line.strip():
                    continue
                fields = line.split()
                if len(fields) != 5:
                    raise ValueError(f"YOLO 라벨 필드 오류: {label}:{line_number}")
                class_id = int(fields[0])
                values = [float(value) for value in fields[1:]]
                if class_id not in NAMES:
                    raise ValueError(f"클래스 ID 오류: {label}:{line_number}")
                if any(not 0.0 <= value <= 1.0 for value in values):
                    raise ValueError(f"좌표 범위 오류: {label}:{line_number}")
                if values[2] <= 0.0 or values[3] <= 0.0:
                    raise ValueError(f"0 크기 bbox: {label}:{line_number}")
                class_counts[NAMES[class_id]] += 1
            images.append(str(image.resolve()))
    if split_counts != {"train": 2752, "audit": 386}:
        raise ValueError(f"감사 결과와 이미지 수가 다릅니다: {split_counts}")
    if len(images) != 3138 or len(images) != len(set(images)):
        raise ValueError("고난도 합성은 중복 없는 3,138장이어야 합니다")
    return images, split_counts, class_counts


def heldout_paths(config: dict[str, object]) -> set[str]:
    """학습 목록과 겹치면 안 되는 모든 고정 실사 평가 이미지를 읽는다."""
    result: set[str] = set()
    candidates = [
        Path(str(config["val"])),
        Path(str(config["test"])),
        trainer.ADDVERB_VAL,
        trainer.ADDVERB_TEST,
        trainer.LOCO / "valid.txt",
        trainer.LOCO / "test.txt",
    ]
    for path in candidates:
        if path.suffix.lower() == ".yaml":
            nested = yaml.safe_load(path.read_text(encoding="utf-8"))
            base = Path(str(nested.get("path", path.parent)))
            for key in ("val", "test"):
                entry = nested.get(key)
                if not entry:
                    continue
                item = Path(str(entry))
                if not item.is_absolute():
                    item = base / item
                if item.is_file() and item.suffix.lower() == ".txt":
                    result.update(read_lines(item))
        elif path.is_file():
            result.update(read_lines(path))
    return result


def prepare() -> dict[str, object]:
    if OUT.exists():
        raise FileExistsError(f"기존 결과를 덮어쓰지 않습니다: {OUT}")
    source_summary = json.loads((SOURCE / "summary.json").read_text(encoding="utf-8"))
    if source_summary.get("total_exposures") != 27165:
        raise ValueError("장면 균형 기준 Train 노출 수가 바뀌었습니다")
    source = read_lines(SOURCE / "train.txt")
    if len(source) != 27165:
        raise ValueError("장면 균형 기준 train.txt가 27,165회 노출이 아닙니다")
    hard, hard_splits, hard_boxes = collect_hard_images()
    if set(source) & set(hard):
        raise ValueError("기준 Train과 고난도 합성에 중복 경로가 있습니다")

    config = yaml.safe_load((SOURCE / "data.yaml").read_text(encoding="utf-8"))
    if read_names(SOURCE / "data.yaml") != NAMES:
        raise ValueError("기준 데이터 클래스 순서가 다릅니다")
    heldout = heldout_paths(config)
    if set(source + hard) & heldout:
        raise ValueError("Train과 고정 실사 평가 이미지가 겹칩니다")

    combined = source + hard
    random.Random(SEED).shuffle(combined)
    OUT.mkdir(parents=True)
    (OUT / "train.txt").write_text("\n".join(combined) + "\n", encoding="utf-8")
    config["path"] = str(OUT)
    config["train"] = str(OUT / "train.txt")
    (OUT / "data.yaml").write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    summary: dict[str, object] = {
        "seed": SEED,
        "base_train_exposures": len(source),
        "hard_synthetic_exposures": len(hard),
        "hard_synthetic_split_counts": hard_splits,
        "hard_synthetic_bbox_counts": dict(hard_boxes),
        "total_train_exposures": len(combined),
        "hard_synthetic_fraction": len(hard) / len(combined),
        "validation_and_test": "장면 균형 기준과 동일한 실사 전용 분할",
    }
    (OUT / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def train() -> None:
    trainer.OUT, trainer.RUNS, trainer.RUN_NAME = OUT, RUNS, RUN_NAME
    trainer.train()


def evaluate() -> None:
    trainer.OUT, trainer.RUNS, trainer.RUN_NAME = OUT, RUNS, RUN_NAME
    evaluator.RUNS = RUNS
    trainer.evaluate()


def report() -> None:
    prepared = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
    baseline = json.loads((BASELINE_RUN / "fair_summary.json").read_text(encoding="utf-8"))
    current = json.loads((RUNS / RUN_NAME / "fair_summary.json").read_text(encoding="utf-8"))
    lines = [
        "# 고난도 Isaac Sim v2 추가 학습 비교",
        "",
        f"- 기준 Train {prepared['base_train_exposures']:,}회 + 고난도 합성 "
        f"{prepared['hard_synthetic_exposures']:,}장 = {prepared['total_train_exposures']:,}회 노출",
        "- 두 모델 모두 COCO YOLO11s 초기 가중치, 640px, 30 epoch, batch 32, seed 42, 동일 증강 사용",
        "- 고난도 합성은 Train에만 추가하고 모델 선택과 최종 평가는 고정 실사 분할만 사용",
        f"- 선택 epoch: 기준 {baseline['selected_epoch']}, 고난도 추가 {current['selected_epoch']}",
        "",
        "| 도메인 | 기준 Val mAP@50 | 고난도 Val mAP@50 | 기준 Test mAP@50 | 고난도 Test mAP@50 | Test 차이 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for domain in ("aihub", "addverb", "loco"):
        old = baseline["test"][domain]["overall"]["map50"]
        new = current["test"][domain]["overall"]["map50"]
        lines.append(
            f"| {domain} | {baseline['validation'][domain]:.4f} | "
            f"{current['validation'][domain]:.4f} | {old:.4f} | {new:.4f} | {new-old:+.4f} |"
        )
    lines.extend(
        [
            "",
            "## 해석 제한",
            "",
            "- 3,138장을 더 보므로 epoch당 계산량도 증가한다. 개선분에는 데이터 효과와 추가 step 효과가 함께 포함된다.",
            "- 한 seed 비교이며 실제 AMR 전면 카메라 현장 데이터가 없어 현장 일반화를 확정할 수 없다.",
            "- 고난도 합성 audit은 생성 품질검사용이었고 독립 성능평가에는 사용하지 않았다.",
            "",
            f"- 학습 설정: `{OUT / 'data.yaml'}`",
            f"- 평가 결과: `{RUNS / RUN_NAME / 'fair_summary.json'}`",
        ]
    )
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "train", "evaluate", "report"))
    stage = parser.parse_args().stage
    if stage == "prepare":
        print(json.dumps(prepare(), ensure_ascii=False, indent=2), flush=True)
    elif stage == "train":
        train()
    elif stage == "evaluate":
        evaluate()
    else:
        report()


if __name__ == "__main__":
    main()
