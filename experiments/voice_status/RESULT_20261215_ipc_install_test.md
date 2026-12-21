# 노트북을 실제 IPC로 보고 설치 안내대로 이식 + 화면 켜고 실제처럼 실행 (12/15)

결론: **설치 안내(INSTALL_AMR.md, main 51c33af) 2·4·5절은 적힌 대로 됐다. 번역만 문서대로는 안 켜졌다** — IPC 시스템 파이썬에 ctranslate2·sentencepiece가 없고,
문서에 넣는 방법이 없다(노드는 오류 한 번 남기고 한국어 틀 문장으로 계속 감). VLM이 깔아 둔 `~/vlm_git/.pylib/translate`를 PYTHONPATH로 주니 다운로드 없이 됐다.
그 뒤 12분 실행에서 LLM 문장 102개 모두 번역, 검사 걸림 0, 이상 출력 0. 화면 2개(IPC VLM, 한국어 상태 안내)는 노트북에 떠 있고 끄지 않았다.
코드·문서는 고치지 않았다(빠진 점은 아래 표에 기록만).

## 1. 설치 단계 (문서대로 됐는지)
| 단계 | 문서 | 결과 | 고친 것·빠진 점 |
|---|---|---|---|
| 준비 | `<저장소>`의 ros_ws/src 두 패키지 | ○ | 노트북 ~/amr_detection은 다른 작업 중(c6fbf8f)이라 손대지 않고 main 51c33af 파일을 `~/amr_detection_51c33af`에 복사해 `<저장소>`로 씀. 실제 IPC는 저장소 받기(git·LFS 모델) 방법이 문서에 없음 |
| 2-1 작업공간 복사 | `mkdir … && cp -r …` | ○ | — |
| 2-2 빌드 | `colcon build` | ○ | 2개 패키지 6.6초 |
| 2-3 설정 복사 | `cp … status_voice_amr.yaml ~/amr_status_voice/` | ○ | — |
| 번역 켜기(참고) | 모델 복사 + `ko.translate_model` 절대 경로 | △ | 모델을 어디에 둘지 문서에 없음 → `~/amr_status_voice/models/`에 둠 |
| 번역 라이브러리 | "IPC 파이썬에 ctranslate2·sentencepiece가 있어야 한다" | ✗ | 문서대로 켜면 `ModuleNotFoundError: No module named 'ctranslate2'` → 틀 문장만. 설치·경로 방법이 문서에 없음. VLM의 `~/vlm_git/.pylib/translate`(ctranslate2 4.9.0, sentencepiece 0.2.2)를 노드 실행 때 PYTHONPATH로 주어 해결(다운로드 없음) |
| 3 젯슨 켜기 | `ros2 launch vlm_bridge jetson.launch.py situation_enable:=true llm_enable:=true` | △ | 문서 명령 앞에 `cd ~/Desktop/vlm && source /opt/ros/jazzy/setup.bash && source ros2_install/setup.bash`가 없음, `peer:=192.168.0.17`도 없음(VLM README에는 있음). 붙여서 켬: VLM 12.9초·상황 16.7초·LLM 노드 뜸 |
| 4 preflight | `ros2 run … preflight --no-llm --json …` | ○ | 받음 32·있음0건 25·타입없음 7(nav2_msgs 없음, 문서에 "없으면 건너뜀"이라 맞음)·없음 0·타입다름 0. 단 노드 출력 토픽을 **4개**만 봄(0.28.0 새 토픽 `/amr/voice/text_plain_ko` 빠짐) |
| 4 LLM 확인 | `ros2 action list -t \| grep generate_text` | △ | 처음엔 ros2 daemon이 안 떠 있어 멈춤 → `ros2 daemon start` 뒤 `/amr/llm/generate_text [amr_llm_msgs/action/GenerateText]` 보임 |
| 5 노드 켜기 | `ros2 launch … status_voice.launch.py config:=… lift_present:=true` | ○ | 시작 로그 문서대로(`LLM: ros_action (있음) …`, `구독 57개`). 번역은 위 PYTHONPATH를 더해야 켜짐 |

## 2. 실행 구성 (표준 launch 명령)
- 노트북: 카메라 대신 녹화 재생(두 녹화 반복) → `ros2 launch amr_vision vision.launch.py` → `ros2 launch vlm_bridge ipc.launch.py headless:=false`(화면) → 가짜 AMR 시나리오(12/07 30분 시나리오 앞 1200초 반복) → preflight → 상태 안내 launch(lift_present:=true) → 한국어 보기 창.
- 젯슨: 운영 폴더 그대로 3절 명령 + peer.
- 시험 도우미: 노트북 `~/amr_status_voice_rehearsal/ipc_1215/`(ipc_1215.sh 켜기·끄기, ko_view.py 보기 창, 기록기). 운영 코드·설정 안 바꿈.

## 3. 한국어 (노드 켠 뒤 12분, 09:27~09:39)
| 토픽 | 나간 수 | 영어 LLM | 번역 | 틀 | 검사 걸림 |
|---|---|---|---|---|---|
| 주변 /amr/voice/text | 9 | 9 | 9 | 0 | 0 |
| 관제 /amr/status/text | 243 | 92 | 92 | 151(영어도 틀) | 0 |
| 요약 | 1 | 1 | 1 | 0 | 0 |
- `/amr/voice/text_plain_ko` 9개 = 주변 JSON text_ko 9개와 글 같음.
- 이상 출력(`<think>`·빈 답·잘림·기호) 영어·한국어 모두 0.
- 판정: 주변 9개 모두 맞음, 관제 표본 20 모두 맞음(번역 기준). 관제 영어 원문 하나가 "arrived at the final goal with 1 waypoint left and about 60 m to the final goal"(도착했다면서 60m 남음)로 영어 LLM 쪽 모순이 있었고 번역은 그대로 옮김.

| 영어 | 한국어(ft3) |
|---|---|
| The robot has arrived, please stay clear of its path. | 로봇이 도착했습니다. 로봇 길에서 비켜 주세요. |
| The robot has stopped because an obstacle is in front, please step aside. | 앞에 장애물이 있어 멈췄습니다. 비켜 주세요. |
| The lift is going down, please stay clear. | 리프트가 내려가는 중이니 떨어져 주세요. |

## 4. 안내 시간·젯슨
"관제 상태에 사건이 처음 보인 노드 시각 → 주변 안내 노드 시각"(voice_lag_status.py, 노드 기록 없이 같은 방법으로 비교. 12/09 정지 중앙 1.30초로 발표값 1.32초와 맞음)
| | 12/09 0.27.0 | 12/14 번역 | 12/15 이식 |
|---|---|---|---|
| 주변 안내 중앙·최대 | 1.04·5.3초(20) | 0.85·4.1초(20) | 1.00·2.5초(9) |
| 정지 안내 중앙 | 1.30초(5) | 1.50초(5) | 0.95초(2) |
| 젯슨 남은 메모리 최소 | 2.08 GB | 2.09 GB | 2.07 GB |
| VLM 4B 추론 중앙 | — | 4.2초 | 3.9초 |
- 이번 실행은 가짜 AMR을 노드보다 3분 먼저 켜서 시나리오 앞쪽(리프트·출발·첫 정지)은 노드가 못 봤다(안내 9건).
- IPC VLM 2B 실패(`Failed to handle generation request`) 86/3225 — 12/09 58/3258, 12/14 81/3078과 같은 수준(이번 일 아님).

## 5. 화면
- WSLg에 창 2개: IPC VLM 화면(ipc.launch headless:=false, 09:23 Tk 창), 한국어 상태 안내 창(ko_view.py, 09:27). weston.log에 오류 없음. 끄지 않고 둠.
- 한국어 창: 위 주변 음성 한국어(크게)·영어(작게)·번역/틀 개수, 가운데 관제 한국어(크게)·영어(작게)·mode, 아래 구간 요약.

## 6. 끄는 방법
- 노트북(창·노드·AI·재생 전부): `~/amr_status_voice_rehearsal/ipc_1215/ipc_1215.sh stop` (SIGINT → 15초 뒤 SIGTERM)
- 젯슨: `kill -INT -- -$(cat ~/.ipc1215_vlm.pid); kill -- -$(cat ~/.ipc1215_mem.pid); kill $(cat ~/.ipc1215_tegra.pid)` 뒤 `pgrep -af "jetson_|ros2 launch"`로 남은 것 확인.

## 7. 그 밖에 본 것 (고치지 않음)
- 가짜 AMR의 `/amr/safety/deceleration_stopped`·`emergency_stopped`(VOLATILE)를 IPC VLM(`ipc_gemini_vlm`, block_trigger stop 기본)이 TRANSIENT_LOCAL로 구독해 받지 못함(QoS 불일치). 상태 안내 노드는 VOLATILE이라 받음. **실제 제어가 이 토픽을 어떤 QoS로 내는지** 확인 필요(VLM 막힘 시작 신호가 안 올 수 있음).
- 노트북 상태: 이전 `~/amr_status_voice_ws`·`~/amr_status_voice`는 `_backup_20261215`로 옮김. 새 것은 51c33af 문서대로 설치한 것.
