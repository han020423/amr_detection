"""같은 실사+합성 Train에서 YOLO11s 640 px와 960 px 입력을 비교한다.

사용자 요청에 따라 기존 혼합 학습 이미지 27,165회 노출과 COCO 초기 가중치,
30 epoch, 증강, 난수 seed, 세 실사 Validation/Test 분할을 유지한다. GPU 메모리
때문에 물리 배치는 32→16으로 줄이지만 Ultralytics의 nbs=64 축적을 통해
정상 구간의 유효 배치는 64로 맞춘다. 따라서 해상도가 주된 변경점이지만
미니배치·워밍업 구현까지 완전히 동일한 실험은 아니다.

Addverb 이미지는 원본부터 이미 640x640인 반면 LOCO·AI-Hub·Isaac 이미지는
더 큰 원본이다. 960으로 올려도 Addverb에서 사라진 세부 픽셀이 복구되지는
않으므로, Addverb person 개선을 보장하지 않는다. 원본은 읽기만 한다.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from compare_coco_synthetic_real_v3 import ADDVERB_TEST, ADDVERB_VAL, COCO, LOCO, NAMES, ROOT
from compare_coco_synthetic_mixed_v1 import OUT as DATA, RUNS as PREVIOUS_RUNS, RUN_NAME as PREVIOUS_RUN_NAME


RUNS = ROOT / "runs/coco_synthetic_mixed_resolution_v1"
RUN_NAME = "yolo11s_coco_mixed960_30"
RUN = RUNS / RUN_NAME
REPORT = ROOT / "reports/coco_synthetic_mixed_resolution_v1.md"
IMGSZ = 960
BATCH = 16


def train() -> None:
    """이미지·클래스·분할은 그대로 두고 960 px 입력으로 새 모델을 학습한다."""
    from ultralytics import YOLO

    if RUN.exists():
        raise FileExistsError(f"기존 실험을 덮어쓰지 않습니다: {RUN}")
    if not (DATA / "data.yaml").is_file() or not COCO.is_file():
        raise FileNotFoundError("기존 혼합 Train 설정 또는 COCO 가중치가 없습니다")
    model = YOLO(str(COCO))
    model.train(
        data=str(DATA / "data.yaml"), epochs=30, imgsz=IMGSZ, batch=BATCH,
        workers=4, device="0", project=str(RUNS), name=RUN_NAME,
        exist_ok=False, pretrained=True, optimizer="AdamW", lr0=0.0005,
        lrf=0.1, warmup_epochs=3.0, warmup_bias_lr=0.1,
        weight_decay=0.0005, cls_pw=0.3, cos_lr=True,
        patience=30, seed=42, deterministic=True, amp=True, cache=False,
        save_period=1, plots=True, val=True, close_mosaic=5,
        hsv_h=0.015, hsv_s=0.5, hsv_v=0.3, degrees=0.0,
        translate=0.1, scale=0.3, shear=0.0, perspective=0.0,
        flipud=0.0, fliplr=0.5, mosaic=0.5, mixup=0.0, verbose=True,
    )


def score(weight: Path, data: Path, split: str) -> dict[str, object]:
    """640 학습 모델도 똑같이 960 px로 추론해 학습 해상도 효과를 분리한다."""
    from ultralytics import YOLO

    model = YOLO(str(weight))
    if {int(index): str(name) for index, name in model.names.items()} != NAMES:
        raise ValueError(f"모델 클래스 순서가 다릅니다: {weight}")
    result = model.val(
        data=str(data), split=split, imgsz=IMGSZ, batch=BATCH,
        workers=4, device="0", plots=False, verbose=False,
        project=str(RUNS / "evaluations"), name="current", exist_ok=True,
    )
    values = result.results_dict
    overall = {
        "precision": float(values["metrics/precision(B)"]),
        "recall": float(values["metrics/recall(B)"]),
        "map50": float(values["metrics/mAP50(B)"]),
        "map50_95": float(values["metrics/mAP50-95(B)"]),
    }
    classes = {}
    for index, value in enumerate(result.box.ap_class_index):
        class_id = int(value)
        precision, recall, map50, map50_95 = result.box.class_result(index)
        classes[NAMES[class_id]] = {
            "precision": float(precision), "recall": float(recall),
            "map50": float(map50), "map50_95": float(map50_95),
        }
    speed = {key: float(value) for key, value in result.speed.items()} if result.speed else {}
    return {"overall": overall, "classes": classes, "speed_ms_per_image": speed}


def evaluate() -> None:
    """Test를 보지 않고 세 실사 Validation 평균 최고 epoch를 먼저 선택한다."""
    checkpoints = sorted((RUN / "weights").glob("epoch*.pt"), key=lambda item: int(item.stem[5:]))
    if len(checkpoints) != 30:
        raise ValueError(f"30개 checkpoint가 필요합니다: {len(checkpoints)}")
    with (RUN / "results.csv").open(encoding="utf-8-sig", newline="") as stream:
        training_rows = [{key.strip(): value for key, value in row.items()} for row in csv.DictReader(stream)]
    if len(training_rows) != 30:
        raise ValueError(f"학습 기록이 30 epoch보다 적습니다: {len(training_rows)}")
    rows = []
    for epoch, weight in enumerate(checkpoints, 1):
        row: dict[str, object] = {
            "epoch": epoch,
            "weight": str(weight),
            "aihub": float(training_rows[epoch - 1]["metrics/mAP50(B)"]),
        }
        for domain, data in (("addverb", ADDVERB_VAL), ("loco", LOCO / "data.yaml")):
            print(f"[960] {domain} Validation {epoch}/30", flush=True)
            row[domain] = score(weight, data, "val")["overall"]["map50"]
        row["mean_map50"] = sum(float(row[name]) for name in ("aihub", "addverb", "loco")) / 3
        rows.append(row)
    selected = max(rows, key=lambda row: float(row["mean_map50"]))
    with (RUN / "fair_validation.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    # 640 모델은 앞선 실험에서 실사 Validation으로 이미 선택된 epoch23을
    # 그대로 쓴다. 이번 Test 결과를 보고 epoch를 다시 고르지 않는다.
    previous = json.loads((PREVIOUS_RUNS / PREVIOUS_RUN_NAME / "fair_summary.json").read_text(encoding="utf-8"))
    previous_weight = Path(previous["selected_weight"])
    if not previous_weight.is_file():
        raise FileNotFoundError(previous_weight)
    tests = (
        ("aihub", DATA / "data.yaml"),
        ("addverb", ADDVERB_TEST),
        ("loco", LOCO / "data.yaml"),
    )
    result = {
        "selected_epoch": selected["epoch"],
        "selected_weight": selected["weight"],
        "validation": {name: selected[name] for name in ("aihub", "addverb", "loco")},
        "validation_mean_map50": selected["mean_map50"],
        "test_960_train_960_infer": {},
        "test_640_train_960_infer": {},
    }
    for domain, data in tests:
        print(f"[960 학습/960 추론] {domain} 고정 Test", flush=True)
        result["test_960_train_960_infer"][domain] = score(Path(str(selected["weight"])), data, "test")
        print(f"[640 학습/960 추론] {domain} 고정 Test", flush=True)
        result["test_640_train_960_infer"][domain] = score(previous_weight, data, "test")
    (RUN / "fair_summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


def report() -> None:
    """추론 해상도만 바꾼 효과와 학습 해상도까지 바꾼 효과를 분리해 기록한다."""
    previous = json.loads((PREVIOUS_RUNS / PREVIOUS_RUN_NAME / "fair_summary.json").read_text(encoding="utf-8"))
    current = json.loads((RUN / "fair_summary.json").read_text(encoding="utf-8"))
    lines = [
        "# 실사+합성 혼합 YOLO11s: 입력 640 vs 960",
        "",
        "## 조건",
        "",
        "- 같은 27,165회 Train 노출, COCO 초기 가중치, 30 epoch, seed42, 증강, 실사 Validation/Test 분할 사용",
        "- 960 학습은 GPU 메모리 때문에 batch16, 기존 640 학습은 batch32. Ultralytics nbs64 축적으로 정상 구간 유효 배치는 둘 다 약 64",
        "- 물리 배치와 워밍업 세부 동작은 같지 않으므로 해상도만 단독 변경한 완전한 통제 실험은 아님",
        "- 640 모델: 앞선 세 실사 Validation에서 선택한 epoch23 유지. 960 모델: 이번 960 Validation 평균으로 epoch 선택",
        f"- 960 선택 epoch: {current['selected_epoch']}",
        "- Addverb 원본은 640x640이므로 960 입력은 확대 보간. LOCO 1920x1080, AI-Hub 3840x2160, 합성 1280x800은 원본 세부정보 활용 가능",
        "",
        "## 고정 실사 Test",
        "",
        "| 데이터셋 | 640 학습/640 추론 mAP@50 | 640 학습/960 추론 | 960 학습/960 추론 | 960 학습/960 추론 mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for domain in ("aihub", "addverb", "loco"):
        first = previous["test"][domain]["overall"]
        inference_only = current["test_640_train_960_infer"][domain]["overall"]
        trained = current["test_960_train_960_infer"][domain]["overall"]
        lines.append(
            f"| {domain} | {first['map50']:.4f} | {inference_only['map50']:.4f} | "
            f"{trained['map50']:.4f} | {trained['map50_95']:.4f} |"
        )
    lines += [
        "",
        "## 클래스별 Test mAP@50",
        "",
        "| 데이터셋 | 클래스 | 640/640 | 640/960 | 960/960 |",
        "| --- | --- | ---: | ---: | ---: |",
    ]
    for domain in ("aihub", "addverb", "loco"):
        old_classes = previous["test"][domain]["classes"]
        infer_classes = current["test_640_train_960_infer"][domain]["classes"]
        new_classes = current["test_960_train_960_infer"][domain]["classes"]
        for class_name in NAMES.values():
            if class_name not in old_classes or class_name not in infer_classes or class_name not in new_classes:
                continue
            lines.append(
                f"| {domain} | {class_name} | {old_classes[class_name]['map50']:.4f} | "
                f"{infer_classes[class_name]['map50']:.4f} | {new_classes[class_name]['map50']:.4f} |"
            )
    lines += [
        "",
        "## 해석 제한",
        "",
        "- 이미 반복 확인한 고정 Test이므로 작은 점수 차이를 일반화 개선으로 단정하지 않는다. Test로 모델/임계값을 다시 선택하지 않는다.",
        "- Addverb Test의 person 정답은 한 60초 촬영 구간에 편중돼 있다. 작은 person 성능은 촬영 묶음 단위로 별도 해석한다.",
        "- 큰 입력은 추론 속도·GPU 메모리 비용도 늘린다. 현장 AMR 배포 가능 여부는 목표 장치에서 별도 측정해야 한다.",
        "",
        f"- 960 학습 run: `{RUN}`",
        f"- 선택/평가 JSON: `{RUN / 'fair_summary.json'}`",
    ]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("train", "evaluate", "report"))
    stage = parser.parse_args().stage
    if stage == "train":
        train()
    elif stage == "evaluate":
        evaluate()
    else:
        report()


if __name__ == "__main__":
    main()
