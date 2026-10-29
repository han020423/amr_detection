"""COCO 초기 모델에 실사와 Isaac Sim 이미지를 동시에 넣어 학습한다.

앞선 v3 실험은 '합성으로 먼저 학습한 뒤 실사로 학습'했다. 이 스크립트는
처음부터 두 데이터를 같은 Train 목록에 넣는 별개 실험이다. 실사 22,305회
노출과 기존 AI-Hub·Addverb·LOCO Validation/Test는 v3에서 그대로 가져온다.
합성 생성 과정의 ``audit``은 *합성 품질점검용* 분할일 뿐 실사 성능 평가셋이
아니므로 사용 가능한 train/audit 4,860장 모두 Train에만 넣는다.

원본 이미지와 라벨은 읽기만 한다. 결과는 새 데이터 목록·학습 run·보고서에
작성한다. 합성 추가로 epoch당 step이 늘어나므로 동일 30 epoch 비교가
동일 계산량 비교는 아니라는 제한을 보고서에 명시한다.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

import yaml

from compare_coco_synthetic_real_v3 import (
    ADDVERB_TEST,
    ADDVERB_VAL,
    COCO,
    LOCO,
    NAMES,
    OUT as REAL,
    ROOT,
    RUNS as PREVIOUS_RUNS,
    score,
)


SYNTHETIC = ROOT / "data/processed/isaac_sdg_v1_5000"
OUT = ROOT / "data/processed/final_five_coco_synthetic_mixed_v1"
RUNS = ROOT / "runs/coco_synthetic_mixed_v1"
RUN_NAME = "yolo11s_coco_real_synthetic30"
REPORT = ROOT / "reports/coco_synthetic_mixed_v1.md"


def read_lines(path: Path) -> list[str]:
    """Train의 의도적 재노출을 없애지 않고 경로를 읽는다."""
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def prepare() -> dict[str, object]:
    """합성 라벨을 확인한 뒤 원본을 복사하지 않는 새 Train 목록을 만든다.

    합성 ``audit`` 이미지를 실사 Validation으로 취급하면 모델 선택이 합성
    장면에 유리해진다. 그래서 합성 이미지는 전부 Train에만 넣고, 세 실사
    도메인의 Validation/Test 목록은 이전 공정 비교와 동일하게 고정한다.
    """
    if OUT.exists():
        raise FileExistsError(f"기존 혼합 데이터 목록을 덮어쓰지 않습니다: {OUT}")
    if not COCO.is_file():
        raise FileNotFoundError(COCO)
    real_train = read_lines(REAL / "train.txt")
    if len(real_train) != 22305 or len(set(real_train)) != 21251:
        raise ValueError("v3 실사 Train 수가 달라졌습니다")

    synthetic_config = yaml.safe_load((SYNTHETIC / "data.yaml").read_text(encoding="utf-8"))
    synthetic_names = {int(key): str(value) for key, value in synthetic_config["names"].items()}
    if synthetic_names != NAMES:
        raise ValueError(f"합성 클래스 순서가 실사와 다릅니다: {synthetic_names}")

    synthetic_images: list[str] = []
    class_counts: Counter[str] = Counter()
    split_counts: dict[str, int] = {}
    for split in ("train", "audit"):
        image_dir = SYNTHETIC / "images" / split
        label_dir = SYNTHETIC / "labels" / split
        if not image_dir.is_dir() or not label_dir.is_dir():
            raise FileNotFoundError(f"합성 이미지·라벨 폴더가 없습니다: {split}")
        images = sorted(path for path in image_dir.iterdir() if path.suffix.lower() in {".png", ".jpg", ".jpeg"})
        split_counts[split] = len(images)
        for image in images:
            label = label_dir / f"{image.stem}.txt"
            if not label.is_file():
                raise FileNotFoundError(f"합성 이미지의 라벨이 없습니다: {label}")
            for line_number, line in enumerate(label.read_text(encoding="utf-8").splitlines(), 1):
                if not line.strip():
                    continue  # 객체가 없는 합성 장면도 음성 예시로 유지한다.
                fields = line.split()
                if len(fields) != 5:
                    raise ValueError(f"YOLO 라벨 필드 오류: {label}:{line_number}")
                class_id = int(fields[0])
                coordinates = [float(value) for value in fields[1:]]
                if class_id not in NAMES or any(not 0 <= value <= 1 for value in coordinates):
                    raise ValueError(f"클래스 ID·좌표 범위 오류: {label}:{line_number}")
                if coordinates[2] <= 0 or coordinates[3] <= 0:
                    raise ValueError(f"크기가 0인 합성 박스: {label}:{line_number}")
                class_counts[NAMES[class_id]] += 1
            synthetic_images.append(str(image.resolve()))

    if split_counts != {"train": 4215, "audit": 645}:
        raise ValueError(f"합성 이미지 수가 품질점검 기록과 다릅니다: {split_counts}")
    if len(set(synthetic_images)) != len(synthetic_images):
        raise ValueError("합성 목록에 중복 경로가 있습니다")
    real_validation_and_test = [
        REAL / "data.yaml", ADDVERB_VAL, ADDVERB_TEST, LOCO / "data.yaml",
    ]
    if not all(path.is_file() for path in real_validation_and_test):
        raise FileNotFoundError("실사 평가 설정이 없습니다")
    all_eval_paths = set()
    for item in (REAL / "data.yaml", LOCO / "data.yaml", ADDVERB_VAL, ADDVERB_TEST):
        config = yaml.safe_load(item.read_text(encoding="utf-8"))
        for key in ("val", "test"):
            entry = config.get(key)
            if entry is None:
                continue
            path = Path(entry)
            if not path.is_absolute():
                path = Path(config["path"]) / path
            if path.is_file() and path.suffix.lower() == ".txt":
                all_eval_paths.update(read_lines(path))
    if set(real_train + synthetic_images) & all_eval_paths:
        raise ValueError("Train과 실사 평가 목록에 동일 경로가 있습니다")

    OUT.mkdir(parents=True)
    train = real_train + synthetic_images
    (OUT / "train.txt").write_text("\n".join(train) + "\n", encoding="utf-8")
    real_config = yaml.safe_load((REAL / "data.yaml").read_text(encoding="utf-8"))
    config = {
        "path": str(OUT),
        "train": str(OUT / "train.txt"),
        "val": real_config["val"],
        "test": real_config["test"],
        "nc": len(NAMES),
        "names": NAMES,
    }
    (OUT / "data.yaml").write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")
    summary: dict[str, object] = {
        "real_train_exposures": len(real_train),
        "real_train_unique": len(set(real_train)),
        "synthetic_usable": len(synthetic_images),
        "synthetic_split_counts": split_counts,
        "synthetic_bbox_counts": dict(class_counts),
        "mixed_train_exposures": len(train),
        "synthetic_image_fraction": len(synthetic_images) / len(train),
        "validation_and_test": "v3와 동일한 실사 전용 분할",
    }
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def train(*, mosaic: float = 0.5, seed: int = 42) -> None:
    """기준 조건으로 학습한다. 대조 실험에는 Mosaic와 seed만 명시적으로 받는다.

    인자를 생략하면 기존 혼합 실험의 설정을 그대로 사용한다. 같은 학습
    함수를 재사용하면 신규 증강 비교에서 다른 하이퍼파라미터가 실수로
    함께 바뀌는 일을 줄일 수 있다.
    """
    from ultralytics import YOLO

    run = RUNS / RUN_NAME
    if run.exists():
        raise FileExistsError(f"기존 run을 덮어쓰지 않습니다: {run}")
    if not (OUT / "data.yaml").is_file():
        raise FileNotFoundError("먼저 prepare를 실행하세요")
    model = YOLO(str(COCO))
    model.train(
        data=str(OUT / "data.yaml"), epochs=30, imgsz=640, batch=32,
        workers=4, device="0", project=str(RUNS), name=RUN_NAME,
        exist_ok=False, pretrained=True, optimizer="AdamW", lr0=0.0005,
        lrf=0.1, warmup_epochs=3.0, warmup_bias_lr=0.1,
        weight_decay=0.0005, cls_pw=0.3, cos_lr=True,
        patience=30, seed=seed, deterministic=True, amp=True, cache=False,
        save_period=1, plots=True, val=True, close_mosaic=5,
        hsv_h=0.015, hsv_s=0.5, hsv_v=0.3, degrees=0.0,
        translate=0.1, scale=0.3, shear=0.0, perspective=0.0,
        flipud=0.0, fliplr=0.5, mosaic=mosaic, mixup=0.0, verbose=True,
    )


def evaluate() -> None:
    """세 실사 Validation 평균으로 epoch를 고른 *후* 고정 Test를 평가한다."""
    run = RUNS / RUN_NAME
    checkpoints = sorted((run / "weights").glob("epoch*.pt"), key=lambda item: int(item.stem[5:]))
    if len(checkpoints) != 30:
        raise ValueError(f"30개 epoch checkpoint가 필요합니다: {len(checkpoints)}")
    with (run / "results.csv").open(encoding="utf-8-sig", newline="") as stream:
        training_rows = [{key.strip(): value for key, value in row.items()} for row in csv.DictReader(stream)]
    if len(training_rows) != 30:
        raise ValueError(f"학습 결과가 30 epoch 미만입니다: {len(training_rows)}")
    rows = []
    for epoch, checkpoint in enumerate(checkpoints, 1):
        row: dict[str, object] = {
            "epoch": epoch,
            "weight": str(checkpoint),
            "aihub": float(training_rows[epoch - 1]["metrics/mAP50(B)"]),
        }
        for domain, data in (("addverb", ADDVERB_VAL), ("loco", LOCO / "data.yaml")):
            print(f"[혼합] {domain} Validation {epoch}/30", flush=True)
            row[domain] = score(checkpoint, data, "val")["overall"]["map50"]
        row["mean_map50"] = sum(float(row[name]) for name in ("aihub", "addverb", "loco")) / 3
        rows.append(row)
    selected = max(rows, key=lambda row: float(row["mean_map50"]))
    with (run / "fair_validation.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    result = {
        "selected_epoch": selected["epoch"],
        "selected_weight": selected["weight"],
        "validation": {name: selected[name] for name in ("aihub", "addverb", "loco")},
        "validation_mean_map50": selected["mean_map50"],
        "test": {},
    }
    for domain, data in (("aihub", OUT / "data.yaml"), ("addverb", ADDVERB_TEST), ("loco", LOCO / "data.yaml")):
        print(f"[혼합] {domain} 고정 Test", flush=True)
        result["test"][domain] = score(Path(str(selected["weight"])), data, "test")
    (run / "fair_summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


def report() -> None:
    """동일 실사 Test의 직접·선행학습·혼합 경로를 비교한다."""
    prepared = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
    baseline = json.loads((PREVIOUS_RUNS / "direct_real30/fair_summary.json").read_text(encoding="utf-8"))
    pretrained = json.loads((PREVIOUS_RUNS / "synthetic_real30/fair_summary.json").read_text(encoding="utf-8"))
    mixed = json.loads((RUNS / RUN_NAME / "fair_summary.json").read_text(encoding="utf-8"))
    lines = [
        "# COCO→실사+합성 동시 혼합 학습 비교",
        "",
        "## 실험 조건",
        "",
        f"- Train: 실사 {prepared['real_train_exposures']:,}회 노출 + 합성 {prepared['synthetic_usable']:,}장 = {prepared['mixed_train_exposures']:,}회 노출",
        "- 합성 5,000장 생성 작업 중 변환·품질 필터를 통과한 4,860장 사용(기존 합성 train 4,215 + 품질점검 audit 645). 합성은 Validation/Test에 넣지 않음",
        "- 세 경로 모두 COCO YOLO11s 초기 가중치. 혼합 경로의 실사 분할·30 epoch·batch 32·640 px·AdamW·seed 42는 직접 경로와 동일",
        "- epoch는 세 실사 Validation mAP@50의 동일 가중 평균으로 선택한 뒤 고정 Test 평가",
        f"- 선택 epoch: 직접 {baseline['selected_epoch']}, 합성 선행학습 {pretrained['selected_epoch']}, 혼합 {mixed['selected_epoch']}",
        "",
        "## 고정 실사 Test",
        "",
        "| 데이터셋 | 직접 mAP@50 | 합성 선행학습 mAP@50 | 동시 혼합 mAP@50 | 혼합−직접 | 직접 mAP@50-95 | 혼합 mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for domain in ("aihub", "addverb", "loco"):
        old = baseline["test"][domain]["overall"]
        pre = pretrained["test"][domain]["overall"]
        new = mixed["test"][domain]["overall"]
        lines.append(
            f"| {domain} | {old['map50']:.4f} | {pre['map50']:.4f} | {new['map50']:.4f} | "
            f"{new['map50'] - old['map50']:+.4f} | {old['map50_95']:.4f} | {new['map50_95']:.4f} |"
        )
    lines += [
        "",
        "## 클래스별 실사 Test mAP@50",
        "",
        "| 데이터셋 | 클래스 | 직접 | 혼합 | 차이 |",
        "| --- | --- | ---: | ---: | ---: |",
    ]
    for domain in ("aihub", "addverb", "loco"):
        old_classes = baseline["test"][domain]["classes"]
        new_classes = mixed["test"][domain]["classes"]
        for name in NAMES.values():
            if name not in old_classes or name not in new_classes:
                continue
            old = old_classes[name]["map50"]
            new = new_classes[name]["map50"]
            lines.append(f"| {domain} | {name} | {old:.4f} | {new:.4f} | {new-old:+.4f} |")
    lines += [
        "",
        "## 해석 제한",
        "",
        "- 동일 epoch지만 혼합 경로는 epoch당 4,860장을 더 보므로 학습 step·계산량도 늘어난다. 개선되어도 합성 자체의 효과와 추가 계산량의 효과를 완전히 분리할 수 없다.",
        "- 한 seed만 비교했다. 실사 Test를 여러 실험에 반복 사용했으므로 작은 차이는 확정적 일반화 개선으로 보지 않는다.",
        "- 합성 품질점검 audit 645장은 독립 성능 측정용이 아니며 이 실험에서는 Train에만 사용했다.",
        "- AI-Hub에는 AMR 정답이 없고 현장 촬영 데이터도 없다. AMR 및 실제 현장 성능은 별도로 판단해야 한다.",
        "",
        "## 재현 경로",
        "",
        f"- 혼합 데이터 설정: `{OUT / 'data.yaml'}`",
        f"- 학습 요약: `{RUNS / RUN_NAME / 'fair_summary.json'}`",
    ]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "train", "evaluate", "report"))
    stage = parser.parse_args().stage
    if stage == "prepare":
        print(json.dumps(prepare(), ensure_ascii=False, indent=2))
    elif stage == "train":
        train()
    elif stage == "evaluate":
        evaluate()
    else:
        report()


if __name__ == "__main__":
    main()
