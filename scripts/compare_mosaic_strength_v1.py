"""최고 모델과 같은 데이터에서 Mosaic 확률 0.5/0.2를 비교한다.

    두 실험은 동일한 COCO YOLO11s 가중치에서 시작한다. 이미지/라벨,
    학습 노출 횟수, 640px, 30 epoch, seed 43과 나머지 설정을 맞추고
    Mosaic 확률만 바꾼다. 이전 seed 42 모델은 별도 참고 결과다.
    각 실험의 checkpoint는 세 실사 Validation mAP@50 평균으로 고른다.
    원본 및 기존 모델은 수정하지 않고 신규 run/보고서에 결과를 저장한다.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import os
from collections import Counter
from pathlib import Path

import yaml

import compare_coco_synthetic_mixed_v1 as baseline
import compare_coco_synthetic_real_v3 as scoring


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed/final_five_coco_synthetic_mixed_v1"
RUNS = ROOT / "runs/mosaic_strength_v1"
REPORT = ROOT / "reports/mosaic_strength_v1.md"
METRICS = ROOT / "reports/mosaic_strength_v1_metrics.csv"
SEED = 43
ARMS = {"control": 0.5, "weak": 0.2}
PRIOR = ROOT / "runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/fair_summary.json"


def digest(path: Path) -> str:
    """파일 내용의 해시로 입력 변경을 감지해 두 실험의 조건을 고정한다."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def normalized(path: str) -> str:
    """Windows 경로의 대소문자와 구분자를 통일해 분할 간 경로 중복을 확인한다."""
    return os.path.normcase(str(Path(path).resolve()))


def kind(path: str) -> str:
    """혼합 폴더의 AI-Hub 이미지를 Addverb로 잘못 집계하지 않도록 파일명도 확인한다."""
    value = path.lower()
    if "isaac_sdg_v1_5000" in value:
        return "synthetic"
    if "loco_all_5593_pool_v1" in value:
        return "loco"
    if "aihub__" in value or "final_five_addverb_aihub400" in value:
        return "aihub"
    if "final_five_no_pallet_addverb_full" in value:
        return "addverb"
    raise ValueError(f"이미지 출처 미확인: {path}")


def label_path(image: Path) -> Path:
    parts = list(image.parts)
    positions = [i for i, part in enumerate(parts) if part.lower() == "images"]
    if len(positions) != 1:
        raise ValueError(f"YOLO images/labels 대응 폴더 확인 실패: {image}")
    parts[positions[0]] = "labels"
    return Path(*parts).with_suffix(".txt")


def inputs() -> dict[str, object]:
    """학습/평가 목록과 라벨 해시를 기록해 두 실험의 데이터 동일성을 보장한다.

    Test 라벨 읽기는 무결성 확인용이다. 증강 설정이나 epoch 선택에는 Test
    성능을 사용하지 않는다. 합성 audit는 품질 점검 분할이므로 Train에만
    포함되며, 성능 평가는 AI-Hub/Addverb/LOCO 실사로 각각 진행한다.
    """
    specs = {
        "aihub": DATA / "data.yaml",
        "addverb_val": baseline.ADDVERB_VAL,
        "addverb_test": baseline.ADDVERB_TEST,
        "loco": baseline.LOCO / "data.yaml",
    }
    files = {str(path): digest(path) for path in specs.values()}
    files[str(baseline.COCO)] = digest(baseline.COCO)
    groups: dict[str, list[str]] = {}
    for domain, config_path in specs.items():
        config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        if {int(k): str(v) for k, v in config["names"].items()} != baseline.NAMES:
            raise ValueError(f"클래스 순서 불일치: {config_path}")
        keys = {"aihub": ("train", "val", "test"), "addverb_val": ("val",),
                "addverb_test": ("test",), "loco": ("val", "test")}[domain]
        for split in keys:
            item = Path(config[split])
            if not item.is_absolute():
                item = Path(config["path"]) / item
            files[str(item)] = digest(item)
            groups[f"{domain}_{split}"] = baseline.read_lines(item)
    train = groups["aihub_train"]
    unique = {normalized(path): Path(path) for values in groups.values() for path in values}
    train_set = {normalized(path) for path in train}
    heldout_sets = {key: {normalized(path) for path in values}
                    for key, values in groups.items() if key != "aihub_train"}
    for key, values in heldout_sets.items():
        if train_set & values:
            raise ValueError(f"Train/평가 경로 중복: {key}")
    for left, left_set in heldout_sets.items():
        for right, right_set in heldout_sets.items():
            if left < right and left_set & right_set:
                raise ValueError(f"평가 분할 경로 중복: {left}/{right}")
    label_hash = hashlib.sha256()
    for key, path in sorted(unique.items()):
        if not path.is_file():
            raise FileNotFoundError(path)
        label = label_path(path)
        if not label.is_file():
            raise FileNotFoundError(label)
        label_hash.update(key.encode("utf-8"))
        label_hash.update(label.read_bytes())
    exposures = Counter(kind(path) for path in train)
    unique_train = {normalized(path): path for path in train}
    counts = Counter(kind(path) for path in unique_train.values())
    if exposures != {"addverb": 16570, "aihub": 1328, "loco": 4407, "synthetic": 4860}:
        raise ValueError(f"기준 데이터 수가 바뀌었습니다: {exposures}")
    return {
        "files_sha256": files,
        "all_labels_sha256": label_hash.hexdigest(),
        "train_exposures": len(train), "train_unique": len(unique_train),
        "domain_exposures": dict(exposures), "domain_unique": dict(counts),
        "heldout_counts": {key: len(values) for key, values in groups.items() if key != "aihub_train"},
        "seed": SEED, "mosaic_probabilities": ARMS,
        "albumentations_installed": importlib.util.find_spec("albumentations") is not None,
    }


def prepare() -> None:
    """실험 계획과 입력을 저장한다. 재실행 시 입력이 같을 때만 이어간다."""
    value = inputs()
    RUNS.mkdir(parents=True, exist_ok=True)
    target = RUNS / "preflight.json"
    if target.exists():
        previous = json.loads(target.read_text(encoding="utf-8"))
        if previous != value:
            raise ValueError("대조 실험 입력이 변경됐습니다. preflight.json을 확인하세요")
    else:
        target.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in value.items() if not k.endswith("sha256")}, ensure_ascii=False, indent=2), flush=True)


def configure(arm: str) -> Path:
    baseline.OUT = DATA
    baseline.RUNS = RUNS
    baseline.RUN_NAME = f"yolo11s_mosaic{int(ARMS[arm] * 100):02d}_seed{SEED}_30"
    scoring.RUNS = RUNS / arm
    return RUNS / baseline.RUN_NAME


def train(arm: str) -> None:
    """두 모델은 COCO부터 새로 학습한다. 기존 최고 모델의 추가 학습이 아니다."""
    if inputs() != json.loads((RUNS / "preflight.json").read_text(encoding="utf-8")):
        raise ValueError("학습 직전 데이터/라벨/환경이 변경됐습니다")
    directory = configure(arm)
    if directory.exists():
        raise FileExistsError(f"기존 run을 덮어쓰지 않습니다: {directory}")
    print(f"[TRAIN] {arm}, seed={SEED}, mosaic={ARMS[arm]}", flush=True)
    baseline.train(mosaic=ARMS[arm], seed=SEED)


def evaluate(arm: str) -> None:
    """동일 Validation 선택 절차를 재사용하고 신규 평가 출력 경로를 분리한다."""
    directory = configure(arm)
    if (directory / "fair_summary.json").is_file():
        print(f"[EVALUATE] 기존 완료 결과 재사용: {arm}", flush=True)
        return
    baseline.evaluate()


def report() -> None:
    """seed 43 대조 실험과 이전 seed 42 결과를 구분해 전체/클래스 지표를 저장한다."""
    results = {"prior_seed42": json.loads(PRIOR.read_text(encoding="utf-8"))}
    for arm in ARMS:
        results[arm] = json.loads((configure(arm) / "fair_summary.json").read_text(encoding="utf-8"))
    rows = []
    for arm, result in results.items():
        for domain in ("aihub", "addverb", "loco"):
            for name, metrics in {"all": result["test"][domain]["overall"], **result["test"][domain]["classes"]}.items():
                rows.append({"experiment": arm, "domain": domain, "class": name,
                             "selected_epoch": result["selected_epoch"], **metrics})
    with METRICS.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    lines = ["# Mosaic 강도 대조 실험", "",
             "- 데이터: 기존 최고 모델의 실사+합성 통합본. Train 27,165회 노출(고유 26,111장).",
             "- seed 43의 COCO YOLO11s, 640px, 30 epoch, batch32. 확률 0.5와 0.2만 변경하고 나머지 조건은 동일.",
             "- 기존 seed 42 최고 모델은 참고 결과로 표시하며, Mosaic 효과는 같은 seed 43의 두 모델을 비교해 판단.",
             "- 세 실사 Validation mAP@50 평균으로 각각 checkpoint를 선택한 뒤 고정 Test 평가.",
             "- 기존 300장/150장 검수본 및 장면 재배분본은 사용하지 않음.", "",
             "| Test | 기존 seed42 | Mosaic 0.5 seed43 | Mosaic 0.2 seed43 | 0.2−0.5 |",
             "| --- | ---: | ---: | ---: | ---: |"]
    for domain in ("aihub", "addverb", "loco"):
        numbers = [results[arm]["test"][domain]["overall"]["map50"] for arm in results]
        lines.append(f"| {domain} | {numbers[0]:.4f} | {numbers[1]:.4f} | {numbers[2]:.4f} | {numbers[2] - numbers[1]:+.4f} |")
    lines.extend(["", "| Test | 클래스 | 기존 seed42 | Mosaic 0.5 seed43 | Mosaic 0.2 seed43 |", "| --- | --- | ---: | ---: | ---: |"])
    for domain in ("aihub", "addverb", "loco"):
        for name in baseline.NAMES.values():
            if not all(name in value["test"][domain]["classes"] for value in results.values()):
                continue
            values = [result["test"][domain]["classes"][name]["map50"] for result in results.values()]
            lines.append(f"| {domain} | {name} | {values[0]:.4f} | {values[1]:.4f} | {values[2]:.4f} |")
    lines.extend(["", "## 선택 및 해석", ""])
    for arm, result in results.items():
        lines.append(f"- {arm}: 선택 epoch {result['selected_epoch']}, Validation 평균 {result['validation_mean_map50']:.4f}, 가중치 `{result['selected_weight']}`.")
    delta = results["weak"]["validation_mean_map50"] - results["control"]["validation_mean_map50"]
    lines.extend([f"- Mosaic 약화에 따른 Validation 평균 변화: {delta:+.4f}.",
                  "- seed 43 한 쌍의 비교다. 기존 seed 42와 seed 43의 차이만으로 무작위 변동의 전체 범위를 추정할 수는 없다.",
                  "- Test는 과거 실험에도 반복 사용됐으며, 현장 AMR 카메라의 독립 평가셋은 없다.",
                  f"- 입력 무결성/구성: `{RUNS / 'preflight.json'}`", f"- 클래스별 지표 CSV: `{METRICS}`", ""])
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    print(f"[COMPLETE] {REPORT}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "train", "evaluate", "report", "all"))
    parser.add_argument("--arm", choices=tuple(ARMS))
    args = parser.parse_args()
    if args.stage in ("train", "evaluate") and args.arm is None:
        parser.error("--arm이 필요합니다")
    if args.stage == "prepare":
        prepare()
    elif args.stage == "train":
        train(args.arm)
    elif args.stage == "evaluate":
        evaluate(args.arm)
    elif args.stage == "report":
        report()
    else:
        prepare()
        for arm in ARMS:
            train(arm)
        for arm in ARMS:
            evaluate(arm)
        report()


if __name__ == "__main__":
    main()
