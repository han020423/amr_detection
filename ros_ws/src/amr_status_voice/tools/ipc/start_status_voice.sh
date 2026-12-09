#!/usr/bin/env bash
# 상태 안내 노드 켜기(IPC). 이미 돌고 있으면 그대로 둔다. 제어를 멈추지 않아도 켤 수 있다(노드는 읽기만 하고 출력 토픽 4개만 낸다).
source "$(dirname -- "${BASH_SOURCE[0]}")/env.sh"
mkdir -p "$STATUS_VOICE_LOGS" "$(dirname "$STATUS_VOICE_PID")"
if [ -f "$STATUS_VOICE_PID" ] && kill -0 "$(cat "$STATUS_VOICE_PID")" 2>/dev/null; then
  echo "이미 실행 중: PID $(cat "$STATUS_VOICE_PID")"; exit 0
fi
for f in "$VLM_ENV" "$STATUS_VOICE_WS/install/setup.bash" "$STATUS_VOICE_CONFIG"; do
  [ -f "$f" ] || { echo "없음: $f (env.sh 확인)"; exit 1; }
done
LOG="$STATUS_VOICE_LOGS/status_voice_$(date +%Y%m%d_%H%M%S).log"
ARGS="config:=$STATUS_VOICE_CONFIG llm_server:=$JETSON_LLM"
[ -n "$LIFT_PRESENT" ] && ARGS="$ARGS lift_present:=$LIFT_PRESENT"
setsid bash -c "source '$VLM_ENV' >/dev/null && source '$STATUS_VOICE_WS/install/setup.bash' && exec ros2 launch amr_status_voice status_voice.launch.py $ARGS" \
  > "$LOG" 2>&1 < /dev/null &
echo $! > "$STATUS_VOICE_PID"
for i in $(seq 1 30); do grep -aq "LLM:" "$LOG" && break; sleep 1; done
echo "시작: PID $(cat "$STATUS_VOICE_PID"), 로그 $LOG"
grep -a "LLM:\|구독\|건너뛴 토픽\|ERROR\|Traceback" "$LOG" | sed 's/^\[[^]]*\] //' | cut -c1-220
