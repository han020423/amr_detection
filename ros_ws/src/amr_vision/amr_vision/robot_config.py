"""로봇마다 다른 카메라 장착 설정 파일을 고른다(리프트형·컨베이어형).

순서: 환경변수 AMR_ROBOT(lift/conveyor) > 컴퓨터 이름 > 리프트형(경고). launch의 params_file:=를 주면 이것을 쓰지 않는다.
"""
import os
import socket

CONFIGS = {"lift": "vision.yaml", "conveyor": "vision_conveyor.yaml"}
LABELS = {"lift": "리프트형", "conveyor": "컨베이어형"}
# 컴퓨터 이름 앞부분 → 로봇. 이름은 제어 쪽 launch(amr_all_with_acs_full.launch.py)의 표와 같다.
HOSTS = {"hana-amr-01": "lift", "hana-amr-02": "conveyor"}


def select(hostname=None, environ=None):
    """반환: (로봇, 설정 파일 이름, 고른 이유, 경고 또는 None)."""
    environ = os.environ if environ is None else environ
    hostname = socket.gethostname() if hostname is None else hostname
    chosen = environ.get("AMR_ROBOT", "").strip().lower()
    if chosen:
        if chosen not in CONFIGS:
            raise ValueError(f"AMR_ROBOT={chosen!r}: {' / '.join(CONFIGS)} 중 하나여야 합니다.")
        return chosen, CONFIGS[chosen], f"환경변수 AMR_ROBOT={chosen}", None
    robot = next((r for prefix, r in HOSTS.items() if hostname.lower().startswith(prefix)), None)
    if robot:
        return robot, CONFIGS[robot], f"컴퓨터 이름 {hostname}", None
    return ("lift", CONFIGS["lift"], f"컴퓨터 이름 {hostname}(표에 없음)",
            "로봇을 알 수 없어 리프트형 설정을 씁니다. 컨베이어형이면 AMR_ROBOT=conveyor 또는 params_file:=...vision_conveyor.yaml로 켜세요.")
