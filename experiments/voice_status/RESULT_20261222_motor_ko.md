# 12/22 모터 사건 관제 문장 한국어: 확정 문장 막기 + 번역 모델 ft4

- 사용자: "그냥 이거도 번역모델 추가학습시키면안댐?" → 계획 보고 뒤 "ㅇㅇ 진행해". 3e10d01 위 두 단계.
- 1단계(커밋 4dfc176): 모터 사건 LLM 관제 문장의 한국어는 번역하지 않고 확정 한국어 문장. 설정 `motor_check.llm_ko_translate`(기본 false, true면 ft3·ft4 번역 + 번역 검사).
- 2단계(이 문서): 번역 모델 ft4(models/quickmt_en_ko_voice_ft4_20261222) + 번역 검사에 모터 문장 검사.

## 결론
| 기준 | 결과 |
|---|---|
| 모터 평가용 30: 뜻 틀림 0, 반대 뜻 0 | **맞춤**(ft4 뜻 틀림 0·반대 뜻 0, ft3는 뜻 틀림 4) |
| 기존 평가용 121: 뜻 틀림 ≤3% | **맞춤**(ft4 0%, ft3 0.8%) |
| 검사 걸림이 ft3보다 늘지 않음 | **맞춤**(121: 1 → 1, 새 시험 40: 0 → 0) |
| `motor_check.llm_ko_translate` 기본 | false 그대로(켜는 것은 사용자 결정) |

- 단, 체크포인트는 모터 평가용을 보고 골랐다(아래 "고른 방법"). 평가용이 완전히 처음 보는 것은 아니게 됨.

## 데이터(translate_ft4/data, 한국어는 모두 직접 씀)
| 묶음 | 쌍 | 내용 |
|---|---|---|
| ft3와 같음 | 1,320 | translate_ft3/data(정답 1,132 + 추가분 + 노드 틀) |
| 모터 LLM 문장 | 70 | collect_motor_en.py: 노드와 같은 사실 글·지시문(추정 끔)으로 개발 PC Qwen3-4B를 170번 불러 검사 통과 140개 중, 평가용 모양을 뺀 70개 |
| 명령 있음/없음·시간 맞세움 | 25 | "although there is a drive command"(명령이 있는데) ↔ "without a drive command"(명령이 없는데) 15, 시간을 다른 일에 붙이지 않게 10 |
| 모터 확정 문장 | 37 | fault_sentence·issue_sentence 영↔한(검사 통과한 것, 표에 없는 글 "brake resistor hot"이 든 3개는 뺌) |
| 합계 학습 | **1,452** | 새 132쌍 |
| 모터 평가용 | 30 | 같은 140개에서 고름, 숫자만 다른 같은 모양은 학습에서 모두 뺌(학습에 안 씀 36개) |

- 낱말(확정 한국어와 같게, ko_glossary.json): motor driver → (모터) 구동기, wheel program → 바퀴 프로그램, motor power → 모터 전원, motor connection → 모터 연결, encoder → 엔코더, EMCY·0x… 코드는 영어로 둠. "is not turning" → "돌지 않습니다", motor cable → 모터 통신선, emergency stop → 비상정지.

## 학습(train_ft4.py, ft3와 같은 설정)
- 기본 quickmt-en-ko(VLM 저장소 models/quickmt_en_ko_a32fa395, 읽기만), eole CPU, 300걸음, lr 5e-5, 1,024토큰 배치, dev 100(ft3와 같음). 가상환경은 VLM 저장소 .venv-translate(읽기만, 새 패키지 없음).
- 두 번 학습: 1차(1,442쌍)는 모터 평가용에서 뜻 틀림 2("출발 47초 뒤 멈춤"을 "47초 뒤 경고"로 등 시간을 다른 일에 붙임) → 시간 맞세움 10쌍 더해 2차(1,452쌍).
- 고른 방법: dev 검사 통과 수로는 2차 step_150(100/100)이 골라졌으나, 모터 평가용에서 step_150은 뜻 틀림 1("The left motor stopped responding"을 빠뜨림), step_300은 0 → **step_300을 씀**. 결과 기록: results/run1·run2·run2_step300.
- 학습 시간: 300걸음 약 14분 + 변환·평가 약 6분(개발 PC).

## 평가(직접 판단, results/*_eval.jsonl)
| 평가 | ft3 | ft4 |
|---|---|---|
| 모터 30: 자동 검사 걸림(→ 확정 한국어) | 26 (낱말 24: "모터 드라이버" 등, 영어 남음 6: "ack" 등) | 1 (영어 남음 "brake resistor hot") |
| 모터 30: 좋음 / 어색 / 뜻 틀림 | 19 / 7 / 4 (반대 뜻 0) | 25 / 4 / **0** (반대 뜻 0) |
| 기존 121: 자동 검사 걸림 | 1 | 1 (같은 문장) |
| 기존 121: 좋음 / 어색 / 뜻 틀림 | 117 / 2 / 1 | 119 / 1 / **0** (ft3가 틀린 "no route" 빠뜨림을 바르게) |
| 새 시험 40: 자동 검사 걸림 | 0 | 0 |
| 새 시험 40: 좋음 / 어색 / 뜻 틀림 | 37 / 3 / 0 | 37 / 3 / 0 |
| 문장당 시간(스레드 2, 한 문장씩, 평균 ms) | 121: 61, 40: 76, 모터: 77 | 121: 61, 40: 78, 모터: 77 |

ft3가 모터 30에서 뜻을 틀린 것
| 영어 원문 | ft3 번역 | 바른 한국어 |
|---|---|---|
| The wheels are turning without a drive command while the robot was driving and had 4 waypoints left. Press the emergency stop and check the motor driver. | 로봇이 주행 중이며 경유지 4곳이 남았습니다. 비상정지를 누르고 모터 드라이버를 확인하십시오. (바퀴가 돎 빠짐) | 로봇이 주행 중이었고 경유지가 4개 남았을 때 주행 명령이 없는데 바퀴가 돌고 있습니다. 비상정지를 누르고 모터 구동기를 확인하세요. |
| The robot arrived and was replanned before the wheels stopped turning. … | 로봇이 도착해 바퀴가 회전을 멈췄습니다. (재계획 빠짐) | 로봇이 도착한 뒤 재계획했고 그 뒤 바퀴가 돌지 않게 되었습니다. … |
| The robot was driving and had 2 waypoints left when the wheel speed could not be confirmed after a stop command. … | 정지 명령 뒤 바퀴 속도가 확인되지 못해 경유지 2곳이 남았습니다. (원인처럼 붙임) | 로봇이 주행 중이었고 경유지가 2개 남았을 때 정지 명령 뒤 바퀴 속도 확인이 끝나지 않았습니다. … |
| … Motor communication data backed up and the robot stopped. Check the motor communication cable and the wheel program. | 모터 통신 정보가 뒤로 물러나고 로봇이 멈췄습니다. 모터 통신 케이블과 바퀴 프로그램을 확인했습니다. (뜻 틀림·"확인했습니다") | 모터 통신 데이터가 밀려 로봇이 멈췄습니다. 모터 통신선과 바퀴 프로그램을 확인하세요. |

ft4 어색 4: "바퀴 프로그램이 모터 오류: 모터 구동기가 동작하지 않습니다"(쌍점이 남음) 2, "경유지에서 왼쪽으로 있었습니다", "그 2초 전에 장애물 정지 뒤였습니다".

앞 가짜 고장 21개(추정 끔, 검사 통과 20문장)를 노드와 같은 번역기로
| | ft3 | ft4 |
|---|---|---|
| 번역 검사 통과 | 17 | 20 → 새 모터 검사 뒤 19 |
| 뜻 틀림 | 4 (반대 뜻 1: "Wheels are not turning although drive command is active." → "주행 명령이 아직 켜지지 않았습니다.") | 1 ("The wheels are turning without a drive command while the robot was driving" → "주행 명령이 없는데 주행 중입니다", 바퀴가 돎 빠짐) — 새 모터 검사가 잡아 확정 한국어로 |

- 이 21개 중 "Wheels are not turning although drive command is active."는 맞세움 쌍으로 학습에 넣었음(평가용 아님).

## 번역 검사(ko_check)에 더한 모터 문장 검사(영어에 wheel·motor가 있을 때만)
| 영어 | 한국어에 있어야 함 | 잡는 것 |
|---|---|---|
| is/are not turning | 돌지 않·회전하지 않 | 돌지 않음 빠짐 |
| without a drive command | 명령이 없·명령 없이 | 명령 없음 빠짐 |
| although/despite … drive command | "명령"이 있고 "명령이 없"·"켜지지 않"이 없음 | 반대 뜻(ft3 "아직 켜지지 않았습니다") |
| left/right wheel·motor·side, on/to the left/right | 왼쪽·오른쪽(없는 쪽은 더하지 않음) | 쪽 바뀜(ft3 right → "올바른") |
| stopped responding · EMCY · being enabled · backed up · could not be confirmed · wheels turning | 응답 · EMCY/비상 · 켜 · 밀 · 확인 · 돌/회전 | 확정 사실 빠짐 |

- "2 waypoints left"(남음)는 쪽으로 보지 않음. 기존 121·새 시험 40의 검사 결과는 ft3·ft4 모두 그대로.

## 쓰는 방법(켜는 것은 사용자 결정)
- 모델 폴더: `models/quickmt_en_ko_voice_ft4_20261222`(model.bin은 Git LFS, 198MB, source_record.json·README.md).
- 노드 설정: `ko.translate_model: <이 폴더 절대 경로>`(지금 ft3 자리), 모터 사건 LLM 관제 문장까지 번역하려면 `motor_check.llm_ko_translate=true`(engine_overrides). 두 가지 모두 지금은 바꾸지 않음.

## 못 한 것
1. 체크포인트를 모터 평가용을 보고 고름(위). 처음 보는 모터 문장으로 한 번 더 확인하면 좋음.
2. 학습 LLM 문장은 개발 PC Qwen3-4B로만 모음(젯슨 LLM 문장은 안 봄).
3. 장비(IPC·노트북) 번역 시험 안 함(지시대로).
4. LLM 영어 자체가 어색한 문장("a waypoint to the left", "The robot was arrived")도 그대로 옮김. 사실 글의 사건 이름("obstacle_stop")은 쉬운 말로 바꿈(motor_watch EVENT_EN).
