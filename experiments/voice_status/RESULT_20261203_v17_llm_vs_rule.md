# 상태 안내 v17 — 1.7B가 규칙 문장보다 나은 점이 있나 (분석만, 2026-12-03)

## 결론 (문장 종류별)

| 문장 | 1.7B가 실제로 나은 점 | 차이 없는 점 | 1.7B가 오히려 못한 점 |
|---|---|---|---|
| **관제** | 같은 문장이 덜 반복된다(서로 다른 문장 181개 대 153개). 다만 관제에서는 장점이라 보기 어렵다. | 틀린 말이 거의 없다(1.5% 대 0%). | **정보를 덜 넣는다.** 중요 사실 포함이 79% 대 100%다. 리프트 12/55, 재출발 같은 최근 사건 4/45로 많이 빠진다.<br>**읽기도 못하다.** 짝 40개에서 R1 나음 18, 비슷 21, 1.7B 나음 1이다. 장황한 "with all 1 waypoints passed and about 0 m", 쓸모없는 "battery is normal" 때문이다.<br>**느리다.** 0.77~1.40초 대 0.01ms다. |
| **주변** | 없음 | **같다.** v13부터 지시문이 상황마다 할 말을 정해서, 60건 모두 규칙 문장과 같은 6개 문장이 나온다. 짝 10개 모두 글자까지 같다. | 시간(0.39초)과 메모리만 더 든다. |
| **요약** | **읽기가 낫다.** 짝 10개 중 1.7B 나음 8, R1 나음 2다. "has completed the leg, with one stop for a person that cleared after 6 s; the battery remained at 45%"처럼 매끄럽다. | 틀린 말이 둘 다 0이다. | 경유지를 13개 중 0개 넣었다(R1은 13/13). 2개는 정지 시간이나 "completed"를 빠뜨렸다. |
| **처음 보는 조합·토픽 빠짐** | **규칙을 안 늘려도 된다.** 다듬기 표본만으로 만든 R1은 처음 보는 줄에서 문장이 깨진다("The robot is unknown.", "motor warnings 1 29 s ago"). 제대로 하려면 규칙이 약 13개 더 필요하다. LLM은 사실 글 줄만 있으면 그대로 말한다. 단, v5 근거는 4B(v4 지시문)다. **1.7B는 이번에 시험하지 않았다.** | — | 시험 표본의 드문 경우(위치 잃음, 노드 꺼짐)에서 1.7B가 세 문장을 써 검사에 걸렸다. 그래서 실제로는 틀 문장(R0)이 나갔다. |

- **한 줄 결론: 지금 표본(평소 운행)에서는 1.7B가 규칙보다 나은 것이 요약의 매끄러움뿐이다.**
  - 관제는 잘 만든 규칙(R1)이 정보·읽기·속도 모두 낫다.
  - 주변은 같다.
- 1.7B의 실제 이점은 **"규칙을 미리 만들어 두지 않은 상황"에 대한 대응**이다. 이 이점은 이번 표본에서는 거의 드러나지 않았다.
- 덧붙여 1.7B를 쓰는 지금 구조에도 규칙 틀 문장(R0)과 검사가 들어 있다. 1.7B가 R0를 대체하는 것이 아니라 그 위에 얹힌 구조다.

## 1. 기준 (돌리기 전 고정)
1. **틀린 말**:
   - L은 v15 판정을 쓴다(나간 문장 기준. 검사 탈락이면 틀 문장 R0가 나간 것으로 본다).
   - R0·R1은 v15 검사(숫자·상태·리프트·배터리)에 걸린 것과 직접 읽은 것에서 코드 실수만 센다.
2. **정보 포함**: 항목마다 사실 글에 있으면 '필요', 문장에 있으면 '들어감'으로 정규식으로 자동 셌다.
   - 관제 항목: 상태, 정지 원인, 장애물 거리, 남은 거리, 경유지, 배터리 low/critical, 리프트, 고장, 최근 30초 안의 설명 사건(사람이 비켜 재출발, 위치 잃음/되찾음, 노드 꺼짐/켜짐).
   - 요약 항목: 거리, 시간, 정지, 배터리, 경유지, 남은 거리.
3. **읽기 쉬움**: L과 R1의 짝 60개(관제 40, 주변 10, 요약 10)를 비교했다.
   - 관제는 주행 상태별로, 주변은 안내 종류별로 골고루 뽑았다.
   - A/B 순서는 무작위(씨앗 17)로 하고 출처를 가린 채 읽었다. 판정은 L 나음 / R1 나음 / 비슷 중 하나이고, 이유를 한 줄 적었다.
4. **다양성**: 서로 다른 문장 수, 반복 비율(1 − 서로 다른 수/전체), 가장 흔한 문장 비율을 셌다.
5. **처음 보는 조합·토픽 빠짐**:
   - v5(토픽 일부 빠짐) 사실 글에 R1을 적용했다. 다듬기 표본에 없던 줄 종류마다 R1이 제대로 처리하는지 보고, 필요한 규칙 수를 셌다.
   - 시험 표본의 드문 조합(고장, 위치 잃음, 노드 꺼짐, 리프트 + 사람)도 같은 방식으로 봤다.
6. **비용**: 시간, 메모리, 유지보수(새 토픽을 넣을 때 할 일).

- 비교 대상:
  - R0는 지금 노드의 틀 문장이다(검사 탈락 때 나가는 것).
  - R1은 v17/rule17.py다. 우선순위는 상태·원인 → 장애물/사람 → 남은 거리·경유지 → 배터리 → 리프트 → 고장 → 최근 사건이다.
  - L은 v15b 1.7B가 실제로 나간 문장이다.
- R1은 다듬기 표본(TUNE8 124 + TUNE15 29)만 보고 만들었고, 1회 다듬었다(쉼표, 단수형, 0 m, "once"). 시험 표본에 적용한 것은 한 번뿐이다.
- 크기: 코드 146줄, 조건(if/elif·삼항) 61개, 정규식 16개다.
- 새 LLM 실행은 없다. 개발 PC에서만 했고 젯슨·노트북에는 접속하지 않았다.

## 2. 결과표 (시험 표본: 관제 200, 주변 60, 요약 17)

| 기준 | R0 지금 틀 문장 | R1 잘 만든 규칙 | L 1.7B v15b(나간 문장) |
|---|---|---|---|
| 1 틀린 말 | 관제·주변·요약 0 (검사 걸림 0, 읽은 것 중 0) | 관제·주변·요약 0 (검사 걸림 0, 드문 경우 42개 + 짝 60개 읽음 중 0) | 관제 **1.5% (3/200)**, 주변 0, 요약 0. 9개는 검사가 틀 문장으로 바꿈 |
| 2 정보 포함(관제 / 요약) | 80.9% / 82.9% | **100% / 100%** | 79.0% / 84.1% |
| 2 빠지는 항목(관제) | 리프트 2/55, 최근 사건 3/45, 남은 거리 139/159, 경유지 119/131 | 없음 | **리프트 12/55, 최근 사건 4/45**, 경유지 84/131, 장애물 거리 22/26, 상태 197/200 |
| 3 읽기 쉬움(관제 40) | — | **나음 18** | 나음 1 (비슷 21) |
| 3 읽기 쉬움(주변 10) | — | 같음 10 (글자까지 같음) | 같음 10 |
| 3 읽기 쉬움(요약 10) | — | 나음 2 | **나음 8** |
| 4 다양성(관제): 서로 다른 / 반복 비율 / 가장 흔한 | 109 / 45.5% / 7.0% | 153 / 23.5% / 5.5% | **181** / 9.5% / 7.0% |
| 4 다양성(주변 / 요약) | 6개 / 17개 | 6개 / 17개 | 6개 / 17개 |
| 평균 길이(관제 / 요약, 낱말) | 18.0 / 21.8 | 20.8 / 35.8 | 20.2 / 32.5 |
| 5 처음 보는 줄(v5) | v5 때 틀 문장 그대로(경로 없을 때 "The robot is driving." 등 v5에서 고침) | **약 11개 줄 종류에서 문장이 깨지거나 빠짐 → 규칙 약 11개 더 필요.** 시험 표본 드문 경우까지 약 13개 | v5(4B)는 지어냄 0, "unknown"을 바르게 말함. 1.7B는 시험하지 않음 |
| 6 시간 | ~0ms | **0.011ms/요청** | 0.77초(혼자) / 1.40초(VLM과 같이, v16) |
| 6 메모리 | 0 | 0 | 1.6GB |
| 6 새 토픽을 넣을 때 | 틀 문장 규칙 추가 | 규칙 1~3개 추가(문장 조립·문법) | 사실 글 한 줄 추가(+ 검사 규칙이 필요할 수 있음). R0·검사도 함께 유지 |

- 읽기 쉬움 판정에는 한계가 있다. 판정한 사람(Claude)이 R1을 직접 만들었기 때문에, 출처를 가려도 말투로 짐작할 수 있다.
- 정보 포함 항목은 R1을 만들 때 쓴 우선순위 목록과 같다. 그래서 R1에 유리하다(R1은 항목을 기계적으로 다 넣는다).
- 짝 중 L 쪽 4개는 실제로는 틀 문장(R0)이 나간 것이다. 그중 "L 나음" 1개(노드 고장)도 R0 문장이다. 그래서 관제에서 **1.7B 문장 자체가 R1보다 나았던 짝은 0개**다.

## 3. 처음 보는 조합·토픽 빠짐 (기준 5)

| 줄 종류(다듬기 표본에 없음) | 나온 곳 | R1 결과 | 필요한 규칙 |
|---|---|---|---|
| Drive state: unknown | v5 F | "The robot is unknown." (깨짐) | 1 |
| Localization: unknown / Battery: unknown | v5 D·E·F | 말하지 않음 | 1~2 |
| Lift: unknown | v5 E·F | "The lift is unknown." (어색) | 1 |
| Stop reason: cause unknown + 그 사건 | v5 C | "…Stopped: cause unknown, not cleared yet (0 s so far) 0 s ago." (사건 글이 그대로 붙어 깨짐) | 1~2 |
| 키오스크가 앞에 있는데 주행 중 | v5 모든 단계 | "an obstacle"(종류를 잃음) | 1 |
| motor warnings 사건·고장 | v5 | "motor warnings 1 29 s ago", "fault: 3 motor warnings and motor warnings 3 0 s ago" (깨짐) | 2 |
| Stops at this same spot / Blocked for over 30 s | v5 C / A~E | 말하지 않음 | 2 |
| battery low 사건 | v5 | "The battery is low at 39% and battery low 39% 0 s ago." (중복) | 1 |
| 위치 잃음 → 되찾음 (시험 표본) | R3 | "Localization regained 15 s ago." ("잃었다"가 빠짐) | 1 |
| 노드 꺼짐 고장 + 사건 (시험 표본) | R3 | "Fault: collision_monitor node down and collision_monitor node went inactive 0 s ago." (중복·어색) | 1 |

- LLM 쪽(v5, 4B·v4 지시문) 같은 사실 글에 대한 답은 아래와 같다.
  - "The robot's drive state and localization are unknown."
  - "Motor warnings were reported 29 s ago."
  - "has stopped at this spot twice in the last 10 min"
  - "stopped for an obstacle ahead, which is a kiosk, for 30 s"
  - 모두 줄을 읽어 자연스럽게 말했고 지어냄은 0이었다.
  - 단 1.7B는 이 사실 글로 돌리지 않았다. 1.7B도 같을지는 확인되지 않았다.
- 시험 표본의 드문 경우 3개(위치 잃음 2, 노드 꺼짐 1)에서 1.7B는 내용은 맞게 썼다. 하지만 세 문장이 되어 검사에 걸려 틀 문장(R0)이 나갔다.

## 4. 대표 비교

| 상황 | R1 영어 | 1.7B 영어 (나간 문장) | 한국어(Claude 번역) | 판정·이유 |
|---|---|---|---|---|
| 요약: 60m, 사람 정지 1번(6초) | The robot has driven 60 m in 2 min 8 s and completed the leg, passing 1 of 1 waypoint; it stopped once for a person, cleared after 6 s; the battery stayed at 45%. | The robot has driven 60 m in 2 min 8 s and has completed the leg, with one stop for a person that cleared after 6 s; the battery remained at 45%. | 2분 8초 동안 60m를 달려 구간을 마쳤고, 사람 때문에 한 번 멈췄다가 6초 뒤 풀렸습니다. 배터리는 45% 그대로입니다. | **1.7B 나음**: 세미콜론 나열 없이 매끄러움 |
| 요약: 정지 2번(4초·8초) | …it stopped 2 times for a person, cleared after 4 s and 8 s; … | …with two stops for obstacles cleared after 4 s and 8 s; … | …두 번 멈췄고 4초, 8초 뒤 풀렸습니다… | **1.7B 나음**: "2 times for a person" 어색 |
| 요약: 140m, 정지 2번 | …it stopped 2 times for a person, cleared after 6 s and 4 s; the battery went from 17% to 14%. | The robot has completed a leg of 140 m in 4 min 53 s, with 2 stops cleared within the leg, and the battery decreased from 17% to 14%. | …정지 2번은 구간 안에서 풀렸고, 배터리는 17%에서 14%로 줄었습니다. | **R1 나음**: 1.7B는 멈춘 시간이 빠짐 |
| 관제: 리프트 올린 채 주행, 16m 남음 | The robot is driving with about 16 m to the final goal and its only waypoint passed. The lift is up. | The robot is driving with about 16 m left to the final goal. The battery is normal at 81%. | (R1) 최종 목적지까지 약 16m, 하나뿐인 경유지는 지났습니다. 리프트는 올라가 있습니다. | **R1 나음**: 리프트 상태가 들어감(1.7B는 쓸모 적은 "배터리 정상") |
| 관제: 도착 뒤 대기, 센서 잠듦 | The robot is idle at the final goal. | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is normal at 42%. | (R1) 최종 목적지에서 대기 중입니다. | **R1 나음**: 간결함. 1.7B는 "0 m" 군말 |
| 관제: 리프트 올리는 중 | The robot is stopped while the lift is going up. | The robot is lifting with the lift going up and about 0 m to the final goal. … | (R1) 리프트가 올라가는 동안 로봇은 멈춰 있습니다. | **R1 나음**: 1.7B "lifting with the lift going up" 어색 |
| 관제: 9초 전 사람 정지 뒤 재출발, 배터리 critical | …The battery is critical at 15% and it started again after a stop for a person that lasted 6 s. | (틀 문장) …Also, the battery is critical (15%) and a waypoint was passed. | (R1) 배터리 위급 15%, 사람 때문에 6초 멈췄다가 다시 출발했습니다. | **R1 나음**: 지금 상태를 설명하는 사건이 들어감. 1.7B 문장은 검사에 걸려 틀 문장이 나감 |
| 관제: 대기 중 충돌 감시 노드 꺼짐 | The robot is idle at the final goal. Fault: collision_monitor node down and collision_monitor node went inactive 0 s ago. | (틀 문장) The robot is idle and its sensors are asleep. Also, collision_monitor node is down. | (R1) …고장: collision_monitor 노드 꺼짐, 그리고 collision_monitor 노드가 0초 전 꺼졌습니다. | **L(틀 문장) 나음**: R1은 다듬기 표본에 없던 경우라 중복·어색 |
| 관제(v5): 주행 상태 모름 | The robot is unknown. | (v5 4B) The robot's drive state and localization are unknown. | (R1) 로봇은 모름입니다. / (LLM) 로봇의 주행 상태와 위치를 모릅니다. | **LLM 나음**: R1 깨짐(규칙 필요). 1.7B는 시험 안 함 |
| 관제(v5): 모터 경고 | …The lift is down and motor warnings 1 29 s ago. | (v5 4B) …Motor warnings were reported 29 s ago. | (LLM) 29초 전 모터 경고가 보고되었습니다. | **LLM 나음**: R1 깨짐 |
| 주변: 출발 | The robot is starting to move, please stay clear of its path. | (같음) | 로봇이 출발합니다, 경로에서 떨어져 주세요. | 같음(60건 모두 같은 틀) |

## 5. 읽은 것과 숫자 근거
- 결과(git 밖): results/v17/
  - rows.jsonl: 세 판 문장
  - metrics.json
  - ab_blind.txt, ab_key.json, ab_judged.json: 짝 60개와 판정·이유
  - check_flags.txt: R0·R1 검사 걸림, 0개
- 코드:
  - v17/rule17.py(R1)
  - v17/eval17.py(비교)
- R1 시간은 개발 PC에서 관제 + 주변 한 요청에 0.011ms다(200요청 × 10번 평균).

## 남은 판단 (사용자)
- 1.7B를 계속 쓴다면 이점이 분명한 곳에만 쓰는 것을 생각해 볼 만하다.
  - 요약, 그리고 처음 보는 조합(규칙에 없는 줄이 있을 때)에만 1.7B를 쓴다.
  - 평소 관제·주변은 R1 같은 규칙 문장으로 낸다.
  - 이 혼합안은 시험하지 않았다. Claude 의견이다.
- 처음 보는 줄에서 1.7B가 4B만큼 하는지는 아직 근거가 없다. v5 사실 글로 1.7B를 돌려 보는 시험이 필요하다(젯슨 사용 필요).
