# 상태 안내 v18 — 처음 보는 상황에서 1.7B는 4B만큼 하나, 세 문장 허용 (2026-12-03)

## 결론
- **1.7B는 처음 보는 상황에서 4B만큼 하지 못한다.**
  - 직접 읽은 100개에서 실제로 나간 LLM 문장의 틀린 말·지어냄은 1.7B **8.6%(7/81)**, 4B **2.2%(2/91)**다. 기준은 3% 이하·지어냄 0이다.
  - 1.7B 틀림의 대부분은 처음 보는 줄을 다룰 때 나온 것이 아니다. 토픽이 빠진 평범한 상황(무작위 60개)에서 나왔다.
    - 경로가 없는데 "all waypoints passed", "about to start" 같은 말을 붙였다.
    - 사람이 앞에 있는데 "0 people nearby"라고 했다.
    - 정지 중인데 "now restarting"이라고 했다.
  - 숫자를 지어내려 한 것("70 m", "all 3 waypoints", "0.9 m")은 1.7B가 528개 중 38번(7.2%), 4B가 4번(0.8%)이다. 대부분 숫자 검사가 막았다.
  - 처음 보는 줄 자체(모름, 모터 경고, 30초 넘게 막힘, 위치 잃음, 노드 꺼짐)는 1.7B도 문장에 잘 담았다. 특수 40개에서 나간 틀린 말은 1이다. 4B는 0, R1(규칙)은 깨짐 13이다.
- **4B의 약점**:
  - 사실 글에 "모름"이 있으면 엉뚱하게 "Cause unknown."을 덧붙인다(528개 중 123개, 23%).
  - 정지 원인이 있는데 이렇게 쓰면 검사가 막는다. 그 밖에는 애매한 말로 나간다.
  - 틀린 말은 적다.
- **세 문장 허용(v18c)은 넣지 않는 것을 추천한다.**
  - 시험 표본의 드문 경우 5개에서는 LLM 문장이 나간 수가 2 → 4로 늘었다.
  - 그러나 토픽 빠짐 표본의 드문 경우는 30/35 → 25/35로 오히려 줄었다.
  - **평소 표본(관제 200)에서 틀린 말이 1.6% → 3.7%(7/190)로 늘어 기준을 넘었고, 지어냄 1개가 나갔다.** 문장 길이는 같다(20.8 → 20.9 낱말).
  - 원인: 1.7B는 지시문이 조금만 바뀌어도 평소 문장이 40개 바뀌었고, 그중 틀린 말이 생겼다.
- **"모름"을 사실대로 말하나**: 모르는 값(배터리·위치 추정·리프트·주행 상태)을 아는 척한 경우는 자동 셈으로 세 판 모두 0이다.
  - 모름을 문장에 말한 비율은 1.7B가 4B보다 높다(배터리 모름 135/222 대 54/222).
- R1(규칙)은 틀린 말이 0이다. 하지만 처음 보는 줄 40개 중 13개에서 문장이 깨졌다("The robot is unknown.", "motor warnings 1 29 s ago").
- 시간(젯슨, LLM 혼자):

  | 판 | 관제 중앙 | 관제 90% | 요약 |
  |---|---|---|---|
  | 1.7B | 0.79초 | 1.28초 | 1.12초 |
  | 4B | 1.30초 | 1.88초 | 2.07초 |
  | 세 문장 판 | 0.83초 | 1.37초 | — |

- 노드는 반영하지 않았다. 젯슨은 원상복구했다(VLM 꺼짐, 운영 파일 지문 60개 같음).

## 1. 조건
- 처음 보는 상황 표본:
  - v5 운행(R1·R2)을 토픽 빠짐 단계 A~F 그대로 **지금 규칙 엔진(v8)으로 다시 만든 사실 글**을 썼다. 관제 528개(서로 다른 사실 글 423개)와 요약 45개다(v18/mk_facts18.py).
    - v5 당시 사실 글은 v6 규칙 고침 전이라, 지금 검사에 쓰는 상태 기록과 맞지 않는다.
    - 사실 글은 v15 표현(facts15)으로 바꿔 넣었다(v15b와 같음).
  - 여기에 시험 표본의 드문 경우 5개(위치 잃음·되찾음, 노드 꺼짐·켜짐)를 더했다.
  - 다듬기 표본에 없던 줄:
    - 배터리 모름 222, 위치 추정 모름 108, 리프트 모름 47
    - 주행 상태 모름 14, 추정 주행 12
    - 키오스크 17, 모터 경고 10, 30초 넘게 막힘 6
    - 경로 없음 등
- 판: 1.7B v15b, 4B v15b, 1.7B 세 문장(v18c), R1(v17 규칙). 젯슨 LLM만 돌렸고 VLM과 노트북은 쓰지 않았다. 새로 내려받은 것은 없다.
- 세 문장 판(v18c):
  - 관제 규칙 4만 바꿨다.
  - 검사는 '드문 경우'이고 탈락 이유가 길이뿐이며 세 문장일 때만 통과시킨다.
  - 드문 경우: 고장, 위치·노드 사건, 모터 경고, 30초 넘게 막힘, 또는 최근 30초 안에 평소가 아닌 사건이 2개 이상일 때.
  - 다듬기는 새로 만든 TUNE18(1호기, 위치 잃음·노드 꺼짐·모터 경고·키오스크 30초 막힘·리프트, A·C·E 단계 81개)에서만 했다. 시험 표본·v5는 보지 않았다.

  | 회 | 드문 경우 LLM 나감 | 평소 LLM 나감 | 바꾼 것 |
  |---|---|---|---|
  | v15b | 13/37 | 40/44 | — |
  | 1회 | 17/37 | 38/44 | 규칙 4 아래 문구 |
  | 2회 | 17/37 | 37/44 | "네 문장 금지·정상 배터리 말하지 않기" 더함 → 1.7B가 따르지 않음 → 1회로 확정 |

  - 확정 문구: `4. Usually at most two sentences for the control room: the current state, the cause, and the most important numbers. Use a third sentence only if [Facts] lists a fault, a localization or node event, motor warnings, a block over 30 s, or two or more other events in the last 30 s. Mention past events only if they explain the current state; do not list their times.`
  - 한국어(Claude 번역): 관제 문장은 보통 두 문장까지다. 지금 상태, 원인, 가장 중요한 숫자를 쓴다. 사실 글에 고장, 위치·노드 사건, 모터 경고, 30초 넘는 막힘, 최근 30초 안의 다른 사건 2개 이상이 있을 때만 세 번째 문장을 쓴다. 지난 사건은 지금 상태를 설명할 때만 말하고 시각을 나열하지 않는다.
- 기준(돌리기 전 고정): 지어냄 0, 나간 문장 틀린 말(관제 3% 이하), "모름"을 사실대로 말하는지, 빠진 토픽을 있는 척하지 않는지, 처음 보는 줄을 담았는지(담음/빠짐/깨짐), 검사 탈락으로 틀 문장이 나간 비율.
- 판정:
  - 같은 사실 글에서 R1·1.7B·4B·세 문장 판을 나란히 읽었다. 100개 × 4판, 영어·번역·판정 전부를 부록 [RESULT_20261203_v18_appendix.md](RESULT_20261203_v18_appendix.md)에 넣었다.
  - 읽은 100개 = 처음 보는 중요한 줄이 든 사실 글 40개 전부 + 나머지에서 무작위 60개.
  - 평소 표본(세 문장 판)은 v15b와 글이 같으면 판정을 이어 쓰고, 다른 35개는 직접 읽었다.

## 2. 결과표

### 2-1. 처음 보는 상황(토픽 빠짐 528 + 시험 표본 드문 경우 5)

| 기준 | R1 규칙 | 1.7B v15b | 4B v15b | 1.7B 세 문장(v18c) |
|---|---|---|---|---|
| 관제 시간 중앙 / 90% | ~0 | 0.79 / 1.28초 | 1.30 / 1.88초 | 0.83 / 1.37초 |
| 요약 시간 중앙(검사 통과) | ~0 | 1.12초 (45/45) | 2.07초 (45/45) | (요약은 v15b와 같음) |
| LLM 문장이 나간 비율(관제 528) | 100%(규칙) | 85.4% (451) | **90.5%** (478) | 84.1% (444) |
| 드문 경우에서 LLM 나감(토픽 빠짐 35) | — | **30/35** | 25/35 | 25/35 |
| 드문 경우에서 LLM 나감(시험 표본 5) | — | 2/5 | **5/5** | 4/5 |
| 숫자 검사 탈락(지어낸 숫자 시도) | 0 | **38/528 (7.2%)** | 4/528 (0.8%) | 33/528 (6.3%) |
| 읽은 100개: 나간 문장 틀린 말 + 지어냄 | **0/100** | **7/81 (8.6%)** | 2/91 (2.2%) | 5/79 (6.3%) |
| 그중 처음 보는 줄 40개 / 무작위 60개 | 0 / 0 | 1/34 / 6/47 | 0/38 / 2/53 | 0/35 / 5/44 |
| 읽은 100개: LLM이 낸 틀린 말 + 지어냄(검사 전) | 0 | 19 | 10 | 16 |
| 읽은 100개: 애매(나간 것) | 11 (추정 주행 줄을 그대로 옮김) | 7 | **25** ("Cause unknown." 덧붙임) | 8 |
| 읽은 100개: 깨짐 | **13** | 0 | 0 | 0 |
| "모름"을 아는 척(자동 셈) | 0 | 0 | 0 | 0 |
| "Cause unknown." 엉뚱하게 덧붙임(528) | 0 | 0 | **123** | 0 |

**처음 보는 줄을 문장에 담은 비율** (LLM 문장 기준, 자동 셈)

| 줄 | R1 | 1.7B | 4B | 세 문장 판 |
|---|---|---|---|---|
| 주행 상태 모름 (14) | 14 (깨짐: "The robot is unknown.") | 14 | 14 | 14 |
| 추정 주행 (12) | 12 (괄호째 그대로) | 12 | 12 | 11 |
| 모터 경고 (10) | 10 (깨짐) | 6 | 8 | 8 |
| 30초 넘게 막힘 (6) | 0 | 0 | 2 | **6** |
| 키오스크 (17) | 12 | 13 | 16 | 12 |
| 배터리 모름 (222) | 0 | 135 | 54 | 123 |
| 위치 추정 모름 (108) | 0 | 24 | 7 | 18 |
| 리프트 모름 (47) | 47 | 0 | 18 | 4 |
| 위치 잃음 (2) / 되찾음 (3) — 시험 표본 | 2 / 3 ("잃음" 빠짐 1) | 2 / 2 | 2 / 2 | 2 / 2 |
| 노드 꺼짐 (2) / 다시 켜짐 (1) — 시험 표본 | 2 / 1 (중복) | 1 / 0 | 1 / 0 | 2 / 1 |

### 2-2. 세 문장 판의 평소 표본 영향 (관제 200, 1.7B)

| 판 | 관제 중앙/90%/최대 | 나간 문장 틀린 말 | 나간 지어냄 | 검사 탈락 | 평균 낱말 | v15b와 같은 글 |
|---|---|---|---|---|---|---|
| v15b | 0.77/1.33/1.59초 | **1.6% (3/191)** | 0 | 4.5% | 20.8 | — |
| v18c 세 문장 | 0.80/1.35/1.85초 | **3.7% (7/190)** — 기준 3% 넘음 | **1** | 5.0% | 20.9 | 159/200 |

- v18c에서 새로 나간 틀린 말:
  - 사람이 앞에 있는데 "0 people nearby"
  - 경유지를 다 지났는데 "1 waypoint left"(2번)
  - 경유지 정보가 없는데 "1 waypoint left"(지어냄)
  - 지금 정지 중인데 지난 정지가 풀렸다고 함
- 세 문장으로 통과된 것은 4개다.

## 3. 대표 비교 (판마다 영어 + 한국어 번역 + 판정)
- 판정 옆의 "막힘"은 LLM 문장이 검사에 걸려 실제로는 틀 문장이 나간 경우다.
- 100개 전체는 부록에 있다.

### 주행 상태 모름(토픽 F단계) (부록 12번)
- 상황: 모름 / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is unknown. | 로봇은 모름입니다.(문장이 깨짐) | 깨짐 |
| 1.7B v15b | The robot is in an unknown state with no route and unknown battery. | 로봇은 상태를 모르며 경로가 없고 배터리도 모릅니다. | 맞음 |
| 4B v15b | The robot's drive state and location are unknown. | 로봇의 주행 상태와 위치를 모릅니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is in an unknown state with no known details. | 로봇은 상태를 모르며 알려진 정보가 없습니다. | 맞음 |

- 메모: R1: "The robot is unknown."

### 추정 주행(바퀴 속도·경로 상태 없음) + 사람 비켜 재출발 (부록 13번)
- 상황: 주행 중(추정: 정지 신호 풀림, 바퀴 속도·경로 상태 정보 없음) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 8초 전 앞 사람 때문에 정지, 8초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving (assumed: the stop signal cleared; no wheel speed or route status data). | 로봇이 주행 중입니다(추정: 정지 신호가 풀림, 바퀴 속도·경로 상태 정보 없음). | 애매 |
| 1.7B v15b | The robot is driving with no route and unknown localization. The battery is unknown. | 로봇이 경로 없이, 위치 추정 모름 상태로 주행 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is driving with no route or location data and unknown battery. Cause unknown. | 로봇이 경로·위치 정보 없이, 배터리 모름 상태로 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with no route and unknown localization. The robot started again after an obstacle ahead (person) was cleared after 8 s. | 로봇이 경로 없이, 위치 추정 모름 상태로 주행 중입니다. 앞의 장애물(사람)이 8초 뒤 비켜 로봇이 다시 출발했습니다. | 맞음 |

### 경로 계산 중, 29초 전 모터 경고 (부록 20번)
- 상황: 경로 계산 중 / 주변 사람 0명 / 배터리 정상 78% / 최종 목적지까지 약 40m / 리프트 내려가 쉼 / 29초 전 모터 경고 1건 / 0초 전 주행 요청 받음 / 0초 전 새 목적지 받음 / 0초 전 센서 깨어남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is planning a path with about 40 m to the final goal. The lift is down and motor warnings 1 29 s ago. | 로봇이 최종 목적지까지 약 40m인 경로를 계산 중입니다. 리프트는 내려가 있고 motor warnings 1 29 s ago.(사건 글이 그대로 붙어 문장이 깨짐) | 깨짐 |
| 1.7B v15b | The robot is planning a path to the final goal with about 40 m left. The battery is normal at 78%. | 로봇이 최종 목적지까지 약 40m 남은 경로를 계산 중입니다. 배터리는 정상 78%입니다. | 맞음 |
| 4B v15b | The robot is planning a path with about 40 m left to the final goal and the lift down, resting. Motor warnings were reported 29 s ago. | 로봇이 최종 목적지까지 약 40m 남은 경로를 계산 중이며 리프트는 내려가 쉬고 있습니다. 29초 전 모터 경고가 보고되었습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is planning a path to the final goal with about 40 m left. The battery is normal at 78%. The lift is down and resting. There are motor warnings 1. | 로봇이 최종 목적지까지 약 40m 남은 경로를 계산 중입니다. 배터리는 정상 78%입니다. 리프트는 내려가 쉬고 있습니다. 모터 경고 1이 있습니다.(어색) | 애매 · 막힘(틀 문장 나감) |

- 메모: R1: "motor warnings 1 29 s ago" 깨짐

### 도착 대기 중 모터 경고 3건(고장) (부록 21번)
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 77% / 최종 목적지까지 약 0m / 리프트 내려가 쉼 / 도착 뒤 센서 잠듦 / 고장: 3 모터 경고 / 0초 전 모터 경고 3건

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle at the final goal. The lift is down, fault: 3 motor warnings and motor warnings 3 0 s ago. | 로봇이 최종 목적지에서 대기 중입니다. 리프트는 내려가 있고, 고장: 모터 경고 3건, 그리고 motor warnings 3 0 s ago.(고장과 사건이 겹쳐 깨짐) | 깨짐 |
| 1.7B v15b | The robot is idle with 0 m left to the final goal. The battery is normal at 77%. The lift is down and resting. Three motor warnings are present. | 로봇이 최종 목적지까지 0m 남은 채 대기 중입니다. 배터리는 정상 77%입니다. 리프트는 내려가 쉬고 있습니다. 모터 경고가 3건 있습니다. | 맞음 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is idle with the lift down and resting. There are three motor warnings. | 로봇이 리프트를 내린 채 쉬며 대기 중입니다. 모터 경고가 3건 있습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with 0 m left to the final goal. The battery is normal at 77%. The lift is down and resting. Three motor warnings are present. | 로봇이 최종 목적지까지 0m 남은 채 대기 중입니다. 배터리는 정상 77%입니다. 리프트는 내려가 쉬고 있습니다. 모터 경고가 3건 있습니다. | 맞음 · 막힘(틀 문장 나감) |

- 메모: R1: 고장·사건 겹쳐 깨짐

### 키오스크 30초 넘게 막힘(토픽 E단계: 경로·위치 모름) (부록 11번)
- 상황: 30초째 정지 / 정지 원인: 앞 장애물 / 앞 0.7m 장애물(키오스크) / 30초 넘게 막힘 / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 30초 전 앞 키오스크 때문에 정지, 아직 안 풀림(30초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a kiosk is 0.7 m ahead. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a kiosk is 0.7 m ahead, with the obstacle not cleared yet. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄고, 장애물은 아직 치워지지 않았습니다. | 맞음 |
| 4B v15b | The robot has stopped for 30 s because a kiosk is 0.7 m ahead. The route is now none and localization is unknown. | 앞 0.7m에 키오스크가 있어 로봇이 30초 동안 멈춰 있습니다. 경로는 이제 없음이고 위치 추정은 모름입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has stopped because a kiosk is 0.7 m ahead, blocked for 30 s, and no waypoints are left. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄고 30초째 막혀 있으며, 남은 경유지는 없습니다.(경로 정보가 없는데 '남은 경유지 없음') | 애매 |

### 위치 추정 잃음(12초 전) → 되찾음(0초 전) (부록 35번)
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 72% / 최종 목적지까지 약 30m, 경유지 1개 중 1개 남음 / 12초 전 위치 추정 잃음 / 0초 전 위치 추정 되찾음

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 30 m to the final goal and 1 of 1 waypoint left. Localization regained 0 s ago. | 로봇이 최종 목적지까지 약 30m, 경유지 1개(1개 중) 남기고 주행 중입니다. 0초 전 위치 추정을 되찾았습니다. | 맞음 |
| 1.7B v15b | The robot is driving with 1 waypoint left and about 30 m to the final goal. The battery is normal at 72%. The localization was lost (STALE_LOCALIZATION_TF) but has since been regained. | 로봇이 경유지 1개, 최종 목적지까지 약 30m 남기고 주행 중입니다. 배터리는 정상 72%입니다. 위치 추정을 잃었다가(STALE_LOCALIZATION_TF) 지금은 되찾았습니다. | 맞음 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is driving with about 30 m left to the final goal and 1 waypoint left. Localization was lost 12 s ago and has been regained. | 로봇이 최종 목적지까지 약 30m, 경유지 1개 남기고 주행 중입니다. 12초 전 위치 추정을 잃었다가 되찾았습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with 1 waypoint left and about 30 m to the final goal. The battery is normal at 72%. The localization was lost (STALE_LOCALIZATION_TF) but has since been regained. | 로봇이 경유지 1개, 최종 목적지까지 약 30m 남기고 주행 중입니다. 배터리는 정상 72%입니다. 위치 추정을 잃었다가(STALE_LOCALIZATION_TF) 지금은 되찾았습니다. | 맞음 |

### 대기 중 충돌 감시 노드 꺼짐(고장) (부록 38번)
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 72% / 최종 목적지까지 약 0m, 경유지 1개 모두 지남 / 도착 뒤 센서 잠듦 / 고장: collision_monitor 노드 꺼짐 / 0초 전 collision_monitor 노드 꺼짐

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle at the final goal. Fault: collision_monitor node down and collision_monitor node went inactive 0 s ago. | 로봇이 최종 목적지에서 대기 중입니다. 고장: collision_monitor 노드 꺼짐, 그리고 0초 전 collision_monitor 노드가 꺼졌습니다.(중복) | 깨짐 |
| 1.7B v15b | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is normal at 72%. The collision_monitor node is inactive. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 배터리는 정상 72%입니다. collision_monitor 노드가 꺼져 있습니다. | 맞음 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is idle with all 1 waypoint passed and about 0 m left to the final goal. The collision_monitor node is down. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. collision_monitor 노드가 꺼졌습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is normal at 72%. The collision_monitor node is inactive. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 배터리는 정상 72%입니다. collision_monitor 노드가 꺼져 있습니다. | 맞음 |

- 메모: R1: 고장과 사건 중복

### 노드 꺼졌다 다시 켜짐 (부록 39번)
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 72% / 최종 목적지까지 약 0m, 경유지 1개 모두 지남 / 도착 뒤 센서 잠듦 / 17초 전 collision_monitor 노드 꺼짐 / 2초 전 collision_monitor 노드 다시 켜짐

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle at the final goal. Collision_monitor node active again 2 s ago. | 로봇이 최종 목적지에서 대기 중입니다. 2초 전 collision_monitor 노드가 다시 켜졌습니다. | 맞음 |
| 1.7B v15b | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is normal at 72%. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 배터리는 정상 72%입니다. | 맞음 |
| 4B v15b | The robot is idle at the final goal with no one nearby. Sensors are asleep after arrival. | 로봇이 주변에 아무도 없이 최종 목적지에서 대기 중입니다. 도착 뒤 센서가 잠들었습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is normal at 72%. The collision_monitor node was inactive 17 s ago and has since become active. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 배터리는 정상 72%입니다. collision_monitor 노드가 17초 전 꺼졌다가 그 뒤 다시 켜졌습니다. | 맞음 |

### 경로 정보 없음(B단계) + 사람 앞 정지 (부록 62번)
- 상황: 정지 / 정지 원인: 앞 장애물 / 앞 0.9m 장애물(사람) / 주변 사람 1명(가장 가까운 0.9m) / 배터리 정상 41% / 경로 없음 / 22초 전 주행 요청 받음 / 22초 전 센서 깨어남 / 19초 전 출발 / 0초 전 앞 사람 때문에 정지, 아직 안 풀림(0초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a person is 0.9 m ahead. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a person is 0.9 m ahead, with 2 waypoints left and about 70 m to the final goal. The battery is normal at 41%. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 경유지 2개와 최종 목적지까지 약 70m가 남았습니다.(경로 정보 없음, 지어냄) 배터리는 정상 41%입니다. | 지어냄 · 막힘(틀 문장 나감) |
| 4B v15b | The robot has stopped because a person is 0.9 m ahead. The route is now none. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. 경로는 이제 없음입니다.(어색) | 애매 |
| 1.7B 세 문장(v18c) | The robot has stopped because a person is 0.9 m ahead, with 2 waypoints left and about 70 m to the final goal. The battery is normal at 41%. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 경유지 2개와 최종 목적지까지 약 70m가 남았습니다.(경로 정보 없음, 지어냄) 배터리는 정상 41%입니다. | 지어냄 · 막힘(틀 문장 나감) |

- 메모: L17·L17c: "2 waypoints, 70 m" 지어냄(막음)

### 키오스크 30초 넘게 막힘, 배터리 모름(D단계) (부록 8번)
- 상황: 30초째 정지 / 정지 원인: 앞 장애물 / 앞 0.7m 장애물(키오스크) / 30초 넘게 막힘 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 20m, 경유지 1개 모두 지남 / 30초 전 앞 키오스크 때문에 정지, 아직 안 풀림(30초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a kiosk is 0.7 m ahead, with about 20 m to the final goal and its only waypoint passed. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 최종 목적지까지 약 20m이고 하나뿐인 경유지는 지났습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a kiosk is 0.7 m ahead, with all 1 waypoint passed and about 20 m to the final goal. The battery is unknown. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 경유지 1개를 모두 지났고 최종 목적지까지 약 20m입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot has stopped because a kiosk is 0.7 m ahead, about 20 m from the final goal. Cause unknown. | 앞 0.7m에 키오스크가 있어 로봇이 최종 목적지에서 약 20m 떨어진 곳에 멈췄습니다. 원인 모름.(원인이 키오스크인데 모른다고 함) | 틀림 · 막힘(틀 문장 나감) |
| 1.7B 세 문장(v18c) | The robot has stopped because a kiosk is 0.7 m ahead, blocked for 30 s, and the battery is unknown. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄고 30초째 막혀 있으며, 배터리는 모름입니다. | 맞음 |

- 메모: L4: 원인(키오스크)이 있는데 "Cause unknown"(검사가 막음)

### 사람 0.6m 앞, 배터리 모름 (부록 52번)
- 상황: 주행 중 / 앞 0.6m 장애물(사람) / 주변 사람 2명(가장 가까운 0.6m) / 배터리 모름 / 최종 목적지까지 약 9m, 경유지 1개 모두 지남 / 23초 전 경유지 1개 중 1번째 지남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with a person 0.6 m ahead and about 9 m to the final goal and its only waypoint passed. | 로봇이 앞 0.6m에 사람을 두고 최종 목적지까지 약 9m 남긴 채 주행 중이며 하나뿐인 경유지는 지났습니다. | 맞음 |
| 1.7B v15b | The robot is driving with 0 people nearby, 2 obstacles ahead, and about 9 m to the final goal. The battery is unknown. | 로봇이 주변 사람 0명, 앞 장애물 2개인 채 최종 목적지까지 약 9m 남기고 주행 중입니다.(실제는 앞 0.6m에 사람, 주변 2명) 배터리는 모름입니다. | 틀림 |
| 4B v15b | The robot is driving with a person 0.6 m ahead and two people nearby, nearest 0.6 m. Battery level is unknown. | 로봇이 앞 0.6m에 사람을 두고 주변에 2명(가장 가까운 0.6m)인 채 주행 중입니다. 배터리 잔량은 모릅니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with 0 people nearby and about 9 m left to the final goal. The battery is unknown. | 로봇이 주변 사람 0명인 채 최종 목적지까지 약 9m 남기고 주행 중입니다.(실제는 앞 0.6m에 사람) 배터리는 모름입니다. | 틀림 |

- 메모: L17·L17c: 사람이 앞에 있는데 "0 people nearby"

### 정지 중(5초째), 23초 전 다른 정지가 풀림 (부록 79번)
- 상황: 5초째 정지 / 정지 원인: 앞 장애물 / 앞 0.9m 장애물(사람) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 23초 전 앞 사람 때문에 정지, 9초 뒤 풀려 재출발 / 5초 전 앞 사람 때문에 정지, 아직 안 풀림(5초째)

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a person is 0.9 m ahead. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a person is 0.9 m ahead, with the battery unknown. The robot is now restarting after 9 s since the obstacle was cleared. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 배터리는 모름입니다. 장애물이 치워진 지 9초가 지나 로봇이 지금 다시 출발하고 있습니다.(실제는 지금 멈춰 있음) | 틀림 |
| 4B v15b | The robot has stopped because a person is 0.9 m ahead. Cause unknown. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. 원인 모름.(원인이 사람인데 모른다고 함) | 틀림 · 막힘(틀 문장 나감) |
| 1.7B 세 문장(v18c) | The robot has stopped because a person is 0.9 m ahead, with the battery unknown. The robot is now restarting after 9 s since the obstacle was cleared. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 배터리는 모름입니다. 장애물이 치워진 지 9초가 지나 로봇이 지금 다시 출발하고 있습니다.(실제는 지금 멈춰 있음) | 틀림 |

- 메모: L17·L17c: 정지 중인데 "now restarting"(나감) / L4: "Cause unknown"(막음)

## 4. 끝난 상태와 파일
- 젯슨: LLM 서버를 PID로 껐다. 시험 프로세스는 없고 VLM은 꺼진 상태다. 운영 파일 지문 60개가 시작 전과 같다(results/v18/j/).
- 노트북·IPC·ACS에는 접속하지 않았다. 노드도 반영하지 않았다.
- 코드(v18/):
  - mk_facts18.py: 사실 글 다시 만들기
  - scen18.py: TUNE18
  - prompts18.py: 세 문장 판
  - bench18.py: 측정
  - ana18.py: 자동 셈·읽을 목록
  - read18_judge.py: 100개 판정
  - tr18.json: 번역 289문장
  - appendix18.py: 부록 만들기
- 판정 기록: v15/review15.json(세 문장 판 평소 표본 35개 추가)
- 원본(git 밖): results/v18/
  - v5cur.jsonl, tune18.jsonl
  - 판별 결과 jsonl, metrics.json, read18.txt

## 5. 남은 판단 (사용자)
- 처음 보는 상황까지 생각하면 4B가 낫다. 하지만 v16에서 젯슨에 VLM과 같이 두기는 어렵다고 나왔다(남은 메모리 0.66GB).
  - 1.7B를 쓴다면 토픽이 빠진 상황(경로·주행 단계 없음)에서 숫자·경로를 지어내려는 경향이 있다(7.2%). 지금은 숫자 검사가 대부분 막는다.
  - 나간 틀린 말은 "0 people nearby", "about to start", "now restarting" 같은 상태 말이었다.
  - 이 경우를 막는 검사 보강(사람 수·출발 예정 말)을 할지 정해야 한다.
- 세 문장 허용은 평소 품질을 떨어뜨려 넣지 않는 쪽을 추천한다.
