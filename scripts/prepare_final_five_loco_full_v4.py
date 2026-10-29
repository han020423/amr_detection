"""기존 5-class 통합 학습셋의 LOCO 부분을 전체 검수본으로 교체한다.

이 스크립트는 이미지나 라벨 파일을 복사·수정하지 않고, 학습에 사용할 절대경로
목록(`train.txt`)만 새로 만든다. 따라서 Addverb·AI-Hub·LOCO 원본과 이미 만들어진
정제본은 그대로 보존된다.

교체가 필요한 이유는 기존 통합셋에 LOCO 수동 검수본 858장만 들어 있었기 때문이다.
새 LOCO 정제본은 3,962장으로, 사람이 직접 검수한 cart/person과 원본에서 유지한
forklift/pallet_truck(palletjack으로 통합)을 함께 포함한다. 탐지 대상이 없는 2,010장도
hard negative로 모두 남겨 LOCO의 실제 주행 배경에서 발생하는 오탐을 줄이도록 한다.
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import Counter
from pathlib import Path

import yaml


CLASSES = {0: "AMR", 1: "cart", 2: "forklift", 3: "palletjack", 4: "person"}


def parse_args() -> argparse.Namespace:
    """기본 v4와 Addverb cart 균형 보정본을 같은 절차로 재현한다."""

    parser = argparse.ArgumentParser(description="LOCO 전체 검수본 5-class 통합")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/final_five_addverb_aihub400_loco_full/seed_v4"),
    )
    parser.add_argument(
        "--addverb-cart-extra-repeats",
        type=int,
        default=0,
        help="Addverb cart 양성 이미지를 기본 1회 외에 추가 노출할 횟수",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("reports/final_five_loco_full_dataset_v4.md"),
    )
    return parser.parse_args()


def read_list(path: Path) -> list[Path]:
    """YOLO 경로 목록을 읽어 빈 행을 제거하고 절대경로로 반환한다."""

    return [
        Path(line.strip()).resolve()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def label_path(image_path: Path) -> Path:
    """`.../images/...jpg`에 대응하는 `.../labels/...txt` 경로를 구한다.

    각 데이터셋의 실제 경로에서 마지막 `images` 디렉터리만 `labels`로 바꾼다.
    파일 이름만으로 라벨을 찾으면 서로 다른 데이터셋의 동명 파일이 섞일 수 있어
    전체 디렉터리 구조를 유지한다.
    """

    parts = list(image_path.parts)
    image_indices = [index for index, value in enumerate(parts) if value.lower() == "images"]
    if not image_indices:
        raise ValueError(f"images 디렉터리가 없는 경로: {image_path}")
    parts[image_indices[-1]] = "labels"
    return Path(*parts).with_suffix(".txt")


def domain_of(path: Path) -> str:
    """현재 프로젝트의 실제 정제본 경로를 기준으로 데이터셋 출처를 구분한다."""

    normalized = str(path).lower().replace("\\", "/")
    if "loco" in normalized:
        return "loco"
    # 초기 AI-Hub 검수본 일부는 Addverb 통합 폴더 안에 복사되어 있어 폴더명만
    # 보면 Addverb로 잘못 집계된다. 실제 파일명에 남은 AI-Hub 시퀀스 표기도 본다.
    if "aihub" in normalized or re.search(r"_s_i_\d+_frame_\d+", path.stem.lower()):
        return "aihub"
    if "addverb" in normalized or "warehouse" in normalized:
        return "addverb"
    return "other"


def count_annotations(images: list[Path]) -> tuple[Counter[int], int]:
    """이미지 목록의 클래스별 bbox 수와 빈 라벨 이미지 수를 센다."""

    counts: Counter[int] = Counter()
    empty_images = 0
    for image in images:
        label = label_path(image)
        if not label.is_file():
            raise FileNotFoundError(f"라벨 파일 누락: {label}")
        rows = [row for row in label.read_text(encoding="utf-8").splitlines() if row.strip()]
        if not rows:
            empty_images += 1
        for row in rows:
            class_id = int(row.split()[0])
            if class_id not in CLASSES:
                raise ValueError(f"알 수 없는 class id {class_id}: {label}")
            counts[class_id] += 1
    return counts, empty_images


def has_class(image: Path, class_id: int) -> bool:
    """한 이미지에 지정 class가 하나 이상 있는지 YOLO 라벨에서 확인한다."""

    return any(
        row.strip() and int(row.split()[0]) == class_id
        for row in label_path(image).read_text(encoding="utf-8").splitlines()
    )


def write_list(path: Path, images: list[Path]) -> None:
    """Windows에서도 YOLO가 안정적으로 읽도록 절대경로를 한 줄씩 기록한다."""

    path.write_text("\n".join(str(item) for item in images) + "\n", encoding="utf-8")


def main() -> int:
    args = parse_args()
    root = Path(__file__).resolve().parents[1]
    old_root = root / "data/processed/final_five_addverb_aihub400_loco_reviewed/seed_v3"
    loco_root = root / "data/processed/final_five_class/loco_full_train_v2"
    output = args.output.resolve() if args.output.is_absolute() else (root / args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)

    old_train = read_list(old_root / "train.txt")
    non_loco_train = [item for item in old_train if domain_of(item) != "loco"]
    removed_loco = [item for item in old_train if domain_of(item) == "loco"]
    new_loco_train = read_list(loco_root / "train.txt")

    # 기존 LOCO 858장과 새 정제본 3,962장을 동시에 넣으면 동일 원본 장면이
    # 중복 학습되므로 기존 목록은 전부 제거하고 새 정제본만 넣는다.
    addverb_cart_images = [
        item
        for item in non_loco_train
        if domain_of(item) == "addverb" and has_class(item, 1)
    ]
    cart_replay = addverb_cart_images * args.addverb_cart_extra_repeats
    train = non_loco_train + new_loco_train + cart_replay
    valid = read_list(old_root / "valid.txt")
    test = read_list(old_root / "test.txt")

    # 기존 통합셋은 희소한 AI-Hub 표본을 의도적으로 2회 노출한다. 이것은 split
    # 누수가 아니라 학습 샘플링 정책이므로 그대로 보존한다. 새 LOCO는 1회만 넣고
    # 기존 비-LOCO 파일과 겹치지 않는지만 확인한다.
    if len(new_loco_train) != len(set(new_loco_train)):
        raise ValueError("새 LOCO Train 내부에 중복 경로가 있습니다.")
    if set(non_loco_train) & set(new_loco_train):
        raise ValueError("기존 비-LOCO Train과 새 LOCO Train이 겹칩니다.")
    if set(train) & set(valid) or set(train) & set(test) or set(valid) & set(test):
        raise ValueError("통합 데이터의 split 사이에 동일 파일 경로가 있습니다.")

    # LOCO manifest의 촬영 group까지 확인한다. 연속 프레임이 다른 split으로
    # 나뉘면 거의 같은 장면을 보고 평가하는 누수가 생길 수 있기 때문이다.
    group_by_split: dict[str, set[str]] = {"train": set(), "valid": set(), "test": set()}
    with (loco_root / "manifest.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            group_by_split[row["split"]].add(row["group"])
    if (
        group_by_split["train"] & group_by_split["valid"]
        or group_by_split["train"] & group_by_split["test"]
        or group_by_split["valid"] & group_by_split["test"]
    ):
        raise ValueError("LOCO 촬영 group이 split 사이에 중복됩니다.")

    write_list(output / "train.txt", train)
    write_list(output / "valid.txt", valid)
    write_list(output / "test.txt", test)
    config = {
        "path": str(output.resolve()),
        "train": str((output / "train.txt").resolve()),
        "val": str((output / "valid.txt").resolve()),
        "test": str((output / "test.txt").resolve()),
        "nc": len(CLASSES),
        "names": CLASSES,
    }
    (output / "data.yaml").write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )

    train_counts, train_empty = count_annotations(train)
    old_counts, old_empty = count_annotations(old_train)
    domain_counts = Counter(domain_of(item) for item in train)
    rows = []
    for split, items in (("train", train), ("valid", valid), ("test", test)):
        counts, empty = count_annotations(items)
        rows.append(
            {
                "split": split,
                "images": len(items),
                "empty_images": empty,
                **{f"{CLASSES[index]}_annotations": counts[index] for index in CLASSES},
            }
        )
    with (output / "dataset_statistics.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    report = [
        "# 최종 5-class + LOCO 전체 검수본 통합 데이터셋",
        "",
        "## 구성 변경",
        "",
        f"- 기존 Train: {len(old_train):,}장 (기존 LOCO {len(removed_loco):,}장)",
        f"- 새 Train 학습 노출: {len(train):,}개 (고유 파일 {len(set(train)):,}장, 새 LOCO {len(new_loco_train):,}장)",
        f"- 출처별 학습 노출: Addverb {domain_counts['addverb']:,}개, AI-Hub {domain_counts['aihub']:,}개, LOCO {domain_counts['loco']:,}개",
        f"- Addverb cart 양성: {len(addverb_cart_images):,}장, 추가 재노출 {len(cart_replay):,}개({args.addverb_cart_extra_repeats}회 추가)",
        f"- 새 Train 빈 라벨 이미지: {train_empty:,}장 (탐지 대상이 없는 hard negative 포함)",
        "- 기존 LOCO는 제거 후 새 정제본으로 교체하여 동일 원본의 중복 학습 방지",
        "- 원본 및 기존 정제 이미지·라벨 수정 없음",
        "",
        "## Train 클래스별 annotation 수",
        "",
        "| 클래스 | 기존 | 재구성 후 | 증감 |",
        "| --- | ---: | ---: | ---: |",
    ]
    for index, name in CLASSES.items():
        report.append(
            f"| {name} | {old_counts[index]:,} | {train_counts[index]:,} | {train_counts[index] - old_counts[index]:+,} |"
        )
    report.extend(
        [
            "",
            "## 누수 검사",
            "",
            "- Train과 Validation/Test 사이 동일 파일 경로 중복 0건",
            f"- Train 내부 반복 노출: {len(train) - len(set(train)):,}개(기존 AI-Hub 균형 샘플링 정책 유지)",
            "- LOCO Train/Validation/Test 촬영 group 중복 0건",
            f"- 기존 Train 빈 라벨 이미지: {old_empty:,}장",
        ]
    )
    report_path = args.report.resolve() if args.report.is_absolute() else (root / args.report).resolve()
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))
    print(f"\ndata.yaml: {output / 'data.yaml'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
