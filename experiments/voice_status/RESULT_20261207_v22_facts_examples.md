# 상태 안내 v22 — 사실 글 문장형(④)·예시 골라 넣기(①)·생각하고 쓰기(②) (1.7B DSE+C, 2026-12-07)

## 결론
- **네 판 모두 정확성 기준을 지켰다.**
  - 나간 관제 틀린 말은 1.0~2.1%였다(기준 3% 이하).
  - 나간 문장 중 지어낸 말은 0이다.
  - 주변 안내와 요약에서 나간 틀린 말도 0이다.
- **④ 사실 글 문장형(판 A)은 예전 틀림을 모두 없앴다. 대신 새 틀림 한 가지를 만들었다.**
  - 없어진 것은 다음과 같다(기준 → A).
    - 꼬리표 말투("type person (YOLO)", "motor warnings 1"): 37 → 0
    - 배터리가 있는데 "unknown": 2 → 0
    - 리프트 상태 틀림: 10 → 0
    - 위치 잃음·되찾음 시각 섞기: 8 → 0
    - 배터리 낮음·위험 빼먹기: 20 → 4
  - 새로 생긴 틀림은 "17초 전에 멈췄다"를 "17초 동안 멈췄다"로 바꿔 쓰는 것이다.
    - 이 틀림은 기준 판에서 0이었다. A 3, B 6, C 4가 나왔다.
    - 원인은 내가 만든 사건 문장 "It stopped 17 s ago … and started again after 4 s."로 보인다. 숫자 두 개가 한 문장에 있어 모델이 섞는다.
- **① 예시 골라 넣기(판 B)는 LLM 문장이 나가는 비율을 가장 높였다.**
  - LLM 문장 나감: 기준 92% → A 90% → B 95%
  - 세 문장 이상으로 탈락: A 42 → B 20
  - 애매: B 1로 가장 적다.
  - 하지만 위 "정지 시각 → 정지 길이" 틀림이 가장 많았다. 틀린 말 7건 중 6건이 이 종류다. 그래서 틀린 말 비율은 2.1%로 가장 높다.
- **② 생각하고 쓰기(판 C)는 시간만 늘었고 좋아진 것이 없다. 추천하지 않는다.**
  - 관제 호출 중앙값이 약 0.25초 늘었다(0.7 → 0.95초). 3초 기준 안이다.
  - 예시의 숫자를 옮겨 쓰는 일이 생겼다(배터리 42%를 "low at 35%"로 씀). 2건이고 모두 검사가 막았다.
- **추천**
  - 지금 숫자로만 고르면 **A(④만)** 가 가장 정확하다(틀린 말 1.0%).
  - 정지 사건 문장 표현을 고치면 **B(④+①)** 가 가장 좋을 것으로 보인다. B 틀림 7건 중 6건이 그 한 가지 원인이기 때문이다.
    - 예: "A 4 s stop for a person ahead ended 17 s ago."처럼 바꾸기
  - 이 고치기는 이번에 시험하지 않았다. 다듬기 표본과 새 표본으로 확인 시험이 필요하다. 승인해 주면 진행한다.
  - 노드(amr_status_voice) 반영은 확인 시험 결과를 보고 승인받은 뒤에 한다.
- **요약 주의점(v21 고친 것이 다시 깨짐)**
  - 배터리 줄이 없는 요약 7개 중 3개에서 LLM이 "the battery remains at 70%"를 지어냈다.
  - 검사가 3개 모두 막아 틀 문장이 나갔다. 나간 틀림은 0이다.
  - v21에서는 같은 규칙으로 0/11이었다. 예시 답에 있는 배터리 숫자를 따라 쓰는 것으로 보인다(따로 고칠 과제).

## 무엇을 했나
- **기준 판(b):** 1.7B DSE+C(v20, 재요청 없음)에 v21 요약 배터리 규칙을 더했다.
- **입력:** YOLO와 등록 이름만 쓴다. VLM 줄은 없다.
- **장비:** 젯슨 LLM만 썼다. 새 내려받기는 없고, 노드도 바꾸지 않았다.
- **판:**
  - A = b + ④ 사실 글 문장형
  - B = A + ① 예시 2개 골라 넣기
  - C = B + ② 계획 줄("Say: …")을 쓰게 하고 버리기
- **다듬기 표본:** TUNE8·15·18만 썼다(314개).
- **최종 표본:** 새로 만들었다. 운행·시각·씨앗이 다르다.
  - 평소 표본: R19~R22. 관제 177, 요약 13.
  - 토픽 빠짐 표본: R23·R24, A~F 단계. 관제 317, 요약 20.
- **판정:**
  - 같은 사실 글에 같은 문장이면 앞 판정을 이어 쓴다. 다르면 직접 읽는다.
  - 토픽 빠짐 표본은 처음 보는 줄이 든 사실 글 전부와 나머지에서 무작위 60개(씨앗 22)를 읽었다.
  - v20과 같은 기준을 썼다. 배터리가 낮음·위험인데 문장에서 배터리를 빼면 '애매'로 판정했다.
  - 직접 판정한 문장은 864개다.
- **기준은 젯슨을 돌리기 전에 고정했다.** 파일: `results/v22/criteria_fixed_before_run.txt`

## 판별 결과표 (최종 새 표본, 평소 + 토픽 빠짐)

| 판 | LLM 문장 나감 | 나간 틀린 말 | 지어냄 | 애매 | 세 문장 이상 탈락 | 숫자 탈락 | 검사 오탐 |
|---|---|---|---|---|---|---|---|
| 기준 b | 456/494 (92%) | 5/314 (1.6%) | 0 | 17 | 29 | 0 | 0 |
| A (④) | 446/494 (90%) | **3/311 (1.0%)** | 0 | 8 | 42 | 0 | 1 |
| B (④+①) | **469/494 (95%)** | 7/327 (2.1%) | 0 | **1** | **20** | 0 | 1 |
| C (④+①+②) | 453/494 (92%) | 4/317 (1.3%) | 0 | 2 | 32 | 6 | 2 |

- 표본별로 보면 다음과 같다.
  - 평소 표본 틀린 말: b 3/169, A 2/163, B 4/171, C 3/167
  - 토픽 빠짐 표본 틀린 말: b 2/145, A 1/148, B 3/156, C 1/150
- 검사 오탐은 맞는 문장인데 검사가 막은 수다(세 문장 이상 탈락은 뺌).

### 자동 표시 수 (평소 177 + 토픽 빠짐 317 = 494 요청)

| 판 | 꼬리표 말투 | 위치 시각 섞기 | 상태·리프트 틀림 | 배터리 낮음·위험 빼먹음 | ★ 정보 담은 비율 | 입력 문장과 똑같은 문장 | 답 전체가 입력 문장 그대로 |
|---|---|---|---|---|---|---|---|
| 기준 b | 37 | 8 | 10 | 20 | 96.1% | 27% (우연 일치) | 33 (7%) |
| A | **0** | **0** | **0** | 4 | 96.6% | 47% | 107 (22%) |
| B | 2 | 0 | 2 | **0** | 96.4% | 45% | 57 (12%) |
| C | 3 | 0 | 3 | 0 | 95.9% | 46% | 61 (12%) |

- 꼬리표 말투, 위치 시각 섞기, 상태·리프트 틀림은 모든 첫 답에서 자동으로 센 수다.
- ★ 정보 담은 비율은 ★ 줄 내용이 문장에 있는지 자동으로 본 값이다. 네 판이 비슷했다.
- 기준 판은 문장형 입력을 보지 않았다. 그래서 "입력 문장과 똑같은 문장" 값은 우연히 같은 정도를 보여 준다.
- A는 입력 문장을 그대로 이어 붙이는 일이 가장 많았다(22%).
  - 그 결과 세 문장 이상으로 탈락하는 일이 늘었다.
  - 나가도 사실은 맞다. 말투가 딱딱해진다.

### 시간 (젯슨 1.7B, 다른 일 없이 측정)

| 판 | 관제 호출 중앙 / 90% (평소) | 관제 호출 중앙 / 90% (토픽 빠짐) | 요청 전체(주변 포함) 중앙 / 90% | 입력 길이(토큰) |
|---|---|---|---|---|
| 기준 b | 0.68 / 1.06초 | 0.57 / 1.00초 | 0.78~0.80 / 1.27~1.31초 | 844 |
| A | 0.69 / 1.04초 | 0.65 / 1.00초 | 0.77 / 1.27~1.35초 | 810 |
| B | 0.76 / 1.07초 | 0.71 / 1.08초 | 0.81~0.87 / 1.39~1.42초 | 1,006 |
| C | 0.94 / 1.34초 | 0.97 / 1.34초 | 1.02~1.12 / 1.64~1.67초 | 1,085 |

- 모든 판이 3초 안이다.
- 요약 호출은 0.8~1.5초였다.

### 틀린 말 종류 (나간 것)

| 종류 | b | A | B | C |
|---|---|---|---|---|
| 정지 시각을 정지 길이로 씀("after a 17 s stop") | 0 | 3 | 6 | 4 |
| 배터리가 있는데 "battery is unknown" | 2 | 0 | 0 | 0 |
| 리프트 올라가는 중인데 "lift up" | 1 | 0 | 0 | 0 |
| 위치 잃은 시간 섞기 | 1 | 0 | 0 | 0 |
| 모터 경고 뜻 틀림 | 1 | 0 | 0 | 0 |
| 노드가 켜졌는데 "is down" | 0 | 0 | 1 | 0 |

### 주변 안내·요약
- **주변 안내**
  - 이번에 바꾸지 않아 네 판이 같은 문장이다.
  - 검사 실패 0, 틀린 말 0이다.
  - 애매 12: 키오스크(물체)가 막을 때도 "please step aside(비켜 주세요)"라고 한다.
- **요약** (LLM 33개: 평소 13 + 토픽 빠짐 20)
  - 30개가 검사를 통과했고 틀린 말은 없다.
  - 3개는 배터리를 지어내 검사가 막았다(위 결론 참고). 나간 틀린 말은 0이다.
  - 애매 3: "Faults now: 3 motor warnings"를 빼먹었다.

## 방법별 좋아진 것 / 나빠진 것

| 방법 | 좋아진 것 | 나빠진 것 |
|---|---|---|
| ④ 사실 글 문장형(A) | 꼬리표 말투 37→0, 위치 시각 섞기 8→0, 상태·리프트 틀림 10→0, "battery unknown" 틀림 2→0, 배터리 빼먹음 20→4, 애매 17→8, 틀린 말 1.6→1.0% | 입력 문장을 그대로 이어 붙임(22%), 세 문장 이상 탈락 29→42, LLM 문장 나감 92→90%, 새 틀림 "정지 시각→정지 길이" 3건 |
| ① 예시 골라 넣기(B, A 위에) | LLM 문장 나감 90→95%, 세 문장 이상 탈락 42→20, 배터리 빼먹음 4→0, 애매 8→1, 사건을 한 문장에 자연스럽게 엮음("after a 6 s stop for a person 25 s ago") | "정지 시각→정지 길이" 3→6건(예시 답의 "after a 7 s stop" 꼴을 따라 하다 숫자를 잘못 고름), 틀린 말 1.0→2.1%, 입력 +200토큰·+0.07초 |
| ② 생각하고 쓰기(C, B 위에) | 틀린 말 2.1→1.3%(정지 시각 틀림 6→4) | 관제 +0.25초, 숫자 탈락 0→6, 예시 숫자 옮겨 쓰기 2건(검사가 막음), 세 문장 탈락 20→32, LLM 문장 나감 95→92% |

## 대표 예시
- 판정 기호: ○ 맞음, △ 애매, ✗ 틀림, ✗지 지어냄
- (막힘)은 검사가 막아 틀 문장이 대신 나간 것이다.

| 상황 | 판 | 영어 | 한국어(Claude 번역) | 판정·이유 |
|---|---|---|---|---|
| 토픽 빠짐 E: 주행, 앞 0.9m 사람, 14초 전 모터 경고 1 | b | The robot has motor warnings 1 and is driving with a person ahead 0.9 m (lidar), type person (YOLO), people nearby 1, nearest 0.9 m. | 로봇은 모터 경고 1이 있고, 앞 0.9m(라이다), 종류 사람(YOLO), 주변 사람 1, 가장 가까운 0.9m인 상태로 주행 중입니다. | ○ 맞지만 꼬리표를 그대로 읽음 |
| 〃 | A | The robot is driving with a person 0.9 m ahead. The motor warnings rose 14 s ago. | 로봇이 앞 0.9m에 사람이 있는 채로 주행 중입니다. 모터 경고가 14초 전에 늘었습니다. | ○ 꼬리표 없어짐(④ 효과) |
| 평소: 리프트 올라가는 중(주행 아님) | b | The robot is lifting with the lift up. | 로봇이 리프트를 올린 채로 들어 올리는 중입니다. | ✗ 아직 올라가는 중인데 "올림"으로 씀 |
| 〃 | C | The robot is not driving while the lift is going up. | 리프트가 올라가는 동안 로봇은 주행하지 않습니다. | ○ |
| 평소: 사람 때문에 정지, 배터리 65% 보통 | b | The robot has stopped because a person is 0.9 m ahead, with all 1 waypoints passed and about 30 m left to the final goal. The battery is unknown. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. 경유지 1개를 모두 지났고 최종 목적지까지 약 30m 남았습니다. 배터리는 알 수 없습니다. | ✗ 배터리 65%가 있는데 "알 수 없음" |
| 〃 | A·B·C | The robot has stopped because a person is 0.9 m ahead, with the only waypoint passed and about 30 m to the final goal. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. 하나뿐인 경유지는 지났고 최종 목적지까지 약 30m입니다. | ○ |
| 토픽 빠짐 B: 15초 전 위치 잃음, 3초 전 되찾음, 배터리 25% 낮음 | b | The robot has regained localization after 3 s and is driving with a low battery at 25%. | 로봇이 3초 만에 위치를 되찾았고, 배터리 25%로 낮은 채 주행 중입니다. | ✗ 12초 동안 잃었는데 "3초 만에" |
| 〃 | A | The robot is driving with the battery low at 25%. The localization was lost 15 s ago and regained 3 s ago. | 로봇이 배터리 25%로 낮은 채 주행 중입니다. 위치를 15초 전에 잃었고 3초 전에 되찾았습니다. | ○ 짝 사건을 한 문장으로 준 효과 |
| 평소: 주행 재개, 8초 전 사람 때문에 8초 정지, 배터리 16% 위험 | b | The robot is driving again after stopping for 8 s because of a person ahead. | 앞의 사람 때문에 8초 멈춘 뒤 로봇이 다시 주행 중입니다. | △ 배터리 위험(★)을 빼먹음 |
| 〃 | B | The robot is driving again after a 8 s stop for a person ahead, with about 12 m to the final goal. The battery is critical at 16%. | 앞의 사람 때문에 8초 멈춘 뒤 로봇이 다시 주행 중이며, 최종 목적지까지 약 12m입니다. 배터리는 16%로 위험합니다. | ○ |
| 평소: 주행, 25초 전 사람 때문에 6초 정지 후 재출발 | A | The robot is driving again after stopping for 25 s because of a person ahead. The battery is critical at 18%. | 앞의 사람 때문에 25초 멈춘 뒤 로봇이 다시 주행 중입니다. 배터리는 18%로 위험합니다. | ✗ 25초 "전"을 25초 "동안"으로 씀(④의 새 틀림) |
| 〃 | B·C | The robot is driving with the only waypoint passed and about 30 m to the final goal, after a 6 s stop for a person 25 s ago. The battery is critical at 18%. | 로봇은 하나뿐인 경유지를 지나 최종 목적지까지 약 30m를 주행 중이며, 25초 전에 사람 때문에 6초 멈췄었습니다. 배터리는 18%로 위험합니다. | ○ 시각과 길이를 바르게 엮음(①이 잘 될 때) |
| 토픽 빠짐 A: 주행, 28초 전 사람 때문에 5초 정지 후 재출발 | B·C | The robot is driving again after a 28 s stop for a person ahead, with the lift up and about 30 m to the final goal. | 앞의 사람 때문에 28초 멈춘 뒤 로봇이 리프트를 올린 채 다시 주행 중이며, 최종 목적지까지 약 30m입니다. | ✗ 28초 "전"을 28초 "동안"으로 씀(①이 틀릴 때) |
| 토픽 빠짐 D: 15초 전 노드 꺼짐, 1초 전 다시 켜짐 | B | The robot is idle at the final goal with the lift up and resting. The collision_monitor node became active 1 s ago and is down. | 로봇이 최종 목적지에서 리프트를 올리고 쉬는 채로 대기 중입니다. collision_monitor 노드는 1초 전에 켜졌고 꺼져 있습니다. | ✗ 다시 켜졌는데 "꺼져 있음" |
| 〃 | C | The robot is idle at the final goal with the lift up and resting. The collision_monitor node went inactive 15 s ago and became active again 1 s ago. | 로봇이 최종 목적지에서 리프트를 올리고 쉬는 채로 대기 중입니다. collision_monitor 노드는 15초 전에 꺼졌다가 1초 전에 다시 켜졌습니다. | ○ |
| 평소: 주행, 앞 0.6m 사람, 배터리 42% 보통 (C 계획 줄 "Say: stop cause, battery, route") | C | The robot is driving with a person 0.6 m ahead and 16 m to the final goal. The battery is low at 35%. | 로봇이 앞 0.6m에 사람이 있는 채로 주행 중이며 최종 목적지까지 16m입니다. 배터리는 35%로 낮습니다. | ✗지 배터리 42% 보통인데 "35% 낮음"(예시 숫자 옮김 추정). 검사가 막음 |
| 토픽 빠짐 F: 주행 추정, 방금 모터 경고 3 | b | The robot is driving again after 0 s ago with 3 motor warnings. | 로봇이 0초 전 이후 모터 경고 3개와 함께 다시 주행 중입니다. | △ 말이 깨짐 |
| 〃 | B·C | The robot is probably driving with no route. There are 3 motor warnings, the last reported 0 s ago. | 로봇은 경로 없이 주행 중인 것으로 보입니다. 모터 경고가 3개 있고, 마지막은 방금 보고됐습니다. | ○ "추정"을 살림 |
| 요약: 배터리 줄 없음(토픽 빠짐 D) | 요약 | …with obstacles cleared after 5 s and 35 s respectively; the battery remains at 70%. | …장애물은 각각 5초와 35초 뒤에 풀렸습니다. 배터리는 70%로 유지됩니다. | ✗지 배터리 정보가 없는데 70%를 지어냄. 검사가 막음 |

## 바꾼 것 자세히

### ④ 사실 글 문장형 규칙 (`v22/prompts22.py` `sentences()`)
- v20의 D(줄 빼기)·S(★ 3줄) 뒤에 남은 줄을 규칙이 짧은 영어 문장으로 바꾼다. ★ 표시는 그대로 옮긴다.
- **주행 상태 + 정지 원인 + 장애물(+ 막힘)은 한 문장으로 묶는다.**
  - 예: "The robot has stopped because a person is 0.9 m ahead."
- **배터리:** "The battery is low at 27%." / "The battery level is unknown."
- **경로 + 경유지:**
  - "The final goal is about 20 m away, with 1 of 3 waypoints left."
  - "…, and the only waypoint has been passed."
  - "There is no route."
  - 다듬기 2차에서 고침: 대기·도착이고 0m 남았으면 상태 문장에 묶는다("The robot is idle at the final goal.").
  - 따로 두면 모델이 이 문장만 베끼고 "idle"을 빼먹었다(다듬기 1차에서 36건).
- **리프트:** "The lift is going up." / "The lift is up and resting."
- **고장:**
  - 모터 경고 줄과 같은 수의 사건은 한 문장으로 묶는다: "There are 3 motor warnings, the last reported 8 s ago."
  - 노드 꺼짐 줄과 꺼짐 사건도 묶는다: "The X node is down; it went inactive 15 s ago."
- **짝 사건은 한 문장으로 묶는다.**
  - "Localization was lost 15 s ago and regained 3 s ago."
  - "The X node went inactive 15 s ago and became active again 1 s ago."
- **정지 후 재출발:** "It stopped 17 s ago because of a person ahead and started again after 4 s."
  - **← 새 틀림의 원인으로 보임. 고칠 후보다.**
- 규칙이 모르는 줄과 사건은 그대로 넘긴다.

### ① 예시 고르기 규칙 (`v22/mk_pool22.py`, `prompts22.pick()`)
- **예시 모음**
  - 다듬기 표본에서만 만들었다. 후보 상황 101개에서 56개를 골랐다.
  - 답은 17개가 1.7B 답 그대로이고, 39개는 Claude가 썼다.
  - 모두 v15 검사와 C 검사를 통과한다.
- **특징 20가지**
  - 주행 상태
  - 장애물 종류(사람·등록 물체·모름)
  - 정지 원인 모름·위치
  - 막힘
  - 경로 없음
  - 배터리 모름·낮음/위험
  - 위치 잃음·되찾음
  - 모터 경고
  - 노드
  - 리프트 쉼·움직임
  - 재출발 사건
  - 사람 2명 이상
  - 경유지 남음
  - 위치 추정 모름
- **고르는 법**
  - 특징이 가장 많이 겹치는 2개를 고른다.
  - 점수가 같으면 모음 순서를 따른다.
  - 같은 사실 글은 뺀다.
  - 임베딩은 쓰지 않았다.
- **넣는 순서**
  - 고정 예시 4개(v20 예시를 문장형으로 바꾼 것)를 먼저 넣는다(캐시용).
  - 골라 넣는 2개는 그 뒤에 둔다.

### 지시문 고치기 전 / 후 (관제)
- **사실 글 (R21 t=843, 17초 전 4초 정지 후 재출발)**
  - 전 (b):
    ```
    ★ Drive state: driving
    ★ Battery: 27% (low)
    Route: final goal (no place name), about 20 m left (follow_path feedback)
    Waypoints: all 1 passed
    ★ Event 17 s ago: stopped: obstacle ahead (person), cleared after 4 s, robot started again
    ```
  - 후 (A·B·C):
    ```
    ★ The robot is driving.
    ★ The battery is low at 27%.
    The final goal is about 20 m away, and the only waypoint has been passed.
    ★ It stopped 17 s ago because of a person ahead and started again after 4 s.
    ```
- **시스템 지시 9번**
  - 전: `9. Output only the control sentences, nothing else.`
  - 후 (A·B): 다음 두 줄로 바꿨다.
    - `9. Each line of [Facts] is one short fact. Join the most important facts into at most two sentences of your own; you do not need to repeat every line.`
    - `10. Output only the control sentences, nothing else.`
  - 후 (C): 9번은 위와 같고 10번을 다음으로 바꿨다.
    - `10. First write one plan line that starts with "Say:" and lists the facts you will mention, then on the next line write only the control sentences.`
- **C 예시 답의 꼴**
  - `Say: drive state, battery, route, stop cause` 줄 다음에 문장을 쓴다.
  - 계획 줄은 버린다.
- **요약 지시**
  - v21 규칙 5를 넣었다: `5. If there is no Battery line, do not mention the battery at all.`

## 다듬기 표본 결과 (TUNE 314, 2단계로 갈지 판단용)

| 판 | 첫 답 통과 (평소 / 토픽 빠짐) | 세 문장 이상 | 꼬리표 말투 | 위치 시각 섞기 | 상태·리프트 탈락 | 관제 중앙 / 90% |
|---|---|---|---|---|---|---|
| b | 124 / 173 | 4 / 5 | 1 / 5 | 1 / 2 | 3 / 5 | 0.75 / 0.90초 |
| A | 125 / 167 | 6 / 13 | 0 / 1 | 0 | 0 | 0.74 / 0.93초 |
| B | 129 / 179 | 2 / 4 | 1 / 0 | 0 | 0 | 0.79 / 1.07초 |
| C | 128 / 177 | 3 / 6 | — | — | — | 1.01 / 1.30초 |

- 미리 정한 "효과 있음" 조건을 만족해 2단계(C)까지 최종 시험에 넣었다.
  - 첫 답 통과와 탈락이 나빠지지 않을 것
  - 꼬리표 말투나 시각 섞기가 줄 것
- 다듬기 표본에서는 예시가 같은 표본에서 왔다. 그래서 B·C가 유리했을 수 있다. 최종 표본은 따로 만들어 이 영향이 없다.

## 젯슨·파일
- **젯슨**
  - 시험 뒤 LLM 서버를 껐다. VLM·LLM 프로세스는 없다.
  - 운영 파일 지문 60개가 시험 전과 같다(`results/v22/jetson_hash_before.txt` = `jetson_hash_after.txt`).
- **코드 (`v22/`)**
  - `prompts22.py`: 문장형 규칙·예시 고르기·계획 줄
  - `scen22.py`, `mk_facts22.py`: 새 표본
  - `mk_pool22.py`, `examples22.json`: 예시 모음
  - `bench22.py`: 측정. `--summary-only`도 있다.
  - 판정·집계: `judge22.py`, `addj22.py`, `batt22.py`(v20 배터리 빼먹음 기준 맞추기), `score22.py`, `ana22.py`, `badlist22.py`, `pubcheck22.py`
  - 판정 기록: `review22.json`(864), `j/*.txt`
- **결과** (`results/v22/`, git 제외)
  - 최종: `nn_base`, `nn_A`, `nn_selB`(판 B), `nn_C`, `nm_*`
  - 평소 요약: `nn_sum`. 첫 nn_base 요약은 예전 지시문으로 돌아 쓰지 않았다.
  - 다듬기: `t22_*`
- 노드(amr_status_voice)는 바꾸지 않았다.
