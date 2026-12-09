#!/usr/bin/env bash
# 상태 안내 노드 끄기(이 노드만, 프로세스 묶음 단위). 다른 프로세스(제어·AI)는 건드리지 않는다.
source "$(dirname -- "${BASH_SOURCE[0]}")/env.sh"
[ -f "$STATUS_VOICE_PID" ] || { echo "꺼져 있음(PID 파일 없음)"; exit 0; }
P=$(cat "$STATUS_VOICE_PID")
if kill -0 "$P" 2>/dev/null; then
  kill -INT -- -"$P" 2>/dev/null
  for i in $(seq 1 10); do kill -0 "$P" 2>/dev/null || break; sleep 1; done
  kill -0 "$P" 2>/dev/null && kill -TERM -- -"$P" 2>/dev/null
fi
rm -f "$STATUS_VOICE_PID"
echo "꺼짐(PID $P)"
