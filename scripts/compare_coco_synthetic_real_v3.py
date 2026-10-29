"""같은 실사 분할에서 COCO 직접 학습과 합성 사전학습의 기여도를 비교한다.

두 경로 모두 동일한 YOLO11s COCO 가중치에서 시작한다. ``synthetic`` 경로만
이미 완료된 COCO→합성 30 epoch checkpoint를 이어받고, 실사 학습 30 epoch의
이미지 목록·증강·난수 seed·최적화 조건은 ``direct`` 경로와 동일하게 유지한다.

LOCO의 이전 train/validation/test는 새 촬영 세션 분할 v3과 섞으면 누수가 날 수
있다. 따라서 기존 통합 train에서 LOCO 항목만 전부 빼고 v3 train을 넣는다.
Addverb와 AI-Hub는 기존 정제본의 분할을 그대로 사용한다. 원본은 수정하지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / "data/processed/final_five_addverb_aihub400_loco_full/seed_v4"
LOCO = ROOT / "data/processed/final_five_class/loco_grouped_split_v3"
OUT = ROOT / "data/processed/final_five_coco_synthetic_comparison_v3"
RUNS = ROOT / "runs/coco_synthetic_real_v3"
COCO = ROOT / "weights/pretrained/yolo11s.pt"
SYNTHETIC = ROOT / "runs/coco_synthetic_real_v2/yolo11s_coco_synthetic30/weights/best.pt"
ADDVERB_VAL = ROOT / "data/processed/final_five_no_pallet/addverb_validation/data.yaml"
ADDVERB_TEST = ROOT / "data/processed/final_five_no_pallet/addverb/data.yaml"
NAMES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}


def lines(path: Path) -> list[str]:
    """기존 YOLO 절대경로 목록에서 빈 줄만 제거한다. 반복 학습 노출은 보존한다."""
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def prepare() -> dict[str, int]:
    """비-LOCO 실사 목록은 보존하고 LOCO만 세션 분할 v3으로 교체한다.

    동일 이미지의 재노출은 기존 샘플링 정책이므로 train 안에서는 허용한다.
    반면 split 사이에는 같은 경로가 나타나면 안 되므로 집합으로 검사한다.
    """
    old_train = lines(OLD / "train.txt")
    non_loco = [item for item in old_train if "loco" not in item.lower()]
    old_loco_count = len(old_train) - len(non_loco)
    if old_loco_count != 3962:
        raise ValueError(f"기존 LOCO 항목이 예상과 다릅니다: {old_loco_count}")
    loco_train = lines(LOCO / "train.txt")
    loco_valid = lines(LOCO / "valid.txt")
    loco_test = lines(LOCO / "test.txt")
    aihub_valid = lines(OLD / "valid.txt")
    aihub_test = lines(OLD / "test.txt")
    train = non_loco + loco_train
    splits = {
        "train": set(train),
        "loco_valid": set(loco_valid),
        "loco_test": set(loco_test),
        "aihub_valid": set(aihub_valid),
        "aihub_test": set(aihub_test),
    }
    for left_name, left in splits.items():
        for right_name, right in splits.items():
            if left_name < right_name and left & right:
                raise ValueError(f"split 경로 중복: {left_name} / {right_name}")
    if len(loco_train) != 4407 or len(loco_valid) != 458 or len(loco_test) != 429:
        raise ValueError("LOCO v3 이미지 수가 보고서와 다릅니다")
    if not all(path.is_file() for path in (COCO, SYNTHETIC, ADDVERB_VAL, ADDVERB_TEST)):
        raise FileNotFoundError("초기 가중치 또는 평가 data.yaml이 없습니다")

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "train.txt").write_text("\n".join(train) + "\n", encoding="utf-8")
    # 통합 YAML의 val/test는 AI-Hub로 두고 다른 도메인은 별도 YAML로 평가한다.
    config = {
        "path": str(OUT),
        "train": str(OUT / "train.txt"),
        "val": str(OLD / "valid.txt"),
        "test": str(OLD / "test.txt"),
        "nc": 5,
        "names": NAMES,
    }
    (OUT / "data.yaml").write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")
    summary = {
        "train_exposures": len(train),
        "train_unique": len(set(train)),
        "non_loco_exposures": len(non_loco),
        "replaced_loco_exposures": old_loco_count,
        "loco_train": len(loco_train),
        "loco_valid": len(loco_valid),
        "loco_test": len(loco_test),
        "aihub_valid": len(aihub_valid),
        "aihub_test": len(aihub_test),
    }
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


def train(arm: str) -> None:
    """실사 단계만 새로 실행하며 두 경로의 초기 가중치 외 조건을 고정한다."""
    from ultralytics import YOLO

    initial = COCO if arm == "direct" else SYNTHETIC
    run_dir = RUNS / f"{arm}_real30"
    if run_dir.exists():
        raise FileExistsError(f"기존 run을 덮어쓰지 않습니다: {run_dir}")
    model = YOLO(str(initial))
    model.train(
        data=str(OUT / "data.yaml"), epochs=30, imgsz=640, batch=32,
        workers=4, device="0", project=str(RUNS), name=run_dir.name,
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
    """같은 해상도와 추론 설정으로 전체 및 클래스별 박스 지표를 계산한다."""
    from ultralytics import YOLO

    model = YOLO(str(weight))
    if {int(k): str(v) for k, v in model.names.items()} != NAMES:
        raise ValueError(f"클래스 순서가 다릅니다: {weight}")
    result = model.val(
        data=str(data), split=split, imgsz=640, batch=32,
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
    return {"overall": overall, "classes": classes}


def evaluate(arm: str) -> None:
    """Test는 보지 않고 세 Validation 평균으로 epoch를 고른 뒤 한 번만 평가한다."""
    run_dir = RUNS / f"{arm}_real30"
    weights = run_dir / "weights"
    checkpoints = sorted(weights.glob("epoch*.pt"), key=lambda p: int(p.stem[5:]))
    if len(checkpoints) != 30:
        raise ValueError(f"30개 epoch checkpoint가 필요합니다: {len(checkpoints)}")
    # 학습기는 매 epoch 동일한 AI-Hub Validation을 이미 측정해 results.csv에
    # 기록한다. 이를 재사용하면 평가 내용을 바꾸지 않고 60회의 중복 추론을 줄인다.
    with (run_dir / "results.csv").open(encoding="utf-8-sig", newline="") as stream:
        training_rows = [{key.strip(): value for key, value in row.items()} for row in csv.DictReader(stream)]
    if len(training_rows) != 30:
        raise ValueError(f"30개 학습 결과 행이 필요합니다: {len(training_rows)}")
    validation_sets = {
        "addverb": (ADDVERB_VAL, "val"),
        "loco": (LOCO / "data.yaml", "val"),
    }
    rows = []
    for epoch, weight in enumerate(checkpoints, start=1):
        row = {
            "epoch": epoch, "weight": str(weight),
            "aihub": float(training_rows[epoch - 1]["metrics/mAP50(B)"]),
        }
        for domain, (data, split) in validation_sets.items():
            print(f"[{arm}] epoch {epoch}/30 {domain} Validation", flush=True)
            row[domain] = score(weight, data, split)["overall"]["map50"]
        row["mean_map50"] = sum(row[domain] for domain in ("aihub", "addverb", "loco")) / 3
        rows.append(row)
    selected = max(rows, key=lambda row: row["mean_map50"])
    with (run_dir / "fair_validation.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    tests = {
        "aihub": (OUT / "data.yaml", "test"),
        "addverb": (ADDVERB_TEST, "test"),
        "loco": (LOCO / "data.yaml", "test"),
    }
    result = {
        "arm": arm, "selected_epoch": selected["epoch"],
        "selected_weight": selected["weight"],
        "validation": {domain: selected[domain] for domain in ("aihub", "addverb", "loco")},
        "validation_mean_map50": selected["mean_map50"],
        "test": {},
    }
    for domain, (data, split) in tests.items():
        print(f"[{arm}] {domain} 고정 Test", flush=True)
        result["test"][domain] = score(Path(selected["weight"]), data, split)
    (run_dir / "fair_summary.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")


def report() -> None:
    """두 완료 결과를 같은 평가셋끼리만 비교하고 출처·한계를 함께 기록한다."""
    direct = json.loads((RUNS / "direct_real30/fair_summary.json").read_text(encoding="utf-8"))
    synthetic = json.loads((RUNS / "synthetic_real30/fair_summary.json").read_text(encoding="utf-8"))
    prepared = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
    detail_rows = []
    result_rows = []
    for domain in ("aihub", "addverb", "loco"):
        old = direct["test"][domain]["overall"]
        new = synthetic["test"][domain]["overall"]
        result_rows.append((domain, old, new))
        for class_name in NAMES.values():
            old_class = direct["test"][domain]["classes"].get(class_name)
            new_class = synthetic["test"][domain]["classes"].get(class_name)
            if old_class is None or new_class is None:
                continue  # 해당 데이터셋에 정답 박스가 없는 클래스는 점수 비교 대상이 아니다.
            detail_rows.append({
                "domain": domain, "class": class_name,
                "direct_map50": old_class["map50"],
                "synthetic_map50": new_class["map50"],
                "delta_map50": new_class["map50"] - old_class["map50"],
            })
    csv_path = ROOT / "reports/coco_synthetic_real_v3_class_comparison.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(detail_rows[0]))
        writer.writeheader()
        writer.writerows(detail_rows)
    lines_out = [
        "# COCO→실사 vs COCO→합성→실사 공정 비교 (새 LOCO 분할)",
        "",
        "## 동일 조건",
        "",
        "- 실사 Train: 동일한 22,305회 노출(고유 이미지 21,251장); LOCO v3 Train 4,407장 포함",
        "- 실사 30 epoch, YOLO11s, 640 px, batch 32, AdamW, lr0 0.0005, seed 42",
        "- 두 경로 모두 같은 COCO 초기 가중치에서 시작. 합성 경로만 기존 합성 30 epoch best checkpoint를 중간에 사용",
        "- AI-Hub·Addverb·LOCO Validation mAP@50 동일 가중 평균으로 각 경로의 epoch 선택. Test는 선택 후 평가",
        "- LOCO v3: Train 4,407 / Validation 458 / Test 429; 평가 이미지 전부 사람 검수",
        f"- 직접 경로 선택 epoch: {direct['selected_epoch']}; 합성 경로 선택 epoch: {synthetic['selected_epoch']}",
        "",
        "## 고정 Test 결과",
        "",
        "| 데이터셋 | 직접 mAP@50 | 합성 경유 mAP@50 | 차이 | 직접 mAP@50-95 | 합성 경유 mAP@50-95 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for domain, old, new in result_rows:
        lines_out.append(
            f"| {domain} | {old['map50']:.4f} | {new['map50']:.4f} | "
            f"{new['map50'] - old['map50']:+.4f} | {old['map50_95']:.4f} | {new['map50_95']:.4f} |"
        )
    lines_out += [
        "",
        "## 해석 제한",
        "",
        "- 합성 경로는 실사 30 epoch 전에 합성 30 epoch를 더 학습하므로 총 계산량은 동일하지 않다.",
        "- 한 난수 seed의 비교이며 반복 실험의 오차 범위는 아직 측정하지 않았다.",
        "- AI-Hub에는 AMR 정답이 없으므로 AMR 성능은 Addverb에서 판단한다.",
        "- 실제 운영 현장 데이터가 없어 현장 성능을 보장하지 않는다.",
        "- 클래스별 차이는 `reports/coco_synthetic_real_v3_class_comparison.csv`를 참고한다.",
        "",
        "## 재현 경로",
        "",
        f"- 통합 데이터: `{OUT / 'data.yaml'}`",
        f"- 실사 데이터 통계: `{OUT / 'summary.json'}`",
        f"- 직접 경로: `{RUNS / 'direct_real30/fair_summary.json'}`",
        f"- 합성 경로: `{RUNS / 'synthetic_real30/fair_summary.json'}`",
        "",
        f"실사 학습 항목 검증: {prepared['train_exposures']:,}개 노출, {prepared['train_unique']:,}개 고유 이미지.",
    ]
    (ROOT / "reports/coco_synthetic_real_v3_comparison.md").write_text(
        "\n".join(lines_out) + "\n", encoding="utf-8"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "train", "evaluate", "report"))
    parser.add_argument("--arm", choices=("direct", "synthetic"))
    args = parser.parse_args()
    if args.stage == "prepare":
        print(json.dumps(prepare(), ensure_ascii=False, indent=2))
    elif args.stage == "report":
        report()
    else:
        if args.arm is None:
            parser.error("train/evaluate에는 --arm이 필요합니다")
        if args.stage == "train":
            train(args.arm)
        else:
            evaluate(args.arm)


if __name__ == "__main__":
    main()
