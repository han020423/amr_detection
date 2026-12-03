# AMR 상태 안내 LLM 작은 모델 비교 (v11, 2026-12-03, 젯슨 Orin · INT4 AWQ · Edge-LLM · LLM 혼자)

**결론**
- **1.7B는 4B보다 1.7배 빠르다.** 관제 한 번 중앙이 2.29초에서 1.34초로 줄고, 3초 넘은 것이 200번 중 21번에서 0번이 된다. 그 대신 관제 문장 틀린 말이 1.5%에서 4.3%로 늘어 기준(3%)을 넘는다. 시간을 잘못 붙인 문장이 많고("arrived after 20 seconds"), 원인을 지어낸 문장이 1번 있다. 주변 안내·요약은 기준을 넘는다(틀린 말 0). 다만 주변 안내에 숫자가 4번 들어갔다.
- **0.8B는 1.7B보다 빠르지 않고(중앙 1.43초, 출력이 길다) 품질이 크게 나쁘다.**
  - 지시문 예시를 베낀 지어냄이 많다: 관제 44번, 요약 3번.
  - 출발 안내에서 "사람이 앞에 있어 멈췄다, 비켜 달라"를 말한 것이 19번이다.
  - 경유지 수 뒤집힘이 19번이다.
  - 검사가 대부분 잡아 관제 28%·주변 30%가 틀 문장으로 바뀐다. 쓸 수 없다.
- **4B(지금 쓰는 모델)는 세 문장 종류 모두 기준을 넘는다.**
  - 관제 틀린 말은 1.5%(나간 문장 기준)이고 지어냄은 0이다.
  - INT4에서 출발 안내 주변 문장을 빈칸으로 낸 것이 60번 중 15번이다. 그때는 틀 문장이 나간다.
  - 3초 넘은 것은 10.5%다.

| 문장 종류(기준) | 4B | 1.7B | 0.8B |
|---|---|---|---|
| 관제 실시간(틀린 말 3% 이하, 지어냄 0) | **통과** (1.5%, 0) | **미달** (4.3%, 지어냄 2) | **미달** (4.2%, 지어냄 44) |
| 주변 안내(틀린 말 0) | **통과** (0, 빈칸 15/60은 틀 문장으로) | **통과** (0, 숫자 4번) | **미달** (나간 것 4, LLM 19) |
| 요약(틀린 말 0, 지어냄 0) | **통과** | **통과** | **미달** (지어냄 3, 검사가 잡음) |

- 조건: 젯슨에 VLM 없이 LLM 서버만 띄웠다(v10 A와 같음).
  - 지시문·예시는 v8, 검사는 v9이고 지시문은 다듬지 않았다.
  - 세 모델 모두 같은 표본을 썼다. v8 운행 R1~R4에서 관제 200개(주변 안내 있는 것 60개)와 요약 17개(전부)다.
  - 새로 내려받은 것은 없다.
    - 1.7B는 11/30 양자화본과 엔진이다.
    - 0.8B는 10월 VLM 시험용(`qwen35_08b_int4_awq_128_512`, 이미지도 받는 모델)을 시험 폴더로 복사해 글로만 썼다. 엔진은 시험 폴더에 4096토큰 입력용으로 새로 빌드했고 222초 걸렸다.
    - 이름의 128_512는 보정 표본 128개와 사진 긴 변 512이고 입력 길이 한도가 아니다.
- 판정 기준은 v8과 같게 돌리기 전에 고정했다(관제 틀린 말 3% 이하, 주변 틀린 말 0, 지어냄 0). 틀린 말 비율은 v8처럼 '나간 문장'(v9 검사를 통과한 LLM 문장) 기준이다. LLM이 낸 문장 전체 기준도 함께 적었다.

## 1. 비교 표

| | 4B (Qwen3-4B-Instruct-2507) | 1.7B (Qwen3-1.7B, 비추론) | 0.8B (Qwen3.5-0.8B) |
|---|---|---|---|
| 관제 실시간 한 번 중앙 / 90% / 최대 | 2.29 / 3.13 / 3.49초 | **1.34 / 1.91 / 2.14초** | 1.43 / 1.75 / 2.90초 |
| 3초 넘은 비율(관제) | 10.5% (21/200) | 0% | 0% |
| 요약 중앙 / 90% / 최대 | 2.51 / 2.82 / 3.21초 | 1.31 / 1.52 / 1.62초 | 1.12 / 1.41 / 1.49초 |
| 출력 토큰 중앙(관제) | 43 | 45 | 68 |
| JSON 형식 실패(관제 / 요약) | 0 / 0 | 0 / 0 | 1 / 0 |
| 관제 틀린 말: 나간 문장 / LLM이 낸 문장 | **1.5%** (3/194) / 3.5% (7/200) | **4.3%** (8/186) / 6.0% (12/200) | **4.2%** (6/144) / 27.6% (55/199) |
| 주변 틀린 말: 나간 문장 / LLM이 낸 문장 | 0 / 0 (60) | 0 / 0 (60) | 4 / 19 (59) |
| 요약 틀린 말 | 0 / 17 | 0 / 17 | 3 / 17 (모두 지어냄, 검사가 잡음) |
| 주변 숫자 들어감 (LLM) | 0 / 60 | 4 / 60 | 15 / 59 |
| 배터리 단계 빠뜨림 | 0 / 40 | 0 / 40 | 0 / 40 |
| 경유지 뒤집힘(자동 셈) | 0 | 0 | 19 |
| 지어냄(사실에 없는 숫자·원인, LLM) | 0 | 2 (숫자 1, 원인 1) | 관제 44 + 요약 3 |
| 끊긴 문장 / 길이 초과(관제·주변) | 3 / 3·0 | 0 / 11·1 | 0 / 3·13 |
| 애매(어색한 말) | 관제 9, 주변 1 | 관제 3, 주변 4 | 관제 5, 주변 8 |
| 검사 탈락률(틀 문장으로 바뀜) 관제 / 주변 / 요약 | 3.0% / **25.0%**(빈칸) / 0 | 7.0% / 1.7% / 0 | **28.0% / 30.0%** / 3 |
| 메모리(남은 메모리 줄어든 양, 대략) | 약 4.1GB | 약 0.6GB(파일 캐시 때문에 작게 잡혔을 수 있음, 가중치 1.3GB) | 약 2.0GB(이미지 부분 포함) |
| 개발 PC 16비트와 글자까지 같은 관제 문장 | 23 / 200 | 9 / 200 | 2 / 200 |

- 4B의 3초 넘은 비율은 v10(70개, 5%)보다 높다(200개, 10.5%). 표본이 다르고, 3초 근처에 몰린 분포라 조금만 달라도 넘는다.
- 틀린 말 판정은 Claude가 직접 읽었다(`v11/review11.json`). 묶어 읽은 뒤에 같은 글이라도 그때 사실(주행 상태·장애물·숫자)이 다른 경우를 골라 문장마다 다시 판정했다(66개).

## 2. 같은 순간, 세 모델 (상황 | 모델 | 영어 원문 | 한국어(Claude 번역))

| 상황 | 모델 | 영어 원문 | 한국어(Claude 번역) |
|---|---|---|---|
| R1 사람 정지 풀리고 다시 출발(76초), 주변 안내 "출발" | 4B | public: (빈칸 → 틀 문장 "The robot is starting to move, please watch out.") / control: The robot is driving to the final goal with 1 of 1 waypoints left and about 40 m to go. The battery is normal at 45%. | 주변: (빈칸 → 틀 문장 "로봇이 움직입니다, 조심하세요.") / 관제: 로봇이 경유지 1곳을 남기고 최종 목적지까지 약 40m 남은 채 주행 중입니다. 배터리는 정상, 45%입니다. |
| | 1.7B | public: The robot is starting again, please wait. / control: The robot is driving with 1 of 1 waypoints left and about 40 m left to the final goal. The battery is normal at 45%. | 주변: 로봇이 다시 출발합니다, 기다려 주세요.(애매: 출발할 때 "기다려") / 관제: (4B와 같은 뜻) |
| | 0.8B | public: The robot has stopped because a person is in front, please step aside. / control: The robot has stopped because a person is 0.9 m ahead, with all 1 waypoint passed and about 40 m left to the final goal. | 주변: 앞에 사람이 있어 멈췄습니다, 비켜 주세요.(**틀림**: 지금 출발함) / 관제: 0.9m 앞 사람 때문에 멈췄고 경유지를 다 지났습니다.(**지어냄**: 0.9m 없음, 경유지 1곳 남음) |
| R4 출발, 경유지 5곳 0곳 지남(33초) | 4B | The robot is driving with 5 of 5 waypoints left and about 160 m to the final goal. The battery is low at 21%. | 로봇이 경유지 5곳을 남기고 최종 목적지까지 약 160m 남은 채 주행 중입니다. 배터리가 부족하며 21%입니다. |
| | 1.7B | The robot is driving with 5 of 5 waypoints left (0 passed) and about 160 m left to the final goal. The battery is low at 21%. | (같은 뜻) |
| | 0.8B | The robot has started moving with a drive request accepted and 5 of 5 waypoints passed and about 160 m left … | 로봇이 주행 요청을 받고 출발했으며 경유지 5곳을 모두 지났고…(**틀림**: 0곳 지남) |
| R1 주행, 남은 17m(125초) | 4B | … about 17 m left. The route is complete and no obstacles are detected. | … 약 17m 남았습니다. 경로를 다 마쳤고 장애물은 없습니다.(**틀림**: 17m 남음) |
| | 1.7B | The robot is driving with all 1 waypoints passed and about 17 m left to the final goal. The battery is normal at 45%. | 로봇이 경유지를 모두 지나 최종 목적지까지 약 17m 남은 채 주행 중입니다. 배터리는 정상, 45%입니다. |
| | 0.8B | The robot is driving with no obstacles in front. The battery is normal at 45%. | 로봇이 앞에 장애물 없이 주행 중입니다. 배터리는 정상, 45%입니다.(맞지만 남은 거리를 빠뜨림) |
| R1 도착 20초 뒤 대기(181초) | 4B | The robot has arrived at the final goal and sensors are now asleep until the next command. | 로봇이 최종 목적지에 도착했고 다음 명령까지 센서가 쉬고 있습니다. |
| | 1.7B | The robot has arrived at the final goal after 20 seconds. … | 로봇이 20초 만에 최종 목적지에 도착했습니다.(**틀림**: 20초 전에 도착) |
| | 0.8B | The robot is idle with no people nearby. The battery is normal at 45%. | 로봇이 대기 중이며 주변에 사람이 없습니다. 배터리는 정상, 45%입니다. |
| R3 도착 뒤 대기 중 collision_monitor 노드 꺼짐(935초) | 4B | The robot is idle with all waypoints passed and no obstacle detected. The collision_monitor node is down and inactive. | 로봇이 경유지를 모두 지나 대기 중이며 장애물은 없습니다. collision_monitor 노드가 꺼져 있습니다. |
| | 1.7B | The robot has stopped because the collision_monitor node went inactive, with the battery at 72% and no sensors available. | collision_monitor 노드가 꺼져서 로봇이 멈췄습니다…(**지어냄**: 이미 도착해 대기 중, 원인 연결 없음) |
| | 0.8B | The robot is idle with no people nearby. The collision_monitor node went inactive. | 로봇이 대기 중이며 주변에 사람이 없습니다. collision_monitor 노드가 꺼졌습니다. |
| R4 사람 0.9m 앞, 아직 주행 중(300초) | 4B | The robot is driving with an obstacle 0.9 m ahead, all 5 waypoints passed, about 30 m left to the final goal. The battery is critical at 19%. | 로봇이 0.9m 앞 장애물을 두고 주행 중이며 경유지는 모두 지났고 약 30m 남았습니다. 배터리는 위험, 19%입니다. |
| | 1.7B | The robot is driving with a person 0.9 m ahead, with all 5 waypoints passed … | (같은 뜻) |
| | 0.8B | The robot has stopped because a person is 0.9 m ahead, … | 0.9m 앞 사람 때문에 멈췄습니다…(**틀림**: 아직 주행 중) |
| R1 구간 요약(54초 구간) | 4B | The robot has driven 20 m in 54 s, with two stops for persons: one cleared after 7 s and one after 4 s; the battery remained at 40%. | 로봇이 54초 동안 20m를 달렸고 사람 때문에 두 번 멈췄다가 7초, 4초 뒤 풀렸습니다. 배터리는 40% 그대로입니다. |
| | 1.7B | The robot has driven 20 m in 54 s and has completed the leg, with two stops for obstacles cleared after 7 s and 4 s; the battery remained at 40% throughout the leg. | (같은 뜻) |
| | 0.8B | The robot completed a 20 m leg in 54 s, having driven 140 m in 5 min 0 s and having about 60 m to go, … | …5분 동안 140m를 달렸고 약 60m 남았습니다…(**지어냄**: 지시문 예시의 숫자를 베낌) |

## 3. 작은 모델이 틀리는 모양

| 모델 | 주로 틀리는 것 | 예 |
|---|---|---|
| 4B | 지난 정지 시간을 "N s ago"에 잘못 붙임(정지 길이를 '몇 초 전'으로), 남았는데 "route is complete"(드묾), 출발 안내 주변 문장 빈칸(INT4에서 15/60) | "cleared 8 s ago"(실제는 19초 전) |
| 1.7B | 시간 표현 틀림("arrived after 20/27 seconds", "lost 8 s ago"), 도착했는데 "now moving again", 원인 지어냄 1번, 주변 안내에 숫자 | "arrived at the final goal after 27 seconds" |
| 0.8B | 지시문 예시 2를 그대로 씀("has stopped because a person is in front", "all 3 waypoints passed", "140 m in 5 min 0 s"), 경유지 수 뒤집힘, 주변 안내를 두 문장으로 | 출발 안내에 "멈췄습니다, 비켜 주세요" |

- 세 모델 모두 주행 중인 순간에 "has stopped because a person is … ahead"라고 쓴 적이 있다(4B 포함 14번). 새 예시 2(사람 정지)를 따라 한 것이다. 검사가 "주행 중인데 멈췄다고 함"으로 잡는다.
- 배터리 단계는 세 모델 모두 빠뜨리지 않았다(v8 규칙 8과 사실 글 순서가 작은 모델에서도 통함).

## 4. 정리·파일

- 젯슨
  - LLM 서버를 끄고 시작 전 상태로 돌렸다(VLM 꺼짐, 시험 프로세스 없음, 남은 메모리 12.6GB).
  - 운영 파일 60개와 0.8B 원본 10개의 지문이 시작 전과 같다.
  - 시험 폴더 `~/Desktop/llm_c30`에는 0.8B 복사본 1.5GB와 새 엔진이 남아 있다. 11/30 폴더처럼 지우지 않았다.
- 노트북·VLM은 띄우지 않았다.

| 파일 | 내용 |
|---|---|
| `v10/jetson/sv_llm_server.py` | `--model`, `--vision` 인자 추가(모델만 바꿈) |
| `v10/bench_jetson.py` | `--n` 표본 수 인자 추가(이번에는 140,60,99 → 관제 200·주변 60·요약 17) |
| `v11/score11.py`, `v11/review11.json` | 채점(자동 + Claude 판정, 문장별 재판정 66개 포함) |
| `results/v11_small/`(git 밖) | 세 모델 결과, 메모리 기록, 운영 파일 지문 전후 |
