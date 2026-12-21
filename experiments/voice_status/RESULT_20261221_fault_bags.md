# 12/21 제어팀 고장 상황 bag 3개 확인(사용자 "이거도 각각 해봐바")

- 코드: 79dbe88 그대로 재생했다. 고치지 않고 확인만 했다.
- 재생 설정: AMR-01 설정(`status_voice_amr01.yaml`, 자율주행 해석). 개발 PC LLM(Qwen3-4B-Instruct-2507)과 WSL ft3를 썼고, 젯슨·IPC는 쓰지 않았다.
- 파일: `bags_1221_faults/{rpm_loss,velocity_loss,program_exit}/`
  - 각 폴더에 bag, capture_status.json, test_result.json, replay_template.json(틀 문장만), replay_llm.json(LLM)이 있다.
  - 제공 폴더 이름의 담당자 정보는 옮기지 않았다.
- 공통: 각 31~34초, 같은 11개 토픽, MQTT 없음(HA-AMR-001 리프트형).
  - test_result: simulated false(실제 주입), passed true, 주행 요청 5초 뒤 주입, 주입 전 움직이다가 뒤에 멈춤, 주행 프로그램 exit 0.
- **시각 주의**: bag 시각과 test_result 시각이 약 6분 40초 다르다(예: rpm_loss 주입 test_result 13:15:34.10, bag 13:22:14.49). 녹화 장비와 시험 기록 장비의 시계 차이로 보인다. 아래는 모두 **bag 시각**이다.

## 1. rpm-loss(최종 RPM 입력 끊김)
### 시간표
| 시각 | 내용 |
|---|---|
| 13:22:09.1~09.9 | WAKING → PLANNING → STOPPING(0.1초) → VALIDATING → RUNNING "다음 정지 지점으로 주행 중" |
| 13:22:10.1~14.4 | 모터 ARMED, applied·actual이 점점 커짐(왼쪽 최대 약 -1000) |
| **13:22:14.49** | **주입**: amr_motor_state WATCHDOG_TIMEOUT(timeout_latched true, fault false, applied [0,0], actual [-760,200]), rpm_topic_timeout true. **0.1초 뒤(14.59) ARMED·latched false·rpm_topic_timeout false로 돌아감** |
| 13:22:14.6~15.8 | applied 0, actual이 줄어 15.79에 [0,0](바퀴 정지). route_status는 계속 RUNNING |
| 13:22:16.66 | RUNNING message에 "SWAGGER 경로망을 다시 생성해야 시작할 수 있습니다" 덧붙음 |
| 13:22:19.55 | REPLANNING "자동 재계획 대기 · Nav2 drive 종료 (6, 105) · 정지·위치·모터 상태 확인 중" |
| 13:22:19.89~21.0 | busy false "정지 시험 후 재출발이 제한됩니다 · 주행 프로그램을 다시 실행하세요"와 busy true "자동 재계획 대기 · …"가 번갈아 옴 |
| 13:22:21.66 | route_status·velocity_status·geometry_hold 마지막(주행 프로그램 종료) |
| 13:22:21.99 | 다시 WATCHDOG_TIMEOUT(latched, actual 0), rpm_topic_timeout true |
| 13:22:25.6~27.0 | 모터 WAIT_BOTH_ZERO → DISARMED |

- velocity_status는 13:22:19.55까지 holding false·stopped false(속도 출력은 계속)였다. safety_router는 nominal 그대로였다.

### 지금 나가는 안내
| 시각 | 구분 | 영어 | 한국어 |
|---|---|---|---|
| 13:22:11.2 | 주변(LLM) | The robot is starting to move, please stay clear of its path. (로봇이 출발하니 길에서 비켜 주세요.) | 출발합니다. 길에서 비켜 주세요. |
| 13:22:22.1 | 주변(틀) | The robot has a motor fault, please keep away from it. (로봇에 모터 오류가 있으니 가까이 오지 마세요.) | 모터 오류가 생겼으니 로봇에서 떨어져 주세요. |

| 시각 | 관제 | 영어 | 한국어 |
|---|---|---|---|
| 13:21:57.4 | 틀 | The drive state is unknown because wheel and route data are missing. | 바퀴와 주행 단계 정보가 없어 주행 상태를 모릅니다.(녹화 첫 순간) |
| 13:21:57.5 / 58.4 | 틀/LLM | The robot is idle. | 로봇이 대기 중입니다. |
| 13:22:09.1 | 틀 | The robot is planning a path. | 로봇이 경로를 계산 중입니다. |
| 13:22:09.8 | LLM | The robot is planning a path and following the planned route. | 로봇이 경로를 계산 중이며 계획된 경로를 따라가고 있습니다. |
| 13:22:10.0 | 틀 | The robot is driving. | 로봇이 주행 중입니다. |
| 13:22:11.2 | LLM | The robot is driving and following the planned route. | 로봇이 주행 중이며 계획된 경로를 따라가고 있습니다. |
| 13:22:17.1~19.1 | 틀 | The robot has just stopped, cause unknown. / … stopped for 1 s / 2 s, cause unknown. | 로봇이 방금 멈췄고 원인은 모릅니다. / 1초째·2초째 멈춰 있고 원인은 모릅니다. |
| 13:22:18.0 | LLM | The robot has stopped with cause unknown. Route: following the planned route. | 로봇이 원인을 모르게 멈췄습니다. 경로: 계획된 경로를 따라. ← "Route:" 꼴이 그대로 나옴(검사 통과) |
| 13:22:19.6 | 틀 | The robot is replanning its path (replan 1 in the last 10 minutes). | 로봇이 경로를 재계획하고 있습니다(10분 안에 1번째 재계획). |
| 13:22:20.5 | LLM | The robot is replanning the path. Replanning occurred 0 s ago. | 로봇이 경로를 재계획하고 있습니다. 방금 재계획이 있었습니다. |
| 13:22:22.1 | 틀 | … replanning … Also, there is a motor fault (communication timeout) and the robot reports RPM topic timeout. | … 참고: 모터 오류(통신 끊김), RPM 시간 초과. |
| 13:22:23.2 | LLM | The robot is replanning the path while following the planned route. Fault: RPM topic timeout; motor communication timeout. | (번역 검사에 걸려 틀 문장) |
| 13:22:24.7~26.3 | 틀 | The robot is idle. Also, … motor fault / RPM topic timeout / the drive phase signal is lost. | 로봇이 대기 중입니다. 참고: 모터 오류(통신 끊김)·RPM 시간 초과·주행 단계 신호 끊김. |
| 13:22:28.0 | LLM | The robot is idle with a fault: drive phase signal lost. Replanning occurred 7 s ago. | 로봇이 대기 중이며 주행 단계 신호가 끊기는 고장이 있습니다. 7초 전 재계획이 있었습니다. |

### 판단
- **주입(13:22:14.49)을 놓침**: WATCHDOG·rpm_topic_timeout이 0.1초만 켜졌다(메시지 하나). 10Hz 판단 시각 사이에 들어가 꺼진 값만 봤다.
  - 그래서 바퀴가 멈춘 뒤 1초가 지나서야 "원인 모를 정지"가 나왔고, 정지 때 주변 안내는 없었다.
  - ③(주행 끝난 뒤 시간 초과는 고장 아님) 때문이 아니라 짧은 신호를 놓친 것이다.
- **주변 "모터 오류" 안내는 7.6초 늦음**: 정지 뒤 주행 프로그램이 꺼질 때 생긴 두 번째 WATCHDOG(13:22:21.99)로 나왔다.
  - 이때 route_status busy가 true/false로 번갈아 왔다. 마지막 메시지가 true여서 ③이 감추지 않았다.
  - false가 마지막이었다면 ③이 감췄을 것이다(순서에 따라 달라지는 위험).
- "Nav2 drive 종료"를 재계획(REPLANNING)으로 말한다. 실제는 주행 실패이고 "주행 프로그램을 다시 실행하세요"인데 반영하지 않는다.

## 2. velocity-loss(상위 속도 입력 끊김)
### 시간표
| 시각 | 내용 |
|---|---|
| 13:25:51.4~52.3 | WAKING → … → RUNNING |
| **13:25:56.37** | velocity_status 마지막 메시지(속도 게이트 출력이 끊김 = 주입) |
| 13:25:56.70 | safety_router mode **stale_zero**(입력 만료로 0) |
| 13:25:56.80~57.9 | 모터 applied [0,0], actual이 줄어 57.9에 [0,0] |
| 13:25:56.95 | REPLANNING "자동 재계획 대기 · Nav2 drive 종료 (6, 104) · 정지·위치·모터 상태 확인 중" |
| 13:26:03.83 | route_status 마지막(주행 프로그램 종료) |
| 13:26:04.10 | WATCHDOG_TIMEOUT(latched, actual 0), rpm_topic_timeout true |
| 13:26:07.9~09.2 | 모터 WAIT_BOTH_ZERO → DISARMED |

### 지금 나가는 안내
| 시각 | 구분 | 영어 | 한국어 |
|---|---|---|---|
| 13:25:53.6 | 주변(LLM) | The robot is starting to move, please stay clear of its path. (로봇이 출발하니 길에서 비켜 주세요.) | 출발합니다. 길에서 비켜 주세요. |
| 13:26:04.1 | 주변(틀) | The robot has a motor fault, please keep away from it. (로봇에 모터 오류가 있으니 가까이 오지 마세요.) | 모터 오류가 생겼으니 로봇에서 떨어져 주세요. |

- 관제: 대기 → 경로 계산 → 주행 → 13:25:57.0 "로봇이 경로를 재계획하고 있습니다(10분 안에 1번째 재계획)."
  - LLM 13:25:58.0 "The robot is replanning the path. Replanning occurred 0 s ago." (로봇이 경로를 재계획하고 있습니다. 방금 재계획이 있었습니다.)
  - 13:26:04.1 "… 참고: 모터 오류(통신 끊김), RPM 시간 초과." → 대기와 모터 오류·RPM 시간 초과·주행 단계 신호 끊김(rpm-loss와 같은 꼴)

### 판단
- 정지(13:25:56.8~57.9) 때 주변 안내가 없다. 관제는 "재계획 중"이라고만 한다.
  - stale_zero(오래된 속도 명령) 이유는 정지 상태일 때만 쓰는데, 단계가 바로 REPLANNING이라 쓰이지 않았다.
- 주변 "모터 오류"는 정지 7초 뒤 주행 프로그램이 꺼질 때 나왔다. 고장 원인(속도 입력 끊김)과 다른 이름이다.

## 3. program-exit(주행 프로그램 종료)
### 시간표
| 시각 | 내용 |
|---|---|
| 13:26:55.5~56.6 | WAKING → … → RUNNING |
| 13:27:04.4 | 고속 주행 중(actual 약 ±1400) |
| **13:27:05.53** | route_status 마지막. REPLANNING "자동 재계획 대기 · Nav2 drive 종료 (6, 0) · …". 0.1초 안에 velocity_status·geometry_hold·collision·operator_config도 모두 끊김 |
| 13:27:05.86 | WATCHDOG_TIMEOUT(latched, applied [-1408,1392] → 다음부터 [0,0]), rpm_topic_timeout true. 바퀴는 아직 ±1400 |
| 13:27:05.9~07.35 | 바퀴가 줄어 07.35에 거의 0(actual 약 ±5에서 멈춤) |
| 13:27:09.7~11.0 | 모터 WAIT_BOTH_ZERO → DISARMED |

### 지금 나가는 안내
| 시각 | 구분 | 영어 | 한국어 |
|---|---|---|---|
| 13:26:57.8 | 주변(LLM) | The robot is starting to move, please stay clear of its path. (로봇이 출발하니 길에서 비켜 주세요.) | 출발합니다. 길에서 비켜 주세요. |
| 13:27:05.9 | 주변(틀) | The robot has a motor fault, please keep away from it. (로봇에 모터 오류가 있으니 가까이 오지 마세요.) | 모터 오류가 생겼으니 로봇에서 떨어져 주세요. |
| 13:27:10.7 | 주변(LLM) | The robot is starting to move, please stay clear of its path. (로봇이 출발하니 길에서 비켜 주세요.) | 출발합니다. 길에서 비켜 주세요. ← **엉뚱함** |

- 관제: … → 13:27:05.6 "재계획하고 있습니다" → 05.9 "참고: 모터 오류(통신 끊김), RPM 시간 초과"
  - → 13:27:08.6~10.4 "**로봇이 주행 중입니다.** 참고: 모터 오류·RPM 시간 초과·주행 단계 신호 끊김"(엉뚱함) → 10.9 "로봇이 대기 중입니다. 참고: 주행 단계 신호 끊김."

### 판단
- 모터 오류 안내는 주입 0.4초 뒤(바퀴가 아직 돌 때) 나왔다. 빨리 알린 것은 맞지만 이름이 틀렸다(모터 고장이 아니라 주행 프로그램 종료).
- **새 문제**: route_status가 끊긴 뒤에는 바퀴만으로 판단한다. 그런데 모터 actual이 0이 아닌 약 5rpm에서 멈춰 있어 "주행 중"으로 보고, 13:27:10.7에 **가짜 출발 안내**가 나갔다.
  - 엔코더가 없을 때 모터 actual로 대신 보는 규칙(12/21 ④)의 부작용이다.
  - 주행 판단 기준(1rpm)이 모터 actual의 남은 값보다 작다.

## 세 상황 공통 판단
- **③이 주행 중 고장을 감추었는가**: 이번 세 bag에서 감춘 경우는 없다.
  - 다만 rpm-loss처럼 고장 뒤 route_status busy가 false/true로 번갈아 오면, 마지막 값에 따라 감출 수 있다.
  - ③은 단계가 도착·편집·취소(ARRIVED·EDITING·CANCELED)일 때만 적용하는 것이 안전하다.
- **세 상황이 구분되는가**: 구분되지 않는다. 셋 다 결국 "재계획 중" → "모터 오류(통신 끊김)" → "주행 단계 신호 끊김"으로 같은 말이 나온다.
- 구분할 수 있는 신호(bag에 있음)

| 상황 | 신호 |
|---|---|
| rpm-loss | route_status가 살아 있고 주행 중인데 rpm_topic_timeout·WATCHDOG(짧게라도). 뒤이어 "Nav2 drive 종료 (6, 105)", "정지 시험 후 재출발이 제한됩니다 · 주행 프로그램을 다시 실행하세요" |
| velocity-loss | velocity_status가 끊기고 safety_router stale_zero. "Nav2 drive 종료 (6, 104)" |
| program-exit | route_status·velocity_status·geometry_hold·collision이 0.1초 안에 함께 끊기고, 그 뒤 바퀴가 도는 중에 WATCHDOG. "Nav2 drive 종료 (6, 0)" |

- 짧은 신호 놓침: latched 같은 0.1초 신호는 판단 시각 사이에 빠질 수 있다. 받은 메시지마다 '한 번이라도 켜졌는지'를 남겨 두어야 한다.

## 각 상황에 낼 안내 제안(사용자 결정용, 1안)
- 주변은 세 상황 모두 같은 문장으로 한다. 사람에게는 원인보다 "멈췄으니 다가오지 말 것"이 중요하다.
  - 영어: "The robot stopped because of a problem, please keep away." (로봇이 문제가 생겨 멈췄습니다. 가까이 오지 마세요.)
  - 한국어(끊어 말하기): "문제가 생겨 멈췄습니다. 가까이 오지 마세요."
  - 우선 1(급한 안내)로, 주행 중 정지 순간에 한 번 낸다.
- 관제는 원인을 구분한다.

| 상황 | 영어 | 한국어 |
|---|---|---|
| rpm-loss | The robot stopped because the wheel speed commands were lost (RPM input timeout). Restart the drive program. | 바퀴 속도 명령이 끊겨(RPM 입력 시간 초과) 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요. |
| velocity-loss | The robot stopped because its velocity commands stopped arriving (stale command). | 속도 명령이 끊겨(오래된 속도 명령) 로봇이 멈췄습니다. |
| program-exit | The drive program shut down and the robot stopped. Restart the drive program. | 주행 프로그램이 꺼져 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요. |

## 고칠 거리(이번에는 고치지 않음)
1. 짧은 신호(timeout_latched·rpm_topic_timeout·stale_zero)는 받은 순간 기록해 다음 판단에 반영한다(0.1초 신호 놓침).
2. 주행 중(busy·RUNNING/REPLANNING) 위 신호가 오면 고장 정지로 보고, 위 제안처럼 주변 안내 1번과 관제 원인을 낸다.
   - route_status·velocity_status 등이 한꺼번에 끊기면 '주행 프로그램 종료'로 본다.
3. ③의 '주행 아님' 판단을 단계 ARRIVED·EDITING·CANCELED로 좁힌다(busy가 번갈아 오는 경우 대비).
4. "Nav2 drive 종료"·"주행 프로그램을 다시 실행하세요" message가 있으면 재계획이 아니라 주행 실패로 본다.
5. 모터 actual로 바퀴를 볼 때 주행 판단 기준을 올린다(예: 10rpm). 또는 route_status가 끊긴 뒤에는 actual만으로 '주행'을 새로 만들지 않는다(가짜 출발 방지).
6. LLM "Route: following the planned route." 같은 이름표 꼴이 검사를 통과했다. 이름표 검사에 "Route:"를 더한다.
