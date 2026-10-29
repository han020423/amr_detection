"""AI-Hub 전체 이미지에서 이미 검수한 450장을 제외한 재라벨링 목록을 만든다.

AI-Hub 원본 라벨의 ``fixed_object``와 ``moving_object``는 선반, 상자,
지게차, 운반 장비 등이 섞인 포괄 클래스다. 따라서 이를 Addverb의 세부
클래스로 임의 변환하지 않는다. 의미가 정확히 일치하는 ``person``만 기존
박스로 보존하고, 나머지 6-class 후보는 새 Seed 모델이 생성하도록 목록만
준비한다.

이미지나 원본 라벨을 복사·수정하지 않는다. 기존 CVAT 검수 manifest에 기록된
원본 절대 경로를 사용해 450장을 정확히 제외하며, 결과는 CSV manifest와 요약
CSV뿐이다. 이 방식은 디스크 중복을 피하면서도 각 후보를 원본까지 추적할 수
있게 한다.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path


REVIEWED_MANIFESTS = (
    "data/processed/aihub_seed_v2/reviewed_manifest.csv",
    "data/processed/aihub_seed_v3/batch2a_reviewed_manifest.csv",
    "data/processed/aihub_seed_v4/batch2b_reviewed_manifest.csv",
    "data/processed/aihub_seed_v5/batch2c_reviewed_manifest.csv",
)


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="AI-Hub 전체 재라벨링 pool 준비")
    parser.add_argument("--project-root", type=Path, default=root)
    parser.add_argument(
        "--source", type=Path, default=Path("data/processed/aihub_v1")
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/processed/final_six_class/aihub_full_relabel_pool"),
    )
    return parser.parse_args()


def resolve(root: Path, path: Path) -> Path:
    """상대 경로는 프로젝트 기준으로, 절대 경로는 그대로 정규화한다."""

    return (root / path).resolve() if not path.is_absolute() else path.resolve()


def path_key(path: Path) -> str:
    """Windows 경로의 대소문자 차이 때문에 같은 파일이 달라지지 않게 한다."""

    return str(path.resolve()).casefold()


def read_reviewed_paths(root: Path) -> set[str]:
    """네 차례 CVAT 검수 manifest에서 실제 AI-Hub 원본 경로를 읽는다."""

    reviewed: list[str] = []
    for relative in REVIEWED_MANIFESTS:
        manifest = root / relative
        if not manifest.is_file():
            raise FileNotFoundError(f"검수 manifest 누락: {manifest}")
        with manifest.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                reviewed.append(path_key(Path(row["source_image_path"])))

    # manifest 사이 중복이 있으면 450장을 검수했다는 전제가 깨지므로 즉시 중단한다.
    unique = set(reviewed)
    if len(reviewed) != 450 or len(unique) != 450:
        raise ValueError(
            f"검수 경로는 450개여야 합니다: rows={len(reviewed)}, unique={len(unique)}"
        )
    return unique


def count_original_person(label_path: Path) -> int:
    """AI-Hub YOLO class 3(person) 박스만 센다.

    class 0~2는 각각 door/fixed_object/moving_object이며 최종 6-class와 의미가
    일치하지 않는다. 여기서는 통계와 이후 자동 후보 병합에 필요한 사람 수만
    읽고 어떤 원본 라벨도 변경하지 않는다.
    """

    count = 0
    for line in label_path.read_text(encoding="utf-8").splitlines():
        values = line.split()
        if len(values) == 5 and int(float(values[0])) == 3:
            count += 1
    return count


def write_csv(path: Path, rows: list[dict[str, object]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    args = parse_args()
    root = args.project_root.resolve()
    source = resolve(root, args.source)
    output = resolve(root, args.output)
    reviewed = read_reviewed_paths(root)

    rows: list[dict[str, object]] = []
    discovered: set[str] = set()
    excluded = 0
    original_person_boxes = 0
    source_split_counts = {"train": 0, "valid": 0, "test": 0}

    for split in ("train", "valid", "test"):
        for image_path in sorted((source / split / "images").rglob("*.jpg")):
            key = path_key(image_path)
            discovered.add(key)
            if key in reviewed:
                excluded += 1
                continue
            sequence = image_path.parent.name
            label_path = source / split / "labels" / sequence / f"{image_path.stem}.txt"
            if not label_path.is_file():
                raise FileNotFoundError(f"원본 변환 라벨 누락: {label_path}")
            person_count = count_original_person(label_path)
            original_person_boxes += person_count
            source_split_counts[split] += 1
            rows.append(
                {
                    "source_split": split,
                    "sequence": sequence,
                    "image_key": f"{sequence}_{image_path.stem}",
                    "image_path": str(image_path.resolve()),
                    "original_label_path": str(label_path.resolve()),
                    "original_person_count": person_count,
                    "review_status": "needs_review",
                    "is_ground_truth": False,
                }
            )

    missing_reviewed = reviewed - discovered
    if missing_reviewed:
        raise ValueError(f"현재 AI-Hub 변환본에서 검수 원본 {len(missing_reviewed)}장을 찾지 못했습니다.")
    if len(discovered) != 32_420 or excluded != 450 or len(rows) != 31_970:
        raise ValueError(
            "예상 수량과 다릅니다: "
            f"전체={len(discovered)}, 검수 제외={excluded}, 미검수={len(rows)}"
        )

    manifest = output / "relabel_manifest.csv"
    write_csv(manifest, rows, list(rows[0]))
    summary = [
        {"item": "all_aihub_images", "count": len(discovered)},
        {"item": "already_reviewed_excluded", "count": excluded},
        {"item": "remaining_needs_review", "count": len(rows)},
        {"item": "remaining_original_person_boxes", "count": original_person_boxes},
        *(
            {"item": f"remaining_{split}_images", "count": count}
            for split, count in source_split_counts.items()
        ),
    ]
    write_csv(output / "preparation_summary.csv", summary, ["item", "count"])

    print(f"AI-Hub 전체: {len(discovered):,}장")
    print(f"기존 검수 제외: {excluded:,}장")
    print(f"자동 후보 생성 대상: {len(rows):,}장")
    print(f"보존할 원본 person 박스: {original_person_boxes:,}개")
    print(f"완료: {manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
