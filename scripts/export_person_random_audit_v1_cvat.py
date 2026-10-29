"""CVAT Task 15의 저장된 표본 검수 결과를 읽기 전용으로 내보낸다.

사람 위주 검수 결과를 분석하기 위한 스냅샷이며 CVAT와 원본 데이터는
변경하지 않는다. Job 완료 상태도 함께 저장해 검수 범위를 명확히 한다.
"""

from pathlib import Path

import export_loco_cvat_review as exporter


if __name__ == "__main__":
    exporter.OUTPUT = Path("/tmp/person_random_audit_v1_reviewed_raw.json")
    exporter.TASK_NAMES = ("Person Label Random Audit V1 (150)",)
    exporter.EXPECTED_SIZES = (150,)
    exporter.main()
