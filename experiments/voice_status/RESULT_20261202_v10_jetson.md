# AMR 상태 안내 LLM 젯슨 속도 (v10, 2026-12-02, 젯슨 Orin 16GB · Qwen3-4B-Instruct-2507 INT4 AWQ · Edge-LLM)

**결론**
- **LLM만 돌리면 젯슨에서 3초 안에 된다.** 관제·주변 문장은 중앙 2.28초, 90% 2.76초이고 3초 넘은 것은 120번 중 6번(5%, 최대 3.47초)이다. 요약은 중앙 2.54초다.
- **객체탐지 + VLM(2B 이름 붙이기, 4B 막힘 설명)과 같이 돌리기는 이대로는 안 된다.**
  - LLM이 중앙 2.89초, 90% 5.6초로 느려진다. 3초 넘은 것은 68번 중 31번(46%), 요약은 10번 모두 3초를 넘었다(중앙 5.5초).
  - VLM 4B 막힘 설명이 3.7초에서 6.3초로 1.71배 느려진다.
  - VLM 2B 이름 붙이기는 중앙 1.13배(334→377ms), 90%는 529→860ms로 느려진다.
  - 젯슨 남은 메모리는 0.8GB까지 내려갔다.
- **B는 LLM에 쉬지 않고 요청을 보낸 가장 나쁜 경우다.** 실제 노드는 상태가 바뀔 때만 요청한다. v8 운행 기준으로 1분에 약 2.5번이고, LLM이 바쁜 시간은 10% 안팎이다. 그래서 실제로 늦어지는 정도는 이보다 작을 것이다. 다만 막힘(4B가 도는 때)과 정지·출발 안내(LLM이 도는 때)가 같은 순간에 몰리므로, 겹치는 순간에는 위 숫자대로 늦어진다고 봐야 한다.
- **대안(Claude 의견)**
  1. 상태 안내 LLM을 TOP800B(Arc 내장 GPU, OpenVINO)로 옮기는 것이 가장 깔끔하다. 젯슨 VLM과 GPU를 나눠 쓰지 않는다. 노드는 `llm_server` 규약 그대로 붙일 수 있다.
  2. 젯슨에 두려면 입력을 줄여야 한다. 지금 입력 840토큰 가운데 예시 2개가 큰 몫이다. 그리고 막힘 설명(4B)이 도는 동안은 LLM 요청을 미루고 그 순간만 틀 문장을 내는 식으로 겹침을 피해야 한다.
- 문장 내용: 젯슨 INT4 문장이 개발 PC 16비트와 글자까지 같은 것은 140개 중 12개다. 다만 뜻은 대부분 같고 검사 통과는 116/120(97%)으로 개발 PC와 같은 수준이다. 주변 안내 숫자는 0/30이다.

## 1. 결과 표

| | A LLM 혼자 | B 객체탐지 + VLM과 같이 |
|---|---|---|
| 관제 실시간·주변 LLM 한 번(젯슨 안 시간) 중앙 / 90% / 최대 | **2.28초 / 2.76초 / 3.47초** (120번) | **2.89초 / 5.60초 / 7.91초** (68번) |
| 요약 중앙 / 90% / 최대 | 2.54초 / 2.72초 / 2.72초 (20번) | 5.54초 / 6.69초 / 6.69초 (10번) |
| 3초 넘은 비율(관제·주변 / 요약) | **5% (6/120) / 0%** | **46% (31/68) / 100% (10/10)** |
| 왕복(개발 PC → 젯슨 → 개발 PC) | 젯슨 안 시간 + 1ms 안팎 | 같음 |
| VLM 2B 이름 붙이기(이름 부른 프레임) 중앙 / 90% | - | LLM 없을 때 334 / 529ms → LLM과 같이 377 / 860ms (**중앙 1.13배**) |
| VLM 4B 막힘 설명(3초마다) 중앙 / 90% | - | LLM 없을 때 3.69 / 4.87초 → LLM과 같이 6.32 / 7.97초 (**1.71배**) |
| 젯슨 남은 메모리 최솟값 | 10.5GB (LLM만, LLM이 약 4.0GB 씀) | **0.8GB** (LLM + 2B + 4B + 물체 노드) |
| GPU 사용률(GR3D) 평균 / 최대 | 79% / 100% | VLM만 59% → VLM + LLM 93% / 100% |

- 입력은 v8 지시문·예시 그대로다(검사는 v9). 사실 글은 v8 운행(R1~R4) 표본으로, 관제 60개(주변 안내 있는 것 15개 포함)와 요약 10개다.
  - 관제 입력은 중앙 840토큰, 출력은 42토큰이다.
  - A는 두 바퀴(140번)를 돌렸다. B는 노트북 재생이 도는 5분(11:49:42~11:54:38) 안의 요청 78번만 셌다.
- B의 IPC 쪽은 11/27과 같은 방식이다. 노트북(192.168.0.17)이 녹화를 재생하고 amr vision → ipc.launch를 띄웠다(headless, ACS 없음, block_trigger:=path_block, 갤러리 gallery_20261127_neg). 젯슨은 `jetson.launch.py peer:=192.168.0.17 situation_enable:=true`(운영과 같음)다. 녹화는 11/25 컨베이어 2개(155329, 155630)이고 막힘 사건은 4번이다.
  - VLM 기준(LLM 없음)은 같은 재생을 LLM 서버를 끈 채 먼저 돌려 쟀다.
- 11/30 측정(2B VLM과 같이 1.8~1.9배)과 비교하면 이렇다.
  - 이번 2B 중앙 1.13배는 그보다 작다. 11/30은 2B만 돌렸고, 이번에는 2B가 이름을 부르는 프레임이 띄엄띄엄이라 겹치는 순간이 적다.
  - 4B 막힘 설명은 1.71배로 11/30과 비슷한 수준이다.
- 메모리: LLM을 먼저 올리고 VLM을 올리면 셋이 모두 들어갔다(남은 1.3~0.8GB). VLM을 먼저 올린 뒤 LLM을 올리는 순서는 시험하지 않았다(남은 3.4GB로 LLM 4.0GB가 안 들어갈 수 있음).

## 2. 문장 비교: 젯슨 INT4 vs 개발 PC 16비트 (같은 사실 글, 상황 | 영어 원문 | 한국어(Claude 번역))

| 상황 | 판 | 영어 원문 | 한국어(Claude 번역) |
|---|---|---|---|
| R4 출발, 배터리 부족 21% | 젯슨 | public: The robot is moving, please stay clear. / control: The robot is driving with 5 of 5 waypoints left and about 160 m to the final goal. The battery is low at 21%. | 주변: 로봇이 움직입니다, 떨어져 주세요. / 관제: 로봇이 경유지 5곳을 남기고 최종 목적지까지 약 160m 남은 채 주행 중입니다. 배터리가 부족하며 21%입니다. |
| | 개발 PC | (같은 문장) | |
| R1 주행, 경유지 다 지남 | 젯슨 | The robot is driving to the final goal with all 1 waypoints passed and about 6 m left to the final goal. | 로봇이 경유지 1곳을 모두 지나 최종 목적지까지 약 6m 남은 채 주행 중입니다. |
| | 개발 PC | The robot is driving with all 1 waypoint passed and about 6 m left to the final goal. | (같은 뜻) |
| R3 위치 잃었다 되찾음 | 젯슨 | The robot is driving to the final goal with 1 of 1 waypoints left and about 30 m to go. Localization was lost 15 s ago and has been regained. | 로봇이 경유지 1곳을 남기고 최종 목적지까지 약 30m 남은 채 주행 중입니다. 15초 전 위치를 잃었다가 되찾았습니다. |
| | 개발 PC | … Localization was lost 15 s ago and regained 3 s ago. | … 15초 전 위치를 잃었다가 3초 전 되찾았습니다. |
| R1 출발 | 젯슨 | control: The robot is driving to the final goal with 1 of 1 waypoints left, about 60 m ahead. All prior events were normal and sensors are awake. | 로봇이 경유지 1곳을 남기고 약 60m 앞 최종 목적지로 주행 중입니다. 앞선 사건은 모두 정상이었고 센서는 깨어 있습니다.("앞선 사건 모두 정상"은 사실 글에 없는 덧붙임) |
| | 개발 PC | The robot is driving with 1 of 1 waypoints left and about 60 m to the final goal. | 로봇이 경유지 1곳을 남기고 최종 목적지까지 약 60m 남은 채 주행 중입니다. |
| R1 구간 요약 | 젯슨 | The robot has driven 60 m in 2 min 8 s, passed 1 of 1 waypoints, and stopped for an obstacle ahead (person) that cleared after 6 s; the battery remained at 45%. | 로봇이 2분 8초 동안 60m를 달려 경유지 1곳을 지났고, 앞의 사람 때문에 멈췄다가 6초 뒤 풀렸습니다. 배터리는 45% 그대로입니다. |
| | 개발 PC | The robot completed a 60 m leg in 2 min 8 s, passing 1 of 1 waypoints, with a stop for a person that cleared after 6 s; the battery remained at 45%. | (같은 뜻) |

- 젯슨 문장이 검사에서 탈락한 4번(2개 사실 글 × 2바퀴)은 이렇다. 탈락하면 틀 문장이 나간다.
  - 3문장으로 길이 초과("No faults or stops reported" 덧붙임) 1개
  - "an obstacle ahead of a person … cleared 6 s ago"(계산한 시각) 1개
- INT4는 탐욕(greedy) 생성이라 같은 입력이면 같은 문장이 나온다(두 바퀴 결과가 같음). 16비트와는 낱말·어순이 조금 다르다.

## 3. 만든 것·운영 영향

| 파일 | 내용 |
|---|---|
| `v10/jetson/sv_llm_server.py` | 젯슨 Edge-LLM LLM 서버(TCP, `llm_server` 규약). 11/30 모델·엔진 폴더 `~/Desktop/llm_c30` 재사용(새 양자화 없음) |
| `ros_ws/src/amr_status_voice` 백엔드 `jetson_edge_llm` | 노드가 젯슨 서버(`llm.server`, 기본 192.168.0.26:39511)에 접속 |
| `v10/bench_jetson.py`, `v10/analyze10.py` | 측정(v8 사실 글 70개, 시간·검사·16비트 비교), 정리 |
| `v10/jetson/vlm_monitor.py` | 준비만 함. VLM 시간은 노트북 IPC 기록(responses.jsonl, situation.jsonl)으로 재서 쓰지 않음 |
| 노트북 `~/sv_replay_20261202.sh` | 11/27 `name_replay_20261127.sh` 복사본(결과 폴더만 `~/sv_replay_20261202/`) |

- 끝난 뒤
  - 젯슨: LLM 서버·VLM·tegrastats를 모두 껐다(VLM 꺼짐, 시작 전과 같음, 남은 메모리 12.6GB). 운영 파일(config·launch·src·scripts 60개) 지문이 시작 전과 같다.
  - 노트북: 띄운 프로세스가 남지 않았다. ACS는 쓰지 않았고 인증키도 쓰지 않았다.
- 시험 중 실수와 결과
  - A를 끝낸 뒤 `pkill -f`로 LLM 서버를 끄려 했는데 원격 셸만 죽고 서버는 남았다. 그 상태로 VLM을 켜서 "LLM + VLM이 함께 메모리에 들어감"을 먼저 보게 됐다.
  - B 기준 측정 전에 LLM 서버를 끄고, LLM 먼저 → VLM 순서로 다시 올렸다. 측정값에는 영향이 없다.
- 원본(git 밖): `results/v10_jetson/` — A.jsonl, B.jsonl, summary.json, laptop/(base·withllm IPC 기록), jetson/(메모리·tegrastats·서버 로그), 운영 파일 지문 전후.
