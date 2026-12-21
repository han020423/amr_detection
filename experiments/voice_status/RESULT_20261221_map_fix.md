# 12/21 자율주행 bag 고칠 거리 구현(사용자 "ㅇㅇ 같이 넣어서 진행해")

- 근거: `RESULT_20261221_map_bag.md`, `RESULT_20261221_map_bag2.md`
- 기준: b4217cd. 고친 것은 모두 설정으로 켠다.
  - 자율주행 해석(`map_profile`)과 새 설정 값은 AMR-01·AMR-02 설정에서 켠다.
  - 자율주행 단계 규칙은 route_status를 받을 때만 동작한다. 그래서 AMR-02 조그(route_status 없음)는 예전과 같다.
- 시험: 90개 통과, 1개 건너뜀. 새 시험은 `test/test_map_fix_1221.py` 10개다.

## 고친 것
| 번호 | 내용 | 곳 |
|---|---|---|
| ① | 단계 표: VALIDATING·WAKING은 주행 준비, EDITING은 대기, CANCELING은 취소. 표에 없는 새 단계는 busy면 주행 준비, 아니면 대기. 출발 사건은 한 주행(route_status busy false → true)에 처음 움직일 때, 또는 그 주행에서 실제로 멈춘(정지 사건·재계획) 뒤 다시 움직일 때만 | `facts6.py` MAP_PHASE·build·_events |
| ② | STOPPING은 최대 1초까지 앞 단계로 둔다. 곧 다음 단계가 오면 정지 사건이 아니다. message에 "안전 제동"이 있으면 바로 경로 제동 정지. RUNNING·ROTATING이 막 시작한 1초는 바퀴 0을 정지로 보지 않는다 | `facts6.py` |
| ③ | 모터 WATCHDOG_TIMEOUT·timeout_latched인데 fault false이고 주행 중이 아니면(busy false·휴면, route_status가 끊겨도 마지막 값) 고장이 아니다. 주변 안내 없음, 관제는 "RPM 시간 초과" 참고만 | `facts6.py` |
| ④ | 엔코더 토픽이 없으면 `/amr_motor_state` actual로 바퀴를 본다. 바퀴 값 = [-actual[0], actual[1]] | `inputs5.py`, 설정 `drive.motor_actual_fallback` |
| ⑤ | LLM 사실 글에서 모르는 항목 줄(People·Battery·Location·Localization·Lift unknown)을 뺀다. "Route: none"은 route_status 경유지 수·"다음 정지 지점까지 N m"(1m 단위, 1m 아래는 뺌)로 바꾼다 | `core.py` `_render_map` |
| ⑥ | 새 주행이 시작되면 앞 주행 사건을 관제 사실(events·recent·재계획 수)과 LLM 사실 글에서 뺀다 | `facts6.py`, `core.py` |
| ⑦ | 취소 상태면 관제 참고에서 "주행 취소"를 뺀다. 사실 글 "Drive state: drive canceled" → "stopped because the drive was canceled" | `templates.py` `_second`, `core.py` |
| ⑧ | 취소로 멈추면 주변 안내 한 번: "The robot is stopping its drive."(로봇이 주행을 멈춥니다) → "주행을 멈춥니다." | `templates.py` public, `core.py` `_triggers`, prewarm 44문장 |
| ⑨ | 주행 단계 ROTATING도 제자리 회전 안내. 한 주행에 첫 회전만 | `core.py` `_triggers`(한 주행 기준을 route_status 주행 단위로) |
| ⑩ | 경로 안전 제동: 근접 보호(front_stop_active)가 true이거나 경로 제동 정지가 1초 넘게 이어질 때만 "앞에 장애물이 있어 멈췄습니다. 길을 비워 주세요." 한 번. 잠깐 서고 바로 재계획이면 안 함 | `core.py` `_triggers`·`_valid` |
| ⑪ | 장애물 정지가 이어지면 15초마다 다시(전 30초). 같은 정지·같은 시도에서 3번 말하면 그 뒤로는 관제에만. 새 시도(조작 키 새로 누름·ACS 출발 수락) 뒤에는 횟수를 새로 센다 | `core.py` `_speak`, 설정 `voice.interval_s.3=15`, `voice.obstacle_repeat_max=3` |
| 덤 | 새 주행의 출발 안내는 앞 주행 출발 10초 안이어도 냄(취소 뒤 곧 다시 출발한 10:35:05) | `core.py` `_speak` |
| 도구 | `replay_bag.py` 판단 시각 격자를 예전과 같게(변환에서 버리는 메시지 시각도 셈) | 12/21 오전에 바꾼 뒤 8ms 어긋나 80ms짜리 키를 놓치던 것 |

### ④ 근거
- 제어 표(휠 명령 피드백 시트): `/amr_motor_state` 예시 `"actual":[-954,956]`와 `/sensor_calibration/encoder_wheel_delta` 예시 `[시각, 954.0, 956.0]`
  - actual은 "드라이버 raw 부호", encoder는 "전진을 양수로 정규화한 왼쪽·오른쪽 모터축 RPM"이다.
  - 단위는 같은 모터축 RPM이고, 왼쪽만 부호가 반대다.
- AMR-02 실제 녹화(bag_1216_0948)에서 같은 시각에 바퀴 값 [299, 299]일 때 motor actual은 [-299, 301]이었다(12/16 시간표).
- 주기: motor_state 약 10Hz(bag_1216_1529 2204개/220초), encoder 약 5Hz(1166개/220초). 엔진의 3초 끊김 판단에는 충분하다.
- 실제 엔코더 토픽이 한 번이라도 오면 그 뒤로는 엔코더만 쓴다.

### ⑪ 조그 키를 놓은 뒤
- 조그에서 키를 놓고 10초(idle_release_s)가 지나면 정지 신호가 남아 있어도 대기로 바뀐다. 대기가 되면 장애물 정지 조건이 풀려 반복 안내가 멈춘다.
- 시험 `test_11_jog_idle_release_stops_repeat`: 4초에 첫 안내, 15초가 되기 전 대기로 바뀌어 반복이 없다.

## 녹화 재생 전(b4217cd) / 후
### 자율주행 bag_1218_map(AMR-01 설정, 개발 PC LLM Qwen3-4B + ft3)
| 항목 | 전 | 후 |
|---|---|---|
| 주변 안내 | 2(도착, 엉뚱한 모터 오류) | 8 |
| 관제 문장 | 94(LLM 21) | 76(LLM 6) |
| LLM 호출 / 버림 | 47 / 25 | 44 / 19 |
| 구간 요약 | 0 | 1 |
| "주행 보류로 멈춤" | 22 | 0 |
| "주행 상태 모름" | 17 | 1(녹화 첫 순간) |
| "경로 없이·배터리 모름" | 21·12 | 0·0 |
| 모터 오류 | 4(주변 1) | 0 |

- 후 주변 안내 전부

| 시각 | 종류 | 영어 | 한국어 | 판단 |
|---|---|---|---|---|
| 17:52:34.7 | 출발(LLM) | The robot is starting to move, please stay clear of its path. (로봇이 출발하니 길에서 비켜 주세요.) | 출발합니다. 길에서 비켜 주세요. | 맞음(첫 출발) |
| 17:52:40.9 | 회전(틀) | The robot is turning in place, please keep clear. (로봇이 제자리에서 도니 떨어져 주세요.) | 제자리에서 돕니다. 떨어져 주세요. | 맞음(첫 회전) |
| 17:52:57.7 | 출발(LLM) | 같음 | 출발합니다. 길에서 비켜 주세요. | 맞음(경로 제동·재계획 뒤 다시 출발) |
| 17:53:36.4 | 장애물(틀) | The robot has stopped for an obstacle in front, please clear the path. (앞에 장애물이 있어 멈췄으니 길을 비워 주세요.) | 앞에 장애물이 있어 멈췄습니다. 길을 비워 주세요. | 맞음(17:53:33.9 근접 보호 침범. 첫 번째 제동 17:52:51.9는 바로 재계획이라 안 냄) |
| 17:53:41.3 | 출발(LLM) | 같음 | 같음 | 맞음(제동 뒤) |
| 17:53:57.9 | 출발(LLM) | 같음 | 같음 | 맞음(세 번째 제동 뒤) |
| 17:54:07.9 | 출발(LLM) | 같음 | 같음 | 맞음(17:54:03 주행 중 1.5초 실제로 바퀴가 멈췄다가 다시 감) |
| 17:54:33.3 | 도착(LLM) | The robot has arrived at its destination. (로봇이 목적지에 도착했습니다.) | 목적지에 도착했습니다. | 맞음 |

- 구간 요약(LLM): "The robot has completed the leg in 1 min 58 s with four stops, including three path brakes cleared after 3 s each and one stop with unknown cause cleared after 1 s, and four replans." (1분 58초에 구간을 마쳤고 네 번 멈춤: 경로 제동 세 번 각 3초, 원인 모를 정지 한 번 1초, 재계획 네 번)
  - ft3 번역: "…원인 모를 멈췄다가 1초 뒤 풀렸고…" ← 문법이 어색하다.
- LLM 관제 예: "The robot is driving following the planned route with the next stop point about 3 m ahead. It replanned 16 s ago, with 3 replans in the last 10 min and a retry count of 4." (계획 경로를 따라 주행 중, 다음 정지 지점 약 3m 앞, 16초 전 재계획) → "로봇이 계획된 경로를 따라 주행 중이며 다음 정지 지점은 약 3m입니다. 16초 전 재계획했고 최근 10분 동안 재계획 3건, 재시도 4건이 있었습니다." 맞음.

### 자율주행 bag_1221_map(AMR-01 설정, 개발 PC LLM + ft3)
| 항목 | 전 | 후 |
|---|---|---|
| 주변 안내 | 6(도착 5, 엉뚱한 모터 오류 1) | 17 |
| 관제 문장 | 101(LLM 29) | 82(LLM 38) |
| LLM 호출 / 버림 | 53 / 22 | 43 / 5 |
| 구간 요약 | 0 | 5(도착마다) |
| "주행 보류로 멈춤" / "원인 모를 멈춤" | 17 / 6 | 0 / 1(LLM, 아래) |
| "주행 상태 모름" | 24 | 1(녹화 첫 순간) |
| "경로 없이·배터리 모름" | 29·26 | 0·0 |
| 앞 주행 취소가 다음 주행에 따라붙음 | 9(틀 4, LLM 5) | 0 |
| 취소 중복 문장 | 1 | 0 |
| 모터 오류 | 3(주변 1) | 0 |

- 후 주변 안내 전부: 주행 6번에 대해 출발 6, 첫 회전 5, 도착 5, 취소 1.

| 시각 | 종류 | 한국어 | 판단 |
|---|---|---|---|
| 10:33:18.3 / 10:33:52.7 / 10:34:19.7 / 10:34:57.2 / 10:35:06.6 / 10:35:28.2 | 출발(LLM) | 출발합니다. 길에서 비켜 주세요. | 맞음(주행마다 한 번. 10:35:06.6은 취소 9초 뒤 새 주행) |
| 10:33:26.3 / 10:34:07.3 / 10:34:29.7 / 10:35:16.7 / 10:35:35.2 | 회전(틀) | 제자리에서 돕니다. 떨어져 주세요. | 맞음(주행마다 첫 회전) |
| 10:33:43.7 / 10:34:10.8 / 10:34:48.6 / 10:35:21.6 / 10:35:52.8 | 도착(LLM) | 목적지에 도착했습니다. | 맞음 |
| 10:34:58.7 | 취소(틀) | The robot is stopping its drive. (로봇이 주행을 멈춥니다.) → 주행을 멈춥니다. | 맞음(CANCELING·CANCELED에서 한 번) |

- 구간 요약 예: "The robot has completed the leg in 26 s with no stops or replans and unknown distance." (26초에 정지·재계획 없이 구간을 마침, 거리 모름) → "로봇이 정지나 재계획 없이 26초 동안 구간을 마쳤고 거리는 알 수 없습니다." 맞음. 거리는 위치가 없어 모름.
- LLM 관제 예

| 영어 | 한국어(ft3) | 판단 |
|---|---|---|
| The robot is rotating in place while following the planned route. (계획 경로를 따라가며 제자리 회전 중) | 로봇이 계획된 경로를 따라 제자리에서 회전 중입니다. | 맞음 |
| The robot is planning a path and following the planned route. | 로봇이 경로를 계산 중이며 계획된 경로를 따라가고 있습니다. | 맞음(조금 중복) |
| The robot is driving following the planned route with the next stop point about 2 m ahead. | 로봇이 계획된 경로를 따라 주행 중이며 다음 **정지지**는 약 2m 앞입니다. | **번역 틀림**("정지 지점" → "정지지") |
| The robot has stopped with cause unknown. Drive was canceled 0 s ago. (원인 모르게 멈춤, 방금 취소) | 로봇이 원인을 모르게 멈췄습니다. 방금 주행이 취소되었습니다. | **LLM 틀림**: 사실 글은 "Drive state: stopped because the drive was canceled"인데 "cause unknown"이라 씀. 검사에 걸리지 않음 |
| The robot has arrived at the final goal. Fault: RPM topic timeout. | 로봇이 최종 목적지에 도착했습니다. 고장: RPM 토픽 응답이 없습니다. | 도착 뒤 RPM 시간 초과를 "고장"이라 부름(사실 글 Faults 줄에 있음) |

### AMR-02 조그(틀 문장, 0ee488a 결과와 비교)
| 녹화 | 주변 안내 | 관제 문장 | 바뀐 안내 |
|---|---|---|---|
| bag_1218_1405 | 18 → 18 | 53 → 53 | 없음 |
| bag_1216_1529 | 17 → 17 | 51 → 51 | 없음 |

- 두 조그 녹화에는 15초 넘게 이어진 장애물 정지가 없어 ⑪ 반복 규칙이 나올 일이 없었다. 반복 규칙은 가상 사례 시험으로 확인했다(0·15·30초 3번, 그 뒤 관제만, 새 시도 뒤 다시).

## 남은 문제
- LLM이 사실 글과 다르게 "cause unknown"이라 쓴 문장이 검사를 통과했다(취소 순간 1건). 관제 검사에 "사실 글 정지 이유와 다른 원인 말함"을 더하는 것이 후보다.
- 도착 뒤 RPM 시간 초과가 사실 글 Faults 줄에 있어 LLM이 "Fault"라고 부른다. 주행이 끝난 뒤라면 Faults가 아닌 참고 줄로 옮기는 것이 후보다.
- ft3 번역: "next stop point" → "정지지"(2건), 요약 "원인 모를 멈췄다가"가 어색하다.
- 17:54:03처럼 RUNNING 중 바퀴가 1.5초 멈추면 "원인 모를 정지"가 된다. 실제로 멈췄으니 맞지만, 원인(velocity_status holding 등)을 더 볼 수 있다.
- 위치가 없어 구간 요약 거리는 "모름"이다(데이터 한계).
- 실제 자율주행 녹화에 rotation_path_guard·selected_route·acs_destination이 없어 그 경로는 이번에도 확인하지 못했다.
