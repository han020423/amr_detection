"""LOCO 잔여 1,194장 패키지를 로컬 CVAT에 자동 등록한다.

기존 CVAT 내부 API 등록 코드를 재사용하며, 같은 이름의 Task가 있으면 중복 생성하지
않는다. 이미지와 COCO 후보 박스는 프로젝트 공유 폴더에서 직접 읽는다.
"""

from __future__ import annotations

import csv
from pathlib import Path

import register_loco_person_cart_cvat as cvat


PACKAGE_DIR = Path("/home/django/share/cvat_loco_remaining_1194")


def load_batches() -> list[dict[str, object]]:
    """패키지 요약 CSV를 CVAT Task 등록 형식으로 변환한다."""

    def filename(value: str) -> str:
        return value.replace("\\", "/").rsplit("/", 1)[-1]

    with (PACKAGE_DIR / "package_summary.csv").open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        rows = list(csv.DictReader(stream))
    return [
        {
            "name": (
                f"LOCO Remaining Review Batch {int(row['batch']):02d} "
                f"({int(row['images'])})"
            ),
            "images": filename(row["images_zip"]),
            "annotations": filename(row["coco_json"]),
            "image_count": int(row["images"]),
            "annotation_count": int(row["candidate_boxes"]),
        }
        for row in rows
    ]


if __name__ == "__main__":
    cvat.PACKAGE_DIR = PACKAGE_DIR
    cvat.SHARE_RELATIVE_DIR = Path("cvat_loco_remaining_1194")
    cvat.BATCHES = load_batches()
    cvat.main()
