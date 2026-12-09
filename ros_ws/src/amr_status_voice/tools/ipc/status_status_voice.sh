#!/usr/bin/env bash
# 상태 안내 노드 상태: 실행 여부, 최근 로그, 출력 토픽 한 번씩(5초 안).
source "$(dirname -- "${BASH_SOURCE[0]}")/env.sh"
if [ -f "$STATUS_VOICE_PID" ] && kill -0 "$(cat "$STATUS_VOICE_PID")" 2>/dev/null; then
  echo "실행 중: PID $(cat "$STATUS_VOICE_PID")"
else
  echo "꺼져 있음"
fi
LOG=$(ls -t "$STATUS_VOICE_LOGS"/status_voice_*.log 2>/dev/null | head -1)
[ -n "$LOG" ] && { echo "로그 $LOG"; grep -a "LLM:\|WARN\|ERROR\|기록 저장" "$LOG" | tail -5 | sed 's/^\[[^]]*\] //' | cut -c1-200; }
source "$VLM_ENV" >/dev/null && source "$STATUS_VOICE_WS/install/setup.bash"
for t in /amr/status/text /amr/voice/text; do
  out=$(timeout 5 ros2 topic echo --once --field data "$t" 2>/dev/null | grep -v "^WARNING" | head -3)
  echo "-- $t"
  [ -n "$out" ] && echo "$out" || echo "(5초 안에 메시지 없음 — 상태 문장은 바뀔 때만, 주변 안내는 출발·정지·도착·리프트 때만 나옴)"
done
