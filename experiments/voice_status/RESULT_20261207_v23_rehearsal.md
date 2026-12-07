# 상태 안내 실제 배치 리허설 (5번, 2026-12-07)

## 결론
- **배치·실행 방법은 그대로 옮길 수 있는 상태다.**
  - 실제와 같은 순서로 띄웠다: 젯슨 VLM → 젯슨 LLM 서버 → 노트북(IPC 역할) 카메라·객체탐지·VLM 중계 → 상태 안내 노드.
  - 가짜 AMR이 낸 30분 운행 동안 노드는 죽지 않았다. 출력 토픽 4개도 계속 나왔다.
  - 젯슨 LLM 서버를 꺼도 틀 문장으로 계속 나갔고, 다시 켜면 LLM 문장으로 돌아왔다.
  - 설치 안내는 `ros_ws/src/amr_status_voice/INSTALL_AMR.md`에 있다.
- **합격 기준 6개 중 2개를 넘지 못했다. 둘 다 원인이 같다.**
  - 원인: 실제 카메라 입력에서는 관제 LLM 요청이 시뮬레이션의 약 10배(30분 683번, 2초마다 1번)로 많았다.
    - 주변 사람 수·거리가 매초 흔들린다(0명 ↔ 1명).
    - 객체탐지의 ERROR 로그("원본 프레임이 너무 오래됨")가 사건으로 들어와 상태가 계속 "바뀐" 것으로 잡혔다.
  - 그 결과 1: LLM이 만드는 주변 안내가 관제 요청 뒤에 줄을 서서 2~7.5초 늦었다.
  - 그 결과 2: 젯슨 GPU가 바빠 VLM 4B 막힘 설명이 1.5배 느려졌다.
  - LLM 없이 틀 문장으로 낸 안내는 1.3초 안이었다(LLM 서버 끈 동안 5개 모두).
  - 고칠 방법은 아래 "고칠 것"에 적었다. 이번에는 고치지 않았다(계획 밖).
- **문장 정확성은 기준을 지켰다.**
  - 틀린 말 0, 지어낸 말 0이다.
  - 애매 21개는 객체탐지 오류 로그를 "Event 11 s ago: amr_vision: ValueError…"처럼 꼬리표째 옮긴 문장이다.
- **ACS로 보내지 않았고 인증키도 쓰지 않았다.**
  - 실제 AMR·IPC(0.250)·제어 코드는 건드리지 않았다.
  - 노트북 DDS는 이 장비 안(localhost)과 젯슨(static peer)만 연결하므로, 가짜 제어 토픽이 실제 IPC에 닿지 않는다.

## 합격 기준 (돌리기 전 고정) 결과

| 기준 | 결과 | 판정 |
|---|---|---|
| 주변 안내: 사건 뒤 1.5초 안 | LLM 안내 22개: 중앙 약 3.6초(0.9~7.4초), 1.5초 안 2개. 사건 34개 중 12개는 LLM 기다리는 사이 다음 사건에 밀려 빠짐(`dropped`). 틀 문장 안내(LLM 끈 동안) 5개: 0.2~1.3초 | **미달** |
| 관제: 90%가 3초 안 | LLM 요청 시작→반영: 중앙 1.8초, 90% 2.6초(3초 넘음 23/683 = 3.4%) | 통과 |
| 틀린 말 3% 이하, 지어냄 0 | 나간 LLM 관제 (사실, 문장) 638개 기계 검사 + 무작위 40개 직접 읽음: 틀림 0, 지어냄 0, 애매(꼬리표째 옮김) 21. 주변 LLM 24개·요약 5개 모두 맞음 | 통과 |
| 젯슨 남은 메모리 1GB 이상 | 최소 2.06GB(VLM 2B·4B + LLM 1.7B) | 통과 |
| VLM 막힘 설명 1.3배 넘게 느려지지 않음 | 4B 중앙 5.73초 vs 기준(LLM·노드 없음) 3.82초 = **1.50배**. 2B 90% 0.53 vs 0.39초 = 1.36배. 고장 시험 10분(요청 적음)은 4B 1.19배 | **미달** |
| 30분 노드 안 죽음, LLM 서버 꺼도 문장 계속 | 노드는 끝까지 살아 있었고 판단 간격은 최대 0.26초였다. 서버를 끄면 틀 문장, 켜면 11초 뒤 LLM 문장이 돌아왔다 | 통과 |

- **늦음은 노드 단조 시계로 쟀다.** 노트북 WSL 시스템 시계가 600초에 약 7초 튀어(11/25에 본 문제), 벽시계로 재면 늦음이 부풀려진다.
- **노트북이 15:03~15:19에 절전에 들어갔다.** WSL은 10:12부터 계속 켜져 있었으니 재부팅은 아니다.
  - 그 사이 모든 프로세스가 멈췄다가 깨어나 이어서 돌았다.
  - 30분 시나리오는 약 1726초까지 정상으로 돌았다. 나머지 70초는 깨어난 뒤에 끝났다.
  - 깨어난 직후 노드는 LLM 요청이 60초 시간 초과되어 틀 문장으로 넘어갔다.
  - Windows 쪽 절전 기록은 WSL에서 볼 수 없었다(Windows 프로그램 연동 꺼짐).

## 고장 시험 (10분, 같은 시나리오 앞부분)

| 고장 | 결과 |
|---|---|
| 젯슨 LLM 서버 끔(330~450초) | 관제 153개·주변 안내 5개·요약 1개가 모두 틀 문장(`template_fallback`)으로 나갔다. 노드는 계속 돌았다 |
| 다시 켬(450초, 서버 준비 약 10초) | 461초에 첫 LLM 관제 문장이 나갔다 |
| 제어 토픽 끊김(200~320초: route_status·velocity_status·배터리·모터 상태) | 배터리·모터는 "signal lost"로 나왔다. 예: "The fault: motor state signal lost; battery signal lost." route·velocity는 마지막 값을 60초 유지하는 설정(v6 결론)이라, 120초 끊김은 경로 줄이 없어지는 것으로만 드러났다 |
| 노트북이 갑자기 사라짐(절전, 우연) | 노드: 깨어난 뒤 LLM 60초 시간 초과 → 틀 문장으로 계속. **젯슨 LLM 서버: 사라진 접속을 붙잡아 새 접속을 못 받았다**(한 번에 한 접속). 노드가 접속을 닫자 스스로 풀렸다 → 서버 연결 시간 제한 필요 |

## 대표 문장 (실제 출력)
- 판정 기호: ○ 맞음, △ 애매

| 시나리오 상황 | 토픽 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|---|
| 리프트 올림 시작 | 주변 | The lift is going up, please stay clear. | 리프트가 올라갑니다. 떨어져 주세요. | ○ (2.3초 늦음) |
| 출발 | 주변 | The robot is starting to move, please stay clear of its path. | 로봇이 출발합니다. 길에서 비켜 주세요. | ○ |
| 사람 때문에 정지 | 주변 | The robot has stopped because a person is in front, please step aside. | 앞에 사람이 있어 로봇이 멈췄습니다. 비켜 주세요. | ○ (5.8초 늦음) |
| 키오스크 막힘 | 주변 | The robot has stopped because a kiosk is in front, please step aside. | 앞에 키오스크가 있어 로봇이 멈췄습니다. 비켜 주세요. | ○ (2.8초 늦음) |
| 주행 중, 카메라에 사람 7m | 관제 | The robot is driving with the lift up, 1 waypoint passed and about 16 m to the final goal. There is 1 person nearby, the nearest 7.1 m away. | 로봇이 리프트를 올린 채, 경유지 1개를 지나 최종 목적지까지 약 16m를 주행 중입니다. 주변에 사람이 1명 있고 가장 가까운 사람은 7.1m 떨어져 있습니다. | ○ |
| 정지 후 재출발 | 관제 | The robot is driving again after a 5 s stop for a person ahead, with 1 waypoint left and about 40 m to the final goal. The lift is up and resting. | 앞의 사람 때문에 5초 멈춘 뒤 로봇이 다시 주행 중이며, 경유지 1개가 남았고 최종 목적지까지 약 40m입니다. 리프트는 올라간 채 쉬고 있습니다. | ○ |
| 라이다 장애물(카메라는 종류 모름), 배터리 부족 | 관제 | The robot is driving with an obstacle 0.9 m ahead, with the lift up and about 20 m to the final goal. The battery is low at 37%. | 로봇이 앞 0.9m에 장애물이 있는 채로, 리프트를 올리고 최종 목적지까지 약 20m를 주행 중입니다. 배터리는 37%로 낮습니다. | ○ |
| 도착 후 대기, 배터리 부족 | 관제 | The robot is idle at the final goal with a person 0.4 m away. The battery is low at 39%. | 로봇이 최종 목적지에서 대기 중이며 0.4m 거리에 사람이 있습니다. 배터리는 39%로 낮습니다. | ○ |
| 리프트 동작 중 + 객체탐지 오류 로그 | 관제 | The robot is not driving while the lift is operating, with no route. Event 11 s ago: amr_vision: ValueError: CameraInfo 수신 대기. | 리프트가 작동하는 동안 로봇은 주행하지 않으며 경로는 없습니다. 11초 전 사건: amr_vision: ValueError: CameraInfo 수신 대기. | △ 꼬리표·한국어 로그를 그대로 옮김 |
| 대기 + 객체탐지 지연 오류 | 관제 | The robot is idle at the final goal with the lift down and resting. The error occurred 3 s ago with the vision system. | 로봇이 최종 목적지에서 리프트를 내리고 쉬는 채로 대기 중입니다. 3초 전에 비전 시스템에서 오류가 났습니다. | ○ (AI 쪽 처리 지연을 로봇 오류처럼 알림, 아래 고칠 것) |
| 제어 토픽 끊김 | 관제 | The robot is idle at the final goal with the lift down and resting. The fault: motor state signal lost; battery signal lost. | 로봇이 최종 목적지에서 리프트를 내리고 쉬는 채로 대기 중입니다. 고장: 모터 상태 신호 끊김, 배터리 신호 끊김. | ○ |
| LLM 서버 끈 동안 사람 정지 | 주변 | The robot has stopped for a person in front, please step aside. | 앞의 사람 때문에 로봇이 멈췄습니다. 비켜 주세요. | ○ 틀 문장, 1.3초 |
| 키오스크 구간 도착 요약 | 요약 | The robot has driven 60 m in 2 min 46 s and has completed the leg with one stop for a kiosk that cleared after 44 s; the battery went from 39% to 38%. | 로봇이 2분 46초 동안 60m를 달려 구간을 마쳤고, 키오스크 때문에 한 번 멈췄다가 44초 뒤 풀렸습니다. 배터리는 39%에서 38%가 됐습니다. | ○ |
| LLM 서버 끈 동안 도착 요약 | 요약 | The leg was completed after 1 min 32 s and 40 m driven, with 2 stop(s) (obstacle ahead: 1, person: 1), … | 1분 32초 동안 40m를 달려 구간을 마쳤고, 정지 2번(앞 장애물 1, 사람 1)… | ○ 틀 문장 |
| 노트북 절전에서 깨어난 직후(모든 신호 끊김) | 관제 | The robot is idle with no route. There are multiple faults: position signal lost, motor state signal lost, wheel encoder signal lost, … | 로봇은 경로 없이 대기 중입니다. 여러 고장이 있습니다: 위치 신호 끊김, 모터 상태 신호 끊김, 바퀴 엔코더 신호 끊김, … | ○ |

## 고칠 것 (이번에 안 함, 다음 일 제안)
1. **주변 안내를 LLM 줄에서 앞세우기.** 지금은 주변 안내가 관제 LLM 요청과 한 줄로 서서 늦거나 빠진다. 다음 중 하나를 고르면 된다.
   - 주변 호출을 줄 맨 앞에 넣는다.
   - 주변은 틀 문장을 먼저 내고 LLM 답이 오면 바꾼다.
2. **관제 LLM 요청 줄이기.**
   - 주변 사람 거리·0↔1 흔들림만 바뀐 것은 새 요청으로 보지 않는다.
   - 같은 상태면 최소 간격(예: 5초)을 둔다.
   - 기대 효과: 요청이 시뮬레이션 수준(1분 약 3번)으로 내려가면 VLM 4B 느려짐도 v16(1.12배) 수준으로 돌아올 것으로 본다(시험 필요).
3. **AI 노드(amr_vision 등) `/rosout` ERROR 처리.** 로봇 고장이 아니라 AI 처리 지연이다. 사건에서 빼거나 "AI 처리 지연"으로 바꾼다(꼬리표째 옮김 21개의 원인).
4. **젯슨 LLM 서버 연결 시간 제한.** 사라진 접속(절전·네트워크 끊김)이 서버를 붙잡지 않게 읽기 시간 제한이나 TCP keepalive를 둔다.
5. (참고) 노트북에는 `nav2_msgs`가 없어 nav2 형식 토픽 8개를 건너뛰었다. 실제 IPC에는 nav2가 있다.
   - 건너뛴 것: 충돌 감시 상태, FollowPath 등 액션 피드백
   - 그래서 남은 거리는 경로 좌표(path) 기준으로 나왔다.

## 구성 (실제 배치와 같게)
- **젯슨**
  - VLM: `jetson.launch.py peer:=192.168.0.17 situation_enable:=true`(운영 그대로)
  - LLM 서버: 새 폴더 `~/amr_status_llm`(`start.sh`·`stop.sh`·`status.sh`, 1.7B INT4, 엔진은 처음 시작 때 1분 12초)
- **노트북(IPC 역할)**
  - AI: amr_vision → ipc.launch(headless, path_block, gallery_20261127_neg). 11/25 컨베이어 녹화 155329·155630을 100초마다 번갈아 재생했다(30분 16번, 키오스크 구간 1번 쉼).
  - 노드: 새 작업공간 `~/amr_status_voice_ws`(colcon), `ros2 launch amr_status_voice status_voice.launch.py config:=status_voice_amr.yaml`(리프트형이라 lift_present만 true), ipc_env.bash(domain 61, Fast DDS, 주소 제한 없음)
- **가짜 AMR**(진짜 AMR 데이터 아님)
  - 시나리오: `v23/scen_rehearsal.py`
    - 리프트형 30분, 5구간
    - 사람 정지 9번(녹화 막힘 시각에 맞춤), 키오스크 45초 막힘
    - 도착 5번, 리프트 4번, 배터리 42→36%(약 600초에 부족 단계)
  - 발행: `replay --scen-file … --exclude /amr/vision/detections,/vlm_live/situation --window detections@925-980`
    - 키오스크 구간에만 가짜 등록 물체 검출을 낸다. 그 밖의 검출은 실제 객체탐지가 낸다.
- **기준:** LLM 서버·노드 없이 같은 재생 6번(10분)

## 원상복구·지킨 것
- **젯슨:** LLM 서버·VLM·기록을 껐다. 남은 메모리 12.6GB, 운영 파일 지문 60개 같음.
  - 남긴 것: `~/amr_status_llm`(배치용), `~/amr_status_rehearsal_20261207`(기록)
- **노트북:** 띄운 프로세스가 남지 않았다. 운영 파일·갤러리·.bashrc 지문 41개 같음. `vlm_git/config/ipc_vlm.json`은 v16 전부터 고쳐진 상태 그대로다.
  - 남긴 것: `~/amr_status_voice_ws`, `~/amr_status_voice_rehearsal`(1.2GB, 녹화 기록 포함)
- ACS 전송 없음, 인증키 안 씀, 로컬 커밋만.

## 파일
- 패키지(`ros_ws/src/amr_status_voice`)
  - `INSTALL_AMR.md`(설치 안내)
  - `config/status_voice_amr.yaml`
  - `tools/jetson/amr_status_llm/`
  - `tools/record_outputs.py`
  - `replay.py`(가짜 AMR 옵션)
- `experiments/voice_status/v23/scen_rehearsal.py`
- `experiments/voice_status/v23/rehearsal/`: 노트북·젯슨 스크립트, `analyze_reh.py`
- 원본(git 밖): `results/v23_rehearsal/`
  - `lap_s0_base`·`lap_s1_normal`·`lap_s2_fault`: 노트북 기록, 출력 토픽, 노드 기록
  - `jet`·`jet_all`: 젯슨 메모리·tegrastats·VLM·서버 로그
  - `s1_summary.json`·`s2_summary.json`
  - 지문 전후
