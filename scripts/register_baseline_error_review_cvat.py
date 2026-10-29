"""640 기준 모델의 300장 오류 검수 패키지를 로컬 CVAT에 등록한다.

원본 데이터가 아닌 ``data/processed``의 읽기 전용 공유 패키지만 CVAT에 전달한다.
같은 이름의 Task가 있으면 기존 등록 코드를 통해 이미지를 중복 업로드하지 않고
수량을 검증한다. 박스는 모델 예측이 아니라 기존 annotation의 수정용 초안이다.
"""

from __future__ import annotations

import json
from pathlib import Path

import register_loco_person_cart_cvat as cvat


PACKAGE_DIR = Path("/home/django/share/cvat_baseline_error_review_v1")


def main() -> None:
    summary = json.loads((PACKAGE_DIR / "package_summary.json").read_text(encoding="utf-8"))
    if summary["images"] != 300 or summary["classes"] != [
        "AMR", "cart", "forklift", "palletjack", "person"
    ]:
        raise ValueError(f"검수 패키지 수량·클래스가 예상과 다릅니다: {summary}")
    cvat.PACKAGE_DIR = PACKAGE_DIR
    cvat.SHARE_RELATIVE_DIR = Path("cvat_baseline_error_review_v1")
    cvat.BATCHES = [{
        "name": "Baseline 640 Error Review V1 (300)",
        "images": "images.zip",
        "annotations": "annotations_coco.json",
        "image_count": summary["images"],
        "annotation_count": summary["annotations"],
        "subset": "baseline-error-review",
    }]
    cvat.main()


if __name__ == "__main__":
    main()
