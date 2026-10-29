"""검수가 끝난 LOCO cart·person v2 Task #8~#10을 읽기 전용으로 내보낸다.

기존 CVAT export 로직을 그대로 사용하면서 대상 Task 이름과 예상 이미지 수,
출력 파일만 v2 검수 묶음에 맞춘다. CVAT의 이미지나 annotation은 수정하지 않는다.
"""

from pathlib import Path

import export_loco_cvat_review as exporter


if __name__ == "__main__":
    exporter.OUTPUT = Path("/tmp/loco_cart_person_v2_reviewed_raw.json")
    exporter.TASK_NAMES = (
        "LOCO Cart Person V2 Review Batch 01 (500)",
        "LOCO Cart Person V2 Review Batch 02 (500)",
        "LOCO Cart Person V2 Review Batch 03 (243)",
    )
    exporter.EXPECTED_SIZES = (500, 500, 243)
    exporter.main()
