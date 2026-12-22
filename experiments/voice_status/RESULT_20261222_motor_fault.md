# 12/22 모터 고장·이상 동작 감지와 안내

- 사용자: "모터 상태등을 파악해서 고장이나 이상 동작을 감지해서 멘트하는거도 추가해야할거같음" → 설계 보고 뒤 "ㅇㅇ 진행해". 406bdf3 위.
- 받는 것: 지금 받는 `/amr_motor_state`뿐(applied·actual = [왼, 오] rpm). 새 입력 토픽 없음. 주행·제어 쪽 코드는 손대지 않음.

## 결론
| 항목 | 결과 |
|---|---|
| 가짜 입력 시험 | 새 12개 통과. 한쪽 0·둘 다 0·명령 없이 돎·고장 글 16가지·건너뛰는 때 10가지·오탐 없음 4가지(출발 가속·감속·제자리 회전·한쪽 목표 작음)·"True" 안 나옴·LLM 지킴 |
| 녹화 8개 다시 돌리기 | 새 모터 안내 **0건**(주변·관제), 기존 안내·관제 문장 406bdf3과 **모두 같음** |
| 가짜 고장 21개 LLM | 추정 켬: 21개 중 11개 통과, 그중 틀린 추정 1·사실을 추정으로 1 → **추정 끔을 기본으로**. 추정 끔: 21개 중 20개 통과 |
| 시험 전부 | amr_status_voice 118 통과·1 건너뜀, amr_voice_tts 3 통과 |

## 바뀐 것
| 파일 | 내용 |
|---|---|
| amr_status_voice/motor_watch.py(새) | 감지 규칙, 고장 글 → 종류·쪽, 확정 문장(영·한), LLM 2단계 사실 글·지시문·지킴 검사 |
| amr_status_voice/core.py | 사실에 `motor_fault_info`·`motor_issue`, 관제 확정 문장이 맨 먼저, 주변 `motor_abnormal`(우선 1, 한 번), 모터 사건이 바뀌면 상태가 바뀐 것(앞 LLM 문장이 남지 않게), 관제 2단계 LLM |
| engine_v6/v6/facts6.py(+ experiments 복사본) | `fault` 참이면 글을 `fault_reason`·`first_error`·`last_error`에서(없으면 'fault') — "모터 오류(True)" 없앰 |
| node.py, tools/replay_bag.py | 새 주변 안내는 끊어 말하기를 다시 걸지 않음(이미 두 마디), 재생 결과에 `motor_llm` |
| config/status_voice_amr01.yaml·amr02.yaml | `motor_check.*` 값(아래) |
| amr_voice_tts/tools/make_prewarm.py, config/prewarm_ko.txt | "로봇이 정상으로 움직이지 않습니다. 로봇에서 떨어져 주세요." 추가(46문장) |
| test/test_motor_watch_1222.py(새), README | 시험 12개, 설명 |
| experiments/voice_status/motor_fault/ | LLM 시험 도구·결과(eval_results.json), 녹화 8개 재생 결과 |

## 감지 규칙과 설정(`motor_check.*`, 두 yaml에 넣음)
| 키 | 값 | 뜻 |
|---|---|---|
| cmd_rpm | 100 | 명령이 있다고 보는 목표 |
| still_rpm | 10 | 안 돈다고 보는 실제 |
| follow_rpm | 50 | 한쪽만 안 돎에서 다른 쪽이 따라간다고 보는 실제 |
| stall_s | 1.0 | 바퀴 안 돎(두 바퀴·한쪽)이 이어져야 하는 초 |
| spin_rpm | 50 | 명령 없이 돎에서 실제 |
| spin_s | 2.0 | 명령 없이 돎이 이어져야 하는 초 |
| clear_s | 1.0 | 조건이 이만큼 풀려 있어야 이상을 지움 |
| reannounce_s | 60 | 같은 종류는 지운 뒤 이 초 안에 다시 잡혀도 주변 안내 안 함 |
| stale_s | 1.0 | 모터 신호가 이보다 오래되면 판단 안 함 |
| llm_rewrite | true | 관제 2단계 LLM |
| llm_guess | **false** | 추정 원인 덧붙이기(아래 시험으로 끔) |
| llm_delay_s | 2.0 | 확정 문장 뒤 LLM을 부르기까지 |
| llm_timeout_s | 15 | 사건부터 이보다 늦은 LLM 답은 버림 |

- 두 바퀴 다 안 돎: 두 바퀴 목표 ≥100rpm·실제 <10rpm 1초. 한쪽만: 한쪽이 그렇고 다른 쪽 실제 ≥50rpm(목표가 100 아래인 쪽은 판단에서 뺌). 명령 없이 돎: 두 바퀴 목표 0·어느 쪽이든 실제 ≥50rpm 2초.
- 건너뛰는 때: 장애물·비상정지·명령 끊김 고장 정지·모터 고장 정지 이유가 살아 있음, `fault` 참, `timeout_latched`·`WATCHDOG_TIMEOUT`, `encoder_enabled` 거짓, applied·actual 없음, 모터 신호 1초 넘게 끊김. `encoder_enabled` 키가 없는 AMR-02는 actual이 한 번이라도 바뀐 뒤부터.

## 안내
| 경우 | 주변(틀, 우선 1, 한 번) | 관제 확정 문장(풀릴 때까지) |
|---|---|---|
| 고장(fault 참) | 예전 그대로 "The robot has a motor fault, please keep away from it." (모터 오류가 생겼으니 로봇에서 떨어져 주세요.) | 고장 글 표(아래) |
| 두 바퀴 다 안 돎 | "The robot is not moving normally, please keep away from it." (로봇이 정상으로 움직이지 않습니다. 로봇에서 떨어져 주세요.) | The wheels are not turning although there is a drive command. Check the motor power and the motor driver. (주행 명령이 있는데 바퀴가 돌지 않습니다. 모터 전원과 구동기를 확인하세요.) |
| 한쪽만 안 돎 | 위와 같음 | Only the left wheel is not turning. Check the left motor connection. (왼쪽 바퀴만 돌지 않습니다. 왼쪽 모터 연결을 확인하세요.) |
| 명령 없이 돎 | 위와 같음 | The wheels are turning without a drive command. Press the emergency stop and check the motor driver. (명령이 없는데 바퀴가 돌고 있습니다. 비상정지를 누르고 구동기를 확인하세요.) |

고장 글 표(Node 1 = 왼쪽, 2 = 오른쪽, 한국어 관제)
| 받은 글 | 관제 |
|---|---|
| Node N Heartbeat stale · TPDO1 stale | 왼쪽 모터 응답이 끊겨 멈췄습니다. 왼쪽 모터 통신선과 전원을 확인하세요. |
| EMCY | 오른쪽 모터 구동기가 비상 신호(EMCY)를 보내 멈췄습니다. 오른쪽 모터 구동기를 확인하세요. |
| TPDO1 vendor fault | 왼쪽 모터 구동기가 고장을 알려 멈췄습니다. 왼쪽 모터 구동기를 확인하세요. |
| drive not NMT Operational | 모터 구동기가 동작 상태가 아니어서 멈췄습니다. 모터 구동기 전원과 통신을 확인하세요. |
| STOP verification timeout | 정지 확인이 제때 끝나지 않아 멈췄습니다. 바퀴와 모터 구동기를 확인하세요. |
| RPDO zero stop: actual RPM verification timeout | 정지 명령 뒤 바퀴 속도 확인이 끝나지 않아 멈췄습니다. 엔코더와 모터 구동기를 확인하세요. |
| serial RX·framing backlog | 모터 통신 데이터가 밀려 멈췄습니다. 모터 통신선과 바퀴 프로그램을 확인하세요. |
| unexpected external CAN command or command echo | 다른 곳에서 모터 명령이 들어와 멈췄습니다. 모터에 명령을 보내는 다른 프로그램이 있는지 확인하세요. |
| Node N error code 0x…, motor_error_codes | 오른쪽 모터 구동기 오류(코드 0x7500)로 멈췄습니다. 모터 구동기 설명서에서 코드를 확인하세요.(코드 뜻은 지어내지 않음) |
| Node N fault during Enable | 왼쪽 모터를 켜는 중 고장이 나 멈췄습니다. 왼쪽 모터 구동기를 확인하세요. |
| 표에 없는 글 | 모터 오류(받은 글 그대로)로 멈췄습니다. 모터 구동기를 확인하세요. |
| 글 없음(AMR-02) | 모터 오류가 생겨 멈췄습니다. 원인은 받지 못했습니다. |
| 앞서 경고(AMR-01 last_ack_warning 등) | 위 문장 뒤에 "앞서 왼쪽 모터 응답 경고가 있었습니다." |

## 2. 녹화 8개 다시 돌리기(틀, 406bdf3과 비교)
| 녹화 | 주변 | 관제 | 새 모터 안내 | 조건이 가장 길게 이어진 것(기준) |
|---|---|---|---|---|
| 원격 수동 조작 1216 | 같음 | 같음 | 0 | — |
| 원격 수동 조작 1529 | 같음 | 같음 | 0 | 명령 없이 돎 0.6초(2초), 두 바퀴 0.1초(1초) |
| 원격 수동 조작 1405 | 같음 | 같음 | 0 | 명령 없이 돎 0.6초(2초) |
| 고장 3개 | 같음 | 같음 | 0 | 없음(감시 시간 초과·고장 정지로 건너뜀) |
| 자율주행 1218 | 같음 | 같음 | 0 | 명령 없이 돎 0.8초(감속, 2초) |
| 자율주행 1221 | 같음 | 같음 | 0 | 명령 없이 돎 0.1초 |

- 원격 수동 조작 녹화는 처음 actual이 안 바뀌는 동안(64·261회 판단)은 건너뜀(AMR-02 규칙). 한쪽만 안 돎은 8개 모두 0번.

## 3. 가짜 고장 21개(개발 PC Qwen3-4B, 결과 motor_fault/eval_results.json)
- 0초에 확정 문장이 나가고, LLM 문장은 사건 뒤 3.0~4.0초에 나옴(LLM 0.95~1.95초).
- 한국어는 노드처럼 ft3 번역(번역 검사에 걸리면 확정 한국어).

| 설정 | 통과 | 지킴에 걸려 확정 문장으로 | 통과한 것 중 문제 |
|---|---|---|---|
| 추정 켬 | 11/21 | 10(사실 빠짐 5: "바퀴가 명령에 응답하지 않음"으로 바꿈 3 등, 사실을 추정으로 4, 비상정지 빠짐 1) | 틀린 추정 1(명령 없이 돎인데 "바퀴 프로그램이 명령을 보낸 것으로 보입니다" — 명령 0과 반대), 사실을 추정으로 1 |
| 추정 끔(기본) | 20/21 | 1(글 없는 고장에서 "모터 오류"가 빠짐) | 영어는 사실과 맞음. 번역 검사 통과 17개 중 한국어 뜻이 틀린 것 약 4 |

- 처음 검사(사실이 추정 문장 안에만 있어도 통과)로는 추정 켬 16/21 통과에 틀린 추정 2·사실을 추정으로 3 → 검사 2개를 더함(확정 사실은 추정 문장 밖에, 명령 없이 돎은 비상정지 꼭).
- 추정 끔 예(한쪽 안 돎, 주행 7초 뒤): "The robot was driving and, 7 seconds after starting, only the left wheel stopped turning while the right wheel worked normally. Check the left motor connection." (로봇이 주행 중이며 출발 7초 뒤, 오른쪽 바퀴가 정상적으로 움직이는 동안 왼쪽 바퀴만 멈췄습니다. 왼쪽 모터 연결을 확인하십시오.)
- 한국어 번역이 틀린 예: "Wheels are not turning although drive command is active." → "주행 명령이 아직 켜지지 않았습니다."(반대 뜻), "Motor communication data backed up" → "모터 통신 정보가 뒤로 풀려".

## 못 한 것·정해야 할 것
1. LLM 관제 문장의 한국어: ft3 번역이 17개 중 약 4개에서 뜻을 틀림(반대 뜻 1). 지금은 번역 검사를 통과하면 그대로 나감. 모터 사건만 한국어는 확정 문장으로 두고 영어만 LLM 문장으로 할지 정해야 함.
2. 값(100·10·50rpm, 1·2초)은 녹화 8개 정상 주행에서 잰 것으로 정함. 실제 고장 녹화가 없어 진짜 고장에서 잡히는지는 가짜 입력으로만 확인.
3. writer4 고장 낱말 검사는 넓히지 않음: 모터 사건 중에는 보통 관제 LLM을 부르지 않고(확정 문장), 2단계 LLM은 motor_watch.check_llm으로 따로 검사.
4. AMR-02는 고장 글이 없어 늘 "원인은 받지 못했습니다". 경고 수·글도 없음(녹화 키 기준).
5. 장비 시험 안 함(지시대로).
