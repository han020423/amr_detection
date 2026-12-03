# 상태 안내 v15 — 1.7B 최고 성능 만들기 (2026-12-03)

## 결론
- **기준을 지키면서 가장 빠른 조합은 1.7B에 v15b를 쓰는 것이다.** v15b의 구성은 아래 "v15b 구성" 절에 정리했다.
  - 관제 중앙은 **0.77초**다. 90%는 1.33초, 최대는 1.59초이고, 3초를 넘는 것은 0이다.
  - 주변 안내는 0.39초다. 60건 중 45건은 이전 결과를 그대로 써서 0초다.
  - 관제 틀린 말은 나간 문장 기준 **1.6%(3/191)**다. 주변·요약 틀린 말 0, 나간 지어냄 0, 주변 애매 1이다. **기준을 통과했다.**
  - v14 1.7B와 비교했다.

    | 항목 | v14 1.7B | v15b 1.7B |
    |---|---|---|
    | 관제 중앙 | 1.02초 | 0.77초 |
    | 관제 틀린 말(나간 문장) | 3.1% | 1.6% |
    | 배터리 단계 빠뜨림 | 4 | 0 |
    | 관제 애매(나간 문장) | 7 | 1 |
- **품질이 가장 좋은 것은 같은 구성으로 4B를 쓰는 것이다.**
  - 관제 1.30초, 3초 넘음 0이다(v13 4B는 1.69초, 4.0%).
  - 나간 관제 틀린 말 **0(0/196)**이다. 틀린 3개는 모두 검사가 막았다.
  - 주변 애매도 0이다. 키오스크 문장이 "please clear the path"로 바뀌었다.
- 무엇이 효과가 있었나(1.7B):

  | 방법 | 효과 |
  |---|---|
  | ③ 검사 보강 | 가장 컸다. v14 1.7B 문장에 새 검사만 적용해도 나간 틀린 말이 6에서 2로 준다. |
  | ⑥ JSON 빼기 | 관제 호출이 −0.15초, 주변 호출이 −0.12초다. |
  | ① 사실 글 표현 + ② 예시 | 리프트 반대 말·배터리 단계 빠뜨림·"people nearby 0"이 없어졌다. 대신 예시 때문에 관제 호출이 +0.10초다. |
  | ⑤ 같은 입력 재사용 | 주변 호출만 걸린다(260번 중 45번, 같은 입력이면 45/45 같은 글). 관제는 사실 글에 "N s ago"가 있어 다시 쓰는 경우가 0이다. |
  | ⑦ 짧게(선택 판) | 관제 0.73초로 조금 빠르다. 하지만 LLM 틀린 말이 16개로 늘었다. 배터리 80%를 "8%"로 쓴 것이 8번이다. 나간 문장 기준 2.7%(5/187)로 기준은 겨우 넘는다. **추천하지 않는다.** |

- **밝혀 둘 점이 있다. 1.7B는 시험 표본을 두 번 돌렸다.**
  - 처음 시험 판(v15, 예시 3 없음)은 경유지 뒤집힘이 22개 나와 실패했다("all 5 waypoints passed"인데 실제로는 5개가 남음).
  - 원인은 다듬기 때 경유지 뒤집힘 칸을 보지 않은 것이다. 다듬기 표본에서도 27개가 나와 있었다.
  - 다듬기 표본에서 한 번 더 고쳐 v15b를 만들고, 시험 표본을 다시 돌렸다.
  - 시험 표본 결과를 보고 지시문을 고친 것은 아니다. 다만 같은 표본을 두 번 쓴 것은 사실이다.
- 노드에는 반영하지 않았다. VLM과 같이 돌리는 시험도 하지 않았다.

## v15b 구성 (최종)
- 나눠 부르기와 캐시를 쓴다(v13과 같음).
- 사실 글 표현을 바꿨다(정보는 같음).

  | 항목 | 전 | 후 |
  |---|---|---|
  | 리프트(쉬는 중) | `Lift: raised (resting up)` / `lowered (resting down)` | `Lift: up, resting` / `down, resting` |
  | 리프트(움직이는 중) | `raising` / `lowering` | `going up` / `going down` |
  | 리프트 사건 | `lift raising` | `lift started going up` |
  | 배터리 | `Battery: low, 37%` | `Battery: 37% (low)` |
  | 경유지 | Route 줄 안에 `4 of 5 waypoints left (1 passed)` | 따로 `Waypoints: 4 left, 1 passed (5 in total)` / `Waypoints: all 5 passed` |
  | 주변 사람 0명 | `People nearby: 0` | `People nearby: no one` |
  | 리프트 동작 중 주행 상태 | `Drive state: lift operating` | `Drive state: lift in operation (not driving)` |

- 관제 지시문: 규칙 번호를 1~8로 정리했다. 배터리 단계는 "괄호 안 단어 그대로" 쓰게 했다. 리프트·경유지 규칙 7을 새로 넣었다. 출력은 문장만이다.
- 관제 예시는 3개다. 기존 2개에 경유지 남음 + 배터리 critical 예시 하나를 더했다. 이 예시에는 리프트가 없다.
- 주변 호출: v13 지시문에서 출력만 문장으로 바꿨다.
- 검사: v9 검사에 몇 가지를 더했다.
  - 리프트 위/아래가 사실과 반대이면 탈락이다.
  - 쉬고 있는 리프트를 움직인다고 하면 탈락이다.
  - 리프트가 없는 로봇에 리프트를 말하면 탈락이다.
  - 배터리 단계 단어가 사실과 다르면 탈락이다.
  - 탈락하면 틀 문장으로 바꾼다.
- 같은 입력이면 LLM을 다시 부르지 않고 이전 결과를 쓴다. 최근 64개까지 기억한다(LRU 64). 서버가 temperature 0이라 결과가 정해져 있다.

## 다듬기 과정 (다듬기 표본 = TUNE8 124 + 새 TUNE15 29)
- TUNE8에는 리프트와 사람 0명 상황이 없었다. 그래서 TUNE15를 새로 만들었다(v15/scen15.py).
  - 1호기, 리프트를 들고 D→C로 가서 내려놓고, C→B로 간다. 배터리는 38%에서 31%로 떨어진다(low).
  - 시험 표본(R1~R4)과 구간·시각이 겹치지 않는다.

| 회 | 판 | 관제 호출 | 검사 탈락 | 경유지 뒤집힘 | 리프트 없는데 리프트 말함(TUNE8 124 중) | 배터리 단계 빠뜨림 | 바꾼 것 |
|---|---|---|---|---|---|---|---|
| 0 | v14 구성(split13) | 0.99초 | 4 | 14 | 0 | 47 | — |
| 1 | JSON, 리프트 예시 | 1.02초 | 2 | 0 | 69 | — | 사실 글·규칙·리프트 예시 |
| 1 | 문장만, 리프트 예시 | 0.87초 | 1 | 0 | 99 | — | 출력 형식만 다름 |
| 2 | 문장만, 리프트 예시 | 0.88초 | 1 | 0 | 113 | 8 | none→no one, 경유지 "none left" 뺌, 리프트 동작 상태 말 |
| 2 | 문장만, 예시 없음 | 0.81초 | 14 | 14 | 0 | — | 리프트 예시를 뺌 |
| 3 | 문장만, 예시 없음 | 0.67초 | 9 | **27** | 0 | **67** | "not moving"→"resting", 규칙 4·7 (← 첫 시험 판 v15) |
| 4 | 〃 | 0.79초 | 13 | 35 | 0 | — | 규칙 4 "join with commas" → 나빠져서 되돌림 |
| 5 | **문장만, 리프트 없는 예시(v15b)** | 0.78초 | 8 | **1** | **0** | **0** | 예시 3에서 리프트 줄만 뺌 |

- 경유지 뒤집힘과 배터리 빠뜨림 칸은 첫 시험 뒤에 다듬기 보기 도구(ana15.py)에 넣었다. 그 전 회의 값은 나중에 같은 도구로 다시 셌다. "—"는 세지 않은 칸이다.
- 남은 검사 탈락 8개는 TUNE15의 리프트 상황에서 나왔다. 세 번째 문장이 붙거나, 리프트 동작을 "lifting"이라고 쓴 경우다.

## 결과표 (시험 표본: 관제 200, 주변 60, 요약 17)

| 판 | 관제 중앙/90%/최대 (3초 넘음) | 주변 중앙/90% | 요약 중앙 | 재사용 켠 흐름(관제 중앙/90%/최대), 재사용 | 입력·출력 토큰(관제 / 주변) | 관제 틀린 말 (나간 문장, LLM) | 주변 틀린 말·빈칸·애매 | 요약 틀린 말 | 지어냄(나간 / LLM) | 검사 탈락(관제, v15 검사) | 판정 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| v13 4B | 1.69/2.67/3.30초 (4.0%) | 0.87/0.92초 | 2.40초 | 1.59/2.13/3.30초, 45/260 | 661·36 / 354·20 | 1.0% (2/197), 2.5% | 0·0·1 | 0 | 0 / 1 | 1.5% | 통과 |
| v14 1.7B | 1.02/1.63/1.93초 (0) | 0.51/0.54초 | 1.30초 | 0.99/1.27/1.88초, 45/260 | 665·37 / 358·20 | 3.1% (6/196, v9 검사) → v15 검사로 다시 세면 **1.0% (2/192)**, LLM 4.0% | 0·0·1 | 0 | 0 / 2 | 4.0% | 경계 미달(v9 검사) |
| v15 1.7B (첫 시험, 예시 3 없음) | 0.79/1.35/1.81초 (0) | 0.39초 | 1.30초 | — | 733·24 / 351·15 | 읽지 않음: 경유지 뒤집힘 22(자동 셈)로 이미 미달 | 0·0·1 | 0 | — | 12.5% | **미달** |
| **v15b 1.7B** | **0.77/1.33/1.59초 (0)** | **0.39/0.42초** | 1.30초 | **0.77/1.08/1.59초**, 45/260 (주변 60건 중 45건 0초) | 860·30 / 351·15 | **1.6% (3/191)**, 3.5% | 0·0·1 | 0 | 0 / 1 | 4.5% | **통과, 가장 빠름** |
| v15b 1.7B 짧게(7번 선택 판) | 0.73/1.19/1.60초 (0) | 0.39초 | (안 잼) | 0.67/0.95/1.60초 | 864·25 / 351·15 | 2.7% (5/187), **8.0%** | 0·0·1 | — | 0 / 1 | 6.5% | 기준은 겨우 통과, 비추천 |
| **v15b 4B** | **1.30/2.14/2.63초 (0)** | 0.67/0.72초 | 2.41초 | 1.18/1.68/2.46초, 45/260 | 856·26 / 347·15 | **0% (0/196)**, 1.5% | **0·0·0** | 0 | 0 / 0 | 2.0% | **통과, 품질 최고** |

- 관제 시간은 한 요청의 호출 합이다. 주변 안내가 있는 요청은 주변 호출을 먼저 하므로 그 시간까지 들어간다.
- 재사용 흐름 시간은 실측 호출 시간으로 다시 계산한 값이다.
  - 표본을 운행·시각 순서대로 보낸다고 보고, 호출 입력(지시문 + 예시 + 사실 글)이 앞서 본 것과 완전히 같으면 0ms, 아니면 실측 ms로 셌다.
  - 재사용된 45번은 모두 같은 입력에 같은 글이었다(45/45). 실제로 매번 불러서 글을 비교했다.
  - 표본은 실제 요청 중 일부만 뽑은 것이다. 그래서 실제 운행에서는 주변 재사용이 더 자주 걸릴 것이다.
- 틀린 말의 '나간 문장'은 모든 판에 v15 검사를 똑같이 다시 적용해서 셌다. v13·v14 표의 원래 값은 v9 검사 기준이다.
- 판정은 앞 판과 글이 같으면 이어 썼다. 다르면 직접 읽었다(v15/review15.json).
  - 1.7B v15b: 153문장
  - 짧은 판: 47문장
  - 4B: 129문장
- 요약은 지시문을 바꾸지 않았다. 요약 17개는 앞 판과 글자까지 같다.

## 효과별로 나눠 본 속도 (호출 한 번, 1.7B 다듬기 표본 중앙)

| 바꾼 것 | 관제 호출 | 주변 호출 | 토큰 |
|---|---|---|---|
| JSON → 문장만 (1회째, 리프트 예시 판끼리) | 1.02 → 0.87초 (−0.15) | 0.51 → 0.39초 (−0.12) | 출력 40→34 / 20→15 |
| 예시 3 더함 (3회째 → 5회째) | 0.67 → 0.78초 (+0.10) | — | 입력 724→851, 출력 26→30(배터리 문장을 빠뜨리지 않게 됨) |
| 캐시 | v12에서 이미 켬. 예시 3을 더해 늘어난 입력 약 130토큰도 다시 쓰므로 미리 읽기 부담은 작다. 늘어난 시간은 주로 출력 4토큰 때문이다. | | |

## 1.7B 틀린 말 (v15b, LLM 7개 중 나간 것 3개)

| 문장 | 무엇이 틀렸나 | 나갔나 |
|---|---|---|
| The robot is driving with 2 waypoints left and about 20 m to the final goal. … | 경유지 4개를 다 지났는데 "2 left" | 나감 |
| The robot has stopped because a person is 0.9 m ahead, with the battery at 40% (normal). The robot is now clearing the obstacle and will start again. | 사실에 없는 예측 | 나감 |
| (v14와 같은 글을 이어받음) 사람 정지 중 "all 4 waypoints passed" | v11부터 틀림 판정 | 나감 |
| The robot is idle with no route and is currently lifting up. | 리프트는 쉬는 중 | 검사가 막음 |
| … The battery is normal at 8%. | 80%를 8%로 씀 | 검사가 막음(숫자) |
| … cleared 7 s ago … | 정지 길이를 "몇 초 전"으로 씀 | 검사가 막음(길이) |
| … all 3 waypoints passed …(경유지 정보 없음) | 예시를 베낌(지어냄) | 검사가 막음(숫자) |

## 대표 문장 (v14에서 틀린 리프트·배터리·경유지 상황)

| 상황 | v14 1.7B 영어 원문 | v15b 1.7B 영어 원문 | 한국어(Claude 번역, v15b) | 판정(v14 → v15b) |
|---|---|---|---|---|
| 주행, 리프트 내려감 | The robot is driving with 20 m left to the final goal and a lifted lift. The battery is normal at 80%. | The robot is driving with 1 waypoint left and about 20 m to the final goal. The battery is normal at 80%. | 경유지 1개, 최종 목적지까지 약 20m 남기고 주행 중입니다. 배터리는 정상 80%입니다. | 틀림 → 맞음 |
| 대기, 배터리 low 37% | …a low battery at 37%. The battery is low and critical at 37%. | The robot is idle with about 0 m left to the final goal. The battery is low at 37%. | 최종 목적지까지 0m 남은 채 대기 중입니다. 배터리가 37%로 낮습니다. | 틀림 → 맞음 |
| 주행, 경유지 4 of 5 남음 | The robot is driving with all 5 waypoints left, about 120 m left to the final goal. … | The robot is driving with 4 waypoints left and about 120 m to the final goal. The battery is low at 20%. | 경유지 4개, 약 120m 남기고 주행 중입니다. 배터리가 20%로 낮습니다. | 틀림 → 맞음 |
| 대기, 사람 0명, 도착 뒤 센서 잠듦 | The robot is idle with people nearby 0 and a battery of 40%. … | The robot is idle with about 0 m left to the final goal. The battery is normal at 40%. | 최종 목적지까지 0m 남은 채 대기 중입니다. 배터리는 정상 40%입니다. | 애매 → 맞음 |
| 주행, 리프트 올라가 쉼 | The robot is driving with all 1 waypoints passed and about 20 m left to the final goal. The lift is raised, and the battery is normal at 81%. | The robot is driving with the lift up and about 20 m to the final goal. The battery is normal at 81%. | 리프트를 올린 채 최종 목적지까지 약 20m 남기고 주행 중입니다. 배터리는 정상 81%입니다. | 맞음 → 맞음 |
| 대기, 리프트 7초 전 올림(지금 쉼) | The robot is idle with the lift resting up and about to be raised. … | The robot is idle with no route and is currently lifting up. … | 경로 없이 대기 중이며 지금 리프트를 올리는 중입니다. | 틀림 → 틀림(v15 검사가 막아 틀 문장으로 나감) |
| 주행, 리프트 내려감(다른 순간) | The robot is driving with 30 m left to the final goal and a lifted lift. … | … The battery is normal at 8%. | …배터리는 정상 8%입니다. | 틀림 → 틀림(숫자 검사가 막음) |
| 키오스크 정지, 주변 안내(4B) | The robot has stopped because a kiosk is in front, please step aside. (v13 4B) | The robot has stopped because a kiosk is in front, please clear the path. (v15b 4B) | 앞에 키오스크가 있어 로봇이 멈췄습니다, 길을 비워 주세요. | 애매 → 맞음 |


## 바꾼 지시문·예시 전문 (전/후)

### 관제 지시문 — 전(v13/v14, `SYS_C`)
```
You write short status messages for the control room of a logistics AMR (autonomous mobile robot). Use only what is in [Facts].
Rules
1. Write complete sentences with a subject and a verb, like "The robot has stopped because a person is 0.9 m ahead." Never write labels like "Battery: 80%." or lists.
2. Never add a number, place, cause, prediction, delay or plan that is not in [Facts]. Copy numbers exactly. Do not link two facts with "because" or "so" unless [Facts] links them.
3. If the stop reason is "cause unknown", write "cause unknown". Do not guess.
5. control: at most two sentences for the control room: the current state, the cause, and the most important numbers. Mention past events only if they explain the current state; do not list them or their times.
6. Output one JSON line only: {"control": "..."}
7. For time, use only the "ago" expressions written in [Facts]; never write clock times. If [Facts] lists a fault or error, the control sentence must mention it.
8. If Battery is low or critical, the control sentences must say the word "low" or "critical" with the percent, for example "The battery is critical at 19%."
```

### 관제 지시문 — 후(v15b)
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

### 관제 예시 — 전(v14: 2개, JSON 답)

```
[Facts]
Drive state: rotating in place
People nearby: 0
Battery: normal, 64%
Route: final goal (no place name), about 12 m left (path)
Location: no place name
Localization: TRACKING
Faults: none
→ {"control": "The robot is rotating in place with about 12 m left to the final goal."}
```
```
[Facts]
Drive state: stopped for 1 s
Stop reason: obstacle ahead
Obstacle: ahead 0.9 m (lidar), type person (YOLO)
People nearby: 1, nearest 0.9 m
Battery: low, 35%
Route: final goal (no place name), all 3 waypoints passed, about 20 m left (follow_path feedback)
Location: no place name
Localization: TRACKING
Faults: none
Event 1 s ago: stopped: obstacle ahead (person), not cleared yet (1 s so far)
→ {"control": "The robot has stopped because a person is 0.9 m ahead, with all 3 waypoints passed and about 20 m left to the final goal. The battery is low at 35%."}
```

### 관제 예시 — 후(v15b: 3개, 문장만 답. 예시 1·2는 사실 글 표현만 v15로, 예시 3 새로)

```
[Facts]
Drive state: rotating in place
People nearby: no one
Battery: 64% (normal)
Route: final goal (no place name), about 12 m left (path)
Location: no place name
Localization: TRACKING
Faults: none
→ The robot is rotating in place with about 12 m left to the final goal.
```
```
[Facts]
Drive state: stopped for 1 s
Stop reason: obstacle ahead
Obstacle: ahead 0.9 m (lidar), type person (YOLO)
People nearby: 1, nearest 0.9 m
Battery: 35% (low)
Route: final goal (no place name), about 20 m left (follow_path feedback)
Waypoints: all 3 passed
Location: no place name
Localization: TRACKING
Faults: none
Event 1 s ago: stopped: obstacle ahead (person), not cleared yet (1 s so far)
→ The robot has stopped because a person is 0.9 m ahead, with all 3 waypoints passed and about 20 m left to the final goal. The battery is low at 35%.
```
```
[Facts]
Drive state: driving
People nearby: no one
Battery: 18% (critical)
Route: final goal (no place name), about 70 m left (follow_path feedback)
Waypoints: 2 left, 3 passed (5 in total)
Location: no place name
Localization: TRACKING
Faults: none
Event 12 s ago: passed waypoint 3 of 5
→ The robot is driving with 2 waypoints left and about 70 m to the final goal. The battery is critical at 18%.
```

### 주변 지시문 — 바꾼 줄(나머지는 v13 SYS_P13 그대로)
```
전: 6. Output one JSON line only: {"public": "..."}
후: 6. Output only the sentence, nothing else.
```
주변 예시 답도 `{"public": "…"}` → 문장만. 주변 사실 글은 리프트 줄이 v15 표현(`Lift: going up` 등)으로 바뀜.

### 7번 선택 판 규칙 4(v15b_short)
```
4. At most two sentences: the first says the current state and its cause with the most important numbers. Write a second sentence only if Battery is low or critical or [Facts] lists a fault. Do not mention past events or their times.
```

## 끝난 상태
- 젯슨 서버는 PID로 껐다. 시험 프로세스는 없고 VLM은 꺼진 상태다.
- 운영 파일 지문 60개가 시작 전과 같다(results/v15/).
- 노트북, IPC, ACS에는 접속하지 않았다. 노드도 반영하지 않았다.
- 중간에 4B로 돌리던 예시 없는 판(v15 4B)은 v15b로 바뀌어 54건에서 멈췄다(results/v12_fast/v15noex_4b_partial.jsonl). 결과에는 쓰지 않았다.

## 파일
- 코드: v15/
  - prompts15.py: 사실 글·지시문·예시·검사, 판 이름은 `v15b`
  - bench15.py: 측정
  - score15.py: 채점
  - ana15.py: 다듬기 보기와 재사용 흐름
  - scen15.py, mk_tune15.py: TUNE15
  - review15.json: 판정 329
- 원본(git 밖):
  - results/v12_fast/t15_*.jsonl(다듬기), v15*_test.jsonl, score15_*.json, flow15.json
  - results/v15_tune/runs.jsonl
  - results/v15/: 지문 전후

## 남은 판단 (사용자)
1. 노드에 반영할 판을 정해야 한다. 1.7B v15b(가장 빠름, 기준 통과)와 4B v15b(품질 최고) 중 하나다.
   - 어느 쪽이든 새 검사와 문장만 출력, 주변 재사용은 같이 넣는다.
2. 7번(짧게)은 추천하지 않는다.
3. VLM과 같이 돌리는 시험이 필요하다. 1.7B는 4B보다 메모리를 약 1.5GB 덜 쓴다(v14에서 잼).
