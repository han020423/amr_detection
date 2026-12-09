# amr_status_voice IPC 실행 설정 — 바꿀 곳은 이 파일 하나(12/09). start/stop/status 스크립트가 읽는다.
STATUS_VOICE_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"   # 이 폴더(~/amr_status_voice)

# AI 쪽 통신 환경(domain 61, Fast DDS, 주소 제한 없음): VLM 저장소의 ipc_env.bash를 그대로 불러 AI 노드와 같게 맞춘다(c817a93 이후판).
VLM_ENV="$HOME/vlm_git/packaging/ipc/scripts/ipc_env.bash"
# 노드 작업공간(colcon build 한 곳)
STATUS_VOICE_WS="$HOME/amr_status_voice_ws"
# 노드 설정(실제 AMR용 복사본). 토픽 이름·QoS·기준값은 이 yaml에서
STATUS_VOICE_CONFIG="$STATUS_VOICE_ROOT/status_voice_amr.yaml"
# 젯슨 LLM 서버 주소:포트(젯슨 ~/amr_status_llm, 기본 39511). yaml의 llm.server보다 이 값이 우선
JETSON_LLM="192.168.0.26:39511"
# 리프트형(HA-AMR-001)이면 true, 컨베이어형(HA-AMR-002)이면 false. 비우면 yaml 값
LIFT_PRESENT=""

STATUS_VOICE_LOGS="$STATUS_VOICE_ROOT/logs"
STATUS_VOICE_PID="$STATUS_VOICE_ROOT/run/status_voice.pid"
