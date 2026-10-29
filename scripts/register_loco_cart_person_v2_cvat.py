"""생성된 LOCO cart·person v2 패키지를 로컬 CVAT에 등록한다.

기존 CVAT 내부 API 구현을 재사용하되 패키지 위치와 Task 이름만 v2로 바꾼다.
동일한 이름의 Task가 있으면 기존 등록 스크립트의 재실행 안전 검사를 그대로 쓴다.
"""

from __future__ import annotations

import csv
from pathlib import Path

import register_loco_person_cart_cvat as cvat


PACKAGE_DIR = Path("/home/django/share/cvat_loco_cart_person_v2")


def load_batches() -> list[dict[str, object]]:
    """Windows에서 만든 CSV 경로를 Linux 컨테이너의 파일명으로 변환한다."""

    def filename(value: str) -> str:
        # package_summary.csv는 Windows에서 생성되어 역슬래시를 사용한다.
        # Path.name은 Linux 안에서 역슬래시를 구분자로 보지 않으므로 먼저 통일한다.
        return value.replace("\\", "/").rsplit("/", 1)[-1]

    summary = PACKAGE_DIR / "package_summary.csv"
    with summary.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    return [
        {
            "name": f"LOCO Cart Person V2 Review Batch {int(row['batch']):02d} ({int(row['images'])})",
            "images": filename(row["images_zip"]),
            "annotations": filename(row["coco_json"]),
            "image_count": int(row["images"]),
            "annotation_count": int(row["candidate_boxes"]),
        }
        for row in rows
    ]


if __name__ == "__main__":
    cvat.PACKAGE_DIR = PACKAGE_DIR
    cvat.SHARE_RELATIVE_DIR = Path("cvat_loco_cart_person_v2")
    cvat.BATCHES = load_batches()
    cvat.main()
