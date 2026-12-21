# 12/21 제어팀 자율주행(map_) 새 bag 확인(2번째)

- 사용자 요청(12/21): "새 녹화임 얘도 해봐"
- 지난번(57de2c2, `RESULT_20261221_map_bag.md`)과 같은 방법으로 확인했다. 고치지 않았다.

## bag
- 파일: `bags_1221_map/bag_1221_map/bag_0.mcap`(제어팀 제공, 사용자 다운로드 `bag_0 (1).mcap`), `capture_status.json`
- 시각·양: 12/21 10:32:59 ~ 10:36:35, 216초, 메시지 19,749개
- 토픽: 지난번과 같은 11개. front_stop_active·path_stop_active·safety_router는 처음에 한 번씩만 왔다(false·false·nominal).
- MQTT는 연결되지 않았다(HA-AMR-001, 리프트형). AMR-01 설정(`status_voice_amr01.yaml`, 자율주행 해석)으로 재생했다.

### 시간표
| 시각 | 내용 |
|---|---|
| 10:33:02~16 | EDITING "출발 대기 · 경유지 0개 · 시작 버튼을 눌러야 출발합니다 · 목적지를 가장 가까운 노드로 보정 (0.061m)". 모터 10:33:10 ARMED |
| 10:33:16 | 주행 1 시작: WAKING "출발 준비 중" → PLANNING "최종 목적지 경로 계산 중" → STOPPING "실제 정지 확인 중" → VALIDATING → RUNNING "다음 정지 지점으로 주행 중"(남은 거리 message 계속) |
| 10:33:26~42 | STOPPING → ROTATING "정지 확인 완료 · 제자리 방향 정렬 중" → STOPPING "회전 완료 · 정지 출력 확인 중" → VALIDATING → RUNNING → … → **ARRIVED "최종 목적지 도착"**(10:33:42.7) → 잠듦 |
| 10:33:47.9~34:09.8 | 주행 2: EDITING → WAKING(sensors → resuming → costmaps) → … → **ARRIVED**(10:34:09.8) |
| 10:34:15~47.9 | 주행 3 → **ARRIVED**(10:34:48.0) |
| 10:34:52~58.7 | 주행 4: RUNNING 3초 뒤 **CANCELING "주행 취소 처리 중 · 정지를 확인하세요" → CANCELED "주행 취소 완료"**(10:34:58.7) → 잠듦 |
| 10:35:00.9~20.6 | 주행 5. 10:35:17.1 ROTATING 중 message "주행·취소 처리 중입니다. 먼저 취소하고 정지를 확인하세요"(조작 요청 거절로 보임) → **ARRIVED**(10:35:20.6) |
| 10:35:22.6~52.2 | 주행 6 → **ARRIVED**(10:35:52.2). 10:36:23 message에 "SWAGGER 경로망을 다시 생성해야 시작할 수 있습니다" 덧붙음 |
| 10:36:28.7 | amr_motor_state WATCHDOG_TIMEOUT(timeout_latched true, fault false), rpm_topic_timeout true(도착 36초 뒤) |
| 10:36:32~35 | 모터 WAIT_BOTH_ZERO → DISARMED, route_status 끊김(종료) |

- 경로 안전 제동, 근접 보호(front_stop_active), 재계획은 한 번도 없었다.
- collision_monitor_state는 내내 0, operator_config/hold는 false, 모터 fault는 내내 false였다.
- 나온 phase(바뀐 횟수): EDITING 7, WAKING 16, PLANNING 6, STOPPING 22, VALIDATING 9, RUNNING 162, ROTATING 9, ARRIVED 16, **CANCELING 1, CANCELED 3**
  - 지난 bag에 없던 것: **CANCELING·CANCELED**(취소).
  - REPLANNING은 이번에 없다.
  - AP_WAIT·LIFT·APPROACH_LIFT_WAIT·RESIZING·GEOMETRY_FAILED는 이번에도 없다.

## 재생
- 결과 파일: `bags_1221_map/replay_map_template.json`(틀 문장만), `replay_map_llm.json`
- LLM: 개발 PC Windows `.venv`, Qwen3-4B-Instruct-2507(GPU). 한국어는 WSL ft3. 젯슨·IPC는 쓰지 않았다.
- LLM은 53번 불렀고 29개를 썼다. 22개는 답이 오기 전에 상태가 바뀌어 버렸다. 한 번에 중앙값 0.9초, 최대 1.9초 걸렸다.
- 관제 문장 101개(틀 72, LLM 29), 주변 안내 6개, 구간 요약 0개

### 주변 안내(전부)
| 시각 | 상황 | 영어 | 한국어 | 판단 |
|---|---|---|---|---|
| 10:33:44.6 | 주행 1 도착 | The robot has arrived at its destination. (로봇이 목적지에 도착했습니다.) | 목적지에 도착했습니다. | 맞음(LLM. 틀 문장으로는 10:33:42.7) |
| 10:34:11.1 | 주행 2 도착 | 같음 | 같음 | 맞음 |
| 10:34:49.5 | 주행 3 도착 | 같음 | 같음 | 맞음 |
| 10:35:22.6 | 주행 5 도착 | 같음 | 같음 | 맞음 |
| 10:35:53.5 | 주행 6 도착 | 같음 | 같음 | 맞음 |
| 10:36:28.8 | 도착 36초 뒤 구동기 감시 시간 초과 | The robot has a motor fault, please keep away from it. (로봇에 모터 오류가 있으니 가까이 오지 마세요.) | 모터 오류가 생겼으니 로봇에서 떨어져 주세요. | **틀림**: 고장이 아님(fault false) |

- 출발 안내 0개(주행 6번), 취소 안내 0개. 회전 안내도 없다. 주행 단계로 회전은 알지만, 회전 안내는 rotation_path_guard 토픽에만 걸려 있고 그 토픽이 bag에 없다.

### 관제 문장 — 틀(서로 다른 문장별 횟수, LLM 재생 기준)
| 횟수 | 영어 | 한국어 | 판단 |
|---|---|---|---|
| 16 | The robot has just stopped because of a drive hold. | 로봇이 주행 보류 때문에 방금 멈췄습니다. | **틀림**: STOPPING(구간 전환 정지 확인)과 geometry_hold. 실제 문제 정지가 아님 |
| 13 | The drive state is unknown because wheel and route data are missing. | 바퀴와 주행 단계 정보가 없어 주행 상태를 모릅니다. | **틀림**: 주행 단계(WAKING·VALIDATING·EDITING·CANCELING)는 왔는데 엔진이 모름 |
| 9 | The robot is driving. | 로봇이 주행 중입니다. | 맞음 |
| 8 | The robot is rotating in place. | 로봇이 제자리에서 회전 중입니다. | 맞음 |
| 6 | The robot has just stopped, cause unknown. | 로봇이 방금 멈췄고 원인은 모릅니다. | **틀림**: geometry_hold 없는 STOPPING(도착 직전 정지 확인 등) |
| 5 | The robot is planning a path. | 로봇이 경로를 계산 중입니다. | 맞음 |
| 5 | The robot has arrived at the final goal. | 로봇이 최종 목적지에 도착했습니다. | 맞음 |
| 2 | The drive state is unknown … Also, the drive was canceled. | 바퀴와 주행 단계 정보가 없어 주행 상태를 모릅니다. 참고: 주행 취소. | 틀림(위와 같음) |
| 1 | The drive was canceled and the robot has stopped. Also, the drive was canceled. | 주행이 취소되어 로봇이 멈췄습니다. 참고: 주행 취소. | **어색**: 취소를 두 번 말함 |
| 1 | The robot is planning a path. Also, the drive was canceled. | 로봇이 경로를 계산 중입니다. 참고: 주행 취소. | **틀림**: 다음 주행(5)에 앞 주행 취소가 따라붙음 |
| 1 | The robot has just stopped because of a drive hold. Also, the drive was canceled. | 로봇이 주행 보류 때문에 방금 멈췄습니다. 참고: 주행 취소. | 틀림(위 두 문제가 겹침) |
| 1 | The robot is driving. Also, the drive was canceled. | 로봇이 주행 중입니다. 참고: 주행 취소. | **틀림**: 새 주행 중인데 앞 취소를 말함 |
| 1 | The robot has arrived at the final goal. Also, there is a motor fault (communication timeout) and the robot reports RPM topic timeout. | 로봇이 최종 목적지에 도착했습니다. 참고: 모터 오류(통신 끊김), RPM 시간 초과. | 틀림(고장 아님) |
| 1 | The drive state is unknown … Also, there is a motor fault (communication timeout) and the robot reports RPM topic timeout. | … 참고: 모터 오류(통신 끊김), RPM 시간 초과. | 틀림 |
| 1 | … Also, the robot reports RPM topic timeout and the drive phase signal is lost. | … 참고: RPM 시간 초과, 주행 단계 신호 끊김. | 종료라 맞지만 '종료'로 구분하지 못함 |
| 1 | … Also, the drive phase signal is lost. | … 참고: 주행 단계 신호 끊김. | 같음 |

### 관제 문장 — LLM(전부 29개, 같은 문장은 묶음)
| 횟수 | 시각 | 영어 | 한국어(ft3) | 판단 |
|---|---|---|---|---|
| 9 | 10:33:18 등 | The robot is driving with no route and the battery level is unknown. (경로 없이 주행 중, 배터리 모름) | 로봇이 경로 없이 주행 중이며 배터리 잔량은 알 수 없습니다. | 번역 맞음. 내용은 "경로 없이"가 틀림(경로가 있는데 사실 글에 없음), 배터리 군더더기 |
| 8 | 10:33:27 등 | The robot is rotating in place with no route and the battery level is unknown. | 로봇이 경로 없이 제자리에서 회전 중이며 배터리 잔량은 알 수 없습니다. | 같음 |
| 5 | 10:33:44 등 | The robot has arrived at the final goal with no route and the battery level is unknown. | 로봇이 경로 없이 최종 목적지에 도착했으며 배터리 잔량은 알 수 없습니다. | 같음 |
| 4 | 10:33:00 등 | The robot's drive state is unknown, with no route and an unknown battery level. | 로봇의 주행 상태를 알 수 없으며 경로가 없고 배터리 잔량도 알 수 없습니다. | 내용 틀림(주행 준비 단계를 모름) |
| 1 | 10:34:59.6 | The robot's drive state is canceled with no route and the battery level is unknown. (주행 상태가 취소됨) | 로봇의 주행 상태가 경로 없이 취소되고 배터리 잔량은 알 수 없습니다. | **영어 어색 + 번역 틀림**("경로 없이 취소") |
| 2 | 10:35:02, 10:35:23 | The robot's drive state is unknown, with no route. Drive was canceled 2 s ago / 24 s ago. | 로봇의 주행 상태를 알 수 없고 경로는 없습니다. 2초 전 주행이 취소되었습니다. | 번역 맞음. 24초 전은 다음 주행(5) 도착 뒤라 **앞 주행 취소가 따라붙음** |
| 3 | 10:35:06, 10:35:14, 10:35:28 | The robot is driving with no route and the battery level is unknown. Drive was canceled 7 s / 15 s / 29 s ago. | 로봇이 경로 없이 주행 중이며 배터리 잔량은 알 수 없습니다. N초 전 주행이 취소되었습니다. | 번역 맞음. **새 주행 중에 앞 취소를 말함**(29초 전은 주행 6) |
| 1 | 10:36:29.8 | The robot has arrived at the final goal with no route and a fault in motor communication. (도착했고 모터 통신 고장) | 로봇이 경로 없이 **모터 통신에 고장이 있어** 최종 목적지에 도착했습니다. | **번역 틀림**(인과를 지어냄) + 고장 아님 |

## 지난번 고칠 거리 8개와 새 문제
| 번호 | 문제 | 이번 bag |
|---|---|---|
| 1 | 모르는 phase(VALIDATING·WAKING·EDITING) → "주행 상태 모름", 출발 안내 없음 | **나옴**. 주행 6번에 출발 안내 0, "모름" 13번(+취소 붙은 2번). CANCELING도 모름 |
| 2 | STOPPING을 정지로 셈 | **나옴**. "주행 보류 때문에 방금 멈췄습니다" 16번, "원인 모름" 6번(정지 사건 23번) |
| 3 | 도착 뒤 WATCHDOG_TIMEOUT을 모터 오류로 안내 | **나옴**. 10:36:28.8 주변 안내(우선 1) + 관제 |
| 4 | 경로 안전 제동 때 주변 장애물 안내 여부 | 이번에는 제동이 없음(확인 못 함) |
| 5 | LLM 문장에 "with no route", "battery level is unknown" | **나옴**. LLM 29개 모두 |
| 6 | ft3 인과 지어냄("고장이 있어 도착") | **나옴**. 10:36:29.8 |
| 7 | LLM 버림 많음 | **나옴**. 22/53 |
| 8 | 종료 때 route_status 끊김 → "주행 단계 신호 끊김" | **나옴** |
| 9(새) | 취소 뒤 다음 주행에 "참고: 주행 취소"·"N초 전 주행이 취소되었습니다"가 따라붙음 | 틀 4개·LLM 5개. 최근 사건 15초 창과 LLM 사건 목록이 주행이 바뀌어도 이어짐. 새 주행(EDITING → WAKING)이 시작되면 앞 주행 사건을 끊어야 함 |
| 10(새) | 취소 틀 문장이 취소를 두 번 말함 | "주행이 취소되어 로봇이 멈췄습니다. 참고: 주행 취소." 상태가 canceled면 참고에서 canceled를 빼야 함 |
| 11(새) | LLM "drive state is canceled with no route" 어색 + ft3 "경로 없이 취소" | 사실 글 Drive state: canceled 표현과 문제 5가 겹침 |
| 12(새) | 취소 때 주변 안내 없음 | 취소하면 로봇이 멈춰 선다. 주변에 알릴지(예: "주행을 멈춥니다") 결정 필요 |
| 13(새) | ROTATING 중 message "주행·취소 처리 중입니다. 먼저 취소하고 정지를 확인하세요"(조작 요청 거절) | 반영 안 됨(관제 참고 후보) |
| 14(새) | 같은 목적지를 6번 오간 반복 주행인데 구간 요약 0 | 문제 1(출발 사건 없음)과 같은 원인 |
| 15(새) | 자율주행 회전 안내 없음 | 회전은 주행 단계 ROTATING으로 알지만, 회전 안내는 rotation_path_guard 토픽에만 걸려 있음. 이 bag 토픽 목록에 rotation_path_guard가 없다 → 주행 단계 ROTATING으로도 회전 안내를 낼지 결정 필요 |

- 이 bag의 한계는 지난번과 같다. 위치·엔코더·라이다·경유지 마커·selected_route·acs_destination·/lift/*가 없다.
