# 상태 안내 v21 — VLM·YOLO 합치기, 시간 흐름 묶기, 사건 엮기, 요약 보강 (1.7B DSE+C, 2026-12-04)

## 결론
- **지금 구성의 1.7B(L)는 새 일 4가지 대부분에서 규칙 문장(R1+)보다 의미가 크지 않았다.**
  - 같은 상황 90쌍을 출처를 가리고 비교했다. "관제 담당자가 더 잘 이해하는 쪽"은 다음과 같았다.
    - L 나음 18
    - R1+ 나음 56
    - 비슷 16
  - 까닭은 L이 두 문장 제한과 ★3줄 때문에 새 정보를 자주 빼기 때문이다.

    | 새 정보 | L이 담은 비율 | R1+가 담은 비율 |
    |---|---|---|
    | 사건 사슬 | 0/18 | 18/18 |
    | 배터리 추세 | 0/18 | 18/18 |
    | 정지 누적 | 2/15 | 15/15 |

  - R1+는 규칙이 줄을 그대로 붙이므로 언제나 다 담는다. 대신 문장이 길다(새 줄이 든 관제 평균 43낱말 대 L 22.6낱말).
- **L이 나은 곳은 두 군데였다.**
  1. **VLM 설명을 매끄럽게 옮길 때.**
     - 예: "The camera shows a black chair and box blocking the path."(카메라에는 검은 의자와 상자가 길을 막고 있는 것이 보입니다.)
     - VLM·YOLO 합치기 짝은 L 나음 9, R1+ 나음 15, 비슷 7이었다.
  2. **데이터가 빠졌을 때의 요약.**
     - R1+ 규칙은 위치·경로 토픽이 빠진 E단계 요약 11개를 모두 "driven None m"으로 망가뜨렸다.
     - L은 11개 모두 제대로 썼다. 이 짝은 L 나음 9였다.
- **정확성은 기준을 지켰다.**
  - 1.7B 관제: 나간 LLM 문장 134개 중 틀림·지어냄 0이다.
  - 물체·숫자를 지어낸 첫 답은 모두 검사가 막았다(뒤에 따로 적음).
  - 요약: 22개 중 틀림 1이다(정지 시각을 "115초 동안 막음"으로 씀).
  - VLM 왜곡(카메라 출처 없이 단정): 관제 1, 요약 10. 모두 애매로 판정했다. 요약에서 출처를 빼는 일이 잦았다.
  - **v20에서 찾은 "배터리 줄이 없는데 배터리를 지어냄" 문제는 고쳐졌다.** E단계 요약 11개 중 배터리를 말한 것이 0이다(v20은 2/20 지어냄).
- **4B(같은 입력, 참고):**
  - 새 정보를 조금 더 담았다(배터리 추세 12/18, 사건 사슬 5/18, 요약에서 카메라 출처 13/20).
  - 하지만 나간 관제 틀림이 3이었다(장애물을 "a sensor"라고 함 등). 요약 지어냄은 1이었다("cart").
  - 관제 호출 시간은 1.7B의 약 1.9배다.
- **시간:**
  - 1.7B 관제 호출: 중앙 0.82초, 90% 1.22초
  - 요청 전체(주변 포함): 중앙 0.87초, 90% 1.46초
  - 요약: 중앙 1.54초, 90% 2.17초
  - 입력이 길어졌지만 3초 넘는 경우는 없었다.
- **추천(시험하지 않음):**
  - 반복 정지·누적 시간·배터리 추세·사건 사슬은 규칙이 짧은 문장으로 붙인다.
  - LLM은 VLM 설명 옮기기와 요약(특히 데이터가 빠진 경우)을 맡는 혼합안이 낫다.
- 젯슨은 원상복구했다. LLM·VLM 프로세스는 없고 운영 파일 지문 60개가 같다. VLM은 띄우지 않았고, 노트북 기록은 읽기만 했다. 노드에는 반영하지 않았다.

## 1. 무엇을 했나

### 1-1. 실제 VLM·YOLO 글 (읽기만, 새로 띄우지 않음)
- **VLM:** `vlm/results/block_prompt_20261126/*.jsonl` — 11/26 4B 막힘 설명이다.
  - 영어 원문 143개, 50장면 × 지시문 3판(path·deceleration·emergency)이다.
  - 원인: 키오스크·의자·화분·금속 장비·사람·사람+지게차·작은 물체·벽.
  - 글이 영어라 번역하지 않고 그대로 넣었다.
- **YOLO:** `vlm/data/conveyor_replay_20261125/amr/*/*_scene.json` — 11/25 컨베이어 녹화 350프레임의 yolo 결과다.
  - 들어 있는 물체: 사람 1~3명, 팔레트잭, 카트.
- **다듬기와 최종 나누기:** VLM은 장면 단위로, YOLO는 프레임 홀수/짝수로 나눴다. 다듬기 때 본 장면은 최종에 쓰지 않았다.
- **가상 AMR 상태와 짝짓기:**
  - 새 운행의 정지마다 원인 꼬리표를 붙이고, 같은 원인의 실제 VLM 설명과 YOLO 프레임을 붙였다.
  - 사람 수·가장 가까운 거리는 가상 AMR 사실 글(People nearby)과 맞췄다.
  - 팔레트잭·카트는 실제 프레임에서, 등록 물체 이름(키오스크)은 Obstacle 줄에서 가져왔다.
  - VLM은 정지 3초 뒤 돌았다고 보고, 정지 4초째부터 "N s ago"를 붙였다.

### 1-2. 새 운행 (돌리기 전 고정)
- **다듬기:** T21A(2호기 30분), T21B(1호기 26분) — 관제 117, 요약 8
- **최종:** F21A·F21B·F21C(30~40분) — 관제 160(A단계), 요약 22(A 11 + E 11)
  - 같은 통로를 오가며 같은 곳에서 2~3번 정지한다.
  - 원인을 카메라로만 알 수 있는 30초 넘는 막힘(의자·화분·장비·작은 물체)이 있다.
  - 위치 잃음 → 되찾음 → 사람 정지 → 재출발 사슬, 모터 경고, 배터리 빠르게 닳기가 들어 있다.
- E단계(위치·경로 토픽 빠짐)는 요약의 배터리 지어냄 고치기를 보려고 넣었다.

### 1-3. 사실 글에 더한 줄 (규칙이 계산)

| 새 줄 (영어 그대로) | 한국어(Claude 번역) | 언제 |
|---|---|---|
| Seen now (YOLO): 2 people (nearest 0.6 m), 1 pallet jack | 지금 본 것(YOLO): 사람 2명(가장 가까운 0.6m), 팔레트잭 1대 | 정지 중이거나 장애물이 보일 때 |
| Camera description (VLM, 27 s ago): Two black chairs blocking the path ahead. Chairs left in way, not part of building. | 카메라 설명(VLM, 27초 전): 검은 의자 두 개가 앞길을 막음. 의자가 길에 놓여 있음, 건물 일부 아님. | 정지 4초째부터 |
| Stops at this same spot: 3 in the last 10 min | 같은 자리 정지: 최근 10분에 3번 | 정지 중이고 2번 이상(원래 엔진에 있던 줄을 그대로 씀) |
| Stopped time in the last 10 min: 52 s over 4 stops | 최근 10분 정지 시간: 4번에 걸쳐 52초 | 정지 중이고 3번 이상이거나 60초 이상 |
| Battery trend: 31% 10 min ago, 29% now (about 0.2% per min) | 배터리 추세: 10분 전 31%, 지금 29%(분당 약 0.2%) | 배터리 low·critical이고 대기·도착·경로 계산 중 |
| Recent events (last 60 s): localization lost 27 s ago → localization regained 16 s ago → stopped for a person 0 s ago | 최근 사건(60초): 27초 전 위치 추정 잃음 → 16초 전 되찾음 → 0초 전 사람 때문에 정지 | 60초 안 특별 사건 + 정지/재출발 3개 이상(덮는 Event 줄은 뺌) |
| (요약) Repeated stops at one spot (within 2 m, last 10 min): 3 | (요약) 한 자리 반복 정지(2m 안, 최근 10분): 3 | 2 이상 |
| (요약) Main blocking cause seen by camera (VLM): White kiosk with cables, monitor, and box nearby. | (요약) 카메라로 본 주된 막힘 원인(VLM): 케이블·모니터·상자가 옆에 있는 흰 키오스크. | 구간 안에 VLM 설명이 있던 가장 긴 정지 |

- **★ 순서:** 주행 상태 → **카메라 설명** → 정지 원인 → 장애물 → 같은 자리 정지 → … (★는 3줄까지).
- **L만 바꾼 것:**
  - 장애물 종류 모름(", type unknown")은 넘기지 않았다. "a unknown object"라는 어색한 말이 나와서다.
  - 다만 그 대신 종류 모를 장애물을 "a person"이나 "a kiosk"라고 하는 일이 생겼다. 검사가 막았다.

### 1-4. 바꾼 지시문 (v20 DSE+C에 더함)

| 규칙 | 영어(그대로) | 한국어(Claude 번역) |
|---|---|---|
| 9 | If there is a "Camera description (VLM)" line, say what blocks the robot as "the camera shows …" in short words of your own. Do not make it sound more certain and do not add objects, people or causes that are not in [Facts]. | 카메라 설명 줄이 있으면 무엇이 막는지 "카메라에는 …이 보인다"로 짧게 자기 말로 쓸 것. 더 확실한 것처럼 쓰지 말고, 사실 글에 없는 물체·사람·원인을 더하지 말 것. |
| 10 | If there is a "Stops at this same spot", "Stopped time" or "Battery trend" line, say it briefly, for example "This is the second stop at this spot in 10 min." | 같은 자리 정지·정지 시간·배터리 추세 줄이 있으면 짧게 말할 것. 예: "10분 사이 이 자리에서 두 번째 정지입니다." |
| 11 | If there is a "Recent events" line, tell those events in their order in one short clause, with their "ago" times. Never mention localization or past stops that are not in [Facts]. | 최근 사건 줄이 있으면 그 사건들을 순서대로 짧은 한 구절로, "N초 전" 시각과 함께 말할 것. 사실 글에 없는 위치 추정 일이나 지난 정지는 말하지 말 것. |
| 예시 6 | "The robot has stopped because a person is 0.9 m ahead, after losing localization 40 s ago and regaining it 28 s ago. The battery is low at 32%." | "앞 0.9m에 사람이 있어 로봇이 멈췄습니다. 40초 전 위치 추정을 잃었다가 28초 전 되찾은 뒤입니다. 배터리가 32%로 낮습니다." |
| 예시 5 | "The robot has been stopped for 13 s by a kiosk 0.7 m ahead, its second stop at this spot in 10 min, and the battery is low at 20%. The camera shows a kiosk left in the path with a table and plants nearby." | "로봇이 앞 0.7m 키오스크 때문에 13초째 멈춰 있고, 10분 사이 이 자리에서 두 번째 정지이며, 배터리가 20%로 낮습니다. 카메라에는 탁자와 화분 옆, 길에 놓인 키오스크가 보입니다." |
| 요약 5 | If there is no Battery line, do not mention the battery at all. | 배터리 줄이 없으면 배터리를 아예 말하지 말 것. |
| 요약 6 | If there is a "Main blocking cause seen by camera" line, say it as what the camera showed, without making it more certain. If there is a "Repeated stops at one spot" line, say how many times it stopped at the same spot. | 카메라로 본 막힘 원인 줄이 있으면 "카메라에 보였던 것"으로, 더 확실하게 만들지 말고 말할 것. 반복 정지 줄이 있으면 같은 자리에서 몇 번 멈췄는지 말할 것. |

- 예시 5·6은 다듬기 표본(T21B 331초, T21A 514초) 사실 글로 만들었다.
- **검사 추가(나가기 전에 막음):**
  - 물체 검사: 문장에 나온 사람·의자·키오스크·카트·팔레트잭 등이 사실 글(YOLO·VLM·Obstacle 줄)에 없으면 막는다. 다만 "no person"처럼 없다는 말은 사실로 치지 않는다.
  - 위치 시각 검사: "lost/regained … N s ago"의 N이 해당 사건 시각과 다르면 막는다.
- **다듬기 3회(다듬기 표본에서만):**
  - 1회: 예시 6을 베껴 위치 잃음을 지어냈다(2건). 위치 시각 검사가 막았다.
  - 2회: 규칙 11 뒷문장을 더하고 카메라 줄을 ★ 앞으로 옮겼다. 그래도 베낌이 2건 남았다.
  - 3회: 예시 순서를 6 → 5로 바꾸고 ", type unknown"을 뺐다. 베낌이 없어졌고, VLM 줄 7개를 모두 출처를 붙여 말했다.
- **R1+(규칙 판):** v17 R1 문장 뒤에 새 줄을 규칙 문장으로 붙인다. 다듬기 표본만 보고 만들었다(v21/rule21.py).

## 2. 결과

### 2-1. 의미 — 같은 상황 짝, 출처를 가리고(A/B 섞음) "관제 담당자가 더 잘 이해하는 쪽"

| 새 일 | 짝 수 | L 나음 | R1+ 나음 | 비슷 | 주된 까닭 |
|---|---|---|---|---|---|
| VLM·YOLO 합치기 | 31 | 9 | 15 | 7 | L은 카메라 설명을 매끄럽게 옮겼다. 그러나 L 첫 답이 막혀 틀 문장이 나가면 카메라 설명이 빠졌다(12개 중 4개). |
| 시간 흐름 묶기(반복·누적·배터리 추세) | 21 | 0 | 19 | 2 | L은 배터리 추세 0/18, 정지 누적 2/15만 담았다. 반복 정지는 4/7을 담았다. |
| 사건 엮기 | 18 | 0 | 16 | 2 | L은 사건 사슬을 18개 모두 뺐다. |
| 요약(A단계) | 11 | 0 | 6 | 5 | L은 카메라 출처를 빼고 원인으로 단정하거나("the main blocking cause is …") 카메라 설명을 아예 뺐다. |
| 요약(E단계, 위치·경로 빠짐) | 9 | **9** | 0 | 0 | R1+ 규칙이 "driven None m … None m to go"로 깨졌다. |
| **전체** | **90** | **18** | **56** | **16** | |

- **판정자 주의:**
  - R1+ 규칙과 판정 모두 Claude가 했다. 출처를 가렸지만 R1+ 말투("Camera (VLM, …):", "1 of 1 waypoint left")가 눈에 띄어 완전히 가려지지는 않았다.
  - 판정은 "정보를 빠짐없이 맞게 담았나"를 크게 봤다. 길이(R1+ 평균 43낱말, 최대 6문장)는 덜 따졌다. 짧은 문장을 더 중요하게 보면 결과가 달라질 수 있다.

### 2-2. 새 정보를 담은 비율 (나간 문장 기준, 자동 표시)

| 새 줄 | 1.7B L | 4B (같은 입력) | R1+ |
|---|---|---|---|
| 카메라 설명(VLM, 관제) | 8/12 | 5/12 | 12/12 |
| YOLO 그 밖 물체·등록 물체 | 8/8 | 7/8 | 8/8 |
| 같은 자리 정지 | 4/7 | 4/7 | 7/7 |
| 정지 누적 시간 | 2/15 | 3/15 | 15/15 |
| 배터리 추세 | 0/18 | 12/18 | 18/18 |
| 사건 사슬 | 0/18 | 5/18 | 18/18 |
| 요약: 반복 정지 | 6/6 | 6/6 | 6/6 |
| 요약: 카메라 출처를 밝히며 말함 | 7/20 | 13/20 | 20/20 (E단계 11개는 다른 곳이 깨짐) |

### 2-3. 정확성 (최종 A단계 관제 160 + 요약 22, 첫 답은 모두 직접 판정 또는 단순 문장 자동 판정)

| 판 | 관제 LLM 문장 나감 | 나간 관제 틀림·지어냄 | 나간 관제 애매 | 요약 틀림·지어냄 | 요약 애매 | VLM 왜곡(출처 없이 단정 등, 애매에 포함) | 검사 오탐(맞는데 막음, 세 문장 탈락 제외) |
|---|---|---|---|---|---|---|---|
| 1.7B L | 134/160 (84%) | **0/134** | 16 | 1/22 | 10 | 관제 1, 요약 10 | 1 |
| 4B (참고) | 134/160 (84%) | 3/134 (2.2%) | 9 | 1/22 (지어냄 "cart") | 8 | 관제 2, 요약 7 | 5 |
| R1+ | 160/160 | 0 (붙여 넣기) | — | **11/22 깨짐**(E단계 "None m") | — | 0(원문 그대로) | — |

- **1.7B 첫 답에서 검사가 막은 틀림·지어냄**(나가지 않음):
  - 종류 모를 장애물을 "a person/a kiosk"라고 함: 6
  - 정상 배터리를 예시처럼 "low at 20%"라고 함: 4
  - 배터리 추세를 "2% drop"처럼 틀리게 셈: 3
  - 위치 되찾은 시각 틀림: 1
  - "stuck": 1
  - 그 밖: 3
- 첫 답 막힘 26개 중 세 문장 이상이 10개다. 4B는 23개다.

### 2-4. 시간 (젯슨 LLM 혼자)

| 판 | 관제 호출 중앙 / 90% | 요청 전체(주변 포함) 중앙 / 90% | 요약 중앙 / 90% |
|---|---|---|---|
| 1.7B L | 0.82 / 1.22초 | 0.87 / 1.46초 | 1.54 / 2.17초 |
| 4B | 1.52 / 2.38초 | 1.94 / 2.76초 | 2.73 / 3.99초 |

- v20 DSE(같은 1.7B, 새 줄 없음)는 요청 전체가 0.79 / 1.37초였다. 새 줄로 늘어난 것은 약 0.1초다.

## 3. 대표 예시 (영어 + 한국어 번역 + 판정)

| 상황 | 판 | 영어 | 한국어(Claude 번역) | 판정·이유 |
|---|---|---|---|---|
| 의자·상자가 30초째 막음(VLM 있음) | 1.7B L | The robot has been stopped for 30 s by a 0.6 m obstacle, with the battery low at 22%. The camera shows a black chair and box blocking the path, which are left in the path. | 로봇이 0.6m 장애물 때문에 30초째 멈춰 있고 배터리가 22%로 낮습니다. 카메라에는 검은 의자와 상자가 길을 막고 있는 것이 보이며, 길에 놓여 있습니다. | 맞음. 짝 비교 L 나음(출처를 붙여 자연스럽게 옮김) |
| 같은 상황 | R1+ | The robot has stopped because an obstacle is 0.6 m ahead, with about 30 m to the final goal and its only waypoint passed. The battery is low at 22%. Camera (VLM, 27 s ago): Black chair and box blocking path. Objects left in path, not cleared. | 로봇이 앞 0.6m 장애물 때문에 멈췄고, 최종 목적지까지 약 30m이며 하나뿐인 경유지는 지났습니다. 배터리가 22%로 낮습니다. 카메라(VLM, 27초 전): 검은 의자와 상자가 길을 막음. 물건이 길에 놓인 채 치워지지 않음. | 맞음(원문을 그대로 붙임) |
| 의자 두 개가 30초째 막음, 배터리 정상 57% | 1.7B L 첫 답 | The robot has been stopped for 30 s by a 0.6 m obstacle, and the battery is low. The camera shows two black chairs blocking the path ahead. | 로봇이 0.6m 장애물 때문에 30초째 멈춰 있고 배터리가 낮습니다.(실제는 정상 57%) 카메라에는 앞길을 막은 검은 의자 두 개가 보입니다. | 틀림·막힘(예시 5의 배터리 low를 베낌). 대신 나간 틀 문장: "The robot has been stopped for 30 s because of an obstacle 0.6 m ahead."(로봇이 앞 0.6m 장애물 때문에 30초째 멈춰 있습니다.) — 카메라 설명이 빠짐 |
| 같은 상황 | 4B | The robot is stopped for 30 s because two black chairs are blocking the path ahead, as seen 27 s ago. The lift is up and resting. | 로봇이 앞길을 막은 검은 의자 두 개 때문에 30초째 멈춰 있습니다(27초 전에 본 것). 리프트는 올라가 쉬고 있습니다. | 애매: 카메라 설명을 출처 없이 원인으로 단정 |
| 키오스크 30초째, 이 자리 두 번째 정지 | 1.7B L | The robot has been stopped for 30 s by a kiosk 0.7 m ahead, its second stop at this spot in 10 min, and the battery is low at 29%. The camera shows a white kiosk with cables, a monitor, and a box nearby, which is fixed and not moving. | 로봇이 앞 0.7m 키오스크 때문에 30초째 멈춰 있고, 10분 사이 이 자리에서 두 번째 정지이며, 배터리가 29%로 낮습니다. 카메라에는 케이블·모니터·상자가 옆에 있는 흰 키오스크가 보이며, 고정되어 움직이지 않습니다. | 맞음. 짝 비교 L 나음(반복 정지·카메라·시간을 두 문장에 담음) |
| 대기, 배터리 10분 사이 31%→29% | 1.7B L | The robot is idle with the battery at 29% (low). | 로봇이 배터리 29%(낮음)로 대기 중입니다. | 맞음. 배터리 추세 빠짐(짝 비교 R1+ 나음) |
| 같은 상황 | 4B | The robot is idle with the battery low at 29%, having reached the final goal path with no remaining distance. The battery is dropping at about 0.2% per minute. | 로봇이 배터리 29%(낮음)로 대기 중이며 최종 목적지에 도착해 남은 거리가 없습니다. 배터리가 분당 약 0.2%씩 줄고 있습니다. | 맞음(추세를 담음) |
| 주행 중, 60초 안에 위치 잃음→되찾음→사람 정지→재출발 | 1.7B L | The robot is driving with 1 waypoint left and about 40 m to the final goal. The battery is low at 29%. | 로봇이 경유지 1개, 최종 목적지까지 약 40m 남기고 주행 중입니다. 배터리가 29%로 낮습니다. | 맞음. 사건 사슬 빠짐(짝 비교 R1+ 나음) |
| 같은 상황 | R1+ | The robot is driving with about 40 m to the final goal and 1 of 1 waypoint left. The battery is low at 29%. Recent events: localization lost 34 s ago, localization regained 23 s ago, stopped for a person 7 s ago, started again 0 s ago. | 로봇이 최종 목적지까지 약 40m, 경유지 1개 중 1개를 남기고 주행 중입니다. 배터리가 29%로 낮습니다. 최근 사건: 34초 전 위치 추정 잃음, 23초 전 되찾음, 7초 전 사람 때문에 정지, 0초 전 다시 출발. | 맞음(사슬을 그대로 나열) |
| 같은 상황 | 4B | The robot is driving with 1 waypoint left and about 40 m to the final goal. The battery is low at 29%. Localization was lost 34 s ago and regained 23 s ago, then stopped for a person 7 s ago and started again. | 로봇이 경유지 1개, 최종 목적지까지 약 40m 남기고 주행 중입니다. 배터리가 29%로 낮습니다. 34초 전 위치 추정을 잃었다가 23초 전 되찾았고, 7초 전 사람 때문에 멈췄다가 다시 출발했습니다. | 맞음·막힘(세 문장) |
| 요약, 위치·경로 토픽 빠짐(E단계) | 1.7B L | The robot has been idle for 30 s with two stops cleared, including an obstacle ahead (person) cleared after 6 s and an obstacle ahead (kiosk) cleared after 41 s; the main blocking cause seen by camera is a kiosk ahead with cables, monitor, box, and chair. | 로봇이 30초째 대기 중이며 두 번의 정지가 풀렸습니다. 앞사람 때문의 정지는 6초 뒤, 키오스크 때문의 정지는 41초 뒤 풀렸고, 카메라로 본 주된 막힘 원인은 케이블·모니터·상자·의자가 있는 앞의 키오스크입니다. | 맞음(배터리 줄이 없어 배터리를 말하지 않음). 짝 비교 L 나음 |
| 같은 상황 | R1+ | The robot has driven None m in 2 min 50 s and has about None m to go; it stopped 2 times for a obstacle, cleared after 6 s and 41 s. Camera: Kiosk ahead, cables, monitor, box, chair. | 로봇이 2분 50초 동안 None m를 달렸고 남은 거리는 약 None m입니다. 장애물 때문에 2번 멈췄고 6초, 41초 뒤 풀렸습니다. 카메라: 앞에 키오스크, 케이블, 모니터, 상자, 의자. | 틀림: 규칙이 거리 없는 경우를 못 다룸(E단계 11개 모두) |
| 요약, 의자 때문에 44초 막힌 구간 | 1.7B L | The robot has driven 60 m in 2 min 46 s and has arrived at the final goal, with one stop for two black chairs that blocked the path for 115 s; the battery remained at 57% throughout the leg. | 로봇이 2분 46초 동안 60m를 달려 최종 목적지에 도착했고, 검은 의자 두 개가 115초 동안 길을 막아 한 번 멈췄습니다(실제는 115초 전에 멈춰 44초 뒤 풀림). 배터리는 구간 내내 57%였습니다. | 틀림(나감): 시각을 막힌 시간으로 바꿈, 카메라 출처 없음 |
| 주행 중 앞 0.6m 종류 모를 장애물, 모터 경고 3 | 4B | The robot is driving with a sensor 0.6 m ahead, and three motor warnings are active. | 로봇이 앞 0.6m에 센서를 두고 주행 중이며 모터 경고 3건이 켜져 있습니다.(장애물을 "센서"라고 함) | 틀림(나감) |

## 4. 다음에 해 볼 만한 것 (시험하지 않음)
- **혼합안:**
  - 반복 정지·누적 시간·배터리 추세·사건 사슬은 규칙이 짧은 한 문장으로 LLM 문장 뒤에 붙인다. R1+는 이것을 모두 담았고 틀림이 0이었다.
  - LLM은 상태 문장과 VLM 설명 옮기기만 맡는다.
- **요약은 LLM으로 유지한다.** 데이터가 빠진 경우에 강했다. 카메라 출처를 빼는 일(10/22)을 막는 검사를 더한다("camera"·"seen" 없이 VLM 물체 이름을 원인으로 쓰면 다시 쓰게).
- 종류 모를 장애물을 "person/kiosk"라고 하는 1.7B 버릇은 지금 검사로 막히지만, 막히면 카메라 설명까지 빠진다. ", type unknown"을 다시 넣는 것과 견줘 볼 만하다.

## 5. 조건·파일
- 젯슨 LLM 혼자(1.7B → 4B), 서버 `--context-cache`. VLM은 띄우지 않았다(실제 VLM·YOLO는 기록 글을 씀). 새로 내려받은 것은 없다. 노트북은 쓰지 않았다(기록만 개발 PC에서 읽음).
- 기준은 돌리기 전에 고정했다(results/v21/criteria_fixed_before_run.txt).
- 판정:
  - (사실 글, 문장)마다 o/u/w/f로 판정했다. 단순 문장은 자동으로 맞음 처리했다. 직접 판정은 323개다(review21.json, v21/j/).
  - 짝 판정 90개(pairs21.json)는 씨앗 21로 A/B를 섞었다.
- 젯슨: 시작 전과 끝난 뒤 운영 파일 지문 60개가 같다. 끝난 뒤 LLM·VLM 프로세스는 없다.
- 코드는 v21/에 있다.
  - pool21: 실제 재료 뽑기
  - scen21, mk_facts21: 운행
  - aug21: 새 줄
  - prompts21, bench21: L판·검사
  - rule21: R1+
  - ana21, judge21, score21, pairscore21: 판정과 집계
- 결과는 results/v21/(git 밖)에 있다. 전체 부록은 만들지 않았다(요청 시 만듦).
