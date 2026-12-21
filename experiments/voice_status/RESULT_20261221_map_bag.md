# 12/21 제어팀 자율주행(map_) bag으로 상태 안내 문장(LLM 포함) 확인

- 사용자 요청(12/21): "이건 주행 rosbag인데 이거로 llm문장만들기나 확인해봐"
- 이번에는 고치지 않았다. 확인과 고칠 거리 목록만 정리한다.

## bag
- 파일: `bags_1218_map/bag_1218_map/bag_0.mcap`(제어팀 제공, 원본은 사용자 다운로드 폴더), `capture_status.json`
- 시각·양: 12/18 17:49:58 ~ 17:55:00, 302초, 메시지 27,664개
- 토픽은 제어 표 "ACS_주행상태_제공범위_20261217.xlsm"의 11개다.
  - route_status, velocity_status, geometry_hold, collision_monitor_state, safety_router/status
  - operator_config/hold·status, front_stop_active, path_stop_active, amr_motor_state, rpm_topic_timeout
- 없는 것: 위치(pose), 엔코더, 라이다·카메라 거리, 조작 키, acs_destination, 경유지 마커·selected_route, /lift/*
- MQTT는 연결되지 않았다. 장비는 HA-AMR-001(리프트형)로 보인다. 그래서 AMR-01 설정(`status_voice_amr01.yaml`, map_ 프로필)으로 재생했다.

### 시간표(값이 바뀐 때)
| 시각 | 내용 |
|---|---|
| 17:49:58~52:29 | phase EDITING(2.5분, 경로 편집). message "경유지 1개 · 최종 목적지를 지정하세요 …" → "출발 대기 · 경유지 5개 · 시작 버튼을 눌러야 출발합니다". 모터 DISARMED → 17:50:12 ARMED |
| 17:52:31.9 | WAKING "출발 준비 중 · 센서·위치·코스트맵 갱신" |
| 17:52:32.7~33.0 | PLANNING "경유지 1 경로 계산 중" → STOPPING "실제 정지 확인 중" → VALIDATING "다음 주행 구간 코스트맵 확인 중" → RUNNING "다음 정지 지점으로 주행 중" / "다음 정지 지점까지 0.54 m" |
| 17:52:40~48 | 구간 끝: STOPPING → PLANNING "경유지 2 …" → STOPPING → ROTATING "정지 확인 완료 · 제자리 방향 정렬 중" → STOPPING "회전 완료 · 정지 출력 확인 중" → VALIDATING → RUNNING. 경유지마다 이 순서가 되풀이된다 |
| 17:52:51.9 | path_stop_active true, STOPPING "SLAM 경로 안전 제동 · 정지 확인 중" → REPLANNING "자동 재계획 대기 · …", retry_pending true |
| 17:52:54.5 | REPLANNING "자동 재계획 대기 · 사용 가능한 경로망 경로 없음 · 정지 후 재확인 …" → 17:52:55.9 RUNNING(재시도 2회) |
| 17:53:33.7 | 경로 안전 제동 2번째. front_stop_active true(33.9) → false(35.0) → true(35.3) → false(35.4) |
| 17:53:51.9 | 경로 안전 제동 3번째(재시도 6회까지) |
| 17:54:31.4 | ARRIVED "최종 목적지 도착", power_state pausing → asleep. 17:54:47에 message "…SWAGGER 경로망을 다시 생성해야 시작할 수 있습니다" |
| 17:54:53.0 | amr_motor_state WATCHDOG_TIMEOUT(timeout_latched true), rpm_topic_timeout true. 도착 뒤 명령이 끊긴 구동기 감시. fault는 false |
| 17:54:55~59 | route_status가 끊기고 모터 DISARMED(주행 프로그램 종료로 보임) |

- 나온 phase: EDITING 7, WAKING 1, PLANNING 18, STOPPING 28, VALIDATING 11, RUNNING 73, ROTATING 8, REPLANNING 6, ARRIVED 4(바뀐 횟수)
  - 12/18에 말한 AP_WAIT·LIFT·APPROACH_LIFT_WAIT·RESIZING·GEOMETRY_FAILED·CANCELED는 이 bag에 **없다**.
- velocity_status: 구간마다 holding true/stopped true(정지·정렬 중), 주행 중 holding false
- geometry_hold: 구간 사이마다 잠깐 true(STOPPING 동안)
- collision_monitor_state: 내내 action_type 0(정상)
- safety_router: nominal 1번
- operator_config/hold: false
- 모터 fault: 내내 false

## 재생(AMR-01 설정, map_ 프로필)
`tools/replay_bag.py`를 고쳐 두 단계로 돌렸다.
1. WSL에서 bag을 읽어 노드 입력으로 바꾼 것을 jsonl로 저장한다(`--dump-out`).
2. 개발 PC Windows `.venv`(RTX 5070 Ti)에서 Qwen3-4B-Instruct-2507로 LLM 문장을 만든다(`--llm hf_inproc:…`).
3. WSL에서 ft3로 번역한다.

- 젯슨·IPC는 쓰지 않았다.
- 결과 파일: `bags_1218_map/replay_map_template.json`(틀 문장만), `replay_map_llm.json`(LLM)

### 주변 안내
| 시각 | 종류 | 영어 | 한국어 | 비고 |
|---|---|---|---|---|
| 17:54:33.6 | 도착(LLM) | The robot has arrived at its destination. (로봇이 목적지에 도착했습니다.) | 목적지에 도착했습니다. | 맞음. 틀 문장으로는 17:54:31.4 |
| 17:54:53.0 | 모터 오류(틀) | The robot has a motor fault, please keep away from it. (로봇에 모터 오류가 있으니 가까이 오지 마세요.) | 모터 오류가 생겼으니 로봇에서 떨어져 주세요. | **엉뚱함**: 도착 뒤 구동기 감시 시간 초과(WATCHDOG_TIMEOUT, fault false)를 "모터 오류"로 읽음 |

- **출발 안내가 한 번도 없다.** 아래 이상 1 때문이다.

### 관제 문장
- 틀 문장 73개다. LLM 47번 불렀고, 그중 21개를 썼다. 25개는 답이 오기 전에 상태가 바뀌어 버렸다. 한 번에 중앙값 1.6초, 최대 2.3초 걸렸다.
- LLM 문장 예

| 시각 | 영어(LLM) | 한국어(ft3) |
|---|---|---|
| 17:52:34 | The robot is driving with no route and the battery level is unknown. (로봇이 경로 없이 주행 중이고 배터리 잔량은 모릅니다.) | 로봇이 경로 없이 주행 중이며 배터리 잔량은 알 수 없습니다. |
| 17:52:42 | The robot is rotating in place with no route and the battery level is unknown. (로봇이 경로 없이 제자리에서 돌고 있고 배터리 잔량은 모릅니다.) | 로봇이 경로 없이 제자리에서 회전 중이며 배터리 잔량은 알 수 없습니다. |
| 17:52:58 | The robot is driving with no route and the battery level is unknown. Replanning occurred 4 s and 2 s ago, with 2 replans in the last 10 min and retry count 2. (… 4초 전·2초 전 재계획, 10분 안 2번, 재시도 2) | 로봇이 경로 없이 주행 중이며 배터리 잔량은 알 수 없습니다. 4초 전과 2초 전 재계획이 있었고 최근 10분 동안 2건이 있었고 재시도 2건이 있었습니다. |
| 17:54:33 | The robot has arrived at the final goal with no route and a retry count of 6. Replanning occurred 4 times in the last 10 min. (… 재시도 6, 10분 안 재계획 4번) | 로봇이 경로 없이 최종 목적지에 도착했으며 재시도 6번입니다. 최근 10분 동안 재계획이 4번 있었습니다. |
| 17:54:53 | The robot has arrived at the final goal with no route and a fault in motor communication. (최종 목적지에 도착했고 모터 통신 고장이 있습니다.) | 로봇이 경로 없이 **모터 통신에 고장이 있어** 최종 목적지에 도착했습니다. ← 번역이 인과를 지어냄 |

- 틀 문장 흐름: "로봇이 경로를 계산 중입니다." → "로봇이 주행 보류 때문에 방금 멈췄습니다." → "바퀴와 주행 단계 정보가 없어 주행 상태를 모릅니다." → "로봇이 주행 중입니다."
  - 이 흐름이 경유지마다 되풀이된다.
  - 경로 안전 제동 때는 "로봇이 경로 제동 때문에 방금 멈췄습니다." → "로봇이 경로를 재계획하고 있습니다(10분 안에 N번째 재계획)."
- 구간 요약은 0개다. 출발 사건이 없어 구간이 시작되지 않았다.
- LLM 입력(사실 글) 예(17:52:49)

```
Drive state: unknown
Battery: unknown / Route: none / Localization: unknown / Lift: unknown / Faults: none
Event 15 s ago: stopped: drive on hold, not cleared yet (15 s so far)
Event 8 s ago: stopped: drive on hold, not cleared yet (8 s so far)
```

## 이상한 점(이 bag에 실제로 나온 것)
| 번호 | 무엇 | 지금 나가는 것 | 원인 |
|---|---|---|---|
| 1 | 엔진이 모르는 phase **VALIDATING·WAKING·EDITING** | 관제 "바퀴와 주행 단계 정보가 없어 주행 상태를 모릅니다." **출발 안내 없음** | map_ 단계 표에 없음. 엔코더도 없어 '모름'이 된다. 모든 RUNNING 앞이 VALIDATING이라 '모름 → 주행'이고, 출발 사건(정지·대기 → 주행)이 생기지 않는다 |
| 2 | **STOPPING을 그냥 정지로 봄** | 경유지·회전마다 "주행 보류 때문에 방금 멈췄습니다"(정지 사건 22번), LLM 사실 글에 "stopped: drive on hold, not cleared yet"이 쌓임 | STOPPING은 "실제 정지 확인 중·회전 완료 정지 확인"인 짧은(0.05~0.6초) 정상 단계다. geometry_hold가 같이 true라 이유가 '주행 보류'가 된다. 출발 사건이 없어 정지가 '풀리지 않음'으로 남는다 |
| 3 | 도착 뒤 **WATCHDOG_TIMEOUT**(timeout_latched, fault false) | 주변 "모터 오류가 생겼으니 로봇에서 떨어져 주세요."(우선 1) + 관제 "모터 오류(통신 끊김)" | timeout_latched를 모터 고장으로 읽는다. 도착·휴면 뒤 명령이 없어 생긴 감시 시간 초과라 고장이 아니다 |
| 4 | 경로 안전 제동("SLAM 경로 안전 제동", path_stop_active, front_stop_active) | 관제 "경로 제동 때문에 방금 멈췄습니다". 주변 안내 없음 | STOPPING이 잠깐이고 곧 REPLANNING이라 정지 이유가 경로 제동이다. front_stop_active는 REPLANNING 중이라 쓰이지 않았다. 장애물 정지 안내가 필요한지 결정이 필요하다 |
| 5 | LLM 문장에 "with no route", "battery level is unknown"이 매번 나옴 | 위 예 | 사실 글 Route: none(경유지 마커·selected_route가 bag에 없음), Battery: unknown(AMR에 배터리 토픽 없음). 모르는 항목을 굳이 말한다 |
| 6 | 모터 통신 시간 초과 문장 번역 | "모터 통신에 고장이 있어 … 도착했습니다"(인과를 지어냄). 1건은 번역 검사(낱말 communication timeout → 통신 끊김 없음)에 걸려 틀 문장으로 나감 | ft3 번역 한계 |
| 7 | LLM 25/47개를 버림 | — | STOPPING·VALIDATING이 0.1~0.6초마다 바뀌어 답이 오기 전에 상태가 바뀜(이상 1·2와 같은 원인) |
| 8 | route_status가 끊김(17:54:55) | 관제 "주행 단계 신호 끊김" | 주행 프로그램 종료로 보인다(정상 종료와 구분 못 함) |

- **이 bag의 한계**(데이터가 없어서, 고칠 거리 아님)
  - 위치·엔코더가 없다. 남은 거리, 실제 움직임 확인(바퀴 0), 주행 거리 요약을 할 수 없다. 주행 여부는 phase로만 판단한다.
  - 라이다·카메라 거리가 없다. 장애물 거리·방향을 말할 수 없다.
  - 경유지 마커·selected_route·acs_destination이 없다. 경로·경유지 진행·ACS 수락 문장을 확인할 수 없다.
  - /lift/*가 없다. 리프트형인데 리프트 상태를 모른다.
  - 모터 상태 actual(바퀴 실제 RPM)은 있다. 하지만 엔진은 엔코더 토픽만 쓴다. 고칠 거리 5에 넣었다.

## 고칠 거리(제안, 고치지 않음)
1. map_ 단계 표에 VALIDATING·WAKING을 '주행 준비(planning과 같게)'로, EDITING을 '대기'로 넣는다. 출발 사건 기준에도 이 둘을 넣는다(출발 안내가 나오게).
2. STOPPING은 바로 다음 단계를 보고 판단한다(0.5~1초 미루기). 곧 ROTATING·PLANNING·VALIDATING·RUNNING이면 정상 구간 전환으로 보고 정지로 세지 않는다. message가 "SLAM 경로 안전 제동"일 때만 정지 이유(경로 제동)로 본다.
3. 모터: status WATCHDOG_TIMEOUT·timeout_latched만 있고 fault가 false이며 도착·휴면(asleep) 중이면 고장이 아니다. 관제 참고만 하고 주변 안내는 내지 않는다.
4. 경로 안전 제동·front_stop_active일 때 주변 장애물 안내를 낼지 결정이 필요하다. 사용자 결정 거리다.
5. 엔코더 토픽이 없으면 amr_motor_state actual(raw 부호)로 바퀴 움직임을 대신 본다. 그러면 바퀴 0 확인·출발 판단이 된다.
6. 사실 글에서 모르는 항목(Route: none, Battery: unknown)을 빼거나, 지시문에 "모르는 것은 말하지 말 것"을 넣는다. route_status의 waypoints·"다음 정지 지점까지 N m" message로 경로 사실을 채우는 것도 후보다.
7. LLM 요청은 짧은 단계 전환이 가라앉은 뒤(1초)에 보낸다(2를 고치면 대부분 해결).
8. ft3 번역: "arrived … with a fault" 꼴은 인과를 만드는 오역이 생긴다. 번역 검사에 "~어서/~있어 … 도착" 같은 인과 추가를 걸어 잡거나, 학습 자료에 넣는다.
