"""LOCO person/cart 검수 패키지를 로컬 CVAT에 자동 등록한다.

이 스크립트는 브라우저 조작이나 사용자 비밀번호 입력 없이 CVAT 서버 컨테이너
안에서 실행한다. Django의 인증된 내부 API를 사용하므로 CVAT가 제공하는 일반
Task 생성·데이터 업로드·annotation import 절차를 그대로 거친다.

재실행 안전성도 고려했다. 같은 이름의 Task가 이미 있으면 새 Task를 만들지 않고,
이미지 또는 annotation 중 아직 등록되지 않은 단계만 이어서 수행한다. 기존 Task의
annotation 수가 예상값과 다르면 임의로 덮어쓰지 않고 오류로 중단한다.

주의:
    이 파일은 CVAT 서버 컨테이너의 ``python manage.py shell``에서 실행해야 한다.
    로컬 ``data/processed``가 컨테이너의 ``/home/django/share``로 마운트된 현재
    프로젝트 구성을 기준으로 한다.
"""

from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import quote

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient


USERNAME = "han020423"
# 로컬 프로젝트의 data/processed가 CVAT 서버와 worker 양쪽에 /home/django/share로
# 마운트되어 있다. 큰 이미지 ZIP은 multipart 메모리 복사 대신 이 공유 경로에서
# 읽게 해 업로드 누락과 불필요한 복사를 방지한다.
PACKAGE_DIR = Path("/home/django/share/cvat_loco_person_cart_v1")
SHARE_RELATIVE_DIR = Path("cvat_loco_person_cart_v1")
POLL_INTERVAL_SECONDS = 2
POLL_TIMEOUT_SECONDS = 1_800

# 최종 학습 후보 클래스와 CVAT 표시 색상이다. pallet과 ladder는 확정 방침에 따라
# 제외하고, LOCO의 pallet_truck은 Addverb 기준 명칭인 palletjack으로 통합했다.
LABELS = [
    {"name": "AMR", "type": "rectangle", "color": "#3F51B5", "attributes": []},
    {"name": "cart", "type": "rectangle", "color": "#FF9800", "attributes": []},
    {"name": "forklift", "type": "rectangle", "color": "#F44336", "attributes": []},
    {"name": "palletjack", "type": "rectangle", "color": "#9C27B0", "attributes": []},
    {"name": "person", "type": "rectangle", "color": "#4CAF50", "attributes": []},
]

BATCHES = [
    {
        "name": "LOCO Person Cart Review Batch 01 (500)",
        "images": "loco_person_cart_batch01_images.zip",
        "annotations": "loco_person_cart_batch01_annotations_coco.json",
        "image_count": 500,
        "annotation_count": 1082,
    },
    {
        "name": "LOCO Person Cart Review Batch 02 (500)",
        "images": "loco_person_cart_batch02_images.zip",
        "annotations": "loco_person_cart_batch02_annotations_coco.json",
        "image_count": 500,
        "annotation_count": 1058,
    },
    {
        "name": "LOCO Person Cart Review Batch 03 (295)",
        "images": "loco_person_cart_batch03_images.zip",
        "annotations": "loco_person_cart_batch03_annotations_coco.json",
        "image_count": 295,
        "annotation_count": 728,
    },
]


def require_ok(response, expected: set[int], action: str) -> None:
    """API 응답이 예상 상태가 아니면 원문을 포함해 즉시 중단한다."""

    if response.status_code not in expected:
        raise RuntimeError(
            f"{action} 실패: HTTP {response.status_code}, 응답={response.data!r}"
        )


def wait_request(client: APIClient, rq_id: str, action: str) -> None:
    """CVAT worker의 비동기 작업이 끝날 때까지 요청 상태를 확인한다."""

    started = time.monotonic()
    last_status = None
    while time.monotonic() - started < POLL_TIMEOUT_SECONDS:
        response = client.get(f"/api/requests/{rq_id}")
        require_ok(response, {200}, f"{action} 상태 조회")
        status = str(response.data.get("status", "")).lower()
        if status != last_status:
            print(f"  - {action}: {status}", flush=True)
            last_status = status
        if status == "finished":
            return
        if status == "failed":
            message = response.data.get("message") or response.data.get("exc_info")
            raise RuntimeError(f"{action} worker 실패: {message}")
        time.sleep(POLL_INTERVAL_SECONDS)
    raise TimeoutError(f"{action}가 {POLL_TIMEOUT_SECONDS}초 안에 끝나지 않음")


def list_all_tasks(client: APIClient) -> dict[str, dict]:
    """현재 사용자의 Task를 이름 기준으로 반환한다."""

    response = client.get("/api/tasks?page_size=1000")
    require_ok(response, {200}, "Task 목록 조회")
    return {task["name"]: task for task in response.data.get("results", [])}


def get_task(client: APIClient, task_id: int) -> dict:
    """이미지 업로드 후 갱신된 Task 정보를 읽는다."""

    response = client.get(f"/api/tasks/{task_id}")
    require_ok(response, {200}, f"Task {task_id} 조회")
    return dict(response.data)


def get_annotation_count(client: APIClient, task_id: int) -> int:
    """현재 Task에 저장된 rectangle 수를 반환한다."""

    response = client.get(f"/api/tasks/{task_id}/annotations")
    require_ok(response, {200}, f"Task {task_id} annotation 조회")
    return len(response.data.get("shapes", []))


def get_job_count(client: APIClient, task_id: int) -> int:
    """100장 단위로 생성된 검수 Job 수를 확인한다."""

    response = client.get(f"/api/jobs?task_id={task_id}&page_size=1000")
    require_ok(response, {200}, f"Task {task_id} Job 조회")
    return int(response.data.get("count", len(response.data.get("results", []))))


def create_task(client: APIClient, batch: dict) -> int:
    """5개 통합 클래스를 가진 비어 있는 CVAT Task를 생성한다."""

    payload = {
        "name": batch["name"],
        "labels": LABELS,
        "segment_size": 100,
        "overlap": 0,
        # 다른 검수 묶음도 같은 안전한 등록 함수를 재사용할 수 있게 한다.
        # 기존 호출은 subset을 지정하지 않으므로 이전 LOCO 값이 그대로 유지된다.
        "subset": batch.get("subset", "LOCO-review"),
    }
    response = client.post("/api/tasks", payload, format="json")
    require_ok(response, {201}, f"{batch['name']} 생성")
    return int(response.data["id"])


def upload_images(client: APIClient, task_id: int, image_archive: Path) -> None:
    """원본을 수정하지 않고 준비된 이미지 ZIP 사본만 CVAT에 첨부한다."""

    # server_files는 /home/django/share 기준의 상대 경로만 허용한다. 이 경로는
    # cvat_server와 cvat_worker_import가 함께 보므로 비동기 처리 시에도 파일이 보인다.
    server_file = (SHARE_RELATIVE_DIR / image_archive.name).as_posix()
    response = client.post(
        f"/api/tasks/{task_id}/data",
        {
            "server_files": [server_file],
            "image_quality": 70,
            "sorting_method": "lexicographical",
            "use_zip_chunks": True,
        },
        # 실제 바이너리는 공유 폴더에 있으므로 JSON으로 배열을 그대로 전달해야 한다.
        # multipart로 문자열 배열을 보내면 DRF가 빈 server_files로 해석할 수 있다.
        format="json",
    )
    require_ok(response, {202}, f"Task {task_id} 이미지 업로드")
    rq_id = response.data.get("rq_id")
    if not rq_id:
        raise RuntimeError(f"Task {task_id} 이미지 업로드 응답에 rq_id가 없음")
    wait_request(client, rq_id, f"Task {task_id} 이미지 처리")


def import_annotations(client: APIClient, task_id: int, annotation_file: Path) -> None:
    """자동 추론 후보 bbox를 COCO 1.0 형식으로 불러온다.

    모든 bbox는 확정 정답이 아니라 검수 후보이다. 사용자는 CVAT에서 오탐 삭제,
    미탐 추가, 경계상자 보정을 수행해야 한다.
    """

    format_name = quote("COCO 1.0")
    # annotation JSON은 수백 KB이므로 명시적인 업로드 파일 객체로 전달한다.
    # 일반 파일 핸들을 ListSerializer에 넣을 때 발생할 수 있는 파일명 누락을 피한다.
    annotations = SimpleUploadedFile(
        annotation_file.name,
        annotation_file.read_bytes(),
        content_type="application/json",
    )
    response = client.post(
        f"/api/tasks/{task_id}/annotations?format={format_name}",
        {"annotation_file": annotations},
        format="multipart",
    )
    require_ok(response, {201, 202}, f"Task {task_id} annotation import")
    if response.status_code == 202:
        rq_id = response.data.get("rq_id")
        if not rq_id:
            raise RuntimeError(f"Task {task_id} annotation 응답에 rq_id가 없음")
        wait_request(client, rq_id, f"Task {task_id} annotation 처리")


def main() -> None:
    """세 패키지를 순서대로 생성·업로드·검증한다."""

    missing = [
        str(PACKAGE_DIR / batch[key])
        for batch in BATCHES
        for key in ("images", "annotations")
        if not (PACKAGE_DIR / batch[key]).is_file()
    ]
    if missing:
        raise FileNotFoundError("컨테이너 입력 파일 누락: " + ", ".join(missing))

    user = get_user_model().objects.get(username=USERNAME)
    client = APIClient()
    client.force_authenticate(user=user)
    existing = list_all_tasks(client)
    results = []

    for batch in BATCHES:
        print(f"\n[{batch['name']}]", flush=True)
        task = existing.get(batch["name"])
        if task is None:
            task_id = create_task(client, batch)
            print(f"  - 새 Task 생성: {task_id}", flush=True)
        else:
            task_id = int(task["id"])
            print(f"  - 기존 Task 이어서 처리: {task_id}", flush=True)

        current = get_task(client, task_id)
        image_count = int(current.get("size") or 0)
        if image_count == 0:
            upload_images(client, task_id, PACKAGE_DIR / batch["images"])
            image_count = int(get_task(client, task_id).get("size") or 0)
        if image_count != batch["image_count"]:
            raise RuntimeError(
                f"Task {task_id} 이미지 수 불일치: "
                f"예상 {batch['image_count']}, 실제 {image_count}"
            )
        print(f"  - 이미지 확인: {image_count}장", flush=True)

        annotation_count = get_annotation_count(client, task_id)
        if annotation_count == 0:
            import_annotations(client, task_id, PACKAGE_DIR / batch["annotations"])
            annotation_count = get_annotation_count(client, task_id)
        if annotation_count != batch["annotation_count"]:
            raise RuntimeError(
                f"Task {task_id} annotation 수 불일치: "
                f"예상 {batch['annotation_count']}, 실제 {annotation_count}"
            )
        job_count = get_job_count(client, task_id)
        print(
            f"  - 등록 완료: annotation {annotation_count}개, Job {job_count}개",
            flush=True,
        )
        results.append((task_id, image_count, annotation_count, job_count))

    print("\n=== CVAT_REGISTRATION_RESULT ===", flush=True)
    for batch, result in zip(BATCHES, results):
        task_id, image_count, annotation_count, job_count = result
        print(
            f"task_id={task_id}\tname={batch['name']}\timages={image_count}"
            f"\tannotations={annotation_count}\tjobs={job_count}",
            flush=True,
        )


if __name__ == "__main__":
    # 다른 검수 패키지에서 공통 등록 함수를 가져다 쓸 때는 자동 실행하지 않는다.
    # 직접 실행한 경우에만 이 파일에 정의된 v1 패키지를 등록한다.
    main()
