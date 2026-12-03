# 상태 안내 v13 — 나눠 부르기 주변 호출 다듬기 (2026-12-03)

## 결론
- **주변 문장 애매 22 → 1건**(v12 기준으로 셈). v13 기준(군말도 애매)으로 세면 34 → 1건이다.
  - 남은 1건은 "키오스크 앞, 비켜 주세요"다. 기준선과 v12에서 같은 문장이었고 그때도 애매였다.
- 틀린 말 0, 빈칸 0, 숫자 0을 유지했다.
- 주변 시간은 중앙 0.90초 → **0.87초**로, 짧은 문장이 되어 조금 더 빨라졌다.
- 관제 200개와 요약 17개는 v12 나눠 부르기+캐시와 글자까지 같다(지시문을 바꾸지 않음).
  - 관제 틀린 말 1.0%와 3초 넘는 비율 4.0%(v12 4.5%, 시간 흔들림 정도)도 그대로다.
- 다듬기 표본에서는 첫 판으로 12건이 모두 자연스러워 더 고치지 않았다. 시험 표본으로는 한 번만 돌렸다.
- 노드는 반영하지 않았다(사용자 판단 대기).

## 조건
- 젯슨에서 LLM만 돌렸다: 4B INT4, 캐시 켬, 나눠 부르기. VLM과 노트북은 끈 상태였다.
- 관제 호출과 요약 지시문은 v12 그대로다. 주변 호출의 지시문과 사실 글만 바꿨다.
- 다듬기 표본은 TUNE8 중 주변 안내 12건(출발 6, 도착 4, 사람 정지 2)이다.
- 시험 표본은 v11·v12와 같다: 관제 200(주변 60) + 요약 17.
- 자연스러움 판정 기준은 돌리기 전에 정했다.
  - 맞음: 그 자리에 서 있는 사람이 스피커로 들었을 때 바로 이해되고 어색하지 않다.
  - 애매: 사람 없음, 관제 정보, 숫자, 불필요한 군말("no action required" 류)이 들어 있다.
  - 틀림: 사실과 다르다.

## 결과표

| 방법 | 관제 중앙/90%/최대 (3초 넘음) | 주변 중앙/90% | 요약 중앙 | 관제 틀린 말 | 주변 틀린 말 · 빈칸 · 애매 | 지어냄 | 판정 |
|---|---|---|---|---|---|---|---|
| v12 나눠+캐시 | 1.70/2.72/3.29초 (4.5%) | 0.90/0.94초 | 2.39초 | 1.0% (2/197) | 0 · 0 · 22 (v13 기준 34) | 나간 문장 0 | 통과, 문장 어색 |
| **v13 주변 다듬기** | 1.69/2.67/3.30초 (4.0%) | **0.87/0.92초** | 2.40초 | 1.0% (2/197), 200개 모두 v12와 같음 | **0 · 0 · 1** | 나간 문장 0 | **통과** |

## 상황별 바뀐 문장 (시험 표본 주변 60건)

| 상황(건수) | v12 영어 원문 | v13 영어 원문 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|---|
| 출발(19) | The robot is now moving, and there are no people nearby to step aside. | The robot is starting to move, please stay clear of its path. | 로봇이 출발합니다, 경로에서 떨어져 주세요. | 애매 → 맞음 |
| 출발(7) | The robot is now moving, please stay clear of its/the path. | The robot is starting to move, please stay clear of its path. | 로봇이 출발합니다, 경로에서 떨어져 주세요. | 맞음 → 맞음 |
| 도착(11) | The robot has arrived, no action required. | The robot has arrived at its destination. | 로봇이 목적지에 도착했습니다. | 애매(v13 기준) → 맞음 |
| 도착(2) | The robot has arrived, and there are no people nearby. | The robot has arrived at its destination. | 로봇이 목적지에 도착했습니다. | 애매 → 맞음 |
| 도착(1) | The robot has arrived and is now resting with the lift lowered, no one is nearby. | The robot has arrived at its destination. | 로봇이 목적지에 도착했습니다. | 애매 → 맞음 |
| 리프트 올림(1) | The lift is currently raising, please stay clear of the area. | The lift is going up, please stay clear. | 리프트가 올라갑니다, 떨어져 주세요. | 맞음 → 맞음 |
| 리프트 내림(1) | The lift is currently lowering, please stay clear of the area. | The lift is going down, please stay clear. | 리프트가 내려갑니다, 떨어져 주세요. | 맞음 → 맞음 |
| 사람 정지(17) | The robot has stopped because a person is in front, please step aside. | (같음) | 앞에 사람이 있어 로봇이 멈췄습니다, 비켜 주세요. | 맞음 |
| 키오스크 정지(1) | The robot has stopped because a kiosk is in front, please step aside. | (같음) | 앞에 키오스크가 있어 로봇이 멈췄습니다, 비켜 주세요. | 애매(키오스크에게 비켜 달라는 말) |

- 출발 문장 26건이 한 문장으로 같아졌다. 틀 문장처럼 들리지만, 상황마다 말할 거리를 지시문에 넣은 결과다.
- 남은 키오스크 1건은 v13 규칙 2의 "please step aside or clear the path"에서 사람이 아닌 장애물 쪽을 고르지 못한 경우다.
  - 고치려면 "사람이면 step aside, 물건이면 clear the path"로 나누는 다듬기가 필요하다. 이번엔 하지 않았다.
  - 다듬기 표본에는 사람이 아닌 장애물 정지가 없다.

## 바꾼 지시문 전문 (v13/prompts13.py `SYS_P13`)
```
You write the one sentence that a logistics AMR (autonomous mobile robot) says through its speaker to people standing next to it. Use only what is in [Facts].
Rules
1. Exactly one short, complete sentence (join parts with a comma): what the robot is doing now, then a polite request only if one is needed.
2. What to say for each announcement:
   - robot starts moving: the robot is starting to move, please stay clear of its path.
   - robot arrived: the robot has arrived at its destination.
   - stopped by a person or obstacle: the robot has stopped because of the person or obstacle in front, please step aside or clear the path.
   - lift operation: the lift is going up or down, please stay clear.
   - fault, error or emergency stop: the robot has a problem, please keep away.
3. No numbers, distances, battery, waypoints or other control-room information.
4. Never say whether people are nearby or not, and do not add filler such as "no action required".
5. Do not add causes, predictions or plans that are not in [Facts].
6. Output one JSON line only: {"public": "..."}
```

다른 바꾼 점:
- 주변 사실 글에서 `People nearby:` 줄을 뺐다(`public_facts13`). 사람 때문에 멈춘 것은 Stop reason과 Obstacle 줄로 안다.
- 예시는 v12와 같은 1개(사람 정지)다. 사실 글에서 People nearby 줄만 빠졌다.
- max_tokens 60과 호출 순서(주변 먼저)는 v12와 같다.

## 끝난 상태
- 젯슨 서버는 PID로 껐다. 시험 프로세스는 없고 VLM은 꺼진 상태다.
- 운영 파일 지문 60개가 시작 전과 같다(results/v13_pub/).
- 노트북·IPC·ACS에는 접속하지 않았다.

## 파일
- v13/prompts13.py: 주변 지시문
- v13/bench13.py: v12 측정에 v13 지시문을 쓰는 래퍼, `--only-purpose`
- v13/review13.json: 판정 60
- v12/score12.py: review13.json도 읽음
- 원본 결과: results/v12_fast/v13_tune1.jsonl, v13_test.jsonl, score_v13_test.json (git 밖)

## 남은 판단 (사용자)
- 노드 반영: 캐시 + 나눠 부르기 + v13 주변 지시문.
- 키오스크 같은 물건 정지 문장 다듬기 여부.
