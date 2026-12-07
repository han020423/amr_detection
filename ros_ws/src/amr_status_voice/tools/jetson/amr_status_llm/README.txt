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
주의: 노드 쪽 접속을 요청 도중에 끊으면 서버가 BrokenPipe로 끝날 수 있다 → status로 보고 start로 다시 켠다(노드는 그동안 틀 문장).
