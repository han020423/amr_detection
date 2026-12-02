# 젯슨 상태 안내 LLM 속도 측정 계획(v10, 2026-12-02)

준비물(로컬 커밋됨): `v10/jetson/sv_llm_server.py`(젯슨 LLM 서버), `v10/jetson/vlm_monitor.py`(VLM 시간 기록, 구독만), `v10/bench_jetson.py`(개발 PC에서 같은 사실 글 70개 보냄), 노드 백엔드 `jetson_edge_llm`(TCP 접속).

## 젯슨에 놓기(운영 파일 안 건드림)
- `sv_llm_server.py`, `vlm_monitor.py` → `~/Desktop/llm_c30/`(11/30 시험 폴더). 모델 `models/Qwen3-4B-Instruct-2507_int4_awq`, 엔진 `engines/` 재사용(새로 양자화 안 함).

## A. LLM 혼자(VLM 꺼진 상태 확인 뒤)
1. 젯슨: `cd ~/Desktop/vlm && PYTHONPATH=~/Desktop/vlm/.cache/video/python .venv-edgellm/bin/python ~/Desktop/llm_c30/sv_llm_server.py --listen 0.0.0.0:39511`
2. 개발 PC: `python v10/bench_jetson.py --server 192.168.0.26:39511 --cond A --rounds 2`(관제·주변 60 + 요약 10, 두 바퀴)
3. 젯슨 out/sv_mem_*.jsonl(남은 메모리), tegrastats(GPU 사용률) 함께 기록.

## B. 객체탐지 + VLM과 같이
1. 노트북(amr@192.168.0.17): 11/27과 같은 재생 — 녹화 재생 → amr vision → ipc.launch headless(ACS 없음, block_trigger:=path_block). 막힘이 여러 번 나오는 11/25 컨베이어 녹화.
2. 젯슨: 운영 jetson.launch(2B 이름 + 4B 막힘 설명), peer = 노트북.
3. 젯슨: `vlm_monitor.py 180 base` (LLM 없이 3분) → 같은 재생 구간 다시 → LLM 서버 켜고 `vlm_monitor.py 180 withllm` 동안 개발 PC `bench_jetson.py --cond B --rounds 3`.
4. 비교: 2B 이름 시간·4B 막힘 설명 시간(LLM 없을 때 vs 있을 때), LLM 시간(A vs B), 남은 메모리 최솟값, GPU 사용률.

## 노트북이 안 닿을 때 대안(실행 안 함, 계획만)
- 개발 PC WSL에서 domain 61(방화벽 열림)로 IPC 쪽(amr vision 재생 + ipc.launch headless)을 돌리고 peer를 개발 PC로 젯슨 jetson.launch를 띄우는 방법. 개발 PC WSL에 amr·VLM 설치본이 있어 가능해 보이나, domain 61은 실제 IPC·젯슨과 이어져 있어 실제 IPC가 켜져 있으면 섞일 수 있음 → 사용자 확인 필요.

## 끝나면
- 젯슨: LLM 서버·VLM·모니터 끄고 시작 전 상태(VLM 꺼짐). 노트북: 띄운 재생·amr·ipc 프로세스 정리. 운영 파일 변경 없음 확인(`~/Desktop/vlm` config/launch 날짜·sha).
