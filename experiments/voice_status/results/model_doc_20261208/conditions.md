# 측정 조건 (12/08, 모델 성능 문서용)

## 장비
| 장비 | 역할 | 사양·소프트웨어 |
|---|---|---|
| 젯슨 | VLM 2B·4B, LLM(상태 안내) 실행 | NVIDIA Jetson Orin NX(16GB, Super 개발 키트), JetPack R39(L4T, 2026-06), TensorRT Edge-LLM 0.11.0, ROS 2 Jazzy |
| 노트북(192.168.0.17) | 실제 AMR의 IPC 역할 | WSL Ubuntu 24.04, ROS 2 Jazzy. 녹화 재생 카메라 → 객체탐지(amr_vision) → VLM 중계(ipc_vlm, path_block) + 상태 안내 노드 amr_status_voice 0.26.0 |
| 연결 | 노트북 ↔ 젯슨 | 유선, ROS domain 61, Fast DDS(운영 ipc_env.bash·jetson.launch 그대로) |

## 입력(10분, 모든 경우 같음)
- 카메라: 실제 사무실 녹화 2개(20261125_155329, 20261125_155630)를 녹화 재생기로 번갈아 냄(한 기록 1초씩, 시나리오 20·120·220…520초에 96초씩).
- AMR 토픽: 가짜 AMR 발행기(experiments/voice_status/v23/scen_rehearsal.py, 리프트형). 주행·사람 정지·출발·도착·리프트·배터리를 시나리오대로 낸다.
  - 앞 600초 사건: 리프트 30·177초, 출발 41·303초, 사람 정지 67.8·108.2·333.9·365.4초, 도착 175·395초.
- 실제 AMR·IPC·ACS에는 연결하지 않았다(ACS 전송 없음).

## 설정
- VLM: 운영 jetson.launch 그대로(query_set vlm_path, 물체 노드 켬, category_once on). 4B는 situation_enable:=true(운영에서도 켜는 값).
  - "2B만"은 situation_enable:=false로 했다.
  - "4B만"은 시험 폴더의 vlm_no2b.launch.py로 했다. 운영 vlm.launch.py의 start()를 그대로 부르고, 만든 노드 중 2B(jetson_vlm.py)만 뺀다. 운영 파일은 바꾸지 않았다.
  - 물체 노드(jetson_objects: SAM·DINO, 등록 이름)는 2B·4B의 입력이라 VLM을 켠 경우 모두 같이 켰다. 문서 범위상 모델로 따로 세지 않는다.
- LLM: 상태 안내 노드 0.26.0 기본 설정(v23 B′ 지시문, 고침 1·2·3 + 다시 출발 켬)이고, 젯슨 LLM 서버(sv_llm_server 0.26.0, --context-cache)에 접속한다.
  - 1.7B: ~/amr_status_llm(배치용).
  - 4B: ~/Desktop/llm_c30 시험 폴더의 같은 서버 파일 복사본 + Qwen3-4B-Instruct-2507 INT4.
  - VLM만 켠 경우에는 노드를 LLM 없이(틀 문장만) 돌렸다. 노트북 부하를 같게 하려는 것이다.
- 객체탐지(YOLO, IPC)는 모든 경우에 그대로 돌렸고, 문서 범위상 모델로 세지 않는다.

## 잰 방법
- 시간
  - VLM 2B: 물체 이름 묻기 한 번(raw_calls inference_ms), 카메라 프레임 → IPC가 결과를 받기까지(frame_to_output_ms).
  - VLM 4B: 한 번 추론(inference_ms), 젯슨 안 전체(대기+추론, jetson_total_ms), 막힘 시작 → 설명(막힘 첫 기록 → 사진 시각 + jetson_total_ms).
  - LLM: 호출 한 번(관제·주변·요약), 관제 요청 → 답(노드 기록), 사건 → 주변 안내(노드 단조 시계. 출발·도착·리프트 감지로 시작 시각 보정).
- 메모리: 젯슨 /proc/meminfo MemAvailable(1초마다). 모델 사용량 = 올리기 전 − 올린 뒤(엔진은 이미 만들어져 있음).
- GPU: tegrastats GR3D_FREQ(1초마다), 실행 10분 구간 평균·최대.
- 경우마다 시작 전 노트북·젯슨에 남은 실행기가 0인지 확인했고, 한 벌만 돌았는지 확인했다(노트북 START 5개).
- 젯슨 VLM 결과 기록은 운영 기본 위치 ~/Desktop/vlm/results/ipc_vlm/(situation_*, thermal_*)에도 남는다(운영 때와 같은 출력 기록).

## 한계
- 카메라는 녹화 재생이고 AMR은 가짜 발행기다. 실제 AMR에서는 사건 수·카메라 장면이 다르다.
- 노트북(WSL)이 IPC 역할을 했다. 실제 IPC에서 IPC 쪽 시간(객체탐지·중계)은 다를 수 있다.
- 입력 사진 예시는 기록 시각으로 녹화 프레임을 다시 찾아 만든 것이다(재생 1장 어긋날 수 있어 눈으로 확인함).
