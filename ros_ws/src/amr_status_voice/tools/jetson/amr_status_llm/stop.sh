#!/usr/bin/env bash
# 상태 안내 LLM 서버 정지(젯슨). 이 서버 프로세스만 끈다(VLM은 건드리지 않음).
source "$(dirname -- "${BASH_SOURCE[0]}")/env.sh"
[[ -f "$PIDF" ]] || { echo "꺼져 있음(PID 파일 없음)"; exit 0; }
P=$(cat "$PIDF")
if kill -0 "$P" 2>/dev/null; then
  kill -TERM "$P"; for i in 1 2 3 4 5 6 7 8; do kill -0 "$P" 2>/dev/null || break; sleep 1; done
  kill -0 "$P" 2>/dev/null && kill -KILL "$P"
fi
rm -f "$PIDF"; echo "꺼짐(PID $P)"; free -m | sed -n 2p
