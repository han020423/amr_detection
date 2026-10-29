"""person 무작위 파일럿 150장을 로컬 CVAT에 중복 없이 등록한다.

기존 CVAT 등록 함수를 사용하며 기존 5클래스 학습 박스 290개를 검수용
초안으로 가져온다. 새 추론/학습이나 원본 라벨 수정은 수행하지 않는다.
"""

from __future__ import annotations

import json
from pathlib import Path

import register_loco_person_cart_cvat as cvat


PACKAGE_DIR = Path("/home/django/share/cvat_person_random_audit_v1")


def main() -> None:
    summary = json.loads((PACKAGE_DIR / "package_summary.json").read_text(encoding="utf-8"))
    if summary["images"] != 150 or summary["classes"] != [
        "AMR", "cart", "forklift", "palletjack", "person"
    ]:
        raise ValueError(f"표본 수·클래스가 예상과 다릅니다: {summary}")
    cvat.PACKAGE_DIR = PACKAGE_DIR
    cvat.SHARE_RELATIVE_DIR = Path("cvat_person_random_audit_v1")
    cvat.BATCHES = [{
        "name": "Person Label Random Audit V1 (150)",
        "images": "images.zip",
        "annotations": "annotations_coco.json",
        "image_count": summary["images"],
        "annotation_count": summary["annotations"],
        "subset": "person-random-audit",
    }]
    cvat.main()


if __name__ == "__main__":
    main()
