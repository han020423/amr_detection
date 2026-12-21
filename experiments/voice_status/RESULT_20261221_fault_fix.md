# 12/21 제어팀 고장 상황 bag 고칠 거리 구현(사용자 "ㅇㅇ 진행해")

- 바탕: RESULT_20261221_fault_bags.md의 고칠 거리 6개와 안내 제안(사용자 확정), 4412a47 위.
- 설정: AMR-01 설정(status_voice_amr01.yaml) 그대로, yaml 바뀜 없음. LLM은 개발 PC Qwen3-4B-Instruct-2507, 한국어는 ft3 번역.
- 시험: 기존 + 새 시험 7개(test_fault_1221.py) → **97 통과, 1 건너뜀**. 엔진 복사본 같음(sync_engine --check).

## 결론
| 항목 | 전(4412a47) | 후 |
|---|---|---|
| 정지 순간 주변 안내 | 세 상황 모두 없음 | 세 상황 모두 정지 순간 1번 "문제가 생겨 멈췄습니다. 가까이 오지 마세요."(우선 1) |
| 관제 원인 | 셋 다 "재계획 중 → 모터 오류(통신 끊김)"로 같음 | 원인별 확정 문장 3개로 구분 |
| rpm-loss 0.1초 신호 | 놓침 | 잡음(신호 0.1초 뒤 안내) |
| "모터 오류" 겹침 안내 | 셋 다 나옴 | 없음 |
| program-exit 뒤 가짜 출발 | 나옴(13:27:10.7) | 없음 |
| 자율주행 bag 2개 | — | 틀 재생 79dbe88과 같음. LLM은 1221 "Fault: RPM topic timeout." 이름표 꼴 1줄이 틀로 바뀜(의도), 1218 출발 1번 빠짐(LLM 응답 0.1초 차이, 아래) |
| AMR-02 조그 bag 2개 | — | 79dbe88과 같음(안내·관제 모두) |

## 고친 것(파일)
| 번호 | 내용 | 파일 |
|---|---|---|
| 1 | 짧은 신호를 받은 시각으로 남김: 구동기 감시 시간 초과(timeout_latched·WATCHDOG_TIMEOUT)·rpm_topic_timeout → RPM 입력 끊김, safety_router stale_zero → 속도 입력 끊김. 판단 시각 사이에 꺼져도 1초 안이면 반영 | engine_v6/v5/inputs5.py |
| 2 | 주행 중(busy) 위 신호가 오거나 route_status·velocity_status가 0.5초 안에 함께 끊기면 고장 정지. 0.5초 뒤 원인 결정(프로그램 종료 > 속도 > RPM), 그 주행이 끝날 때까지 정지 이유 fault_*. 이 동안 감시 시간 초과는 모터 오류로 세지 않음(실제 `fault true`는 그대로 모터 오류) | engine_v6/v6/facts6.py |
| 2 | 주변 안내 fault_stop(우선 1, 고장 정지 순간 1번), 관제는 원인별 확정 문장(LLM으로 바꿔 쓰지 않음) | core.py, engine_v6/v2/templates.py, engine_v6/v2/facts.py |
| 3 | "주행 끝난 뒤 시간 초과는 고장 아님" 규칙은 마지막 단계가 ARRIVED·EDITING·CANCELING·CANCELED·IDLE일 때만(busy 값만으로 판단 안 함) | facts6.py |
| 4 | message에 "Nav2 drive 종료"·"주행 프로그램을 다시 실행하세요"가 있으면 재계획이 아니라 주행 실패. 관제 "주행이 중단되어 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요." | facts6.py, core.py |
| 5 | 모터 actual로 바퀴를 볼 때 route_status 단계가 없으면 주행 기준 10rpm. route_status를 받다가 끊기면 바퀴만으로 새 '주행'을 만들지 않음 | facts6.py |
| 6 | LLM 문장에 사실 글 이름표 꼴(Route:·Fault:·Drive state: 등)이 있으면 검사 탈락 → 틀 문장 | core.py |
| — | TTS 미리 만들기에 "문제가 생겨 멈췄습니다. 가까이 오지 마세요." 추가(45문장) | amr_voice_tts/tools/make_prewarm.py, config/prewarm_ko.txt |

- 10rpm 근거: 정지 뒤 모터 actual이 0이 아니라 약 ±5rpm에 남는다(program-exit 13:27:07 뒤). 표에서 954rpm ≈ 0.48m/s라 10rpm ≈ 5mm/s로, 사람이 보기에 정지다.
- 10rpm을 route_status 단계가 없을 때만 쓰는 까닭: 처음에는 늘 10rpm을 썼다. 그러자 자율주행 bag 1221 10:33:21~26에 RUNNING 단계인데 바퀴가 3~8rpm으로 서 있는 5초(회전 전)를 "원인 모를 정지"로 세어 관제 4줄이 새로 나왔다. 단계가 있으면 단계가 정하도록 좁혔다(새 시험 test_slow_wheels_while_running_not_unknown_stop).

## 1. rpm-loss(최종 RPM 입력 끊김)
- 주입 13:22:14.49(0.1초 동안 WATCHDOG_TIMEOUT·rpm_topic_timeout), 바퀴 정지 15.79.

### 주변 안내
| 시각 | 틀/LLM | 영어 | 한국어 |
|---|---|---|---|
| 13:22:09.99 (LLM 11.29) | 틀 / LLM | 틀 "The robot is starting to move, please watch out." (출발합니다. 주의해 주세요.) / LLM "The robot is starting to move, please stay clear of its path." (출발합니다. 길에서 비켜 주세요.) | 틀 "출발합니다. 주의해 주세요." / LLM 번역 "출발합니다. 길에서 비켜 주세요." |
| **13:22:14.59** | 틀(둘 다) | The robot stopped because of a problem, please keep away. (문제가 생겨 멈췄습니다. 가까이 오지 마세요.) | 문제가 생겨 멈췄습니다. 가까이 오지 마세요. |

### 관제 문장(LLM 재생 전부, 틀 재생은 LLM 줄만 빠지고 같음)
| 시각 | 구분 | 영어 | 한국어 |
|---|---|---|---|
| 13:21:57.39 | 틀 | The drive state is unknown because wheel and route data are missing. | 바퀴와 주행 단계 정보가 없어 주행 상태를 모릅니다.(녹화 첫 순간) |
| 13:21:57.49 | 틀 | The robot is idle. | 로봇이 대기 중입니다. |
| 13:21:58.29 | LLM | The robot is idle. | 로봇이 대기 중입니다. |
| 13:22:09.09 | 틀 | The robot is planning a path. | 로봇이 경로를 계산 중입니다. |
| 13:22:09.79 | LLM | The robot is planning a path and following the planned route. | 로봇이 경로를 계산 중이며 계획된 경로를 따라가고 있습니다. |
| 13:22:09.99 | 틀 | The robot is driving. | 로봇이 주행 중입니다. |
| 13:22:11.29 | LLM | The robot is driving and following the planned route. | 로봇이 주행 중이며 계획된 경로를 따라가고 있습니다. |
| 13:22:14.59 | 틀 | The robot stopped because of a problem. | 로봇이 문제가 생겨 멈췄습니다.(원인 정하는 0.5초) |
| **13:22:15.09** | 틀(확정) | The robot stopped because the wheel speed commands were lost (RPM input timeout). Restart the drive program. | 바퀴 속도 명령이 끊겨 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요. |

- 그 뒤(재계획 대기·busy 번갈아 옴·주행 프로그램 종료·다시 시간 초과)에도 이 문장 그대로. 전에 나오던 "Route: …" 이름표 꼴, "모터 오류(통신 끊김)", "주행 단계 신호 끊김"은 없음.

## 2. velocity-loss(상위 속도 입력 끊김)
- 주입 13:25:56.37(velocity_status 끊김), stale_zero 56.70, 바퀴 정지 57.9.

### 주변 안내
| 시각 | 틀/LLM | 영어 | 한국어 |
|---|---|---|---|
| 13:25:52.33 (LLM 53.63) | 틀 / LLM | 틀 "The robot is starting to move, please watch out." (출발합니다. 주의해 주세요.) / LLM "The robot is starting to move, please stay clear of its path." (출발합니다. 길에서 비켜 주세요.) | 틀 "출발합니다. 주의해 주세요." / LLM 번역 "출발합니다. 길에서 비켜 주세요." |
| **13:25:56.73** | 틀(둘 다) | The robot stopped because of a problem, please keep away. (문제가 생겨 멈췄습니다. 가까이 오지 마세요.) | 문제가 생겨 멈췄습니다. 가까이 오지 마세요. |

### 관제 문장
| 시각 | 구분 | 영어 | 한국어 |
|---|---|---|---|
| 13:25:38.63 | 틀 | The drive state is unknown because wheel and route data are missing. | 바퀴와 주행 단계 정보가 없어 주행 상태를 모릅니다.(녹화 첫 순간) |
| 13:25:38.73 | 틀 | The robot is idle. | 로봇이 대기 중입니다. |
| 13:25:39.63 | LLM | The robot is idle. | 로봇이 대기 중입니다. |
| 13:25:51.43 | 틀 | The robot is planning a path. | 로봇이 경로를 계산 중입니다. |
| 13:25:52.23 | LLM | The robot is planning a path and following the planned route. | 로봇이 경로를 계산 중이며 계획된 경로를 따라가고 있습니다. |
| 13:25:52.33 | 틀 | The robot is driving. | 로봇이 주행 중입니다. |
| 13:25:53.63 | LLM | The robot is driving and following the planned route. | 로봇이 주행 중이며 계획된 경로를 따라가고 있습니다. |
| 13:25:56.73 | 틀 | The robot stopped because of a problem. | 로봇이 문제가 생겨 멈췄습니다. |
| **13:25:57.23** | 틀(확정) | The robot stopped because its velocity commands stopped arriving (stale command). | 속도 명령이 끊겨 로봇이 멈췄습니다. |

- 고장 정지가 먼저 잡혀 뒤이은 "Nav2 drive 종료" 재계획 대기는 주행 실패 문장으로 바꾸지 않음(원인 문장 유지).

## 3. program-exit(주행 프로그램 종료)
- route_status 마지막 13:27:05.53("Nav2 drive 종료 (6, 0)"), 0.1초 안에 velocity_status 등도 끊김, 시간 초과 05.86, 바퀴 거의 0 07.35(±5rpm 남음).

### 주변 안내
| 시각 | 틀/LLM | 영어 | 한국어 |
|---|---|---|---|
| 13:26:56.59 (LLM 57.99) | 틀 / LLM | 틀 "The robot is starting to move, please watch out." (출발합니다. 주의해 주세요.) / LLM "The robot is starting to move, please stay clear of its path." (출발합니다. 길에서 비켜 주세요.) | 틀 "출발합니다. 주의해 주세요." / LLM 번역 "출발합니다. 길에서 비켜 주세요." |
| **13:27:05.89** | 틀(둘 다) | The robot stopped because of a problem, please keep away. (문제가 생겨 멈췄습니다. 가까이 오지 마세요.) | 문제가 생겨 멈췄습니다. 가까이 오지 마세요. |

- 전에 13:27:10.7에 나가던 가짜 출발 안내는 없음.

### 관제 문장
| 시각 | 구분 | 영어 | 한국어 |
|---|---|---|---|
| 13:26:37.99 | 틀 | The drive state is unknown because wheel and route data are missing. | 바퀴와 주행 단계 정보가 없어 주행 상태를 모릅니다.(녹화 첫 순간) |
| 13:26:38.09 | 틀 | The robot is idle. | 로봇이 대기 중입니다. |
| 13:26:39.09 | LLM | The robot is idle. | 로봇이 대기 중입니다. |
| 13:26:55.49 | 틀 | The robot is planning a path. | 로봇이 경로를 계산 중입니다. |
| 13:26:56.29 | LLM | The robot is planning a path and following the planned route. | 로봇이 경로를 계산 중이며 계획된 경로를 따라가고 있습니다. |
| 13:26:56.59 | 틀 | The robot is driving. | 로봇이 주행 중입니다. |
| 13:26:57.99 | LLM | The robot is driving and following the planned route. | 로봇이 주행 중이며 계획된 경로를 따라가고 있습니다. |
| 13:27:05.59 | 틀 | The drive was aborted and the robot stopped. Restart the drive program. | 주행이 중단되어 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요.(마지막 route_status의 "Nav2 drive 종료") |
| 13:27:05.89 | 틀 | The robot stopped because of a problem. | 로봇이 문제가 생겨 멈췄습니다. |
| **13:27:06.39** | 틀(확정) | The drive program shut down and the robot stopped. Restart the drive program. | 주행 프로그램이 꺼져 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요. |

- 그 뒤 "주행 중"·"주행 단계 신호 끊김"·"모터 오류"는 없음. 문장 그대로 유지.

## 자율주행 bag 2개(AMR-01 + LLM, 바뀐 것만)
- 틀 재생: 두 bag 모두 79dbe88과 주변 안내·관제 문장이 같음.

| bag | 바뀐 것 | 까닭 |
|---|---|---|
| 1221 | 관제 LLM "The robot has arrived at the final goal. Fault: RPM topic timeout." (로봇이 최종 목적지에 도착했습니다. 고장: RPM 토픽 응답이 없습니다.) 1줄 → 틀 "로봇이 최종 목적지에 도착했습니다. 참고: RPM 시간 초과." | 고칠 거리 6(이름표 꼴 "Fault:" 탈락), 의도한 것 |
| 1218 | 같은 이름표 꼴 1줄 → 틀. LLM 관제 1줄("…다음 정지 지점은 약 1m…") 대신 틀 | 같음 / LLM 응답 시간 차이 |
| 1218 | 17:54:08 출발 안내 빠짐(출발 5 → 4) | 앞 출발 안내(17:53:58.22)와 9.9초 차이라 "같은 문장 10초 안" 규칙에 걸림. 전에는 LLM이 0.2초 늦게 와서 10.0초 차이로 통과. 틀 재생은 전후 모두 이 안내 없음 → 고장 고침과 무관 |

- LLM 호출·버림: 1218 44회·버림 19 → 20, 1221 43회·버림 5 → 5.
- 주변 안내 나머지(출발·회전·취소·도착)는 시각이 ±0.2초 다를 뿐 같음.

## AMR-02 조그 bag 2개(틀)
- bag1218_1405, bag1529: 79dbe88(replay*_mapfix.json)과 주변 안내·관제 모두 같음.

## 남은 문제
1. program-exit에서 0.8초 안에 관제가 세 번 바뀜("주행이 중단되어…" → "문제가 생겨…" → "주행 프로그램이 꺼져…"). 마지막 route_status가 "Nav2 drive 종료"를 담고 끊기기 때문. 마지막 문장은 맞음.
2. 고장 정지는 다음 주행(busy가 다시 켜짐)까지 유지. 같은 주행 안에서 고장이 풀리고 다시 달리는 경우는 bag에 없어 확인 못 함.
3. 1218처럼 LLM 응답 시간에 따라 "같은 문장 10초" 규칙 경계에서 출발 안내가 나가거나 안 나감(전부터 있던 것).
4. 실제 장비(IPC·노트북) 확인은 안 함(이번 범위 밖).

## 재생 파일
- 고장 bag: bags_1221_faults/{rpm_loss,velocity_loss,program_exit}/replay_template_fix.json, replay_llm_fix.json
- 자율주행 bag: bags_1218_map/replay_map_llm_faultfix.json, bags_1221_map/replay_map_llm_faultfix.json
- 조그 bag: bags_1218/replay1405_faultfix.json, replay1529_faultfix.json
