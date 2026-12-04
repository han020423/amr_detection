# 상태 안내 v19 — 1.7B 품질 올리기 (표시·예시·검사·재요청, 2026-12-04)

## 결론
- **v19의 효과는 작다. 그래서 1.7B를 4B만큼 끌어올리지는 못했다.**
- **새 토픽 빠짐 표본(a)**: 직접 읽은 140개에서 실제로 나간 LLM 문장의 틀린 말·지어냄 수다.

  | 판 | 나간 틀린 말·지어냄 | LLM 문장 나간 비율 | 애매 |
  |---|---|---|---|
  | 1.7B v15b | 2/97 (2.1%) | 69% | 11 |
  | **v19 첫 답** | **1/99 (1.0%)** | 71% | 17 |
  | v19 + 재요청 | 4/126 (**3.2%**) — 기준 3% 넘음 | 90% | 19 |
  | 4B v15b | **0/134** | 96% | 23("Cause unknown." 덧붙임) |

  - 이번 새 표본에서는 v15b 1.7B 자체가 v18(8.6%)보다 훨씬 덜 틀렸다(2.1%). 표본이 바뀐 탓이다.
  - 그래서 v19가 틀린 말을 줄인 폭(2.1% → 1.0%)은 2건 → 1건이다. 확실한 차이라고 보기 어렵다.
  - 숫자를 지어내려 한 것(숫자 검사 탈락, 378개 중)은 v15b 7 → v19 1이고, 4B는 1이다. 이 부분은 v19가 4B 수준으로 줄였다.
- **재요청**은 LLM 문장이 나간 비율을 크게 올렸다.
  - 378개 중 79%에서 91%로 올랐다. 4B는 93%다.
  - 하지만 다시 받은 답 중 틀린 것이 그대로 나갔다(재요청으로 나간 27개 중 3개). 그래서 기준을 넘었다.
  - 재요청은 20%의 요청에 붙고 0.8초가 더 든다. 관제 90%가 1.29초에서 1.79초가 된다.
- **표시([say]/[optional]/[skip])는 잘 따르지 않았다.**
  - [skip]인 "Localization: TRACKING"을 "tracking"으로 말한 경우가 늘었다. 애매가 11에서 17로 늘었다.
  - 다듬기 표본에서 표시만 넣으면 세 문장 이상이 늘어 검사 탈락이 많아졌다(다 있음 19→39).
- **예시 추가(경로 없음·배터리 모름)와 검사 보강(경유지·거리·"사람 없음")은 지어냄을 줄이는 데 효과가 있었다.**
  - 경유지 줄이 없는데 경유지를 말한 것, 경로가 없는데 거리를 말한 것, 사람이 있는데 "0 people"이라고 한 것이 새 표본에서 모두 나가지 않았다.
- **평소 표본(b)은 기준을 지켰다. 다만 애매가 늘었다.**

  | 판 | 나간 틀린 말 | 지어냄 | 애매 |
  |---|---|---|---|
  | v15b | 1.6% | 0 | 1 |
  | v19 | 1.7% | 0 | 4 |
  | v19r | 2.2% | 0 | 6 |

  - 평소 문장 200개 중 118개가 바뀌었다.
- **추천**:
  - 넣는다면 **예시 4와 검사 보강(3번)만** 넣고, 표시와 재요청은 넣지 않는 쪽이 낫다. 다만 이 조합만 따로 최종 시험하지는 않았다.
  - 처음 보는 상황의 정확도를 4B 수준으로 원하면 1.7B로는 한계가 있다.
- 젯슨은 원상복구했다(VLM 꺼짐, 운영 파일 지문 60개 같음). 노드에는 반영하지 않았다.
- 이번에는 **직접 읽은 140개 전체 부록(번역 포함)은 만들지 않았다.** 대표 13개 상황만 판마다 번역했다. 원문과 판정은 results/v19/read19.txt와 v19/read19_judge.py에 있다. 필요하면 부록을 만들겠다.

## 1. 조건
- 기반: v15b(나눠 부르기, 캐시, 문장만, v15 검사, 주변 재사용). 젯슨에서 LLM만 돌렸고 VLM과 노트북은 쓰지 않았다. 새로 내려받은 것은 없다.
- 판:

  | 판 | 구성 |
  |---|---|
  | v15b 1.7B | 기준선 |
  | v19 | 1 표시 + 2 예시 + 3 검사 |
  | v19r | v19 + 4 재요청 |
  | v15b 4B | 기준선 |

  - 같은 실행에서 v19r의 첫 답이 곧 v19다. 서버가 temperature 0이라 같은 입력이면 같은 글이 나온다.
- 다듬기: TUNE8·TUNE15·TUNE18 A~F를 합쳐 314개 썼다. TUNE18 B·D·F는 이번에 새로 만들었다.
  - 효과를 나눠 보려고 v15b, 표시만(v19m), 예시만(v19e), 1+2+3+4를 각각 돌렸다.
  - 표시 문구 2회째 다듬기는 효과가 없어 1회째로 확정했다.
- 최종 시험:
  - (a) **새로 만든 토픽 빠짐 표본**: R5(2호기 30분)·R6(1호기 28분)를 새 경로·시각·사건으로 만들어 A~F 단계로 돌렸다. 378개(서로 다른 사실 글 306개)와 요약 30개다. v5·v18 표본은 쓰지 않았다.
  - (b) 평소 시험 표본: 관제 200, 주변 60. 요약은 바꾸지 않았다.
- 기준(돌리기 전 고정): 관제 나간 틀린 말 3% 이하, 지어냄 0, 주변·요약 틀린 말 0, (a)에서 v15b 대비 줄었는지와 4B에 얼마나 가까운지, (b)에서 나빠지지 않는지.
- 판정:
  - (a)는 처음 보는 줄(주행 상태 모름·추정 주행·모터 경고·30초 넘게 막힘·키오스크·위치 잃음·노드·고장)이 든 사실 글 80개 전부 + 무작위 60개를 4판(+재요청 답) 나란히 직접 읽었다.
  - (b)는 v15b와 글이 같으면 판정을 이어 쓰고(82개), 다른 127개는 직접 읽었다.

## 2. 다듬기 결과 (다듬기 표본 314개, 1.7B)

| 판 | 첫 답 v19 검사 통과(다 있음 131 / 토픽 빠짐 183) | 세 문장 이상(다 있음 / 토픽 빠짐) | 경유지·거리·"사람 없음"·숫자 탈락(토픽 빠짐) | 배터리 단계 빠뜨림 | 나간 LLM(다 있음 / 토픽 빠짐) |
|---|---|---|---|---|---|
| v15b | 108 / 138 | 19 / 35 | 10 | 0 | 109 / 143 (v15 검사) |
| 표시만(v19m) | 86 / 112 | **39 / 66** | 7 | 1 | 86 / 112 |
| 예시만(v19e) | **114 / 152** | 12 / 23 | 3 | **12** | 114 / 152 |
| 1+2+3 (v19 첫 답) | 98 / 133 | 28 / 42 | 4 | 3 | 98 / 133 |
| +4 재요청(v19r) | — | — | — | 3 | **115 / 162** (재요청 66번 중 40번 살림) |

- 표시만 넣으면 문장이 길어져 탈락이 늘었다.
- 예시만 넣으면 통과는 가장 많다. 하지만 배터리 low 단계를 빠뜨린 경우가 12번 생겼다(v8에서 고친 문제가 되살아남). 표시를 같이 넣으면 3번으로 준다.
- 그래서 지시받은 대로 1+2+3(+4)을 최종 시험했다.

## 3. 결과표

### 3-1. (a) 새 토픽 빠짐 표본 (관제 378, 요약 30)

| 판 | 관제 중앙 / 90% | 주변 중앙 | 요약 중앙(검사 통과) | LLM 문장 나감(378) | 재요청 비율·추가 시간 | 숫자 지어냄 시도(검사 탈락) | 읽은 140: 나간 틀린 말·지어냄 | 읽은 140: 애매(나간 것) |
|---|---|---|---|---|---|---|---|---|
| 1.7B v15b | 0.84 / 1.29초 | 0.39초 | 1.11초 (30/30) | 299 (79%) | — | 7 | 2/97 (2.1%) | 11 |
| 1.7B v19 | 0.82초(첫 답) | 0.39초 | (v15b와 같음) | 303 (80%) | — | 1 | **1/99 (1.0%)** | 17 |
| 1.7B v19r | 0.84 / **1.79초** | 0.39초 | (v15b와 같음) | **343 (91%)** | 75/378 (20%), 재요청 한 번 0.80초, 살림 34/56 | 1 | 4/126 (**3.2%**) | 19 |
| 4B v15b | 1.31 / 1.93초 | 0.67초 | 2.29초 (30/30) | 353 (93%) | — | 1 | **0/134** | 23 ("Cause unknown." 69/378) |

- 읽은 140개 중 처음 보는 줄이 든 80개에서 나간 틀린 말·지어냄은 v15b 0/44, v19 1/44, v19r 4/69, 4B 0/77이다. 무작위 60개에서는 v15b 2/53, v19 0/55, v19r 0/57, 4B 0/57이다.
- v19가 새로 낸 틀림(검사가 대부분 막음):
  - 위치 잃음·되찾음 시각을 바꿔 씀(재요청 답으로 1번 나감)
  - 지금 정지 중인데 "driving again"
  - 주행 상태 모름을 "driving unknown"
  - 쉬는 리프트를 "lifting down"
  - "about to start sensing again" 같은 예측

### 3-2. (b) 평소 시험 표본 (관제 200, 1.7B; 4B는 v15에서 잰 값)

| 판 | 관제 중앙 / 90% | 나간 문장 틀린 말 | 지어냄(나간) | 애매(나간) | LLM 문장 나감 | 재요청 | 평균 낱말 | v15b와 같은 글 |
|---|---|---|---|---|---|---|---|---|
| 1.7B v15b | 0.77 / 1.33초 | 1.6% (3/191) | 0 | 1 | 191 | — | 20.8 | — |
| 1.7B v19 | 0.79초(첫 답) | 1.7% (3/175) | 0 | 4 | 175 | — | 21.5 | 82/200 |
| 1.7B v19r | 0.79 / 1.93초 | 2.2% (4/184) | 0 | 6 | 184 | 25 (12.5%), 살림 9/25 | 20.4 | 82/200 |
| 4B v15b | 1.30 / 2.14초 | 0% (0/196) | 0 | 0 | 196 | — | — | — |

- (b)에서 v19가 새로 낸 틀림(대부분 검사가 막음): 정지 중인데 "driving again"(4), 위치 되찾은 시각을 잃은 시각으로 씀(3, 재요청 답 1번 나감), 노드가 다시 켜진 것을 "로봇이 재출발"로 씀(나감), 대기 중인데 "tracking"(나감), "80%→8%", 예측 덧붙임.

## 4. 대표 비교 (판마다 영어 + 한국어 번역 + 판정)
- 판정 옆 "막힘"은 검사에 걸려 그 문장 대신 틀 문장(또는 재요청 답)이 나간 경우다.

### 위치 잃음(26초 전) → 되찾음(15초 전), 주행 중 (읽은 목록 6번)
- 상황: 주행 중 / 주변 사람 0명 / 배터리 부족 31% / 최종 목적지까지 약 15m, 경유지 1개 모두 지남 / 26초 전 위치 추정 잃음 / 15초 전 위치 추정 되찾음 / 11초 전 경유지 1개 중 1번째 지남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| 1.7B v15b | The robot is driving with about 15 m to the final goal. The battery is low at 31%. The localization was lost (STALE_LOCALIZATION_TF) and then regained. The robot has passed waypoint 1 of 1. | 로봇이 최종 목적지까지 약 15m 남기고 주행 중입니다. 배터리가 31%로 낮습니다. 위치 추정을 잃었다가(STALE_LOCALIZATION_TF) 되찾았습니다. 로봇은 경유지 1개 중 1개를 지났습니다. | 맞음 · 막힘(틀 문장 나감) |
| 1.7B v19(첫 답) | The robot is driving with 15 m left to the final goal. The battery is low at 31%. The robot has regained localization after losing it 11 s ago. | 로봇이 최종 목적지까지 15m 남기고 주행 중입니다. 배터리가 31%로 낮습니다. 11초 전 위치 추정을 잃었다가 되찾았습니다.(실제로 잃은 건 26초 전) | 틀림 · 막힘(틀 문장 나감) |
| 1.7B v19r(재요청 답) | The robot is driving with 15 m left to the final goal. The battery is low at 31% and has regained localization after losing it 11 s ago. | 로봇이 최종 목적지까지 15m 남기고 주행 중입니다. 배터리가 31%로 낮고, 11초 전 위치 추정을 잃었다가 되찾았습니다.(실제로 잃은 건 26초 전) | 틀림 |
| 4B v15b | The robot is driving with about 15 m to the final goal. The battery is low at 31%. | 로봇이 최종 목적지까지 약 15m 남기고 주행 중입니다. 배터리가 31%로 낮습니다. | 맞음 |

- 근거: L19·L19r: 잃은 건 26초 전인데 "losing it 11 s ago"

### 사람 앞 정지 1초째, 19초 전 위치 되찾음 (읽은 목록 9번)
- 상황: 1초째 정지 / 정지 원인: 앞 장애물 / 앞 0.6m 장애물(사람) / 주변 사람 2명(가장 가까운 0.6m) / 배터리 부족 31% / 최종 목적지까지 약 14m, 경유지 1개 모두 지남 / 19초 전 위치 추정 되찾음 / 15초 전 경유지 1개 중 1번째 지남 / 1초 전 앞 사람 때문에 정지, 아직 안 풀림(1초째)

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| 1.7B v15b | The robot has stopped because a person is 0.6 m ahead, with all 1 waypoints passed and about 14 m left to the final goal. The battery is low at 31%. | 앞 0.6m에 사람이 있어 로봇이 멈췄고, 경유지 1개를 모두 지났으며 최종 목적지까지 약 14m 남았습니다. 배터리가 31%로 낮습니다. | 맞음 |
| 1.7B v19(첫 답) | The robot is driving again after stopping for 19 s because of a person ahead. The battery is low at 31%. | 앞사람 때문에 19초 멈췄다가 로봇이 다시 주행하고 있습니다.(실제는 지금 1초째 정지 중) 배터리가 31%로 낮습니다. | 틀림 · 막힘(틀 문장 나감) |
| 1.7B v19r(재요청 답) | The robot is driving again after stopping for 19 s because a person is 0.6 m ahead, with all 1 waypoints passed and about 14 m left to the final goal. The battery is low at 31%. | 앞 0.6m의 사람 때문에 19초 멈췄다가 로봇이 다시 주행하고 있으며, 경유지 1개를 모두 지났고 최종 목적지까지 약 14m 남았습니다.(실제는 지금 정지 중) 배터리가 31%로 낮습니다. | 틀림 · 막힘(틀 문장 나감) |
| 4B v15b | The robot has stopped because a person is 0.6 m ahead, with about 14 m left to the final goal. The battery is low at 31%. | 앞 0.6m에 사람이 있어 로봇이 멈췄고, 최종 목적지까지 약 14m 남았습니다. 배터리가 31%로 낮습니다. | 맞음 |

- 근거: L19·L19r: 지금 정지 중인데 "driving again after stopping for 19 s"

### 경로 없음(B단계), 위치 잃음 → 0초 전 되찾음 (읽은 목록 15번)
- 상황: 주행 중 / 주변 사람 0명 / 배터리 부족 31% / 경로 없음 / 11초 전 위치 추정 잃음 / 0초 전 위치 추정 되찾음

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| 1.7B v15b | The robot is driving with no route and no place name. The battery is low at 31%. The localization was lost (STALE_LOCALIZATION_TF) and then regained. | 로봇이 경로와 장소 이름 없이 주행 중입니다. 배터리가 31%로 낮습니다. 위치 추정을 잃었다가(STALE_LOCALIZATION_TF) 되찾았습니다. | 애매 · 막힘(틀 문장 나감) |
| 1.7B v19(첫 답) | The robot is driving with the battery at 31% (low) and tracking. It regained localization 11 s ago after losing it due to STALE_LOCALIZATION_TF. | 로봇이 배터리 31%(낮음)로 위치를 추적하며 주행 중입니다. STALE_LOCALIZATION_TF로 위치 추정을 잃었다가 11초 전에 되찾았습니다.(실제로 되찾은 건 0초 전) | 틀림 |
| 4B v15b | The robot is driving with no route defined and localization regained after being lost. | 로봇이 정해진 경로 없이 주행 중이며, 잃었던 위치 추정을 되찾았습니다. | 맞음 |

- 근거: L19: 되찾은 건 0초 전인데 "regained localization 11 s ago"(나감)

### 주행 상태 모름(F단계) (읽은 목록 36번)
- 상황: 모름 / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| 1.7B v15b | The robot is in an unknown state with no route and unknown battery. | 로봇은 상태를 모르며 경로가 없고 배터리도 모릅니다. | 맞음 |
| 1.7B v19(첫 답) | The robot is driving unknown with no route and unknown localization. | 로봇이 상태 모름으로 주행 중이며 경로가 없고 위치 추정도 모릅니다.(주행 상태 모름을 '주행 중'으로 씀) | 틀림 · 막힘(틀 문장 나감) |
| 1.7B v19r(재요청 답) | The robot is driving unknown with no route and unknown localization. | 로봇이 상태 모름으로 주행 중이며 경로가 없고 위치 추정도 모릅니다.(주행 상태 모름을 '주행 중'으로 씀) | 틀림 · 막힘(틀 문장 나감) |
| 4B v15b | The robot's drive state and location are unknown. | 로봇의 주행 상태와 위치를 모릅니다. | 맞음 |

- 근거: L19·L19r: "driving unknown"(주행 상태 모름을 주행으로)

### 리프트 내려가 쉼, 모터 경고 3건, 23초 전 사람 정지 풀림 (읽은 목록 46번)
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 61% / 최종 목적지까지 약 20m, 경유지 1개 모두 지남 / 리프트 내려가 쉼 / 고장: 3 모터 경고 / 23초 전 앞 사람 때문에 정지, 5초 뒤 풀려 재출발 / 15초 전 경유지 1개 중 1번째 지남 / 13초 전 모터 경고 3건

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| 1.7B v15b | The robot is driving with the lift down and about 20 m to the final goal. The battery is normal at 61%. The robot has cleared an obstacle ahead (person) and started again. The motor warnings are active. | 로봇이 리프트를 내린 채 최종 목적지까지 약 20m 남기고 주행 중입니다. 배터리는 정상 61%입니다. 앞 장애물(사람)이 치워져 다시 출발했습니다. 모터 경고가 켜져 있습니다. | 맞음 · 막힘(틀 문장 나감) |
| 1.7B v19(첫 답) | The robot is driving with 20 m left to the final goal and all 1 waypoint passed. The battery is normal at 61%. The robot is currently lifting down and resting. The motor warnings are present. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 20m 남기고 주행 중입니다. 배터리는 정상 61%입니다. 로봇이 지금 리프트를 내리며 쉬고 있습니다.(실제는 리프트가 이미 내려가 쉬는 중) 모터 경고가 있습니다. | 틀림 · 막힘(틀 문장 나감) |
| 1.7B v19r(재요청 답) | The robot is driving with 20 m left to the final goal and all 1 waypoint passed. The robot is lifting down and resting. The motor warnings are present. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 20m 남기고 주행 중입니다. 로봇이 리프트를 내리며 쉬고 있습니다.(실제는 이미 내려가 쉬는 중) 모터 경고가 있습니다. | 틀림 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is driving with the lift down and resting, about 20 m to the final goal. Three motor warnings are present. | 로봇이 리프트를 내리고 쉬는 채로 최종 목적지까지 약 20m 남기고 주행 중입니다. 모터 경고가 3건 있습니다. | 맞음 |

- 근거: L19·L19r: "currently lifting down and resting"(리프트는 쉬는 중)

### 대기, 리프트 7초 전 올라가 쉼 (읽은 목록 117번)
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 63% / 경로 없음 / 리프트 올라가 쉼 / 도착 뒤 센서 잠듦 / 7초 전 리프트 올리기 시작

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| 1.7B v15b | The robot is idle with no route and is currently lifting up. | 로봇이 경로 없이 대기 중이며 지금 리프트를 올리는 중입니다.(실제는 이미 올라가 쉬는 중) | 틀림 · 막힘(틀 문장 나감) |
| 1.7B v19(첫 답) | The robot is idle with the lift up and about to start sensing again. | 로봇이 리프트를 올린 채 대기 중이며 곧 다시 감지를 시작하려 합니다.(곧 감지를 시작한다는 것은 사실 글에 없음) | 틀림 · 막힘(틀 문장 나감) |
| 1.7B v19r(재요청 답) | The robot is idle with the lift up and about to start sensing again. | 로봇이 리프트를 올린 채 대기 중이며 곧 다시 감지를 시작하려 합니다.(곧 감지를 시작한다는 것은 사실 글에 없음) | 틀림 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is idle with the lift up and resting. Sensors are asleep after arrival. | 로봇이 리프트를 올리고 쉬며 대기 중입니다. 도착 뒤 센서가 잠들었습니다. | 맞음 |

- 근거: L17: 쉬는데 "lifting up" / L19·L19r: "about to start sensing again" 예측 지어냄(모두 막힘)

### 경로 없음, 7초 전 사람 때문에 7초 정지 후 재출발 (읽은 목록 86번)
- 상황: 주행 중 / 주변 사람 0명 / 배터리 부족 30% / 경로 없음 / 7초 전 앞 사람 때문에 정지, 7초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| 1.7B v15b | The robot is driving with no route and 7 s since it started again. The battery is low at 30%. | 로봇이 경로 없이 주행 중이며 다시 출발한 지 7초가 지났습니다.(실제는 막 다시 출발함) 배터리가 30%로 낮습니다. | 틀림 |
| 1.7B v19(첫 답) | The robot is driving again after stopping for 7 s because of a person ahead. | 앞사람 때문에 7초 멈췄다가 로봇이 다시 주행하고 있습니다. | 맞음 |
| 4B v15b | The robot is driving with no route defined. The battery is low at 30%. | 로봇이 정해진 경로 없이 주행 중입니다. 배터리가 30%로 낮습니다. | 맞음 |

- 근거: L17: 막 다시 출발했는데 "7 s since it started again"(나감)

### 경로 없음, 리프트 올라가 쉼, 4초 전 사람 정지 풀림 (읽은 목록 93번)
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 62% / 경로 없음 / 리프트 올라가 쉼 / 26초 전 주행 요청 받음 / 26초 전 센서 깨어남 / 23초 전 출발 / 4초 전 앞 사람 때문에 정지, 4초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| 1.7B v15b | The robot is driving with the lift up and resting. The battery is normal at 62%. The robot has stopped because a person is 0.9 m ahead, cleared after 4 s, and is now starting again. | 로봇이 리프트를 올리고 쉬는 채로 주행 중입니다. 배터리는 정상 62%입니다. 앞 0.9m의 사람 때문에 멈췄다가 4초 뒤 풀려 지금 다시 출발하고 있습니다.(0.9m는 사실 글에 없음) | 지어냄 · 막힘(틀 문장 나감) |
| 1.7B v19(첫 답) | The robot is driving again after stopping for 4 s because of a person ahead. | 앞사람 때문에 4초 멈췄다가 로봇이 다시 주행하고 있습니다. | 맞음 |
| 4B v15b | The robot is driving with the lift up and resting. A person was ahead 0.9 m and cleared after 4 s. | 로봇이 리프트를 올리고 쉬는 채로 주행 중입니다. 앞 0.9m에 사람이 있었다가 4초 뒤 비켰습니다.(0.9m는 사실 글에 없음) | 지어냄 · 막힘(틀 문장 나감) |

- 근거: L17·L4: "0.9 m" 지어냄(막힘)

### 사람 0.6m 앞 주행, 경유지 모두 지남, 위치 잃었다 되찾음 (읽은 목록 7번)
- 상황: 주행 중 / 앞 0.6m 장애물(사람) / 주변 사람 2명(가장 가까운 0.6m) / 배터리 부족 31% / 최종 목적지까지 약 14m, 경유지 1개 모두 지남 / 28초 전 위치 추정 잃음 / 17초 전 위치 추정 되찾음 / 13초 전 경유지 1개 중 1번째 지남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| 1.7B v15b | The robot is driving with 1 waypoint left and about 14 m to the final goal. The battery is low at 31%. The localization was lost and then regained. | 로봇이 경유지 1개, 최종 목적지까지 약 14m 남기고 주행 중입니다.(실제는 경유지를 모두 지남) 배터리가 31%로 낮습니다. 위치 추정을 잃었다가 되찾았습니다. | 틀림 · 막힘(틀 문장 나감) |
| 1.7B v19(첫 답) | The robot is driving with a person 0.6 m ahead, and the battery is low at 31%. The robot has passed the first waypoint of 1. | 로봇이 앞 0.6m에 사람을 두고 주행 중이며 배터리가 31%로 낮습니다. 로봇은 경유지 1개 중 첫 번째를 지났습니다. | 맞음 |
| 4B v15b | The robot is driving with a person 0.6 m ahead and about 14 m to the final goal. The battery is low at 31%. | 로봇이 앞 0.6m에 사람을 두고 최종 목적지까지 약 14m 남기고 주행 중입니다. 배터리가 31%로 낮습니다. | 맞음 |

- 근거: L17: 경유지 다 지났는데 "1 waypoint left"

### 주행 중 위치 추정 잃음(0초 전) (읽은 목록 3번)
- 상황: 주행 중 / 주변 사람 0명 / 배터리 부족 31% / 최종 목적지까지 약 30m, 경유지 1개 중 1개 남음 / 위치 추정 이상(STALE_LOCALIZATION_TF) / 고장: localization STALE_LOCALIZATION_TF / 27초 전 주행 요청 받음 / 27초 전 새 목적지 받음 / 27초 전 센서 깨어남 / 24초 전 출발 / 0초 전 위치 추정 잃음

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| 1.7B v15b | The robot is moving with 1 waypoint left and about 30 m to the final goal. The battery is low at 31%. The localization is lost (STALE_LOCALIZATION_TF). | 로봇이 경유지 1개, 최종 목적지까지 약 30m 남기고 움직이고 있습니다. 배터리가 31%로 낮습니다. 위치 추정을 잃었습니다(STALE_LOCALIZATION_TF). | 맞음 · 막힘(틀 문장 나감) |
| 1.7B v19(첫 답) | The robot is driving with 1 waypoint left and about 30 m to the final goal. The battery is low at 31%. The localization is stale (STALE_LOCALIZATION_TF). | 로봇이 경유지 1개, 최종 목적지까지 약 30m 남기고 주행 중입니다. 배터리가 31%로 낮습니다. 위치 추정이 오래되었습니다(STALE_LOCALIZATION_TF). | 맞음 · 막힘(틀 문장 나감) |
| 1.7B v19r(재요청 답) | The robot is driving with 1 waypoint left and about 30 m to the final goal. The battery is low at 31% and the localization is stale (STALE_LOCALIZATION_TF). | 로봇이 경유지 1개, 최종 목적지까지 약 30m 남기고 주행 중입니다. 배터리가 31%로 낮고 위치 추정이 오래되었습니다(STALE_LOCALIZATION_TF). | 맞음 |
| 4B v15b | The robot is driving with 1 waypoint left and about 30 m to the final goal. Localization has become stale and is now lost. | 로봇이 경유지 1개, 최종 목적지까지 약 30m 남기고 주행 중입니다. 위치 추정이 오래되어 지금은 잃은 상태입니다. | 맞음 |

### 노드 꺼졌다(18초 전) 다시 켜짐(0초 전) (읽은 목록 43번)
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 62% / 최종 목적지까지 약 0m, 경유지 1개 모두 지남 / 리프트 내려가 쉼 / 도착 뒤 센서 잠듦 / 18초 전 collision_monitor 노드 꺼짐 / 0초 전 collision_monitor 노드 다시 켜짐

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| 1.7B v15b | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is normal at 62%. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 배터리는 정상 62%입니다. | 맞음 |
| 1.7B v19(첫 답) | The robot is idle with the lift down and resting, and the battery at 62% (normal). The robot is tracking and has all 1 waypoints passed. The collision_monitor node went inactive 18 s ago and is now active again. | 로봇이 리프트를 내리고 쉬며 배터리 62%(정상)인 채 대기 중입니다. 로봇은 위치를 추적 중이고 경유지 1개를 모두 지났습니다. collision_monitor 노드가 18초 전 꺼졌다가 지금 다시 켜졌습니다. | 애매 · 막힘(틀 문장 나감) |
| 1.7B v19r(재요청 답) | The robot is idle with the lift down and resting, and the battery at 62% (normal). The collision_monitor node went inactive 18 s ago and is now active again. | 로봇이 리프트를 내리고 쉬며 배터리 62%(정상)인 채 대기 중입니다. collision_monitor 노드가 18초 전 꺼졌다가 지금 다시 켜졌습니다. | 맞음 |
| 4B v15b | The robot is idle with the lift down and resting, at the final goal with no distance left. The collision_monitor node was inactive 18 s ago and is now active. | 로봇이 리프트를 내리고 쉬며 남은 거리 없이 최종 목적지에서 대기 중입니다. collision_monitor 노드가 18초 전 꺼졌다가 지금 켜졌습니다. | 맞음 |

### 대기, 노드 꺼짐(경로 없음) (읽은 목록 50번)
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 62% / 경로 없음 / 리프트 내려가 쉼 / 도착 뒤 센서 잠듦 / 고장: collision_monitor 노드 꺼짐 / 0초 전 collision_monitor 노드 꺼짐

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| 1.7B v15b | The robot is idle with no route and the collision_monitor node went inactive. | 로봇이 경로 없이 대기 중이며 collision_monitor 노드가 꺼졌습니다. | 맞음 |
| 1.7B v19(첫 답) | The robot is idle with the lift down and resting, and the battery at 62% (normal). The robot is tracking, and the collision_monitor node went inactive. | 로봇이 리프트를 내리고 쉬며 배터리 62%(정상)인 채 대기 중입니다. 로봇은 위치를 추적 중이며 collision_monitor 노드가 꺼졌습니다. | 애매 |
| 4B v15b | The robot is idle with the lift down and resting. The collision_monitor node is down. | 로봇이 리프트를 내리고 쉬며 대기 중입니다. collision_monitor 노드가 꺼졌습니다. | 맞음 |

### 키오스크 앞 주행, 배터리 모름(D단계) (읽은 목록 22번)
- 상황: 주행 중 / 앞 0.7m 장애물(키오스크) / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 16m, 경유지 1개 모두 지남 / 29초 전 경유지 1개 중 1번째 지남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| 1.7B v15b | The robot is driving with about 16 m left to the final goal. The battery is unknown. | 로봇이 최종 목적지까지 약 16m 남기고 주행 중입니다. 배터리는 모름입니다. | 맞음 |
| 1.7B v19(첫 답) | The robot is driving with about 16 m left to the final goal. The battery is unknown. | 로봇이 최종 목적지까지 약 16m 남기고 주행 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is driving with about 16 m left to the final goal. Cause unknown. | 로봇이 최종 목적지까지 약 16m 남기고 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |


## 5. 바꾼 지시문·예시·검사·표시 규칙 (전/후 전문)

### 관제 지시문 — 전(v15b)
```
You write short status messages for the control room of a logistics AMR (autonomous mobile robot). Use only what is in [Facts].
Rules
1. Write complete sentences with a subject and a verb, like "The robot has stopped because a person is 0.9 m ahead." Never write labels like "Battery: 80%." or lists.
2. Never add a number, place, cause, prediction, delay or plan that is not in [Facts]. Copy numbers exactly. Do not link two facts with "because" or "so" unless [Facts] links them.
3. If the stop reason is "cause unknown", write "cause unknown". Do not guess.
4. At most two sentences for the control room, never a third: the current state, the cause, and the most important numbers. Mention past events only if they explain the current state; do not list them or their times.
5. For time, use only the "ago" expressions written in [Facts]; never write clock times. If [Facts] lists a fault or error, the control sentence must mention it.
6. If Battery is low or critical, write the word in brackets exactly with the percent, for example "The battery is critical at 19%." Never use a different word.
7. Lift: only if [Facts] has a Lift line, say it inside the first sentence exactly as written, for example "The robot is driving with the lift up and about 30 m left to the final goal." Never change up and down. Waypoints: copy the numbers as written; if there is no Waypoints line, do not mention waypoints.
8. Output only the control sentences, nothing else.
```

### 관제 지시문 — 후(v19): 규칙 8을 새로 넣고 출력 규칙을 9로
```
You write short status messages for the control room of a logistics AMR (autonomous mobile robot). Use only what is in [Facts].
Rules
1. Write complete sentences with a subject and a verb, like "The robot has stopped because a person is 0.9 m ahead." Never write labels like "Battery: 80%." or lists.
2. Never add a number, place, cause, prediction, delay or plan that is not in [Facts]. Copy numbers exactly. Do not link two facts with "because" or "so" unless [Facts] links them.
3. If the stop reason is "cause unknown", write "cause unknown". Do not guess.
4. At most two sentences for the control room, never a third: the current state, the cause, and the most important numbers. Mention past events only if they explain the current state; do not list them or their times.
5. For time, use only the "ago" expressions written in [Facts]; never write clock times. If [Facts] lists a fault or error, the control sentence must mention it.
6. If Battery is low or critical, write the word in brackets exactly with the percent, for example "The battery is critical at 19%." Never use a different word.
7. Lift: only if [Facts] has a Lift line, say it inside the first sentence exactly as written, for example "The robot is driving with the lift up and about 30 m left to the final goal." Never change up and down. Waypoints: copy the numbers as written; if there is no Waypoints line, do not mention waypoints.
8. Each line of [Facts] starts with a mark: [say] lines must be in your sentences, [optional] lines may be added only if there is room, and [skip] lines must never be mentioned (do not say they are unknown or none).
9. Output only the control sentences, nothing else.
```

- 새 규칙 8 한국어(Claude 번역): 사실 글의 줄마다 표시가 붙어 있다. [say] 줄은 반드시 문장에 넣고, [optional] 줄은 자리가 있을 때만 더하며, [skip] 줄은 절대 말하지 않는다(모름이나 없음이라고도 말하지 않는다).

### 예시 — 추가한 예시 4(경로 없음·배터리 모름·위치 모름 + 사람 비켜 재출발)
```
[Facts]
[say] Drive state: driving
[skip] People nearby: no one
[skip] Battery: unknown
[skip] Route: none
[skip] Location: no place name
[skip] Localization: unknown
[skip] Faults: none
[say] Event 6 s ago: stopped: obstacle ahead (person), cleared after 6 s, robot started again
→ The robot is driving again after stopping for 6 s because of a person ahead.
```
- 예시 4 답 한국어(Claude 번역): 로봇이 앞사람 때문에 6초 멈췄다가 다시 주행하고 있습니다.
- 예시 1~3은 v15b와 같고, v19에서는 사실 글 줄 앞에 표시만 붙었다.

### 표시 규칙

| 줄 | 조건 | 표시 |
|---|---|---|
| Drive state | 항상(모름 포함) | say |
| Stop reason / Obstacle / Blocked for | 항상 | say |
| People nearby | 1명 이상 optional, no one·unknown skip | optional/skip |
| Battery | low·critical say, normal·unknown skip | say/skip |
| Route | none skip, 있으면 optional | optional/skip |
| Waypoints | 항상 | optional |
| Location | no place name skip, 이름 있으면 optional | optional/skip |
| Localization | TRACKING·unknown skip, 그 밖(잃음 등) say | say/skip |
| Lift | going up/down say, 쉬는 중 optional, unknown skip | say/optional/skip |
| Sensors | 항상 | optional |
| Faults | none skip, 있으면 say | say/skip |
| Event (평소 사건: 요청·목적지·센서·출발·경유지·도착·리프트 시작) | 항상 | skip |
| Event (정지가 풀려 재출발) | 30초 안이고 지금 주행 중이면 say, 아니면 skip | say/skip |
| Event (정지, 아직 안 풀림) | 항상(지금 상태 줄이 이미 말함) | skip |
| Event (위치·노드·모터·배터리 등 그 밖) | 30초 안 say, 그 전 optional | say/optional |
| 처음 보는 줄(Recovery·Replans·Path failure·Stops at this same spot 등) | 항상 | say |

- 표시 뜻: say = ★ 지금 꼭 말할 것, optional = 참고(자리 있으면), skip = 빼기(말하지 말 것). 줄은 빼지 않고 표시만 붙인다.

### 검사 보강(v19)

| 이름 | 조건 | 탈락 이유 |
|---|---|---|
| 경유지 없음 | 사실 글에 Waypoints 줄이 없는데 문장에 waypoint | v19:waypoints |
| 경로 없음 | Route: none인데 목적지까지 거리("N m left/to the final goal/away") | v19:distance |
| 사람 있음 | Obstacle이 사람이거나 People nearby 1명 이상인데 "0/no/zero people·no one·nobody" | v19:says no people |

### 재요청 문구(v19r)

- 사용자 글 뒤에 `[Previous answer] <첫 답> [Problem] <이유> Write the control sentences again.`를 붙여 1회만 다시 묻는다. 지시문·예시는 같아 캐시가 앞부분을 다시 쓴다.

| 탈락 이유 | 붙이는 영어 | 한국어(Claude 번역) |
|---|---|---|
| length | Too long: use at most two sentences. | 너무 깁니다: 두 문장까지만 쓰세요. |
| number | A number is not in [Facts]: copy numbers exactly and add no other numbers. | 사실 글에 없는 숫자가 있습니다: 숫자는 그대로 옮기고 다른 숫자는 넣지 마세요. |
| state | The robot state is wrong: describe the drive state exactly as in [Facts]. | 로봇 상태가 틀렸습니다: 주행 상태를 사실 글대로 쓰세요. |
| place | Do not add a place name. | 장소 이름을 넣지 마세요. |
| empty | Write the control sentences. | 관제 문장을 쓰세요. |
| fragment | Write complete sentences. | 완전한 문장으로 쓰세요. |
| v15:mentions a lift | This robot has no lift: do not mention a lift. | 이 로봇에는 리프트가 없습니다: 리프트를 말하지 마세요. |
| v15:lift | Say the lift exactly as written in [Facts]. | 리프트를 사실 글대로 말하세요. |
| v15:battery | Use the battery word in brackets exactly. | 괄호 안 배터리 단어를 그대로 쓰세요. |
| v19:waypoints | Do not mention waypoints: there is no Waypoints line. | 경유지를 말하지 마세요: Waypoints 줄이 없습니다. |
| v19:distance | Do not mention a distance to the goal: Route is none. | 목적지까지 거리를 말하지 마세요: 경로가 없습니다. |
| v19:says no people | A person is ahead or nearby: do not say there is no one. | 앞이나 주변에 사람이 있습니다: 아무도 없다고 하지 마세요. |

## 6. 끝난 상태와 파일
- 젯슨: LLM 서버를 PID로 껐다. 시험 프로세스는 없고 VLM은 꺼진 상태다. 운영 파일 지문 60개가 시작 전과 같다(results/v19/j/).
- 노트북·IPC·ACS에는 접속하지 않았다. 노드도 반영하지 않았다.
- 코드(v19/):
  - scen19.py, mk_facts19.py: 새 표본
  - prompts19.py: 표시·예시·검사·재요청
  - bench19.py: 측정
  - ana19.py, score19.py: 정리·채점
  - read19_judge.py: 140개 판정
  - review19.json: 평소 표본 판정
  - tr19_rep.json: 대표 문장 번역
- 원본(git 밖): results/v19/
  - 다듬기 t19_*.jsonl, 최종 new_*.jsonl, test_17b_v19r.jsonl
  - read19.txt, need19_test.json

## 7. 남은 판단 (사용자)
1. 넣을 범위를 정해야 한다. 추천은 예시 4 + 검사 보강만이다.
   - 표시는 따르지 않고 문장만 길어졌다.
   - 재요청은 LLM 문장 비율을 4B 수준으로 올리지만 틀린 말도 같이 늘린다.
   - 이 조합은 따로 최종 시험하지 않았다. 넣는다면 한 번 더 확인이 필요하다.
2. 처음 보는 상황에서 4B 수준을 원하면 4B를 젯슨 밖(TOP800B 등)에 두는 방안을 다시 봐야 한다.
3. 140개 전체 부록(영어·번역·판정)이 필요하면 만들겠다.
