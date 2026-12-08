amr_status_llm — 상태 안내(amr_status_voice 노드)용 LLM 서버, 젯슨에서 VLM과 따로 실행(12/07 사용자 결정 "가")

위치: ~/amr_status_llm (VLM 저장소 ~/Desktop/vlm, jetson.launch와 별개. VLM 파일은 읽기만: .venv-edgellm 파이썬, .cache/video/python)
  sv_llm_server.py   서버(줄 단위 JSON over TCP, 0.0.0.0:39511). 노드 llm.backend=jetson_edge_llm이 접속
  models/Qwen3-1.7B_int4_awq   모델(11/30 개발 PC 양자화본)
  engines/           Edge-LLM 엔진 캐시(처음 시작 때 만들어짐)
  logs/ run/         로그, PID
  env.sh             경로·주소(바꿀 곳은 여기만)
사용
  bash ~/amr_status_llm/start.sh    # 시작(이미 돌면 그대로). 처음 한 번 엔진 만들기 3~4분
  bash ~/amr_status_llm/status.sh   # 프로세스·포트·모델 이름·메모리
  bash ~/amr_status_llm/stop.sh     # 이 서버만 끔
순서: VLM(jetson.launch) 먼저 → 이 서버 → IPC 노드. 메모리는 서버가 약 1.0GB 더 씀(VLM과 같이 남은 메모리 1GB 이상인지 status로 확인).
연결 시간 제한(12/08): 요청 없이 30초가 지나면 서버가 그 연결을 끊는다(--idle-timeout, 노드는 다음 요청 때 다시 접속).
  TCP keepalive로 사라진 상대를 끊고, 새 접속이 오면 앞 접속을 끊는다(IPC 절전·네트워크 끊김 뒤 붙잡힘 없음).
  status.sh의 접속 확인도 새 접속이라 노드 연결을 한 번 끊는다(노드는 다음 요청 때 자동 재접속, 요청 하나 늦어질 수 있음).
  접속 하나가 요청 도중 끊겨도 그 접속만 끝나고 서버는 계속 돈다.
