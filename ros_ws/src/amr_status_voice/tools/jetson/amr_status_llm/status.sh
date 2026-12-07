#!/usr/bin/env bash
# 상태 안내 LLM 서버 상태: 프로세스, 포트, 접속 인사(모델 이름), 메모리.
source "$(dirname -- "${BASH_SOURCE[0]}")/env.sh"
if [[ -f "$PIDF" ]] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then echo "실행 중: PID $(cat "$PIDF")"; else echo "꺼져 있음"; fi
PORT=${LISTEN##*:}
/usr/bin/python3 - "$PORT" <<'PY'
import socket, sys
try:
    s = socket.create_connection(('127.0.0.1', int(sys.argv[1])), timeout=5)
    print('접속 인사:', s.makefile('r').readline().strip()); s.close()
except OSError as e:
    print('접속 안 됨:', e)
PY
free -m | sed -n 2p
