"""기존 실사+합성 학습에서 장면 노출 비중만 바꿔 비교한다.

검수 300장/150장 라벨은 아직 채택 여부가 결정되지 않았으므로 이 실험에
섞지 않는다. 실사·합성 이미지와 라벨 파일도 수정하지 않고, 새 Train 목록만
만든다. 합성 4,860장, 실사 총 노출 22,305회, 평가 분할 및 학습 조건을
기준 모델과 동일하게 유지한다. 따라서 차이는 실사 샘플링뿐이다.

Addverb에는 같은 원본 장면을 밝기·색상 등으로 바꾼 파생 이미지가 많다.
로컬 처리본 파일명의 원본 키를 사용해 이를 묶되, 키가 모호한 숫자 파일명은
서로 다른 장면일 수 있으므로 묶지 않는다. AI-Hub와 LOCO는 라벨 정책 및
영상 계보가 달라 이번 실험에서 이미지 선정 방식을 바꾸지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

import yaml

import compare_coco_synthetic_mixed_v1 as baseline


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data/processed/final_five_coco_synthetic_mixed_v1"
OUT = ROOT / "data/processed/final_five_coco_synthetic_scene_balanced_v1"
RUNS = ROOT / "runs/coco_synthetic_scene_balanced_v1"
RUN_NAME = "yolo11s_coco_scene_balanced30"
REPORT = ROOT / "reports/coco_synthetic_scene_balanced_v1.md"
SEED = 42
REPLACEMENTS = 700
NAMES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}
PREFIX = re.compile(r"^[0-9a-f]{12}_[0-9]{6}_", re.IGNORECASE)
ROBOFLOW = re.compile(r"\.rf\.[0-9a-f]+$", re.IGNORECASE)
TIMESTAMP = re.compile(r"\d{16,20}_camera\d+", re.IGNORECASE)


def image_kind(image: str) -> str:
    """이미지 출처를 경로·파일명에서 확인한다. 미확인 출처는 조용히 섞지 않는다."""
    lower = image.lower().replace("/", "\\")
    if "isaac_sdg_v1_5000" in lower:
        return "synthetic"
    if "loco_all_5593_pool_v1" in lower:
        return "loco"
    if "aihub__" in lower or "final_five_addverb_aihub400" in lower:
        return "aihub"
    if "final_five_no_pallet_addverb_full" in lower:
        return "addverb"
    raise ValueError(f"알 수 없는 Train 출처: {image}")


def source_key(image: str) -> str:
    """Addverb 파생 파일의 원본 키를 얻는다. 모호한 키는 이미지별로 분리한다."""
    stem = Path(image).stem
    stem = PREFIX.sub("", stem)
    stem = ROBOFLOW.sub("", stem)
    # 시간·카메라 키는 실제 촬영 프레임 계보가 남아 있어 그룹화 가능하다.
    # 숫자만 있는 Roboflow 파일명은 서로 다른 영상에서 재사용되기도 한다.
    if TIMESTAMP.search(stem) or re.search(r"(?:^|_)p?ff?rame_\d+", stem, re.I):
        return stem
    return f"ambiguous:{Path(image).name}"


def label_path(image: str) -> Path:
    """원본/정제본의 YOLO 관례(images→labels)대로 라벨 위치를 찾는다."""
    path = Path(image)
    parts = list(path.parts)
    positions = [i for i, part in enumerate(parts) if part.lower() == "images"]
    if len(positions) != 1:
        raise ValueError(f"images 폴더를 유일하게 찾을 수 없습니다: {image}")
    parts[positions[0]] = "labels"
    return Path(*parts).with_suffix(".txt")


def classes(image: str, cache: dict[str, frozenset[int]]) -> frozenset[int]:
    """박스 개수가 아닌 클래스 존재 여부로 희소 장면을 판단한다."""
    if image not in cache:
        label = label_path(image)
        if not label.is_file():
            raise FileNotFoundError(label)
        found: set[int] = set()
        for number, line in enumerate(label.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            fields = line.split()
            if len(fields) != 5 or not fields[0].isdigit():
                raise ValueError(f"YOLO 라벨 형식 오류: {label}:{number}")
            class_id = int(fields[0])
            if class_id not in NAMES:
                raise ValueError(f"클래스 ID 오류: {label}:{number}")
            found.add(class_id)
        cache[image] = frozenset(found)
    return cache[image]


def select_real(real: list[str]) -> tuple[list[str], dict[str, object]]:
    """반복 장면의 노출을 희소 AMR/cart 장면으로 옮긴다.

    첫 단계에서 정확히 같은 경로의 중복 노출을 제거한다. 추가 제거는
    AMR/cart가 없는 Addverb 원본 키 그룹에서만 수행하며 원본 키마다 한 장은
    남긴다. 빈자리는 AMR/cart 이미지로 채우되, 같은 파일을 최대 3회,
    같은 원본 키를 최대 12회 노출해 한 장면에 과하게 치우치지 않게 한다.
    """
    rng = random.Random(SEED)
    label_cache: dict[str, frozenset[int]] = {}
    original = Counter(real)
    if len(real) != 22305 or len(original) != 21251:
        raise ValueError("기준 실사 Train 목록의 수가 바뀌었습니다")
    kind_counts = Counter(image_kind(path) for path in real)
    group_of = {path: source_key(path) for path in original if image_kind(path) == "addverb"}
    group_images: dict[str, list[str]] = defaultdict(list)
    for path, group in group_of.items():
        group_images[group].append(path)
    baseline_groups = Counter(group_of[path] for path in real if path in group_of)

    selected = Counter(original)
    # AI-Hub 반복 노출은 기존 데이터셋 간 비중을 유지하려고 보존한다.
    # Addverb 동일 파일 재노출만 먼저 다른 Addverb 장면에 양보한다.
    exact_removed = 0
    for path in sorted(selected):
        if image_kind(path) == "addverb" and selected[path] > 1:
            exact_removed += selected[path] - 1
            selected[path] = 1
    if exact_removed > REPLACEMENTS:
        raise ValueError("제거 예산보다 정확 중복 노출이 많습니다")

    # 비희소 Addverb 그룹에서 파생 이미지가 여러 장일 때만 추가로 줄인다.
    # 같은 그룹의 AMR/cart 라벨이 하나라도 있으면 잘못된 음성 표본으로
    # 학습시키지 않도록 그 그룹 전체를 제거 후보에서 제외한다.
    protected = {
        group for group, paths in group_images.items()
        if any(classes(path, label_cache) & {0, 1} for path in paths)
    }
    removable: list[tuple[int, str]] = []
    for group, paths in group_images.items():
        if group in protected or len(paths) < 2:
            continue
        # 그룹마다 최소 한 이미지는 남긴다. 더 반복된 그룹부터 줄인다.
        ordered = sorted(paths)
        rng.shuffle(ordered)
        removable.extend((len(paths), path) for path in ordered[1:])
    removable.sort(key=lambda item: (-item[0], item[1]))
    extra_needed = REPLACEMENTS - exact_removed
    if len(removable) < extra_needed:
        raise ValueError(f"안전한 Addverb 제거 후보 부족: {len(removable)} < {extra_needed}")
    for _, path in removable[:extra_needed]:
        selected[path] -= 1

    # Addverb 실사에서 희소 클래스를 실제로 가진 프레임만 증량한다.
    # 원래 영상에서 다른 프레임/원본 키를 우선하므로 단일 프레임 복제를 피한다.
    candidates: dict[int, list[str]] = {
        cls: sorted(
            path for path in original
            if image_kind(path) == "addverb" and cls in classes(path, label_cache)
        )
        for cls in (0, 1)
    }
    if min(map(len, candidates.values())) == 0:
        raise ValueError("Addverb AMR/cart 후보가 없습니다")
    group_exposure = Counter(
        {group: sum(selected[path] for path in paths) for group, paths in group_images.items()}
    )
    added = Counter()
    for index in range(REPLACEMENTS):
        cls = index % 2  # AMR와 cart 목표 노출을 동일하게 추가한다.
        eligible = [
            path for path in candidates[cls]
            if selected[path] < 3 and group_exposure[group_of[path]] < 12
        ]
        if not eligible:
            raise ValueError(
                f"클래스 {NAMES[cls]}의 서로 다른 장면이 부족합니다: "
                f"추가 진행 {index}/{REPLACEMENTS}, 후보 이미지 {len(candidates[cls])}"
            )
        minimum = min((group_exposure[group_of[path]], selected[path]) for path in eligible)
        smallest = [
            path for path in eligible
            if (group_exposure[group_of[path]], selected[path]) == minimum
        ]
        path = rng.choice(smallest)
        selected[path] += 1
        group_exposure[group_of[path]] += 1
        added[NAMES[cls]] += 1

    # 기준 목록의 순서와 무관하게 결정적 난수 순서로 섞는다. 한 epoch의
    # 초반에 Addverb, 후반에 합성이 몰리는 현상도 방지한다.
    result = [path for path, count in sorted(selected.items()) for _ in range(count)]
    rng.shuffle(result)
    if len(result) != len(real):
        raise AssertionError("실사 학습 노출 수가 변했습니다")
    if Counter(image_kind(path) for path in result) != kind_counts:
        raise AssertionError("실사 데이터셋별 노출 수가 변했습니다")
    new_groups = Counter(group_of[path] for path in result if path in group_of)
    summary: dict[str, object] = {
        "seed": SEED,
        "real_exposures": len(real),
        "real_unique_before": len(original),
        "real_unique_after": len(set(result)),
        "removed_exact_reexposures": exact_removed,
        "removed_common_group_variants": extra_needed,
        "added_exposures": dict(added),
        "source_group_count": len(group_images),
        "addverb_groups_over_12_before": sum(count > 12 for count in baseline_groups.values()),
        "addverb_groups_over_12_after": sum(count > 12 for count in new_groups.values()),
        "source_counts": dict(kind_counts),
        "class_image_exposures_before": {
            NAMES[cls]: sum(count for path, count in original.items() if cls in classes(path, label_cache))
            for cls in NAMES
        },
        "class_image_exposures_after": {
            NAMES[cls]: sum(count for path, count in selected.items() if cls in classes(path, label_cache))
            for cls in NAMES
        },
    }
    return result, summary


def prepare() -> dict[str, object]:
    """평가 목록·원본을 건드리지 않고 새 절대경로 Train 목록만 만든다."""
    if OUT.exists():
        raise FileExistsError(f"기존 실험을 덮어쓰지 않습니다: {OUT}")
    original = baseline.read_lines(SOURCE / "train.txt")
    real = [path for path in original if image_kind(path) != "synthetic"]
    synthetic = [path for path in original if image_kind(path) == "synthetic"]
    if len(real) != 22305 or len(synthetic) != 4860:
        raise ValueError("기준 혼합 데이터 수가 달라졌습니다")
    new_real, summary = select_real(real)
    evaluation = yaml.safe_load((SOURCE / "data.yaml").read_text(encoding="utf-8"))
    heldout = set()
    for path in (Path(evaluation["val"]), Path(evaluation["test"]), baseline.ADDVERB_VAL,
                 baseline.ADDVERB_TEST, baseline.LOCO / "valid.txt", baseline.LOCO / "test.txt"):
        if path.suffix == ".yaml":
            config = yaml.safe_load(path.read_text(encoding="utf-8"))
            for key in ("val", "test"):
                item = Path(config[key])
                if item.suffix == ".txt":
                    heldout.update(baseline.read_lines(item))
        elif path.suffix == ".txt":
            heldout.update(baseline.read_lines(path))
    if set(new_real + synthetic) & heldout:
        raise ValueError("학습과 평가 목록에 동일 이미지가 있습니다")
    combined = new_real + synthetic
    random.Random(SEED).shuffle(combined)
    OUT.mkdir(parents=True)
    (OUT / "train.txt").write_text("\n".join(combined) + "\n", encoding="utf-8")
    evaluation["path"] = str(OUT)
    evaluation["train"] = str(OUT / "train.txt")
    (OUT / "data.yaml").write_text(
        yaml.safe_dump(evaluation, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    summary["synthetic_exposures"] = len(synthetic)
    summary["total_exposures"] = len(combined)
    (OUT / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def report() -> None:
    """세 도메인 결과와 한계점을 기준 모델에 나란히 기록한다."""
    current = json.loads((RUNS / RUN_NAME / "fair_summary.json").read_text(encoding="utf-8"))
    old = json.loads((ROOT / "runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/fair_summary.json").read_text(encoding="utf-8"))
    data = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
    lines = [
        "# 실사 장면 노출 균형 실험", "",
        "- 기준 모델과 동일: COCO YOLO11s, 640px, 30 epoch, batch 32, seed 42, 합성 4,860장, 실사 22,305회 노출, 평가 분할.",
        "- 차이: Addverb의 중복/흔한 파생 장면 700회 노출을 Addverb AMR·cart 장면에 재배분. 이미지·라벨 원본 불변.",
        f"- 정확 동일 경로 재노출 제거 {data['removed_exact_reexposures']:,}회, 비희소 Addverb 파생 이미지 축소 {data['removed_common_group_variants']:,}회.",
        "- 이전 300장/150장 CVAT 검수 라벨은 이 실험에 미반영.",
        f"- 기준 선택 epoch {old['selected_epoch']}, 새 모델 선택 epoch {current['selected_epoch']}: 세 실사 Validation mAP@50 평균 기준.",
        "", "| 도메인 | 기준 Val mAP@50 | 신규 Val mAP@50 | 기준 Test mAP@50 | 신규 Test mAP@50 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for domain in ("aihub", "addverb", "loco"):
        lines.append(
            f"| {domain} | {old['validation'][domain]:.4f} | {current['validation'][domain]:.4f} | "
            f"{old['test'][domain]['overall']['map50']:.4f} | {current['test'][domain]['overall']['map50']:.4f} |"
        )
    lines.extend(["", "| 도메인 | 클래스 | 기준 Test mAP@50 | 신규 Test mAP@50 |", "| --- | --- | ---: | ---: |"])
    for domain in ("aihub", "addverb", "loco"):
        for name in NAMES.values():
            a = old["test"][domain]["classes"].get(name)
            b = current["test"][domain]["classes"].get(name)
            if a and b:
                lines.append(f"| {domain} | {name} | {a['map50']:.4f} | {b['map50']:.4f} |")
    old_test_mean = sum(old["test"][domain]["overall"]["map50"] for domain in ("aihub", "addverb", "loco")) / 3
    new_test_mean = sum(current["test"][domain]["overall"]["map50"] for domain in ("aihub", "addverb", "loco")) / 3
    old_amr = old["test"]["addverb"]["classes"]["AMR"]["map50"]
    new_amr = current["test"]["addverb"]["classes"]["AMR"]["map50"]
    old_cart = old["test"]["addverb"]["classes"]["cart"]["map50"]
    new_cart = current["test"]["addverb"]["classes"]["cart"]["map50"]
    lines.extend([
        "", "## 결론", "",
        f"- 세 Validation 평균 mAP@50: {old['validation_mean_map50']:.4f} → "
        f"{current['validation_mean_map50']:.4f} "
        f"({current['validation_mean_map50'] - old['validation_mean_map50']:+.4f}).",
        f"- 세 고정 Test 평균 mAP@50: {old_test_mean:.4f} → {new_test_mean:.4f} "
        f"({new_test_mean - old_test_mean:+.4f}).",
        f"- Addverb cart는 {old_cart:.4f} → {new_cart:.4f}로 올랐으나 "
        f"AMR은 {old_amr:.4f} → {new_amr:.4f}로 하락.",
        "- 전체 모델 교체는 보류하고 기존 혼합 모델을 유지한다. "
        "희소 클래스 재노출만으로 전반적인 일반화 성능이 개선됐다는 근거는 없다.",
    ])
    lines.extend([
        "", "## 해석 제한", "",
        "- 한 seed의 비교이며, 반복 사용한 Test의 작은 차이는 현장 일반화 개선을 입증하지 않는다.",
        "- 샘플링 변경으로 기준 모델과 epoch당 노출 수는 같지만 이미지 종류와 일부 원본의 재노출 횟수가 다르다.",
        "- AI-Hub/LOCO에는 AMR 정답이 없어 해당 도메인에서 AMR 성능을 판단할 수 없다.",
        "- 실제 AMR 카메라 현장 데이터는 평가에 없고 Hailo-10H 성능도 별도 확인이 필요하다.",
        "", f"- 학습 목록: `{OUT / 'train.txt'}`",
        f"- 평가 결과: `{RUNS / RUN_NAME / 'fair_summary.json'}`",
    ])
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "train", "evaluate", "report"))
    stage = parser.parse_args().stage
    if stage == "prepare":
        print(json.dumps(prepare(), ensure_ascii=False, indent=2), flush=True)
    elif stage == "train":
        baseline.OUT, baseline.RUNS, baseline.RUN_NAME = OUT, RUNS, RUN_NAME
        baseline.train()
    elif stage == "evaluate":
        baseline.OUT, baseline.RUNS, baseline.RUN_NAME = OUT, RUNS, RUN_NAME
        # 원래 평가 함수는 자기 모듈의 RUNS 전역값을 출력 경로로 사용한다.
        # 신규 실험의 추론 산출물이 과거 run 폴더에 기록되지 않게 분리한다.
        import compare_coco_synthetic_real_v3 as previous

        previous.RUNS = RUNS
        baseline.evaluate()
    else:
        report()


if __name__ == "__main__":
    main()
