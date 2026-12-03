# 상태 안내 v12 — 젯슨 LLM 속도 빠르게 하기 (2026-12-03)

## 결론
- **품질을 지키면서 가장 빨라진 것은 앞부분 캐시(KV 재사용)**:
  - 관제 중앙 2.28초에서 1.87초가 되었다. 90%는 3.13초에서 2.65초다.
  - **관제 3초 넘는 비율은 10.5%에서 1.5%가 되었다.**
  - 문장 200개가 기준선과 글자까지 같아 품질 변화가 0이다.
- **가장 좋은 조합은 나눠 부르기와 캐시를 같이 쓰는 것**:
  - 주변 안내가 나오기까지 중앙 2.69초에서 **0.90초**가 되어 3배 빨라졌다. 주변 빈칸은 15/60에서 0이 되었다.
  - 관제는 중앙 1.70초, 3초 넘는 비율 4.5%다.
  - 관제 틀린 말은 1.0%로 기준선 1.5%보다 적다. 주변·요약 틀린 말 0, 나간 문장 지어냄 0으로 품질 기준을 통과했다.
  - 대가가 있다. 출발 안내 19개가 "주변에 사람 없음"을 사람에게 말하는 어색한 문장이 되었다. 틀림은 아니고 "애매"로 셌다.
  - 관제만 보면 캐시 혼자가 더 빠르다(3초 넘음 1.5% 대 4.5%). 주변 안내를 먼저 부르기 때문이다.
- **입력 줄이기와 출력 줄이기는 효과가 없어 미달이다**:
  - 속도는 기준선과 같다(중앙 2.29초).
  - 검사 탈락과 주변 빈칸은 늘었다.
  - 시간은 거의 출력 생성(토큰당 약 36ms × 약 42개)이 차지한다. 입력은 토큰당 약 0.8ms라서 50개를 빼도 0.04초 정도만 준다.
- 노드(amr_status_voice)에는 아직 반영하지 않았다. 사용자 승인 뒤 반영한다.

## 조건
- 장비: 젯슨 Orin 16GB, LLM만 실행했다. VLM과 노트북은 끈 상태다.
- 모델: Qwen3-4B-Instruct-2507 INT4(Edge-LLM)다. 새로 내려받은 것은 없다.
- 시험 표본: v11과 같다. 관제 200개(그중 주변 안내 60개)와 요약 17개다.
- 기준선: v11 4B 결과다.
- 다듬기: 지시문을 바꾸는 방법은 다듬기 표본(TUNE8, 관제 124개, 주변 12개)에서만 다듬었다. 시험 표본으로는 한 번만 쟀다.
- 품질 기준(실행 전 고정):
  - 관제 틀린 말 3% 이하
  - 주변 틀린 말 0
  - 요약 틀린 말 0
  - 지어냄 0
- 채점 방법:
  - 같은 요청에서 기준선과 글이 같으면 기준선 판정을 이어 쓴다.
  - 글이 다르면 직접 읽어 판정했다(v12/review12.json, 194문장). 단, 숫자가 사실 글에 있고 복잡하지 않은 관제 문장은 자동으로 맞음 처리했다.
  - 틀린 말 비율은 '나간 문장'(검사 통과) 기준이다. 괄호 안은 LLM이 낸 문장 전체 기준이다.

## 결과표 (시험 표본)

| 방법 | 관제 중앙/90%/최대 | 주변 중앙/90% | 요약 중앙 | 입력·출력 토큰 | 관제 틀린 말 | 주변 틀린 말·빈칸 | 지어냄 | 검사 탈락률 | 판정 |
|---|---|---|---|---|---|---|---|---|---|
| 기준선 (v11 4B) | 2.28 / 3.13 / 3.49초 (3초 넘음 10.5%) | 2.69 / 3.37초 | 2.51초 | 838 · 43 | 1.5% (3/194) | 0 · 15/60 | 0 | 관제 3.0% · 주변 25% | 기준 |
| 3 캐시 | **1.87 / 2.65 / 3.02초 (1.5%)** | 2.28 / 2.93초 | 2.38초 | 838(그중 약 630 재사용) · 43 | 1.5% (3/194), 기준선과 200개 모두 같음 | 0 · 15/60 | 0 | 관제 3.0% · 주변 25% | **통과** |
| 1 나눠 부르기 | 2.01 / 3.15 / 3.74초 (13%) · 관제 호출만 1.86 / 2.36초 | **1.04 / 1.08초** | 2.51초 | 665 · 39 (두 호출 합) | **1.0% (2/197)** (LLM 기준 2.5%) | 0 · **0/60** (애매 22) | 나간 문장 0 (LLM 1, 검사가 막음) | 관제 1.5% · 주변 0% | 통과 |
| **1+3 조합** | **1.70 / 2.72 / 3.29초 (4.5%)** · 관제 호출만 1.55 / 2.04초 | **0.90 / 0.94초** | 2.39초 | 665 · 39 | 1.0% (2/197) | 0 · 0/60 (애매 22) | 나간 문장 0 | 관제 1.5% · 주변 0% | **통과, 가장 좋은 조합** |
| 2 입력 줄이기 (다듬기 1회 판) | 2.29 / 3.09 / 3.53초 (11.5%) | 2.78 / 3.36초 | 2.52초 | 790 · 43 | (속도 이득 없어 읽기 생략) | 0 · 16/60 | — | **관제 14%** · 주변 27% | 미달 |
| 4 출력 줄이기 | 2.29 / 3.15 / 3.46초 (11.5%) | 2.80 / 3.39초 | 2.51초 | 841 · 43 | (속도 이득 없어 읽기 생략) | 0 · 16/60 | — | 관제 6.5% · 주변 27% | 미달 |

표 읽는 법:
- "관제"는 한 요청의 문장이 다 나오기까지 걸린 시간이다. 나눠 부르기는 두 호출을 합친 시간이다.
- "주변"은 주변 안내 문장이 나오기까지 걸린 시간이다. 나눠 부르기는 주변 호출을 먼저 부른다.
- 나눠 부르기를 쓰면 관제 시간이 둘로 갈린다(1+3 조합 기준):
  - 주변 안내가 없는 140개는 한 번만 부른다. 중앙 1.55초이고 3초 넘는 것은 0이다.
  - 주변 안내가 있는 60개는 두 번 부른다. 중앙 2.48초이고 3초 넘는 것이 9개다.
- 요약에는 방법을 적용하지 않았다(같은 지시문). 요약이 1+3에서 빨라진 것은 캐시 효과다. 요약 틀린 말은 모든 방법에서 0이다.
- 주변 탈락은 모두 빈칸 때문이다. 빈칸이면 틀 문장이 나간다.
- 관제 판정 "애매"는 기준선 9, 나눠 부르기 5다.
  - 나눠 부르기 관제의 틀린 말 1개는 사람 정지 뒤 풀린 시간을 '몇 초 전'으로 쓴 경우다.
  - 지어냄 1개("0.9 m")는 검사가 막아 나가지 않았다.

다듬기 표본(TUNE8) 결과는 아래와 같다. 이 결과로 시험할 판을 정했다.

| 방법 | 중앙 | 비고 |
|---|---|---|
| 기준 | 2.27초 | 입력 824·출력 42 |
| 입력 줄이기 (예시 1개) | 2.16초 | 관제 탈락 10, 출발 주변 빈칸 10/12 → 다듬기 |
| 입력 줄이기 2 (예시 2개, 늘 같은 줄만 뺌) | 2.28초 | 이득 없음, 탈락 3·빈칸 3 → 시험엔 이 판 |
| 출력 줄이기 | 2.26초 | 토큰 그대로 |
| 나눠 부르기 | 1.98초 | 주변 호출 1.06초, 탈락·빈칸 0 |

## 바꾼 줄 (v12/prompts12.py)

### 3 캐시
- 지시문은 그대로다.
- 서버(v10/jetson/sv_llm_server.py)에 `--context-cache`를 켰다:
  - `LLM(..., context_cache_config={'enabled': True})`
  - 요청마다 `SamplingParams(..., reuse_context=True)`
- 시험 동안 재사용이 218번 중 215번 맞았다. 한 번에 약 630토큰(지시문과 예시)을 다시 계산하지 않았다.

### 1 나눠 부르기
- 관제 호출(max_tokens 120):
  - SYS8 첫 줄을 바꿨다: `You write short status messages for the control room of a logistics AMR`
  - 규칙 4(`4. public: ...`) 줄을 뺐다.
  - 규칙 6을 바꿨다: `6. Output one JSON line only: {"control": "..."}`
  - 사실 글과 예시에서 `Announcement for people nearby:` 줄을 뺐다.
- 주변 호출(max_tokens 60): 주변 안내가 필요할 때만, 먼저 부른다. 새 지시문은 아래와 같다.
  ```
  You write one sentence spoken to people next to a logistics AMR (autonomous mobile robot). Use only what is in [Facts].
  Rules
  1. Exactly one complete sentence (join parts with a comma). Say what the robot is doing and what they should do, politely.
  2. No numbers. Never say a distance or any number, for example "The robot has stopped because a person is in front, please step aside."
  3. If the robot stopped for a person or obstacle, ask them to step aside or clear the path. If something has a fault or error, say there is a problem.
  4. Do not add causes, predictions or plans that are not in [Facts].
  5. Output one JSON line only: {"public": "..."}
  ```
  - 사실 글은 일부만 넘긴다: Drive state, Stop reason, Obstacle, People nearby, Recovery, Lift, Faults, Announcement.
  - 숫자는 뺀다: 거리, "for N s", 사람 수(yes/no/unknown으로 바꿈).
  - 예시는 v8 예시 2를 같은 방식으로 줄인 1개다.

### 2 입력 줄이기
- 처음 판: 예시 2개 중 예시 2만 두고, 사실 글과 예시에서 아래 줄을 뺐다.
  - `Location: no place name`
  - `Localization: TRACKING`
  - `Faults: none`
- 다듬기 1회: 예시 1개로 줄이니 출발 주변 문장이 빈칸이 되었다. 그래서 예시 2개는 두고 위 3줄만 뺐다.

### 4 출력 줄이기
- 규칙 6을 `6. Output one JSON line only: {"p": "<public>", "c": "<control>"}`로 바꿨다. 예시 답도 p/c 키로 바꿨다.
- 출력 토큰은 그대로 43개였다. 키 이름은 원래 몇 토큰뿐이다.

## 대표 비교 문장

| 상황 | 방법 | 영어 원문 | 한국어(Claude 번역) |
|---|---|---|---|
| 출발, 주변 사람 0명 (19건) | 기준선 | The robot is moving forward, please stay clear. | 로봇이 앞으로 이동합니다, 비켜 주세요. |
| | 나눠 부르기 | The robot is now moving, and there are no people nearby to step aside. | 로봇이 지금 이동 중이며, 비켜야 할 사람이 주변에 없습니다. (애매: 사람에게 하는 말로 어색) |
| 출발 (기준선 빈칸 → 틀 문장, 15건 중 4건) | 기준선 | (빈칸) | — |
| | 나눠 부르기 | The robot is now moving, please stay clear of its path. | 로봇이 지금 이동합니다, 경로에서 떨어져 주세요. |
| 리프트 올림 (기준선 빈칸) | 나눠 부르기 | The lift is currently raising, please stay clear of the area. | 리프트가 올라가는 중입니다, 주변에서 떨어져 주세요. |
| 도착 (11건) | 기준선 | The robot has arrived at the final goal. | 로봇이 최종 목적지에 도착했습니다. |
| | 나눠 부르기 | The robot has arrived, no action required. | 로봇이 도착했습니다, 따로 하실 일은 없습니다. |
| 사람 때문에 정지 (17건) | 기준선·나눠 부르기 같음 | The robot has stopped because a person is in front, please step aside. | 앞에 사람이 있어 로봇이 멈췄습니다, 비켜 주세요. |
| 관제: 경유지 다 지나고 주행 중 | 기준선 | The robot is driving toward the final goal with all 1 waypoints passed and about 17 m left. The route is complete and no obstacles are detected. | 로봇이 경유지 1개를 모두 지나 최종 목적지로 주행 중이며 약 17m 남았습니다. 경로가 완료되었고 장애물은 없습니다. (틀림: 경로 완료 아님) |
| | 나눠 부르기 | The robot is driving with all 1 waypoints passed and about 17 m left to the final goal. The battery is normal at 45%. | 로봇이 경유지 1개를 모두 지나 주행 중이며 최종 목적지까지 약 17m 남았습니다. 배터리는 정상 45%입니다. (맞음) |
| 관제: 8초 전 사람 정지, 5초 뒤 풀림 | 나눠 부르기 | The robot is driving with a person cleared 5 s ago, 120 m to the final goal, and the battery is low at 20%. | 로봇이 5초 전 사람이 비킨 뒤 주행 중이며, 최종 목적지까지 120m, 배터리는 낮음 20%입니다. (틀림: 풀린 건 3초 전, 검사가 막음) |
| 관제: 캐시 | 캐시 | (200개 모두 기준선과 같은 글) | — |

## 끝난 상태
- 젯슨 서버를 PID로 껐다. 시험 프로세스는 없고 VLM은 꺼진 상태 그대로다.
- 운영 파일 지문 60개가 시작 전과 같다(results/v12_fast/jetson_ops_sha_before.txt, after.txt).
- 노트북, IPC, ACS에는 접속하지 않았다.

## 파일
- 코드:
  - v12/prompts12.py: 방법별 지시문
  - v12/bench_fast.py: 측정
  - v12/score12.py: 채점
  - v12/review12.json: 읽은 판정
- 서버: v10/jetson/sv_llm_server.py에 `--context-cache` 추가
- 결과: results/v12_fast/
  - tune_*.jsonl, test_*.jsonl
  - score_test_*.json
  - review_split.txt

## 남은 판단 (사용자)
- 노드 반영안:
  - 캐시는 품질 변화가 없으니 켜는 것을 추천한다.
  - 나눠 부르기는 주변 안내가 3배 빨라지지만 출발 안내 문장이 어색해진다. 반영 여부를 정해야 한다.
  - 반영한다면 주변 지시문 규칙 3에 "사람이 없어도 비켜 달라고만"을 넣는 다듬기 1회가 필요하다. 이 다듬기는 하지 않았다.
- VLM과 같이 돌릴 때 캐시가 메모리를 더 쓰는지는 이번 조건(LLM만)에서 재지 않았다.
