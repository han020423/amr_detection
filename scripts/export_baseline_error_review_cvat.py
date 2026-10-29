"""CVAT Task 14의 300장 검수 결과를 읽기 전용 스냅샷으로 내보낸다.

기존 공통 exporter를 재사용한다. CVAT에 저장된 박스와 Job 상태만 읽고,
원본 데이터나 CVAT annotation은 변경하지 않는다.
"""

from pathlib import Path

import export_loco_cvat_review as exporter


if __name__ == "__main__":
    exporter.OUTPUT = Path("/tmp/baseline_error_review_v1_raw.json")
    exporter.TASK_NAMES = ("Baseline 640 Error Review V1 (300)",)
    exporter.EXPECTED_SIZES = (300,)
    exporter.main()
