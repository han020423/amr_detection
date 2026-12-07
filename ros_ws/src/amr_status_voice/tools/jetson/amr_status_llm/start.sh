#!/usr/bin/env bash
# 상태 안내 LLM 서버 시작(젯슨). 이미 돌면 그대로 둔다. 엔진은 처음 한 번 만든다(약 3~4분), 그 뒤엔 약 5초.
#   bash ~/amr_status_llm/start.sh
set -u
source "$(dirname -- "${BASH_SOURCE[0]}")/env.sh"
mkdir -p "$ROOT/run" "$LOGD" "$ROOT/engines"
if [[ -f "$PIDF" ]] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then echo "이미 실행 중: PID $(cat "$PIDF")"; exit 0; fi
[[ -x "$PY" ]] || { echo "Edge-LLM 파이썬 없음: $PY"; exit 1; }
[[ -d "$MODEL" ]] || { echo "모델 없음: $MODEL"; exit 1; }
LOG="$LOGD/server_$(date +%Y%m%d_%H%M%S).log"
cd "$ROOT"
PYTHONPATH="$PYPATH" setsid "$PY" "$ROOT/sv_llm_server.py" --model "$MODEL" --context-cache --listen "$LISTEN" > "$LOG" 2>&1 < /dev/null &
echo $! > "$PIDF"
for i in $(seq 1 120); do
  grep -q 'LLM 서버 대기' "$LOG" && { echo "시작됨: PID $(cat "$PIDF"), $LISTEN, 로그 $LOG"; free -m | sed -n 2p; exit 0; }
  kill -0 "$(cat "$PIDF")" 2>/dev/null || { echo "시작 실패(로그 $LOG):"; tail -20 "$LOG"; rm -f "$PIDF"; exit 1; }
  sleep 3
done
echo "6분 안에 준비 안 됨(로그 $LOG)"; exit 1
