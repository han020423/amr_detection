"""로컬 CVAT의 LOCO 검수 Task를 읽기 전용 JSON으로 내보낸다.

브라우저에서 검수를 마친 Task #5~#7의 최종 rectangle을 분석하려면 이미지 frame
이름, label ID, bbox 좌표가 모두 필요하다. CVAT의 일반 annotation 조회 API는 이
정보를 그대로 제공하므로 별도의 포맷 변환 없이 원문을 보존해 내보낸다.

이 스크립트는 Task나 annotation을 수정하지 않는다. Job 상태를 확인해 저장하며,
사용자가 검수를 마쳤지만 Finish 버튼을 누르지 않은 Job은 경고와 함께 그 상태를
JSON에 보존한다. CVAT 서버 컨테이너의 ``python manage.py shell``에서 실행한다.
"""

from __future__ import annotations

import json
from pathlib import Path

from django.contrib.auth import get_user_model
from rest_framework.test import APIClient


USERNAME = "han020423"
# CVAT 서버 컨테이너의 공유 마운트는 읽기 전용으로 연결되어 있다.
# 따라서 컨테이너 내부의 임시 경로에 먼저 저장한 뒤, 호스트 작업 폴더로
# 복사한다. 이 파일은 검수 결과를 읽기만 한 스냅샷이며 CVAT 데이터는 변경하지 않는다.
OUTPUT = Path("/tmp/loco_person_cart_reviewed_raw.json")
TASK_NAMES = (
    "LOCO Person Cart Review Batch 01 (500)",
    "LOCO Person Cart Review Batch 02 (500)",
    "LOCO Person Cart Review Batch 03 (295)",
)
EXPECTED_SIZES = (500, 500, 295)


def require_ok(response, action: str) -> None:
    """CVAT API 오류가 나면 응답 원문과 함께 즉시 중단한다."""

    if response.status_code != 200:
        raise RuntimeError(
            f"{action} 실패: HTTP {response.status_code}, 응답={response.data!r}"
        )


def main() -> None:
    """Job 상태, frame metadata, 최종 annotation을 한 JSON에 저장한다."""

    user = get_user_model().objects.get(username=USERNAME)
    client = APIClient()
    client.force_authenticate(user=user)

    response = client.get("/api/tasks?page_size=1000")
    require_ok(response, "Task 목록 조회")
    tasks_by_name = {task["name"]: task for task in response.data.get("results", [])}
    exported = []

    for task_name, expected_size in zip(TASK_NAMES, EXPECTED_SIZES):
        task = tasks_by_name.get(task_name)
        if task is None:
            raise RuntimeError(f"CVAT Task를 찾을 수 없음: {task_name}")
        task_id = int(task["id"])

        detail_response = client.get(f"/api/tasks/{task_id}")
        require_ok(detail_response, f"Task {task_id} 상세 조회")
        detail = dict(detail_response.data)
        if int(detail.get("size") or 0) != expected_size:
            raise RuntimeError(
                f"Task {task_id} 이미지 수 불일치: "
                f"예상 {expected_size}, 실제 {detail.get('size')}"
            )

        jobs_response = client.get(f"/api/jobs?task_id={task_id}&page_size=1000")
        require_ok(jobs_response, f"Task {task_id} Job 조회")
        jobs = list(jobs_response.data.get("results", []))
        incomplete = [
            {"id": job["id"], "state": job.get("state"), "stage": job.get("stage")}
            for job in jobs
            if str(job.get("state", "")).lower() != "completed"
        ]
        # CVAT은 사용자가 박스를 모두 저장해도 마지막 Job에서 Finish를 누르지
        # 않으면 state가 ``in progress``로 남는다. 사용자가 이번 검수를 완료했다고
        # 명시했으므로 annotation은 내보내되, 상태 불일치를 결과 JSON에 보존한다.
        if incomplete:
            print(f"WARNING Task {task_id} UI상 미완료 Job: {incomplete}", flush=True)

        meta_response = client.get(f"/api/tasks/{task_id}/data/meta")
        require_ok(meta_response, f"Task {task_id} frame metadata 조회")
        labels_response = client.get(f"/api/labels?task_id={task_id}&page_size=1000")
        require_ok(labels_response, f"Task {task_id} label 조회")
        labels = list(labels_response.data.get("results", []))
        annotation_response = client.get(f"/api/tasks/{task_id}/annotations")
        require_ok(annotation_response, f"Task {task_id} annotation 조회")
        annotations = dict(annotation_response.data)

        exported.append(
            {
                "task_id": task_id,
                "task_name": task_name,
                "size": expected_size,
                "labels": [
                    {"id": int(label["id"]), "name": str(label["name"])}
                    for label in labels
                ],
                "jobs": [
                    {
                        "id": int(job["id"]),
                        "start_frame": int(job["start_frame"]),
                        "stop_frame": int(job["stop_frame"]),
                        "state": str(job.get("state", "")),
                        "stage": str(job.get("stage", "")),
                    }
                    for job in jobs
                ],
                "incomplete_jobs": incomplete,
                "frames": list(meta_response.data.get("frames", [])),
                "shapes": list(annotations.get("shapes", [])),
                "tags": list(annotations.get("tags", [])),
                "tracks": list(annotations.get("tracks", [])),
                "version": annotations.get("version"),
            }
        )
        print(
            f"Task {task_id}: images={expected_size}, jobs={len(jobs)}, "
            f"shapes={len(annotations.get('shapes', []))}",
            flush=True,
        )

    payload = {
        "source": "local CVAT final task annotations",
        "read_only_export": True,
        "tasks": exported,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"export={OUTPUT}", flush=True)


if __name__ == "__main__":
    # v2 등 다른 Task 구성이 공통 export 함수를 재사용할 수 있도록 한다.
    main()
