# AMR 상태 안내 ROS 2 노드 (v7, 2026-12-01, 개발 PC WSL 시험)

**결론: v6 엔진을 그대로 쓰는 ROS 2 Jazzy 노드 `amr_status_voice`를 만들었다. 가상 운행을 실제 ROS 메시지로 바꿔 노드에 넣고 오프라인 v6과 비교했다.**
- **LLM 없이:** 운행 2개 × 7단계 = 14개 모두 사건·상태 문장·주변 안내·요약이 시각까지 같았다.
- **LLM 켜고 오프라인처럼 기다리는 방식:** 사건·요약이 같았고, 같은 사실 글을 받은 LLM 요청 103건은 원문까지 같았다.
- **LLM을 실제 시간으로 돌릴 때:** 처음 200초의 사건·주변 안내·요약이 문장까지 같았다(시각만 0.1초 차이). LLM이 판단 주기를 막지 않았다(판단 간격 최대 0.106초).
- 토픽이 일부만 와도(B·C·E·F), 메시지 패키지가 없어도 노드는 죽지 않고 "없음"으로 처리했다.

- 엔진(사실 정리·말할 순간·지시문·검사·틀 문장)은 v6 그대로다(태그 `voice-v6-20261201`). 문장 품질 고침 다섯 가지는 이번에 하지 않았다.
- 접속·발행 범위: IPC·젯슨·노트북·ACS에 접속하지 않았다. 푸시하지 않았고 로컬 커밋만 했다.
- 시험 환경: 개발 PC WSL(Ubuntu-24.04, ROS 2 Jazzy), 도메인 79, localhost만. apt 설치는 하지 않았다(nav2_msgs·vision_msgs 등은 이미 있었다).

## 1. 만든 것 (`ros_ws/src/amr_status_voice`)

| 파일 | 내용 |
|---|---|
| `amr_status_voice/node.py` | 노드. 65개 토픽 구독(실제 타입), 10Hz 판단, 출력 4개, QoS·이름·타입 설정, 단조 시계, 시험용 lockstep 모드 |
| `amr_status_voice/core.py` | v6 엔진 불러오기 + v5 패치 3가지(run5.py와 같은 줄) + LiveEngine(LLM만 일꾼 스레드로, 사실 글은 그 순간에 만듦) |
| `amr_status_voice/engine_v6/` | experiments v6 엔진 파일 15개 복사본(고치지 않음, `tools/sync_engine.py`, 시험으로 같은지 확인) |
| `amr_status_voice/convert.py` | 토픽별 실제 타입 ↔ 엔진 값 변환(받기·내기) |
| `amr_status_voice/llm_backends.py`, `llm_worker.py` | LLM 백엔드: none / hf_inproc / hf_worker(별도 프로세스) / llm_server(TCP 서버 접속) / jetson_edge_llm·openvino(자리만) |
| `amr_status_voice/replay.py` | 시험용 재생기(가상 운행 → 실제 메시지), `replay_check`(노드와 한 프로세스) |
| `config/status_voice.yaml`, `config/status_voice_devpc_llm.yaml` | 설정(토픽 이름·타입·QoS·바뀔 때만 오는 토픽·LLM 백엔드·기준값) |
| `launch/status_voice.launch.py` | 실행 |
| `README.md` | 토픽 표, 실행 명령, IPC에서 확인할 것 |
| `test/`, `tools/` | 변환 왕복 시험, 엔진 사본 시험, 비교 도구, 재생 시험 스크립트 |

### 내는 토픽 (std_msgs/String)

| 토픽 | 내용 | 예(이번 시험에서 실제로 나간 것) |
|---|---|---|
| `/amr/voice/text` | 주변 안내 JSON | `{"text": "The robot is moving towards the final goal, please stay clear.", "lang": "en", "kind": "start", "priority": 4, "mode": "llm", "stamp": …, "t": 34.7}` |
| `/amr/voice/text_plain` | 주변 안내 글만(제어 3.3.7용) | `The robot is moving towards the final goal, please stay clear.` |
| `/amr/status/text` | 관제 실시간 상태 JSON | `{"text": "The robot is idle and its sensors are asleep.", "kind": "status", "mode": "template", …}` |
| `/amr/status/summary` | 구간·주기 요약 JSON | `{"text": "The robot completed a 60 m leg in 2 min 8 s, passing 1 of 1 waypoints, with a stop for a person that cleared after 6 s; the battery remained at 45%.", "kind": "leg_done", "mode": "llm", …}` |

- 한국어(Claude 번역): 출발 안내는 "로봇이 최종 목적지로 움직입니다, 떨어져 주세요."이고, 요약은 "로봇이 2분 8초 동안 60m 구간을 마쳤고 경유지 1곳을 지났으며, 사람 때문에 한 번 멈췄다가 6초 뒤 풀렸습니다. 배터리는 45% 그대로입니다."이다.

### 실행 명령 (개발 PC WSL)

```bash
source /opt/ros/jazzy/setup.bash
```
```bash
mkdir -p ~/amr_status_voice_ws && cd ~/amr_status_voice_ws && colcon build --base-paths /mnt/c/Users/RND-001/prj/amr_detection/.claude/worktrees/voice-status-20261130-37edbd/ros_ws/src/amr_status_voice
```
```bash
source ~/amr_status_voice_ws/install/setup.bash && ros2 launch amr_status_voice status_voice.launch.py
```
LLM을 켤 때는 Windows 쪽 LLM 서버를 먼저 띄운다(Git Bash, 저장소 폴더에서).
```bash
/c/Users/RND-001/prj/amr_detection/.venv/Scripts/python.exe ros_ws/src/amr_status_voice/amr_status_voice/llm_worker.py --model C:/Users/RND-001/llm_models/Qwen3-4B-Instruct-2507 --listen 127.0.0.1:39511
```
```bash
ros2 launch amr_status_voice status_voice.launch.py config:=$HOME/amr_status_voice_ws/install/amr_status_voice/share/amr_status_voice/config/status_voice_devpc_llm.yaml
```

## 2. 확인 시험 결과

| # | 시험 | 결과 | 판정 |
|---|---|---|---|
| 1 | 변환 왕복: 가상 운행 65개(v2 61 + v4 R1~R4·TUNE)의 모든 토픽 값 → 실제 메시지 → 값 | 65/65종 토픽, 값 78,321개 다름 0(방향각은 2π 차이를 같게 봄) | 통과 |
| 2 | 엔진 사본이 experiments v6과 같은지 | 15개 파일 같음 | 통과 |
| 3 | LLM 없이 재생 비교(lockstep): R1·R2 × A·B·C·E·F·A_stream·A_latched 14개 | 14/14 모두 시각까지 같음(사건 504·상태 문장 2,133·주변 안내 287·요약 54, 비교 6가지 × 14 = 84 모두 같음). 메시지 9,775,733개, 보낸 수 = 받은 수 | 통과 |
| 4 | 토픽 일부만(B 경로 없음, C 주행 단계 없음, E 첫 목록만, F 최소) | 14개 중 8개가 이 조건. 노드 죽지 않음, 받은 메시지 = 보낸 메시지(넘김 0), 결과가 오프라인과 같음(빠진 것은 "없음"으로 처리) | 통과 |
| 5 | 메시지 패키지 없음(nav2·vision 타입 3개를 없는 이름으로 바꿈, 실제 시간 100초) | 그 3개 구독만 건너뛰고 경고 한 줄. 노드 계속, 출력 나감 | 통과 |
| 6 | LLM 켜고 오프라인처럼 기다림(R1 A 45분, Qwen3-4B, llm_server) | 사건 47·요약 5(사실 글·문장)가 시각까지 같음. 같은 사실 글의 LLM 원문 103/103 같음. 관제 문장 276 vs 292(아래) | 통과 |
| 7 | LLM 실제 시간(R1 A 처음 200초, 일꾼 스레드, llm_server) | 사건 8개 순서·내용 같음(시각 +0.1초), 주변 안내 4개·요약 1개 문장까지 같음, 같은 사실 글 33/33 원문 같음. LLM 평균 1.28초·최대 2.3초. 판단 간격 최대 0.106초. 메시지 69,444개 빠짐 0 | 통과 |

- 6번 관제 문장 차이: LLM 처리 시간이 오프라인보다 조금 짧아(일꾼 서버 평균 1.40초, 오프라인 1.66초) 다음 요청 시각이 밀린 것이다. 같은 사실 글에는 같은 문장이 나왔다.
  - 주변 안내는 노드 24개, 오프라인 21개다. 오프라인에서는 사람이 비키는 순간 정지 안내가 다시 요청되면서 출발 안내 2개가 밀려 버려졌는데, 노드에서는 LLM이 빨라 안 밀렸다.
  - 이 밀림은 v6 결과 문서 4절에 적은 엔진 동작으로, 시각에 따라 나기도 하고 안 나기도 한다.
- 7번은 노드가 실제로 운용되는 방식이다. 판단·구독은 콜백에서 하고 LLM은 일꾼 스레드에서 돌린다. 상태가 바뀌면 틀 문장이 먼저 나가고, LLM 문장이 오면 바뀐다(상태 문장 76개 중 틀 40·LLM 36, 오프라인 75개 중 40·35).

## 3. 시험 중 찾아서 고친 것

| 무엇 | 원인 | 고침 |
|---|---|---|
| 도메인 79에서 노드와 재생기가 서로 안 보임 | 개발 PC WSL은 미러 네트워크 + Hyper-V 방화벽. 들어오는 통신을 막고 도메인 61 포트(UDP 22650–22859)만 연다. 같은 WSL 안 프로세스끼리도 막힘(도메인 0·7·33·79·120 모두 확인) | 방화벽은 건드리지 않았다. 도메인 61은 IPC·젯슨과 이어져 쓰지 않았다. 노드와 재생기를 한 프로세스(같은 DDS 참여자)에 넣는 `replay_check`로 시험했다. 메시지 타입·QoS·변환·구독·발행은 실제와 같다 |
| WSL에서 Windows 파이썬(LLM 있음)을 바로 못 띄움 | WSL의 Windows 프로그램 실행 연동이 꺼져 있음(Exec format error). WSL 파이썬에는 transformers가 없음 | 설치하지 않고 `llm_server` 백엔드를 추가했다. Windows .venv에서 `llm_worker.py --listen 127.0.0.1:39511`, 노드는 TCP로 접속. 젯슨 등 다른 장비에 LLM을 둘 때도 같은 방식이다 |
| 실제 시간 시험에서 도착이 10초쯤 늦게 잡힘 | 노드가 ROS 시계(시스템 시각)를 썼는데, 이 WSL은 시스템 시각이 단조 시계보다 약 5% 빨리 감(200초에 약 10초) | 엔진 시각을 단조(steady) 시계로 바꿨다(use_sim_time일 때만 ROS 시계). IPC에서 NTP로 시각이 튈 때도 안전하다 |
| 실제 시간 시험에서 메시지가 밀림·6개 빠짐 | 시험 실행기가 spin_once에 매번 다른 대기 시간을 줘서 rclpy가 콜백을 하나씩만 처리함(노드는 rclpy.spin을 써서 해당 없음) | 시험 실행기만 고쳤다. 고친 뒤 빠짐 0 |
| 노드가 자기 로그(/rosout)를 받아 시험 순서가 흔들릴 수 있음 | /rosout을 구독하는데 같은 프로세스 로그도 들어옴 | 이 노드·재생기 이름의 로그는 받지 않게 했다(엔진은 ERROR 이상만 쓰므로 결과 영향 없음) |

## 4. IPC에서 확인할 것

| # | 확인할 것 | 왜 |
|---|---|---|
| 1 | 각 토픽 실제 타입(`ros2 topic info -v`)이 README 표와 같은지 | String(JSON)·Bool·Float64 등은 가정. 다르면 `topics.types` |
| 2 | 발행 QoS(RELIABLE/BEST_EFFORT, TRANSIENT_LOCAL) | 기본 구독은 BEST_EFFORT·VOLATILE이라 둘 다 받는다. 바뀔 때만 오는 토픽(route_markers·stations·액션 status)이 TRANSIENT_LOCAL이면 노드를 늦게 켤 때 마지막 값을 받으려고 `qos.overrides`를 넣을지 정한다 |
| 3 | route_status·velocity_status 발행 방식(주기/바뀔 때만) | latched 60초 유지 여부 |
| 4 | route_markers Marker.type(0 목적지, 2 경유지 가정)과 DELETEALL 사용 | 남은 거리·도착 |
| 5 | `/amr/vision/detections` 좌표(광학 z=앞, x=옆), class_id `registered:<이름>` | 사람·등록 물체 이름 붙이기 |
| 6 | 배터리·리프트 실제 이름·타입 | 가칭. `topics.remap`·`topics.types` |
| 7 | `/wheel_rpm_left·right`, `/amr/imu/rpy` 타입 | Float64·Float64MultiArray 가정 |
| 8 | 출발 순간 주행 단계(driving)가 바퀴 RPM보다 먼저 오는지 | 시험 실행기가 밀렸을 때 한 번, 출발 직전 0.1초 "원인 모를 정지" 사건이 생겼다(고친 뒤 재현 안 됨). 실제 메시지 순서가 그렇다면 v6 규칙(주행 단계 driving + 바퀴 0이 1초 → 정지)이 출발 때 잠깐 정지로 볼 수 있다 |
| 9 | 노드 CPU·메모리(LLM 없이)와 LLM 위치 | 시험용 IPC(0.250) 기준으로는 GPU가 없다. 실제 TOP800B는 Arc 내장 GPU가 있어 OpenVINO 백엔드 후보다(지금 자리만). 젯슨에 `llm_worker.py --listen` 같은 서버를 두는 방법도 있다 |
| 10 | ROS_DOMAIN_ID·DDS | 제어·AI 통합 원안(AI Fast DDS)과 맞춘다. IPC는 개발 PC WSL 같은 방화벽 문제는 없을 것이나 다른 프로세스와 실제로 통신되는지 먼저 본다 |
| 11 | 제어 3.3.7(음성)·ACS가 출력 토픽을 받는지 | `/amr/voice/text_plain`은 글만, 나머지는 JSON |

## 5. 원본

- `results/v7_ros_dry_final`: LLM 없이 14개. `results/v7_ros_llm_sync`: LLM 기다리기. `results/v7_ros_llm_rt`: LLM 실제 시간. `results/v7_ros_skip`: 패키지 없음 시험. 모두 git 밖이다.
- 비교 명령: `python ros_ws/src/amr_status_voice/tools/compare_offline.py <노드 runs.jsonl> <오프라인 runs.jsonl>`. 오프라인 기준은 `results/v6_dry`(LLM 없이)와 `results/v6_final`(LLM)이다.
- GPU는 쓰기 전과 뒤에 LLM 분석 세션에 알렸다(3번 썼고 매번 반환을 확인했다).
