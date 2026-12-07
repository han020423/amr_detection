# amr_status_llm 공통 설정(start/stop/status가 읽음). 값을 바꾸려면 이 파일만 고친다.
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
VLM_DIR="${VLM_DIR:-$HOME/Desktop/vlm}"                       # 젯슨 VLM 설치(읽기만: Edge-LLM 파이썬 환경)
PY="$VLM_DIR/.venv-edgellm/bin/python"
PYPATH="$VLM_DIR/.cache/video/python"
MODEL="${MODEL:-$ROOT/models/Qwen3-1.7B_int4_awq}"            # 11/30 양자화본(1.7B INT4 AWQ)
LISTEN="${LISTEN:-0.0.0.0:39511}"
PIDF="$ROOT/run/server.pid"
LOGD="$ROOT/logs"
