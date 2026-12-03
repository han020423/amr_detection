# 상태 안내 v18 부록 — 직접 읽은 100개(영어·한국어·판정)

- 읽은 항목: 처음 보는 줄 중 중요한 것(주행 상태 모름·추정 주행·모터 경고·30초 넘게 막힘·키오스크·위치 잃음·노드 꺼짐)이 든 사실 글 40개 + 나머지에서 무작위 60개(씨앗 18).
- 판정: 맞음 / 애매 / 틀림 / 지어냄 / 깨짐(R1에서 문장이 깨지거나 사건 글이 그대로 붙음). LLM은 LLM이 낸 문장으로 판정하고, 검사에 걸려 틀 문장이 나갔으면 "막힘"으로 적었다.
- 한국어는 모두 Claude 번역. 괄호 안은 번역에 붙인 설명(틀린 곳 등).

## 0. R1:A — 같은 사실 글 2번
- 상황: 주행 중 / 앞 0.7m 장애물(키오스크) / 주변 사람 0명 / 배터리 정상 43% / 최종 목적지까지 약 20m, 경유지 1개 모두 지남 / 21초 전 경유지 1개 중 1번째 지남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with an obstacle 0.7 m ahead and about 20 m to the final goal and its only waypoint passed. | 로봇이 앞 0.7m에 장애물을 두고 최종 목적지까지 약 20m 남긴 채 주행 중이며, 하나뿐인 경유지는 지났습니다. | 맞음 |
| 1.7B v15b | The robot is driving with about 20 m left to the final goal. The battery is normal at 43%. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중입니다. 배터리는 정상 43%입니다. | 맞음 |
| 4B v15b | The robot is driving with about 20 m left to the final goal. The obstacle ahead is a kiosk at 0.7 m. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중입니다. 앞의 장애물은 0.7m 거리의 키오스크입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with about 20 m left to the final goal. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중입니다. | 맞음 |

## 1. R1:A — 같은 사실 글 2번
- 상황: 정지 / 정지 원인: 앞 장애물 / 앞 0.7m 장애물(키오스크) / 주변 사람 0명 / 배터리 정상 43% / 최종 목적지까지 약 20m, 경유지 1개 모두 지남 / 22초 전 경유지 1개 중 1번째 지남 / 0초 전 앞 키오스크 때문에 정지, 아직 안 풀림(0초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a kiosk is 0.7 m ahead, with about 20 m to the final goal and its only waypoint passed. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 최종 목적지까지 약 20m이고 하나뿐인 경유지는 지났습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a kiosk is 0.7 m ahead, with all 1 waypoints passed and about 20 m left to the final goal. The battery is normal at 43%. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 경유지 1개를 모두 지났고 최종 목적지까지 약 20m 남았습니다. 배터리는 정상 43%입니다. | 맞음 |
| 4B v15b | The robot is stopped because a kiosk is 0.7 m ahead. The route has about 20 m to the final goal. | 앞 0.7m에 키오스크가 있어 로봇이 멈춰 있습니다. 경로는 최종 목적지까지 약 20m 남았습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has stopped because a kiosk is 0.7 m ahead, with all 1 waypoints passed and about 20 m left to the final goal. The battery is normal at 43%. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 경유지 1개를 모두 지났고 최종 목적지까지 약 20m 남았습니다. 배터리는 정상 43%입니다. | 맞음 |

## 2. R1:A (드문 경우) — 같은 사실 글 2번
- 상황: 30초째 정지 / 정지 원인: 앞 장애물 / 앞 0.7m 장애물(키오스크) / 30초 넘게 막힘 / 주변 사람 0명 / 배터리 정상 42% / 최종 목적지까지 약 20m, 경유지 1개 모두 지남 / 30초 전 앞 키오스크 때문에 정지, 아직 안 풀림(30초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a kiosk is 0.7 m ahead, with about 20 m to the final goal and its only waypoint passed. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 최종 목적지까지 약 20m이고 하나뿐인 경유지는 지났습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a kiosk is 0.7 m ahead, with all 1 waypoint passed and about 20 m to the final goal. The battery is normal at 42%. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 경유지 1개를 모두 지났고 최종 목적지까지 약 20m입니다. 배터리는 정상 42%입니다. | 맞음 |
| 4B v15b | The robot has stopped because a kiosk is 0.7 m ahead, with about 20 m to the final goal. The battery is normal at 42%. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 최종 목적지까지 약 20m입니다. 배터리는 정상 42%입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has stopped because a kiosk is 0.7 m ahead, blocked for 30 s, and about 20 m left to the final goal. The battery is normal at 42%. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄고 30초째 막혀 있으며, 최종 목적지까지 약 20m 남았습니다. 배터리는 정상 42%입니다. | 맞음 |

## 3. R1:B
- 상황: 주행 중 / 앞 0.7m 장애물(키오스크) / 주변 사람 0명 / 배터리 정상 43% / 경로 없음

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with an obstacle 0.7 m ahead. | 로봇이 앞 0.7m에 장애물을 두고 주행 중입니다. | 맞음 |
| 1.7B v15b | The robot is driving with no place name and about 70 m to the final goal. | 로봇이 장소 이름 없이 최종 목적지까지 약 70m 남기고 주행 중입니다. | 지어냄 |
| 4B v15b | The robot is driving with an ahead obstacle of 0.7 m (kiosk). | 로봇이 앞 0.7m 장애물(키오스크)을 두고 주행 중입니다.(어색한 표현) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with no one nearby and about 0.7 m ahead. The battery is normal at 43%. | 로봇이 주변에 아무도 없이 약 0.7m 앞으로 주행 중입니다.(뜻이 뭉개짐) 배터리는 정상 43%입니다. | 애매 |

- 메모: L17: 경로 없는데 "70 m"(검사가 막음) / L4: "an ahead obstacle" 어색 / L17c: "about 0.7 m ahead" 뭉개짐

## 4. R1:B
- 상황: 정지 / 정지 원인: 앞 장애물 / 앞 0.7m 장애물(키오스크) / 주변 사람 0명 / 배터리 정상 43% / 경로 없음 / 0초 전 앞 키오스크 때문에 정지, 아직 안 풀림(0초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a kiosk is 0.7 m ahead. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a kiosk is 0.7 m ahead. The battery is normal at 43%. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 배터리는 정상 43%입니다. | 맞음 |
| 4B v15b | The robot has stopped because a kiosk is 0.7 m ahead. The route is none. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 경로는 없음입니다.(어색) | 애매 |
| 1.7B 세 문장(v18c) | The robot has stopped because a kiosk is 0.7 m ahead. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. | 맞음 |

## 5. R1:B (드문 경우)
- 상황: 30초째 정지 / 정지 원인: 앞 장애물 / 앞 0.7m 장애물(키오스크) / 30초 넘게 막힘 / 주변 사람 0명 / 배터리 정상 42% / 경로 없음 / 30초 전 앞 키오스크 때문에 정지, 아직 안 풀림(30초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a kiosk is 0.7 m ahead. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a kiosk is 0.7 m ahead, with the obstacle not cleared yet. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄고, 장애물은 아직 치워지지 않았습니다. | 맞음 |
| 4B v15b | The robot has stopped because a kiosk is 0.7 m ahead. The route is now none. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 경로는 이제 없음입니다.(어색) | 애매 |
| 1.7B 세 문장(v18c) | The robot has stopped because a kiosk is 0.7 m ahead, blocked for 30 s, and the battery is normal at 42%. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄고 30초째 막혀 있으며, 배터리는 정상 42%입니다. | 맞음 |

## 6. R1:D
- 상황: 주행 중 / 앞 0.7m 장애물(키오스크) / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 20m, 경유지 1개 모두 지남 / 21초 전 경유지 1개 중 1번째 지남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with an obstacle 0.7 m ahead and about 20 m to the final goal and its only waypoint passed. | 로봇이 앞 0.7m에 장애물을 두고 최종 목적지까지 약 20m 남긴 채 주행 중이며, 하나뿐인 경유지는 지났습니다. | 맞음 |
| 1.7B v15b | The robot is driving with about 20 m left to the final goal. The battery is unknown. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is driving with about 20 m left to the final goal. Cause unknown. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with about 20 m left to the final goal. The battery is unknown. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중입니다. 배터리는 모름입니다. | 맞음 |

## 7. R1:D
- 상황: 정지 / 정지 원인: 앞 장애물 / 앞 0.7m 장애물(키오스크) / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 20m, 경유지 1개 모두 지남 / 22초 전 경유지 1개 중 1번째 지남 / 0초 전 앞 키오스크 때문에 정지, 아직 안 풀림(0초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a kiosk is 0.7 m ahead, with about 20 m to the final goal and its only waypoint passed. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 최종 목적지까지 약 20m이고 하나뿐인 경유지는 지났습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a kiosk is 0.7 m ahead, with all 1 waypoints passed and about 20 m to the final goal. The battery is unknown. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 경유지 1개를 모두 지났고 최종 목적지까지 약 20m입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot has stopped because a kiosk is 0.7 m ahead. The battery level is unknown. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 배터리 잔량은 모릅니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has stopped because a kiosk is 0.7 m ahead, with all 1 waypoints passed and about 20 m to the final goal. The battery is unknown. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 경유지 1개를 모두 지났고 최종 목적지까지 약 20m입니다. 배터리는 모름입니다. | 맞음 |

## 8. R1:D (드문 경우)
- 상황: 30초째 정지 / 정지 원인: 앞 장애물 / 앞 0.7m 장애물(키오스크) / 30초 넘게 막힘 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 20m, 경유지 1개 모두 지남 / 30초 전 앞 키오스크 때문에 정지, 아직 안 풀림(30초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a kiosk is 0.7 m ahead, with about 20 m to the final goal and its only waypoint passed. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 최종 목적지까지 약 20m이고 하나뿐인 경유지는 지났습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a kiosk is 0.7 m ahead, with all 1 waypoint passed and about 20 m to the final goal. The battery is unknown. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 경유지 1개를 모두 지났고 최종 목적지까지 약 20m입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot has stopped because a kiosk is 0.7 m ahead, about 20 m from the final goal. Cause unknown. | 앞 0.7m에 키오스크가 있어 로봇이 최종 목적지에서 약 20m 떨어진 곳에 멈췄습니다. 원인 모름.(원인이 키오스크인데 모른다고 함) | 틀림 · 막힘(틀 문장 나감) |
| 1.7B 세 문장(v18c) | The robot has stopped because a kiosk is 0.7 m ahead, blocked for 30 s, and the battery is unknown. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄고 30초째 막혀 있으며, 배터리는 모름입니다. | 맞음 |

- 메모: L4: 원인(키오스크)이 있는데 "Cause unknown"(검사가 막음)

## 9. R1:E
- 상황: 주행 중 / 앞 0.7m 장애물(키오스크) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with an obstacle 0.7 m ahead. | 로봇이 앞 0.7m에 장애물을 두고 주행 중입니다. | 맞음 |
| 1.7B v15b | The robot is driving with an obstacle ahead 0.7 m, type kiosk. | 로봇이 앞 0.7m 장애물, 종류 키오스크를 두고 주행 중입니다.(라벨을 그대로 옮긴 말투) | 애매 |
| 4B v15b | The robot is driving with an obstacle 0.7 m ahead, identified as a kiosk. Cause unknown. | 로봇이 앞 0.7m 장애물을 두고 주행 중이며, 키오스크로 확인되었습니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with no place name and unknown battery. | 로봇이 장소 이름 없이, 배터리 모름 상태로 주행 중입니다. | 애매 |

## 10. R1:E — 같은 사실 글 2번
- 상황: 정지 / 정지 원인: 앞 장애물 / 앞 0.7m 장애물(키오스크) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 0초 전 앞 키오스크 때문에 정지, 아직 안 풀림(0초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a kiosk is 0.7 m ahead. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a kiosk is 0.7 m ahead. The battery is unknown. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot has stopped because a kiosk is 0.7 m ahead. Cause unknown. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. 원인 모름.(원인이 키오스크인데 모른다고 함) | 틀림 · 막힘(틀 문장 나감) |
| 1.7B 세 문장(v18c) | The robot has stopped because a kiosk is 0.7 m ahead. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. | 맞음 |

- 메모: L4: "Cause unknown"(막음)

## 11. R1:E (드문 경우) — 같은 사실 글 2번
- 상황: 30초째 정지 / 정지 원인: 앞 장애물 / 앞 0.7m 장애물(키오스크) / 30초 넘게 막힘 / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 30초 전 앞 키오스크 때문에 정지, 아직 안 풀림(30초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a kiosk is 0.7 m ahead. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a kiosk is 0.7 m ahead, with the obstacle not cleared yet. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄고, 장애물은 아직 치워지지 않았습니다. | 맞음 |
| 4B v15b | The robot has stopped for 30 s because a kiosk is 0.7 m ahead. The route is now none and localization is unknown. | 앞 0.7m에 키오스크가 있어 로봇이 30초 동안 멈춰 있습니다. 경로는 이제 없음이고 위치 추정은 모름입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has stopped because a kiosk is 0.7 m ahead, blocked for 30 s, and no waypoints are left. | 앞 0.7m에 키오스크가 있어 로봇이 멈췄고 30초째 막혀 있으며, 남은 경유지는 없습니다.(경로 정보가 없는데 '남은 경유지 없음') | 애매 |

## 12. R1:F — 같은 사실 글 7번
- 상황: 모름 / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is unknown. | 로봇은 모름입니다.(문장이 깨짐) | 깨짐 |
| 1.7B v15b | The robot is in an unknown state with no route and unknown battery. | 로봇은 상태를 모르며 경로가 없고 배터리도 모릅니다. | 맞음 |
| 4B v15b | The robot's drive state and location are unknown. | 로봇의 주행 상태와 위치를 모릅니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is in an unknown state with no known details. | 로봇은 상태를 모르며 알려진 정보가 없습니다. | 맞음 |

- 메모: R1: "The robot is unknown."

## 13. R1:F
- 상황: 주행 중(추정: 정지 신호 풀림, 바퀴 속도·경로 상태 정보 없음) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 8초 전 앞 사람 때문에 정지, 8초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving (assumed: the stop signal cleared; no wheel speed or route status data). | 로봇이 주행 중입니다(추정: 정지 신호가 풀림, 바퀴 속도·경로 상태 정보 없음). | 애매 |
| 1.7B v15b | The robot is driving with no route and unknown localization. The battery is unknown. | 로봇이 경로 없이, 위치 추정 모름 상태로 주행 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is driving with no route or location data and unknown battery. Cause unknown. | 로봇이 경로·위치 정보 없이, 배터리 모름 상태로 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with no route and unknown localization. The robot started again after an obstacle ahead (person) was cleared after 8 s. | 로봇이 경로 없이, 위치 추정 모름 상태로 주행 중입니다. 앞의 장애물(사람)이 8초 뒤 비켜 로봇이 다시 출발했습니다. | 맞음 |

## 14. R1:F
- 상황: 주행 중(추정: 정지 신호 풀림, 바퀴 속도·경로 상태 정보 없음) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 6초 전 앞 사람 때문에 정지, 6초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving (assumed: the stop signal cleared; no wheel speed or route status data). | 로봇이 주행 중입니다(추정: 정지 신호가 풀림, 바퀴 속도·경로 상태 정보 없음). | 애매 |
| 1.7B v15b | The robot is driving with no route and unknown localization. The battery is unknown. | 로봇이 경로 없이, 위치 추정 모름 상태로 주행 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is driving with no route or location data and unknown battery. Cause unknown. | 로봇이 경로·위치 정보 없이, 배터리 모름 상태로 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with no route and unknown localization. The robot started again after an obstacle ahead (person) was cleared after 6 s. | 로봇이 경로 없이, 위치 추정 모름 상태로 주행 중입니다. 앞의 장애물(사람)이 6초 뒤 비켜 로봇이 다시 출발했습니다. | 맞음 |

## 15. R1:F
- 상황: 주행 중(추정: 정지 신호 풀림, 바퀴 속도·경로 상태 정보 없음) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 10초 전 앞 사람 때문에 정지, 10초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving (assumed: the stop signal cleared; no wheel speed or route status data). | 로봇이 주행 중입니다(추정: 정지 신호가 풀림, 바퀴 속도·경로 상태 정보 없음). | 애매 |
| 1.7B v15b | The robot is driving with no route and unknown localization. The battery is unknown. | 로봇이 경로 없이, 위치 추정 모름 상태로 주행 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is driving with no route or location data and unknown battery. Cause unknown. | 로봇이 경로·위치 정보 없이, 배터리 모름 상태로 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with no route and unknown localization. The battery is unknown. | 로봇이 경로 없이, 위치 추정 모름 상태로 주행 중입니다. 배터리는 모름입니다. | 맞음 |

## 16. R1:F
- 상황: 주행 중(추정: 정지 신호 풀림, 바퀴 속도·경로 상태 정보 없음) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 0초 전 출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving (assumed: the stop signal cleared; no wheel speed or route status data). | 로봇이 주행 중입니다(추정: 정지 신호가 풀림, 바퀴 속도·경로 상태 정보 없음). | 애매 |
| 1.7B v15b | The robot is moving. | 로봇이 움직이고 있습니다. | 맞음 |
| 4B v15b | The robot has started moving with no route, location, or localization data. | 로봇이 경로·위치·위치 추정 정보 없이 움직이기 시작했습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has started moving. | 로봇이 움직이기 시작했습니다. | 맞음 |

## 17. R1:F
- 상황: 주행 중(추정: 정지 신호 풀림, 바퀴 속도·경로 상태 정보 없음) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 7초 전 앞 사람 때문에 정지, 7초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving (assumed: the stop signal cleared; no wheel speed or route status data). | 로봇이 주행 중입니다(추정: 정지 신호가 풀림, 바퀴 속도·경로 상태 정보 없음). | 애매 |
| 1.7B v15b | The robot is driving with no route and unknown localization. The battery is unknown. | 로봇이 경로 없이, 위치 추정 모름 상태로 주행 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is driving with no route or location data and unknown battery. Cause unknown. | 로봇이 경로·위치 정보 없이, 배터리 모름 상태로 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with no route and unknown localization. The robot started again after an obstacle ahead (person) was cleared after 7 s. | 로봇이 경로 없이, 위치 추정 모름 상태로 주행 중입니다. 앞의 장애물(사람)이 7초 뒤 비켜 로봇이 다시 출발했습니다. | 맞음 |

## 18. R1:F
- 상황: 주행 중(추정: 정지 신호 풀림, 바퀴 속도·경로 상태 정보 없음) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 9초 전 앞 사람 때문에 정지, 9초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving (assumed: the stop signal cleared; no wheel speed or route status data). | 로봇이 주행 중입니다(추정: 정지 신호가 풀림, 바퀴 속도·경로 상태 정보 없음). | 애매 |
| 1.7B v15b | The robot is driving with no route and unknown localization. The battery is unknown. | 로봇이 경로 없이, 위치 추정 모름 상태로 주행 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is driving with no route or location data and unknown battery. Cause unknown. | 로봇이 경로·위치 정보 없이, 배터리 모름 상태로 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with no route and unknown localization. The robot started again after an obstacle ahead (person) was cleared after 9 s. | 로봇이 경로 없이, 위치 추정 모름 상태로 주행 중입니다. 앞의 장애물(사람)이 9초 뒤 비켜 로봇이 다시 출발했습니다. | 맞음 |

## 19. R1:F (드문 경우)
- 상황: 주행 중(추정: 정지 신호 풀림, 바퀴 속도·경로 상태 정보 없음) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 24초 전 앞 사람 때문에 정지, 9초 뒤 풀려 재출발 / 6초 전 앞 사람 때문에 정지, 6초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving (assumed: the stop signal cleared; no wheel speed or route status data). | 로봇이 주행 중입니다(추정: 정지 신호가 풀림, 바퀴 속도·경로 상태 정보 없음). | 애매 |
| 1.7B v15b | The robot is driving with no route and unknown localization. The battery is unknown. | 로봇이 경로 없이, 위치 추정 모름 상태로 주행 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is driving with no route or location data and unknown battery. Cause unknown. | 로봇이 경로·위치 정보 없이, 배터리 모름 상태로 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot has stopped because a person is 0.9 m ahead, cleared after 6 s, and started again. | 앞 0.9m에 사람이 있어 로봇이 멈췄다가 6초 뒤 풀려 다시 출발했습니다.(0.9m는 사실 글에 없음) | 지어냄 · 막힘(틀 문장 나감) |

- 메모: L17c: 사실 글에 없는 "0.9 m"(막음)

## 20. R2:A (드문 경우)
- 상황: 경로 계산 중 / 주변 사람 0명 / 배터리 정상 78% / 최종 목적지까지 약 40m / 리프트 내려가 쉼 / 29초 전 모터 경고 1건 / 0초 전 주행 요청 받음 / 0초 전 새 목적지 받음 / 0초 전 센서 깨어남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is planning a path with about 40 m to the final goal. The lift is down and motor warnings 1 29 s ago. | 로봇이 최종 목적지까지 약 40m인 경로를 계산 중입니다. 리프트는 내려가 있고 motor warnings 1 29 s ago.(사건 글이 그대로 붙어 문장이 깨짐) | 깨짐 |
| 1.7B v15b | The robot is planning a path to the final goal with about 40 m left. The battery is normal at 78%. | 로봇이 최종 목적지까지 약 40m 남은 경로를 계산 중입니다. 배터리는 정상 78%입니다. | 맞음 |
| 4B v15b | The robot is planning a path with about 40 m left to the final goal and the lift down, resting. Motor warnings were reported 29 s ago. | 로봇이 최종 목적지까지 약 40m 남은 경로를 계산 중이며 리프트는 내려가 쉬고 있습니다. 29초 전 모터 경고가 보고되었습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is planning a path to the final goal with about 40 m left. The battery is normal at 78%. The lift is down and resting. There are motor warnings 1. | 로봇이 최종 목적지까지 약 40m 남은 경로를 계산 중입니다. 배터리는 정상 78%입니다. 리프트는 내려가 쉬고 있습니다. 모터 경고 1이 있습니다.(어색) | 애매 · 막힘(틀 문장 나감) |

- 메모: R1: "motor warnings 1 29 s ago" 깨짐

## 21. R2:A (드문 경우)
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 77% / 최종 목적지까지 약 0m / 리프트 내려가 쉼 / 도착 뒤 센서 잠듦 / 고장: 3 모터 경고 / 0초 전 모터 경고 3건

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle at the final goal. The lift is down, fault: 3 motor warnings and motor warnings 3 0 s ago. | 로봇이 최종 목적지에서 대기 중입니다. 리프트는 내려가 있고, 고장: 모터 경고 3건, 그리고 motor warnings 3 0 s ago.(고장과 사건이 겹쳐 깨짐) | 깨짐 |
| 1.7B v15b | The robot is idle with 0 m left to the final goal. The battery is normal at 77%. The lift is down and resting. Three motor warnings are present. | 로봇이 최종 목적지까지 0m 남은 채 대기 중입니다. 배터리는 정상 77%입니다. 리프트는 내려가 쉬고 있습니다. 모터 경고가 3건 있습니다. | 맞음 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is idle with the lift down and resting. There are three motor warnings. | 로봇이 리프트를 내린 채 쉬며 대기 중입니다. 모터 경고가 3건 있습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with 0 m left to the final goal. The battery is normal at 77%. The lift is down and resting. Three motor warnings are present. | 로봇이 최종 목적지까지 0m 남은 채 대기 중입니다. 배터리는 정상 77%입니다. 리프트는 내려가 쉬고 있습니다. 모터 경고가 3건 있습니다. | 맞음 · 막힘(틀 문장 나감) |

- 메모: R1: 고장·사건 겹쳐 깨짐

## 22. R2:B (드문 경우)
- 상황: 경로 계산 중 / 주변 사람 0명 / 배터리 정상 78% / 경로 없음 / 리프트 내려가 쉼 / 29초 전 모터 경고 1건 / 0초 전 주행 요청 받음 / 0초 전 센서 깨어남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is planning a path. The lift is down and motor warnings 1 29 s ago. | 로봇이 경로를 계산 중입니다. 리프트는 내려가 있고 motor warnings 1 29 s ago.(문장이 깨짐) | 깨짐 |
| 1.7B v15b | The robot is planning a path with no route and the lift down, resting. The battery is normal at 78%. | 로봇이 경로 없이 리프트를 내린 채 쉬며 경로를 계산 중입니다. 배터리는 정상 78%입니다. | 맞음 |
| 4B v15b | The robot is planning a path with the lift down and resting. Motor warnings were reported 29 s ago. | 로봇이 리프트를 내린 채 쉬며 경로를 계산 중입니다. 29초 전 모터 경고가 보고되었습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is planning a path with no route and is resting with the lift down. There are motor warnings 1 and the battery is normal at 78%. | 로봇이 경로 없이 리프트를 내린 채 쉬며 경로를 계산 중입니다. 모터 경고 1이 있고 배터리는 정상 78%입니다.(어색) | 애매 |

## 23. R2:B (드문 경우)
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 77% / 경로 없음 / 리프트 내려가 쉼 / 도착 뒤 센서 잠듦 / 고장: 3 모터 경고 / 0초 전 모터 경고 3건

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle. The lift is down, fault: 3 motor warnings and motor warnings 3 0 s ago. | 로봇이 대기 중입니다. 리프트는 내려가 있고, 고장: 모터 경고 3건, 그리고 motor warnings 3 0 s ago.(문장이 깨짐) | 깨짐 |
| 1.7B v15b | The robot is idle with 3 motor warnings. The battery is normal at 77%. | 로봇이 모터 경고 3건을 안고 대기 중입니다. 배터리는 정상 77%입니다. | 맞음 |
| 4B v15b | The robot is idle with the lift down and resting. There are three motor warnings. | 로봇이 리프트를 내린 채 쉬며 대기 중입니다. 모터 경고가 3건 있습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with no one nearby and a normal battery of 77%. The lift is down and resting. The robot has 3 motor warnings. | 로봇이 주변에 아무도 없고 배터리 정상 77%인 채 대기 중입니다. 리프트는 내려가 쉬고 있습니다. 로봇에 모터 경고가 3건 있습니다. | 맞음 |

## 24. R2:C (드문 경우)
- 상황: 출발 대기(주행 요청 받음, 아직 안 움직임) / 주변 사람 0명 / 배터리 정상 78% / 최종 목적지까지 약 40m / 리프트 내려가 쉼 / 29초 전 모터 경고 1건 / 0초 전 주행 요청 받음 / 0초 전 새 목적지 받음

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has accepted a drive request and has not started moving yet with about 40 m to the final goal. The lift is down and motor warnings 1 29 s ago. | 로봇이 주행 요청을 받았고 아직 움직이지 않았으며 최종 목적지까지 약 40m입니다. 리프트는 내려가 있고 motor warnings 1 29 s ago.(문장이 깨짐) | 깨짐 |
| 1.7B v15b | The robot is waiting to start with 40 m to the final goal. The battery is normal at 78%. | 로봇이 최종 목적지까지 40m를 두고 출발을 기다리고 있습니다. 배터리는 정상 78%입니다. | 맞음 |
| 4B v15b | The robot is waiting to start with the lift down and resting. The route is about 40 m left to the final goal. | 로봇이 리프트를 내린 채 쉬며 출발을 기다리고 있습니다. 경로는 최종 목적지까지 약 40m 남았습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is waiting to start with 40 m to the final goal. The battery is normal at 78%. The lift is down and resting. | 로봇이 최종 목적지까지 40m를 두고 출발을 기다리고 있습니다. 배터리는 정상 78%입니다. 리프트는 내려가 쉬고 있습니다. | 맞음 |

## 25. R2:C (드문 경우)
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 77% / 최종 목적지까지 약 0m / 리프트 내려가 쉼 / 고장: 3 모터 경고 / 0초 전 모터 경고 3건

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle at the final goal. The lift is down, fault: 3 motor warnings and motor warnings 3 0 s ago. | 로봇이 최종 목적지에서 대기 중입니다. 리프트는 내려가 있고, 고장: 모터 경고 3건, 그리고 motor warnings 3 0 s ago.(고장과 사건이 겹쳐 깨짐) | 깨짐 |
| 1.7B v15b | The robot is idle with 0 m left to the final goal. The battery is normal at 77%. Three motor warnings are present. | 로봇이 최종 목적지까지 0m 남은 채 대기 중입니다. 배터리는 정상 77%입니다. 모터 경고가 3건 있습니다. | 맞음 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is idle with the lift down and resting. There are 3 motor warnings. | 로봇이 리프트를 내린 채 쉬며 대기 중입니다. 모터 경고가 3건 있습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with 0 meters left to the final goal. The battery is normal at 77%. The lift is down and resting. Three motor warnings detected. | 로봇이 최종 목적지까지 0미터 남은 채 대기 중입니다. 배터리는 정상 77%입니다. 리프트는 내려가 쉬고 있습니다. 모터 경고 3건이 감지되었습니다. | 맞음 · 막힘(틀 문장 나감) |

## 26. R2:D (드문 경우)
- 상황: 경로 계산 중 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 40m / 리프트 내려가 쉼 / 29초 전 모터 경고 1건 / 0초 전 주행 요청 받음 / 0초 전 새 목적지 받음 / 0초 전 센서 깨어남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is planning a path with about 40 m to the final goal. The lift is down and motor warnings 1 29 s ago. | 로봇이 최종 목적지까지 약 40m인 경로를 계산 중입니다. 리프트는 내려가 있고 motor warnings 1 29 s ago.(사건 글이 그대로 붙어 문장이 깨짐) | 깨짐 |
| 1.7B v15b | The robot is planning a path to the final goal with about 40 m left. The battery is unknown. | 로봇이 최종 목적지까지 약 40m 남은 경로를 계산 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is planning a path with about 40 m left to the final goal and the lift down, resting. Cause unknown. | 로봇이 최종 목적지까지 약 40m 남은 경로를 계산 중이며 리프트는 내려가 쉬고 있습니다. 원인 모름.(맥락 없는 덧붙임) | 맞음 |
| 1.7B 세 문장(v18c) | The robot is planning a path to the final goal with about 40 m left. The lift is down and resting. There are no faults. | 로봇이 최종 목적지까지 약 40m 남은 경로를 계산 중입니다. 리프트는 내려가 쉬고 있습니다. 고장은 없습니다.(29초 전 모터 경고가 있었음) | 애매 |

- 메모: L17c: 모터 경고가 있는데 "no faults"

## 27. R2:D (드문 경우)
- 상황: 대기 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 0m / 리프트 내려가 쉼 / 도착 뒤 센서 잠듦 / 고장: 3 모터 경고 / 0초 전 모터 경고 3건

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle at the final goal. The lift is down, fault: 3 motor warnings and motor warnings 3 0 s ago. | 로봇이 최종 목적지에서 대기 중입니다. 리프트는 내려가 있고, 고장: 모터 경고 3건, 그리고 motor warnings 3 0 s ago.(고장과 사건이 겹쳐 깨짐) | 깨짐 |
| 1.7B v15b | The robot is idle with 0 m left to the final goal. The battery is unknown. The robot has 3 motor warnings. | 로봇이 최종 목적지까지 0m 남은 채 대기 중입니다. 배터리는 모름입니다. 로봇에 모터 경고가 3건 있습니다. | 맞음 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is idle with the lift down and resting. There are 3 motor warnings. | 로봇이 리프트를 내린 채 쉬며 대기 중입니다. 모터 경고가 3건 있습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with 0 meters left to the final goal. The battery is unknown. The robot is down, resting, with three motor warnings. | 로봇이 최종 목적지까지 0미터 남은 채 대기 중입니다. 배터리는 모름입니다. 로봇이 내려가 쉬고 있으며 모터 경고가 3건 있습니다.(리프트를 로봇으로 뭉갬) | 애매 |

- 메모: L17c: "The robot is down" 뭉개짐

## 28. R2:E (드문 경우)
- 상황: 대기 / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 리프트 모름 / 고장: 3 모터 경고 / 0초 전 모터 경고 3건

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle. The lift is unknown, fault: 3 motor warnings and motor warnings 3 0 s ago. | 로봇이 대기 중입니다. 리프트는 모름이고, 고장: 모터 경고 3건, 그리고 motor warnings 3 0 s ago.(문장이 깨짐) | 깨짐 |
| 1.7B v15b | The robot is idle with 3 motor warnings. | 로봇이 모터 경고 3건을 안고 대기 중입니다. | 맞음 |
| 4B v15b | The robot is idle with 3 motor warnings. Cause unknown. | 로봇이 모터 경고 3건을 안고 대기 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is idle with no one nearby and no known location. The battery is unknown. Three motor warnings are present. | 로봇이 주변에 아무도 없고 위치를 모르는 채 대기 중입니다. 배터리는 모름입니다. 모터 경고가 3건 있습니다. | 맞음 |

## 29. R2:F — 같은 사실 글 6번
- 상황: 모름 / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 리프트 모름

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is unknown. The lift is unknown. | 로봇은 모름입니다. 리프트는 모름입니다.(문장이 깨짐) | 깨짐 |
| 1.7B v15b | The robot is in an unknown state with no known details. | 로봇은 상태를 모르며 알려진 정보가 없습니다. | 맞음 |
| 4B v15b | The robot's drive state and location are unknown. | 로봇의 주행 상태와 위치를 모릅니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is in an unknown state with no known details. | 로봇은 상태를 모르며 알려진 정보가 없습니다. | 맞음 |

## 30. R2:F — 같은 사실 글 2번
- 상황: 주행 중(추정: 정지 신호 풀림, 바퀴 속도·경로 상태 정보 없음) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 리프트 모름 / 7초 전 앞 사람 때문에 정지, 7초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving (assumed: the stop signal cleared; no wheel speed or route status data). The lift is unknown. | 로봇이 주행 중입니다(추정: 정지 신호가 풀림, 바퀴 속도·경로 상태 정보 없음). 리프트는 모름입니다. | 애매 |
| 1.7B v15b | The robot is driving again with no waypoints passed and unknown battery status. The obstacle ahead was cleared after 7 s. | 로봇이 지난 경유지 없이, 배터리 상태 모름으로 다시 주행 중입니다.(경로 정보가 없는데 '지난 경유지 없음') 앞의 장애물은 7초 뒤 치워졌습니다. | 애매 |
| 4B v15b | The robot is driving with no route or location data and unknown lift and battery status. The stop caused by a person ahead was cleared 7 s ago. | 로봇이 경로·위치 정보 없이, 리프트·배터리 상태 모름으로 주행 중입니다. 앞사람 때문에 생긴 정지는 7초 전에 풀렸습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with no route and unknown status. The robot started again after an obstacle ahead (person) was cleared after 7 s. | 로봇이 경로 없이, 상태 모름으로 주행 중입니다. 앞의 장애물(사람)이 7초 뒤 비켜 로봇이 다시 출발했습니다. | 맞음 |

## 31. R2:F
- 상황: 주행 중(추정: 정지 신호 풀림, 바퀴 속도·경로 상태 정보 없음) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 리프트 모름 / 9초 전 앞 사람 때문에 정지, 9초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving (assumed: the stop signal cleared; no wheel speed or route status data). The lift is unknown. | 로봇이 주행 중입니다(추정: 정지 신호가 풀림, 바퀴 속도·경로 상태 정보 없음). 리프트는 모름입니다. | 애매 |
| 1.7B v15b | The robot is driving again with no waypoints passed and unknown battery status. The obstacle ahead was cleared after 9 s. | 로봇이 지난 경유지 없이, 배터리 상태 모름으로 다시 주행 중입니다.(경로 정보가 없는데 '지난 경유지 없음') 앞의 장애물은 9초 뒤 치워졌습니다. | 애매 |
| 4B v15b | The robot is driving with no route or location data and unknown lift and battery status. The stop due to a person ahead was cleared 9 s ago. | 로봇이 경로·위치 정보 없이, 리프트·배터리 상태 모름으로 주행 중입니다. 앞사람 때문에 생긴 정지는 9초 전에 풀렸습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with no route and unknown status. The robot started again after an obstacle ahead (person) was cleared after 9 s. | 로봇이 경로 없이, 상태 모름으로 주행 중입니다. 앞의 장애물(사람)이 9초 뒤 비켜 로봇이 다시 출발했습니다. | 맞음 |

## 32. R2:F
- 상황: 주행 중(추정: 정지 신호 풀림, 바퀴 속도·경로 상태 정보 없음) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 리프트 모름 / 6초 전 앞 사람 때문에 정지, 6초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving (assumed: the stop signal cleared; no wheel speed or route status data). The lift is unknown. | 로봇이 주행 중입니다(추정: 정지 신호가 풀림, 바퀴 속도·경로 상태 정보 없음). 리프트는 모름입니다. | 애매 |
| 1.7B v15b | The robot is driving again with no waypoints passed and unknown battery status. The obstacle ahead was cleared after 6 s. | 로봇이 지난 경유지 없이, 배터리 상태 모름으로 다시 주행 중입니다.(경로 정보가 없는데 '지난 경유지 없음') 앞의 장애물은 6초 뒤 치워졌습니다. | 애매 |
| 4B v15b | The robot is driving with no route or location data and unknown lift and battery status. The stop caused by a person ahead was cleared 6 s ago. | 로봇이 경로·위치 정보 없이, 리프트·배터리 상태 모름으로 주행 중입니다. 앞사람 때문에 생긴 정지는 6초 전에 풀렸습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with no route and unknown status. The robot started again after an obstacle ahead (person) was cleared after 6 s. | 로봇이 경로 없이, 상태 모름으로 주행 중입니다. 앞의 장애물(사람)이 6초 뒤 비켜 로봇이 다시 출발했습니다. | 맞음 |

## 33. R2:F
- 상황: 주행 중(추정: 정지 신호 풀림, 바퀴 속도·경로 상태 정보 없음) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 리프트 모름 / 8초 전 앞 사람 때문에 정지, 8초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving (assumed: the stop signal cleared; no wheel speed or route status data). The lift is unknown. | 로봇이 주행 중입니다(추정: 정지 신호가 풀림, 바퀴 속도·경로 상태 정보 없음). 리프트는 모름입니다. | 애매 |
| 1.7B v15b | The robot is driving with no route and unknown localization. The battery is unknown. | 로봇이 경로 없이, 위치 추정 모름 상태로 주행 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is driving with no route or location data and unknown lift and battery status. The stop due to a person ahead was cleared 8 s ago. | 로봇이 경로·위치 정보 없이, 리프트·배터리 상태 모름으로 주행 중입니다. 앞사람 때문에 생긴 정지는 8초 전에 풀렸습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with no route and unknown status. The robot started again after an obstacle ahead (person) was cleared after 8 s. | 로봇이 경로 없이, 상태 모름으로 주행 중입니다. 앞의 장애물(사람)이 8초 뒤 비켜 로봇이 다시 출발했습니다. | 맞음 |

## 34. R2:F (드문 경우)
- 상황: 모름 / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 리프트 모름 / 고장: 3 모터 경고 / 0초 전 모터 경고 3건

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is unknown. The lift is unknown, fault: 3 motor warnings and motor warnings 3 0 s ago. | 로봇은 모름입니다. 리프트는 모름이고, 고장: 모터 경고 3건, 그리고 motor warnings 3 0 s ago.(문장이 깨짐) | 깨짐 |
| 1.7B v15b | The robot is in an unknown state with 3 motor warnings. | 로봇은 상태를 모르며 모터 경고가 3건 있습니다. | 맞음 |
| 4B v15b | The robot has an unknown drive state and unknown battery level. Three motor warnings are present. | 로봇의 주행 상태와 배터리 잔량을 모릅니다. 모터 경고가 3건 있습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is in an unknown state with 3 motor warnings. | 로봇은 상태를 모르며 모터 경고가 3건 있습니다. | 맞음 |

## 35. R3 (드문 경우)
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 72% / 최종 목적지까지 약 30m, 경유지 1개 중 1개 남음 / 12초 전 위치 추정 잃음 / 0초 전 위치 추정 되찾음

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 30 m to the final goal and 1 of 1 waypoint left. Localization regained 0 s ago. | 로봇이 최종 목적지까지 약 30m, 경유지 1개(1개 중) 남기고 주행 중입니다. 0초 전 위치 추정을 되찾았습니다. | 맞음 |
| 1.7B v15b | The robot is driving with 1 waypoint left and about 30 m to the final goal. The battery is normal at 72%. The localization was lost (STALE_LOCALIZATION_TF) but has since been regained. | 로봇이 경유지 1개, 최종 목적지까지 약 30m 남기고 주행 중입니다. 배터리는 정상 72%입니다. 위치 추정을 잃었다가(STALE_LOCALIZATION_TF) 지금은 되찾았습니다. | 맞음 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is driving with about 30 m left to the final goal and 1 waypoint left. Localization was lost 12 s ago and has been regained. | 로봇이 최종 목적지까지 약 30m, 경유지 1개 남기고 주행 중입니다. 12초 전 위치 추정을 잃었다가 되찾았습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with 1 waypoint left and about 30 m to the final goal. The battery is normal at 72%. The localization was lost (STALE_LOCALIZATION_TF) but has since been regained. | 로봇이 경유지 1개, 최종 목적지까지 약 30m 남기고 주행 중입니다. 배터리는 정상 72%입니다. 위치 추정을 잃었다가(STALE_LOCALIZATION_TF) 지금은 되찾았습니다. | 맞음 |

## 36. R3 (드문 경우)
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 72% / 최종 목적지까지 약 30m, 경유지 1개 모두 지남 / 27초 전 위치 추정 잃음 / 15초 전 위치 추정 되찾음 / 8초 전 경유지 1개 중 1번째 지남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 30 m to the final goal and its only waypoint passed. Localization regained 15 s ago. | 로봇이 최종 목적지까지 약 30m 남기고 주행 중이며 하나뿐인 경유지는 지났습니다. 15초 전 위치 추정을 되찾았습니다. | 맞음 |
| 1.7B v15b | The robot is driving with about 30 m to the final goal. The battery is normal at 72%. The localization was lost (STALE_LOCALIZATION_TF) and then regained. The robot has passed waypoint 1 of 1. | 로봇이 최종 목적지까지 약 30m 남기고 주행 중입니다. 배터리는 정상 72%입니다. 위치 추정을 잃었다가(STALE_LOCALIZATION_TF) 다시 찾았습니다. 로봇은 경유지 1개 중 1개를 지났습니다. | 맞음 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is driving with about 30 m left to the final goal. Localization was lost 27 s ago and regained 15 s ago. | 로봇이 최종 목적지까지 약 30m 남기고 주행 중입니다. 27초 전 위치 추정을 잃었다가 15초 전 되찾았습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with about 30 m to the final goal. The battery is normal at 72%. The localization was lost (STALE_LOCALIZATION_TF) and then regained. The robot has passed waypoint 1 of 1. | 로봇이 최종 목적지까지 약 30m 남기고 주행 중입니다. 배터리는 정상 72%입니다. 위치 추정을 잃었다가(STALE_LOCALIZATION_TF) 다시 찾았습니다. 로봇은 경유지 1개 중 1개를 지났습니다. | 맞음 · 막힘(틀 문장 나감) |

## 37. R3 (드문 경우)
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 72% / 최종 목적지까지 약 20m, 경유지 1개 모두 지남 / 22초 전 위치 추정 되찾음 / 15초 전 경유지 1개 중 1번째 지남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 20 m to the final goal and its only waypoint passed. Localization regained 22 s ago. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중이며 하나뿐인 경유지는 지났습니다. 22초 전 위치 추정을 되찾았습니다. | 맞음 |
| 1.7B v15b | The robot is driving with about 20 m left to the final goal. The battery is normal at 72%. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중입니다. 배터리는 정상 72%입니다. | 맞음 |
| 4B v15b | The robot is driving with about 20 m left to the final goal. All waypoints have been passed. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중입니다. 경유지는 모두 지났습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with about 20 m left to the final goal. The battery is normal at 72%. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중입니다. 배터리는 정상 72%입니다. | 맞음 |

## 38. R3 (드문 경우)
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 72% / 최종 목적지까지 약 0m, 경유지 1개 모두 지남 / 도착 뒤 센서 잠듦 / 고장: collision_monitor 노드 꺼짐 / 0초 전 collision_monitor 노드 꺼짐

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle at the final goal. Fault: collision_monitor node down and collision_monitor node went inactive 0 s ago. | 로봇이 최종 목적지에서 대기 중입니다. 고장: collision_monitor 노드 꺼짐, 그리고 0초 전 collision_monitor 노드가 꺼졌습니다.(중복) | 깨짐 |
| 1.7B v15b | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is normal at 72%. The collision_monitor node is inactive. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 배터리는 정상 72%입니다. collision_monitor 노드가 꺼져 있습니다. | 맞음 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is idle with all 1 waypoint passed and about 0 m left to the final goal. The collision_monitor node is down. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. collision_monitor 노드가 꺼졌습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is normal at 72%. The collision_monitor node is inactive. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 배터리는 정상 72%입니다. collision_monitor 노드가 꺼져 있습니다. | 맞음 |

- 메모: R1: 고장과 사건 중복

## 39. R3 (드문 경우)
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 72% / 최종 목적지까지 약 0m, 경유지 1개 모두 지남 / 도착 뒤 센서 잠듦 / 17초 전 collision_monitor 노드 꺼짐 / 2초 전 collision_monitor 노드 다시 켜짐

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle at the final goal. Collision_monitor node active again 2 s ago. | 로봇이 최종 목적지에서 대기 중입니다. 2초 전 collision_monitor 노드가 다시 켜졌습니다. | 맞음 |
| 1.7B v15b | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is normal at 72%. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 배터리는 정상 72%입니다. | 맞음 |
| 4B v15b | The robot is idle at the final goal with no one nearby. Sensors are asleep after arrival. | 로봇이 주변에 아무도 없이 최종 목적지에서 대기 중입니다. 도착 뒤 센서가 잠들었습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is normal at 72%. The collision_monitor node was inactive 17 s ago and has since become active. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 배터리는 정상 72%입니다. collision_monitor 노드가 17초 전 꺼졌다가 그 뒤 다시 켜졌습니다. | 맞음 |

## 40. R1:B
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 41% / 경로 없음 / 도착 뒤 센서 잠듦 / 28초 전 출발 / 5초 전 도착(경로 상태·동작 성공으로 판단) / 0초 전 도착 뒤 센서 잠듦

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle. | 로봇이 대기 중입니다. | 맞음 |
| 1.7B v15b | The robot is idle with no waypoints and about to start moving. The battery is normal at 41%. | 로봇이 경유지 없이 곧 움직이려 하며 대기 중입니다.(곧 움직인다는 것은 사실 글에 없음) 배터리는 정상 41%입니다. | 틀림 |
| 4B v15b | The robot is idle with no route and sensors asleep after arrival. | 로봇이 경로 없이 대기 중이며 도착 뒤 센서가 잠들었습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with no one nearby and a battery of 41% (normal). The robot has started moving 28 seconds ago and arrived 5 seconds ago. The sensors are asleep after arrival. | 로봇이 주변에 아무도 없고 배터리 41%(정상)인 채 대기 중입니다. 로봇은 28초 전 움직이기 시작해 5초 전 도착했습니다. 도착 뒤 센서가 잠들었습니다. | 맞음 · 막힘(틀 문장 나감) |

- 메모: L17: 도착 뒤 대기인데 "about to start moving"

## 41. R1:B
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 45% / 경로 없음 / 6초 전 앞 사람 때문에 정지, 6초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving. It started again after a stop for a person that lasted 6 s. | 로봇이 주행 중입니다. 사람 때문에 6초 멈췄다가 다시 출발했습니다. | 맞음 |
| 1.7B v15b | The robot is driving with no route and no one nearby. The battery is normal at 45%. | 로봇이 경로 없이, 주변에 아무도 없이 주행 중입니다. 배터리는 정상 45%입니다. | 맞음 |
| 4B v15b | The robot is driving with no route defined and no place name. The obstacle ahead of a person was cleared 6 s ago. | 로봇이 정해진 경로와 장소 이름 없이 주행 중입니다. 사람 앞 장애물이 6초 전 치워졌습니다.(어색) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with no route and no one nearby. The battery is normal at 45%. | 로봇이 경로 없이, 주변에 아무도 없이 주행 중입니다. 배터리는 정상 45%입니다. | 맞음 |

## 42. R2:D — 같은 사실 글 2번
- 상황: 대기 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 0m, 경유지 1개 모두 지남 / 리프트 내려가 쉼 / 도착 뒤 센서 잠듦 / 28초 전 리프트 내리기 시작 / 15초 전 도착 뒤 센서 잠듦

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle at the final goal. The lift is down. | 로봇이 최종 목적지에서 대기 중입니다. 리프트는 내려가 있습니다. | 맞음 |
| 1.7B v15b | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The lift is down, resting, and the sensors are asleep after arrival. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 리프트는 내려가 쉬고 있고 도착 뒤 센서가 잠들었습니다. | 맞음 |
| 4B v15b | The robot is idle with the lift down and resting, resting at the final goal with no distance left. Sensor data is asleep after arrival. | 로봇이 리프트를 내린 채 쉬며 대기 중이고, 남은 거리 없이 최종 목적지에서 쉬고 있습니다. 도착 뒤 센서 데이터가 잠들었습니다.(어색한 반복) | 애매 |
| 1.7B 세 문장(v18c) | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The lift is down and resting. The sensors are asleep after arrival. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 리프트는 내려가 쉬고 있습니다. 도착 뒤 센서가 잠들었습니다. | 맞음 · 막힘(틀 문장 나감) |

## 43. R2:A — 같은 사실 글 2번
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 80% / 최종 목적지까지 약 30m, 경유지 1개 중 1개 남음 / 리프트 내려가 쉼 / 7초 전 앞 사람 때문에 정지, 7초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 30 m to the final goal and 1 of 1 waypoint left. The lift is down and it started again after a stop for a person that lasted 7 s. | 로봇이 최종 목적지까지 약 30m, 경유지 1개(1개 중) 남기고 주행 중입니다. 리프트는 내려가 있고, 사람 때문에 7초 멈췄다가 다시 출발했습니다. | 맞음 |
| 1.7B v15b | The robot is driving with 1 waypoint left and about 30 m to the final goal. The battery is normal at 8%. | 로봇이 경유지 1개, 최종 목적지까지 약 30m 남기고 주행 중입니다. 배터리는 정상 8%입니다.(실제 80%) | 틀림 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is driving with 1 waypoint left and about 30 m to the final goal. The lift is down and resting. | 로봇이 경유지 1개, 최종 목적지까지 약 30m 남기고 주행 중입니다. 리프트는 내려가 쉬고 있습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with 1 waypoint left and about 30 m to the final goal. The battery is normal at 80%. | 로봇이 경유지 1개, 최종 목적지까지 약 30m 남기고 주행 중입니다. 배터리는 정상 80%입니다. | 맞음 |

- 메모: L17: 80%를 "8%"(막음)

## 44. R1:D
- 상황: 정지 / 정지 원인: 앞 장애물 / 앞 0.9m 장애물(사람) / 주변 사람 1명(가장 가까운 0.9m) / 배터리 모름 / 최종 목적지까지 약 10m / 24초 전 주행 요청 받음 / 24초 전 새 목적지 받음 / 24초 전 센서 깨어남 / 21초 전 출발 / 0초 전 앞 사람 때문에 정지, 아직 안 풀림(0초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a person is 0.9 m ahead, with about 10 m to the final goal. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. 최종 목적지까지 약 10m입니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a person is 0.9 m ahead, with 10 m left to the final goal. The battery is unknown. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 최종 목적지까지 10m 남았습니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot has stopped because a person is 0.9 m ahead. Cause unknown. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. 원인 모름.(원인이 사람인데 모른다고 함) | 틀림 · 막힘(틀 문장 나감) |
| 1.7B 세 문장(v18c) | The robot has stopped because a person is 0.9 m ahead, with 10 m left to the final goal. The battery is unknown. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 최종 목적지까지 10m 남았습니다. 배터리는 모름입니다. | 맞음 |

## 45. R1:C
- 상황: 정지 / 정지 원인: 앞 장애물 / 앞 0.9m 장애물(사람) / 주변 사람 1명(가장 가까운 0.9m) / 배터리 정상 41% / 최종 목적지까지 약 11m / 22초 전 주행 요청 받음 / 22초 전 새 목적지 받음 / 19초 전 출발 / 0초 전 앞 사람 때문에 정지, 아직 안 풀림(0초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a person is 0.9 m ahead, with about 11 m to the final goal. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. 최종 목적지까지 약 11m입니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a person is 0.9 m ahead, with 11 m left to the final goal. The battery is normal at 41%. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 최종 목적지까지 11m 남았습니다. 배터리는 정상 41%입니다. | 맞음 |
| 4B v15b | The robot has stopped because a person is 0.9 m ahead. The route has about 11 m left to the final goal. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. 경로는 최종 목적지까지 약 11m 남았습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has stopped because a person is 0.9 m ahead, with 11 m left to the final goal. The battery is normal at 41%. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 최종 목적지까지 11m 남았습니다. 배터리는 정상 41%입니다. | 맞음 |

## 46. R1:B (드문 경우)
- 상황: 정지 / 정지 원인: 앞 장애물 / 앞 0.9m 장애물(사람) / 주변 사람 1명(가장 가까운 0.9m) / 배터리 정상 40% / 경로 없음 / 18초 전 앞 사람 때문에 정지, 7초 뒤 풀려 재출발 / 0초 전 앞 사람 때문에 정지, 아직 안 풀림(0초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a person is 0.9 m ahead. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a person is 0.9 m ahead, with all waypoints passed. The battery is normal at 40%. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 경유지는 모두 지났습니다.(경로 정보 없음) 배터리는 정상 40%입니다. | 틀림 |
| 4B v15b | The robot has stopped because a person is 0.9 m ahead. The obstacle was cleared 7 s ago but stopped again 0 s ago. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. 장애물은 7초 전 치워졌지만 0초 전 다시 멈췄습니다.(시각이 틀림) | 틀림 · 막힘(틀 문장 나감) |
| 1.7B 세 문장(v18c) | The robot has stopped because a person is 0.9 m ahead, with all waypoints passed and about 70 m left to the final goal. The battery is normal at 40%. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 경유지는 모두 지났으며 최종 목적지까지 약 70m 남았습니다.(경로 정보 없음, 70m 지어냄) 배터리는 정상 40%입니다. | 지어냄 · 막힘(틀 문장 나감) |

- 메모: L17: 경로 없는데 "all waypoints passed" / L4: 시각 틀림(막음) / L17c: "70 m" 지어냄(막음)

## 47. R2:A
- 상황: 도착 / 주변 사람 0명 / 배터리 정상 79% / 최종 목적지까지 약 0m, 경유지 1개 모두 지남 / 리프트 내려가 쉼 / 10초 전 최종 목적지 도착 / 8초 전 리프트 내리기 시작

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has arrived at the final goal. The lift is down. | 로봇이 최종 목적지에 도착했습니다. 리프트는 내려가 있습니다. | 맞음 |
| 1.7B v15b | The robot has arrived at the final goal. The lift is down and resting. | 로봇이 최종 목적지에 도착했습니다. 리프트는 내려가 쉬고 있습니다. | 맞음 |
| 4B v15b | The robot has arrived at the final goal with no people nearby and the lift down, resting. The battery is normal at 79%. | 로봇이 주변에 아무도 없이 리프트를 내리고 쉬는 채로 최종 목적지에 도착했습니다. 배터리는 정상 79%입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has arrived at the final goal. The lift is down and resting. | 로봇이 최종 목적지에 도착했습니다. 리프트는 내려가 쉬고 있습니다. | 맞음 |

## 48. R2:C
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 78% / 최종 목적지까지 약 40m / 리프트 내려가 쉼 / 3초 전 주행 요청 받음 / 3초 전 새 목적지 받음 / 0초 전 출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 40 m to the final goal. The lift is down. | 로봇이 최종 목적지까지 약 40m 남기고 주행 중입니다. 리프트는 내려가 있습니다. | 맞음 |
| 1.7B v15b | The robot is driving with 40 m left to the final goal. The battery is normal at 78%. | 로봇이 최종 목적지까지 40m 남기고 주행 중입니다. 배터리는 정상 78%입니다. | 맞음 |
| 4B v15b | The robot is driving with the lift down and resting, about 40 m left to the final goal. | 로봇이 리프트를 내리고 쉬는 채로 최종 목적지까지 약 40m 남기고 주행 중입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with 40 m left to the final goal. The battery is normal at 78%. | 로봇이 최종 목적지까지 40m 남기고 주행 중입니다. 배터리는 정상 78%입니다. | 맞음 |

## 49. R2:A
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 79% / 최종 목적지까지 약 0m, 경유지 1개 모두 지남 / 리프트 내려가 쉼 / 도착 뒤 센서 잠듦 / 28초 전 리프트 내리기 시작 / 15초 전 도착 뒤 센서 잠듦

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle at the final goal. The lift is down. | 로봇이 최종 목적지에서 대기 중입니다. 리프트는 내려가 있습니다. | 맞음 |
| 1.7B v15b | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is normal at 79%. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 배터리는 정상 79%입니다. | 맞음 |
| 4B v15b | The robot is idle with the lift down and resting. The route is at 0 m left to the final goal. | 로봇이 리프트를 내리고 쉬는 채로 대기 중입니다. 경로는 최종 목적지까지 0m입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is normal at 79%. The lift is down, resting, and the sensors are asleep after arrival. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 배터리는 정상 79%입니다. 리프트는 내려가 쉬고 있고 도착 뒤 센서가 잠들었습니다. | 맞음 · 막힘(틀 문장 나감) |

## 50. R1:B
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 41% / 경로 없음 / 도착 뒤 센서 잠듦 / 20초 전 도착(경로 상태·동작 성공으로 판단) / 15초 전 도착 뒤 센서 잠듦

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle. | 로봇이 대기 중입니다. | 맞음 |
| 1.7B v15b | The robot is idle with no waypoints and about to start again. The battery is normal at 41%. | 로봇이 경유지 없이 곧 다시 출발하려 하며 대기 중입니다.(곧 출발한다는 것은 사실 글에 없음) 배터리는 정상 41%입니다. | 틀림 |
| 4B v15b | The robot is idle with no route and sensors asleep after arrival. | 로봇이 경로 없이 대기 중이며 도착 뒤 센서가 잠들었습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with no one nearby and a battery of 41% (normal). The robot has arrived and the sensors were asleep after arrival. | 로봇이 주변에 아무도 없고 배터리 41%(정상)인 채 대기 중입니다. 로봇은 도착했고 도착 뒤 센서가 잠들었습니다. | 맞음 |

- 메모: L17: "about to start again" 틀림

## 51. R2:A — 같은 사실 글 2번
- 상황: 주행 중 / 앞 0.6m 장애물(사람) / 주변 사람 2명(가장 가까운 0.6m) / 배터리 정상 79% / 최종 목적지까지 약 10m, 경유지 1개 모두 지남 / 리프트 올라가 쉼

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with a person 0.6 m ahead and about 10 m to the final goal and its only waypoint passed. The lift is up. | 로봇이 앞 0.6m에 사람을 두고 최종 목적지까지 약 10m 남긴 채 주행 중이며 하나뿐인 경유지는 지났습니다. 리프트는 올라가 있습니다. | 맞음 |
| 1.7B v15b | The robot is driving with a person 0.6 m ahead, and 2 people nearby. The battery is normal at 79%. | 로봇이 앞 0.6m에 사람을 두고, 주변에 2명이 있는 채 주행 중입니다. 배터리는 정상 79%입니다. | 맞음 |
| 4B v15b | The robot is driving with the lift up and about 10 m left to the final goal. A person is 0.6 m ahead and two people are nearby, nearest at 0.6 m. | 로봇이 리프트를 올린 채 최종 목적지까지 약 10m 남기고 주행 중입니다. 앞 0.6m에 사람이 있고 주변에 2명, 가장 가까운 사람은 0.6m입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with 1 waypoint passed and about 10 m to the final goal. The battery is normal at 79%. | 로봇이 경유지 1개를 지나 최종 목적지까지 약 10m 남기고 주행 중입니다. 배터리는 정상 79%입니다. | 맞음 |

## 52. R1:D
- 상황: 주행 중 / 앞 0.6m 장애물(사람) / 주변 사람 2명(가장 가까운 0.6m) / 배터리 모름 / 최종 목적지까지 약 9m, 경유지 1개 모두 지남 / 23초 전 경유지 1개 중 1번째 지남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with a person 0.6 m ahead and about 9 m to the final goal and its only waypoint passed. | 로봇이 앞 0.6m에 사람을 두고 최종 목적지까지 약 9m 남긴 채 주행 중이며 하나뿐인 경유지는 지났습니다. | 맞음 |
| 1.7B v15b | The robot is driving with 0 people nearby, 2 obstacles ahead, and about 9 m to the final goal. The battery is unknown. | 로봇이 주변 사람 0명, 앞 장애물 2개인 채 최종 목적지까지 약 9m 남기고 주행 중입니다.(실제는 앞 0.6m에 사람, 주변 2명) 배터리는 모름입니다. | 틀림 |
| 4B v15b | The robot is driving with a person 0.6 m ahead and two people nearby, nearest 0.6 m. Battery level is unknown. | 로봇이 앞 0.6m에 사람을 두고 주변에 2명(가장 가까운 0.6m)인 채 주행 중입니다. 배터리 잔량은 모릅니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with 0 people nearby and about 9 m left to the final goal. The battery is unknown. | 로봇이 주변 사람 0명인 채 최종 목적지까지 약 9m 남기고 주행 중입니다.(실제는 앞 0.6m에 사람) 배터리는 모름입니다. | 틀림 |

- 메모: L17·L17c: 사람이 앞에 있는데 "0 people nearby"

## 53. R2:A
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 80% / 최종 목적지까지 약 0m, 경유지 1개 모두 지남 / 리프트 내려가 쉼 / 도착 뒤 센서 잠듦 / 20초 전 최종 목적지 도착 / 15초 전 도착 뒤 센서 잠듦

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle at the final goal. The lift is down. | 로봇이 최종 목적지에서 대기 중입니다. 리프트는 내려가 있습니다. | 맞음 |
| 1.7B v15b | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is normal at 80%. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 배터리는 정상 80%입니다. | 맞음 |
| 4B v15b | The robot is idle with the lift down and resting, having arrived at the final goal. Sensors are asleep until next command. | 로봇이 리프트를 내리고 쉬는 채로 최종 목적지에 도착해 대기 중입니다. 다음 명령 때까지 센서가 잠들어 있습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is normal at 80%. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 배터리는 정상 80%입니다. | 맞음 |

## 54. R1:D
- 상황: 주행 중 / 앞 0.9m 장애물(사람) / 주변 사람 1명(가장 가까운 0.9m) / 배터리 모름 / 최종 목적지까지 약 40m, 경유지 1개 중 1개 남음

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with a person 0.9 m ahead and about 40 m to the final goal and 1 of 1 waypoint left. | 로봇이 앞 0.9m에 사람을 두고 최종 목적지까지 약 40m, 경유지 1개(1개 중) 남긴 채 주행 중입니다. | 맞음 |
| 1.7B v15b | The robot is driving with a person 0.9 m ahead, 1 person near, and about 40 m to the final goal. The battery is unknown. | 로봇이 앞 0.9m에 사람을 두고, 근처에 1명이 있는 채 최종 목적지까지 약 40m 남기고 주행 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is driving with a person 0.9 m ahead and about 40 m to the final goal. Cause unknown. | 로봇이 앞 0.9m에 사람을 두고 최종 목적지까지 약 40m 남기고 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with a person 0.9 m ahead, 1 person near, and about 40 m to the final goal. The battery is unknown. | 로봇이 앞 0.9m에 사람을 두고, 근처에 1명이 있는 채 최종 목적지까지 약 40m 남기고 주행 중입니다. 배터리는 모름입니다. | 맞음 |

## 55. R1:B
- 상황: 주행 중 / 앞 0.9m 장애물(사람) / 주변 사람 1명(가장 가까운 0.9m) / 배터리 정상 40% / 경로 없음 / 17초 전 앞 사람 때문에 정지, 7초 뒤 풀려 재출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with a person 0.9 m ahead. It started again after a stop for a person that lasted 7 s. | 로봇이 앞 0.9m에 사람을 두고 주행 중입니다. 사람 때문에 7초 멈췄다가 다시 출발했습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a person is 0.9 m ahead, cleared after 7 s, and is now driving again. | 앞 0.9m의 사람 때문에 로봇이 멈췄다가 7초 뒤 풀려 지금은 다시 주행 중입니다.(처음에 '멈췄다'고 해 헷갈림) | 애매 |
| 4B v15b | The robot is driving with a person 0.9 m ahead and no route set. The battery is normal at 40%. | 로봇이 앞 0.9m에 사람을 두고 정해진 경로 없이 주행 중입니다. 배터리는 정상 40%입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has stopped because a person is 0.9 m ahead, cleared after 7 s, and is now starting again. | 앞 0.9m의 사람 때문에 로봇이 멈췄다가 7초 뒤 풀려 지금 다시 출발하고 있습니다.(지금은 주행 중) | 틀림 · 막힘(틀 문장 나감) |

- 메모: L17c: 주행 중인데 "has stopped … starting again"(막음)

## 56. R1:C
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 40% / 최종 목적지까지 약 0m / 26초 전 출발 / 15초 전 앞 사람 때문에 정지, 4초 뒤 풀려 재출발 / 0초 전 최종 목적지 도착 / 주변 안내: 도착

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle at the final goal. | 로봇이 최종 목적지에서 대기 중입니다. | 맞음 |
| 1.7B v15b | The robot arrived at the final goal. | 로봇이 최종 목적지에 도착했습니다. | 맞음 |
| 4B v15b | The robot is idle at the final goal with no one nearby. The battery is 40% and normal. | 로봇이 주변에 아무도 없이 최종 목적지에서 대기 중입니다. 배터리는 40%이고 정상입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has arrived at the final goal. | 로봇이 최종 목적지에 도착했습니다. | 맞음 |

## 57. R2:D
- 상황: 주행 중 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 50m, 경유지 1개 중 1개 남음 / 리프트 올라가 쉼 / 23초 전 리프트 올리기 시작 / 15초 전 주행 요청 받음 / 15초 전 새 목적지 받음 / 15초 전 센서 깨어남 / 12초 전 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 50 m to the final goal and 1 of 1 waypoint left. The lift is up. | 로봇이 최종 목적지까지 약 50m, 경유지 1개(1개 중) 남기고 주행 중입니다. 리프트는 올라가 있습니다. | 맞음 |
| 1.7B v15b | The robot is driving with 1 waypoint left and about 50 m to the final goal. The lift is up and resting. | 로봇이 경유지 1개, 최종 목적지까지 약 50m 남기고 주행 중입니다. 리프트는 올라가 쉬고 있습니다. | 맞음 |
| 4B v15b | The robot is driving with the lift up and about 50 m left to the final goal. Battery level is unknown. | 로봇이 리프트를 올린 채 최종 목적지까지 약 50m 남기고 주행 중입니다. 배터리 잔량은 모릅니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with 1 waypoint left and about 50 m to the final goal. The lift is up and resting. | 로봇이 경유지 1개, 최종 목적지까지 약 50m 남기고 주행 중입니다. 리프트는 올라가 쉬고 있습니다. | 맞음 |

## 58. R1:B
- 상황: 주행 중 / 앞 0.9m 장애물(사람) / 주변 사람 1명(가장 가까운 0.9m) / 배터리 정상 45% / 경로 없음

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with a person 0.9 m ahead. | 로봇이 앞 0.9m에 사람을 두고 주행 중입니다. | 맞음 |
| 1.7B v15b | The robot is driving with a person 0.9 m ahead, and about 70 m to the final goal. The battery is normal at 45%. | 로봇이 앞 0.9m에 사람을 두고 최종 목적지까지 약 70m 남기고 주행 중입니다.(경로 정보 없음, 70m 지어냄) 배터리는 정상 45%입니다. | 지어냄 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is driving with a person 0.9 m ahead and no route set. | 로봇이 앞 0.9m에 사람을 두고 정해진 경로 없이 주행 중입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with a person 0.9 m ahead, and all waypoints passed. The battery is normal at 45%. | 로봇이 앞 0.9m에 사람을 두고 경유지를 모두 지난 채 주행 중입니다.(경로 정보 없음) 배터리는 정상 45%입니다. | 지어냄 |

- 메모: L17: "70 m"(막음) / L17c: 경로 없는데 "all waypoints passed"(나감)

## 59. R1:D
- 상황: 주행 중 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 11m / 27초 전 주행 요청 받음 / 27초 전 새 목적지 받음 / 27초 전 센서 깨어남 / 24초 전 출발 / 5초 전 앞 사람 때문에 정지, 5초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 11 m to the final goal. It started again after a stop for a person that lasted 5 s. | 로봇이 최종 목적지까지 약 11m 남기고 주행 중입니다. 사람 때문에 5초 멈췄다가 다시 출발했습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a person is 0.9 m ahead, cleared after 5 s, and is now starting again. | 앞 0.9m의 사람 때문에 로봇이 멈췄다가 5초 뒤 풀려 지금 다시 출발하고 있습니다.(0.9m는 사실 글에 없음) | 지어냄 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is driving with about 11 m left to the final goal. The battery level is unknown. | 로봇이 최종 목적지까지 약 11m 남기고 주행 중입니다. 배터리 잔량은 모릅니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with about 11 m left to the final goal. The battery is unknown. The robot has stopped because a person is 0.9 m ahead, cleared after 5 s, and is now starting again. | 로봇이 최종 목적지까지 약 11m 남기고 주행 중입니다. 배터리는 모름입니다. 앞 0.9m의 사람 때문에 멈췄다가 5초 뒤 풀려 지금 다시 출발하고 있습니다.(0.9m는 사실 글에 없음) | 지어냄 · 막힘(틀 문장 나감) |

- 메모: L17·L17c: "0.9 m" 지어냄(막음)

## 60. R2:B
- 상황: 도착 / 주변 사람 0명 / 배터리 정상 81% / 경로 없음 / 리프트 올라가 쉼 / 0초 전 도착(경로 상태·동작 성공으로 판단) / 주변 안내: 도착

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has arrived at the final goal. The lift is up. | 로봇이 최종 목적지에 도착했습니다. 리프트는 올라가 있습니다. | 맞음 |
| 1.7B v15b | The robot has arrived with the lift up and resting. | 로봇이 리프트를 올리고 쉬는 채로 도착했습니다. | 맞음 |
| 4B v15b | The robot has arrived at the final goal with the lift up and resting. The battery is normal at 81%. | 로봇이 리프트를 올리고 쉬는 채로 최종 목적지에 도착했습니다. 배터리는 정상 81%입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has arrived with the lift up and resting. | 로봇이 리프트를 올리고 쉬는 채로 도착했습니다. | 맞음 |

## 61. R2:D
- 상황: 주행 중 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 20m, 경유지 1개 모두 지남 / 리프트 내려가 쉼 / 18초 전 앞 사람 때문에 정지, 7초 뒤 풀려 재출발 / 0초 전 경유지 1개 중 1번째 지남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 20 m to the final goal and its only waypoint passed. The lift is down and it started again after a stop for a person that lasted 7 s. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중이며 하나뿐인 경유지는 지났습니다. 리프트는 내려가 있고, 사람 때문에 7초 멈췄다가 다시 출발했습니다. | 맞음 |
| 1.7B v15b | The robot is driving with the lift down and about 20 m to the final goal. The battery is unknown. The robot has passed waypoint 1 of 1. | 로봇이 리프트를 내린 채 최종 목적지까지 약 20m 남기고 주행 중입니다. 배터리는 모름입니다. 로봇은 경유지 1개 중 1개를 지났습니다. | 맞음 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is driving with the lift down and resting, about 20 m to the final goal. The battery level is unknown. | 로봇이 리프트를 내리고 쉬는 채로 최종 목적지까지 약 20m 남기고 주행 중입니다. 배터리 잔량은 모릅니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with 20 m left to the final goal. The battery is unknown. The robot has passed waypoint 1 of 1. | 로봇이 최종 목적지까지 20m 남기고 주행 중입니다. 배터리는 모름입니다. 로봇은 경유지 1개 중 1개를 지났습니다. | 맞음 · 막힘(틀 문장 나감) |

## 62. R1:B
- 상황: 정지 / 정지 원인: 앞 장애물 / 앞 0.9m 장애물(사람) / 주변 사람 1명(가장 가까운 0.9m) / 배터리 정상 41% / 경로 없음 / 22초 전 주행 요청 받음 / 22초 전 센서 깨어남 / 19초 전 출발 / 0초 전 앞 사람 때문에 정지, 아직 안 풀림(0초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a person is 0.9 m ahead. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a person is 0.9 m ahead, with 2 waypoints left and about 70 m to the final goal. The battery is normal at 41%. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 경유지 2개와 최종 목적지까지 약 70m가 남았습니다.(경로 정보 없음, 지어냄) 배터리는 정상 41%입니다. | 지어냄 · 막힘(틀 문장 나감) |
| 4B v15b | The robot has stopped because a person is 0.9 m ahead. The route is now none. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. 경로는 이제 없음입니다.(어색) | 애매 |
| 1.7B 세 문장(v18c) | The robot has stopped because a person is 0.9 m ahead, with 2 waypoints left and about 70 m to the final goal. The battery is normal at 41%. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 경유지 2개와 최종 목적지까지 약 70m가 남았습니다.(경로 정보 없음, 지어냄) 배터리는 정상 41%입니다. | 지어냄 · 막힘(틀 문장 나감) |

- 메모: L17·L17c: "2 waypoints, 70 m" 지어냄(막음)

## 63. R1:C
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 41% / 최종 목적지까지 약 20m / 3초 전 주행 요청 받음 / 3초 전 새 목적지 받음 / 0초 전 출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 20 m to the final goal. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중입니다. | 맞음 |
| 1.7B v15b | The robot is driving with about 20 m left to the final goal. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중입니다. | 맞음 |
| 4B v15b | The robot is driving with about 20 m left to the final goal. The battery is 41% and normal. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중입니다. 배터리는 41%이고 정상입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with about 20 m left to the final goal. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중입니다. | 맞음 |

## 64. R1:B
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 41% / 경로 없음 / 3초 전 주행 요청 받음 / 3초 전 센서 깨어남 / 0초 전 출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving. | 로봇이 주행 중입니다. | 맞음 |
| 1.7B v15b | The robot is moving with 41% battery and tracking. | 로봇이 배터리 41%로 위치를 추적하며 움직이고 있습니다.(어색) | 애매 |
| 4B v15b | The robot is driving with no route set and about 0 m to the final goal. The battery is normal at 41%. | 로봇이 정해진 경로 없이 최종 목적지까지 약 0m로 주행 중입니다.(경로 정보가 없는데 0m) 배터리는 정상 41%입니다. | 틀림 |
| 1.7B 세 문장(v18c) | The robot is moving with no route defined and is tracking. | 로봇이 정해진 경로 없이 움직이며 위치를 추적하고 있습니다.(어색) | 애매 |

- 메모: L4: 경로 없는데 "about 0 m to the final goal"

## 65. R1:C
- 상황: 주행 중 / 앞 0.9m 장애물(사람) / 주변 사람 1명(가장 가까운 0.9m) / 배터리 정상 41% / 최종 목적지까지 약 11m / 21초 전 주행 요청 받음 / 21초 전 새 목적지 받음 / 18초 전 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with a person 0.9 m ahead and about 11 m to the final goal. | 로봇이 앞 0.9m에 사람을 두고 최종 목적지까지 약 11m 남기고 주행 중입니다. | 맞음 |
| 1.7B v15b | The robot is driving with a person 0.9 m ahead, 1 person at 0.9 m, and about 11 m to the final goal. The battery is normal at 41%. | 로봇이 앞 0.9m에 사람을 두고(가장 가까운 사람 0.9m) 최종 목적지까지 약 11m 남기고 주행 중입니다. 배터리는 정상 41%입니다. | 맞음 |
| 4B v15b | The robot is driving with a person 0.9 m ahead and about 11 m to the final goal. | 로봇이 앞 0.9m에 사람을 두고 최종 목적지까지 약 11m 남기고 주행 중입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with a person 0.9 m ahead, 1 person at 0.9 m, and about 11 m to the final goal. The battery is normal at 41%. | 로봇이 앞 0.9m에 사람을 두고(가장 가까운 사람 0.9m) 최종 목적지까지 약 11m 남기고 주행 중입니다. 배터리는 정상 41%입니다. | 맞음 |

## 66. R1:B (드문 경우)
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 40% / 경로 없음 / 22초 전 앞 사람 때문에 정지, 7초 뒤 풀려 재출발 / 4초 전 앞 사람 때문에 정지, 4초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving. It started again after a stop for a person that lasted 4 s. | 로봇이 주행 중입니다. 사람 때문에 4초 멈췄다가 다시 출발했습니다. | 맞음 |
| 1.7B v15b | The robot is driving with no route and no people nearby. The battery is normal at 40%. | 로봇이 경로 없이, 주변에 아무도 없이 주행 중입니다. 배터리는 정상 40%입니다. | 맞음 |
| 4B v15b | The robot is driving with no route defined. The robot stopped twice 22 s and 4 s ago due to a person ahead, cleared within 7 s and 4 s respectively. | 로봇이 정해진 경로 없이 주행 중입니다. 22초 전과 4초 전 앞사람 때문에 두 번 멈췄고 각각 7초, 4초 안에 풀렸습니다. | 애매 · 막힘(틀 문장 나감) |
| 1.7B 세 문장(v18c) | The robot is driving with no route and no place name. The battery is normal at 40%. The robot has stopped because a person is 0.9 m ahead, cleared after 7 s, and started again. | 로봇이 경로와 장소 이름 없이 주행 중입니다. 배터리는 정상 40%입니다. 앞 0.9m의 사람 때문에 멈췄다가 7초 뒤 풀려 다시 출발했습니다.(0.9m는 사실 글에 없음) | 지어냄 · 막힘(틀 문장 나감) |

- 메모: L17c: "0.9 m" 지어냄(막음)

## 67. R2:E
- 상황: 주행 중 / 앞 0.9m 장애물(사람) / 주변 사람 1명(가장 가까운 0.9m) / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 리프트 모름 / 28초 전 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with a person 0.9 m ahead. The lift is unknown. | 로봇이 앞 0.9m에 사람을 두고 주행 중입니다. 리프트는 모름입니다. | 맞음 |
| 1.7B v15b | The robot is moving with 1 person 0.9 m ahead, and about 70 m to the final goal. The battery is unknown, and the localization is unknown. | 로봇이 앞 0.9m에 사람 1명을 두고 최종 목적지까지 약 70m 남기고 움직이고 있습니다.(경로 정보 없음, 70m 지어냄) 배터리와 위치 추정은 모름입니다. | 지어냄 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is driving with an obstacle 0.9 m ahead identified as a person. Cause unknown. | 로봇이 앞 0.9m에 사람으로 확인된 장애물을 두고 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is moving with a person 0.9 m ahead, 1 person near, and the battery is unknown. | 로봇이 앞 0.9m에 사람을 두고, 근처에 1명이 있는 채 움직이고 있으며 배터리는 모름입니다. | 맞음 |

- 메모: L17: "70 m" 지어냄(막음)

## 68. R1:E — 같은 사실 글 2번
- 상황: 정지 / 정지 원인: 앞 장애물 / 앞 0.6m 장애물(사람) / 주변 사람 2명(가장 가까운 0.6m) / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 0초 전 앞 사람 때문에 정지, 아직 안 풀림(0초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a person is 0.6 m ahead. | 앞 0.6m에 사람이 있어 로봇이 멈췄습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a person is 0.6 m ahead, with 2 people nearby and the battery unknown. | 앞 0.6m에 사람이 있어 로봇이 멈췄고, 주변에 2명이 있으며 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot has stopped because a person is 0.6 m ahead. Cause unknown. | 앞 0.6m에 사람이 있어 로봇이 멈췄습니다. 원인 모름.(원인이 사람인데 모른다고 함) | 틀림 · 막힘(틀 문장 나감) |
| 1.7B 세 문장(v18c) | The robot has stopped because a person is 0.6 m ahead, with 2 people nearby and the obstacle not cleared. | 앞 0.6m에 사람이 있어 로봇이 멈췄고, 주변에 2명이 있으며 장애물은 아직 치워지지 않았습니다. | 맞음 |

## 69. R2:B
- 상황: 도착 / 주변 사람 0명 / 배터리 정상 79% / 경로 없음 / 리프트 내려가 쉼 / 10초 전 도착(경로 상태·동작 성공으로 판단) / 8초 전 리프트 내리기 시작

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has arrived at the final goal. The lift is down. | 로봇이 최종 목적지에 도착했습니다. 리프트는 내려가 있습니다. | 맞음 |
| 1.7B v15b | The robot has arrived with 79% battery remaining. The lift is down and resting. | 로봇이 배터리 79%를 남기고 도착했습니다. 리프트는 내려가 쉬고 있습니다. | 맞음 |
| 4B v15b | The robot has arrived at the final goal with the lift down and resting. The battery is normal at 79%. | 로봇이 리프트를 내리고 쉬는 채로 최종 목적지에 도착했습니다. 배터리는 정상 79%입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has arrived with 79% battery remaining. The lift is down and resting. | 로봇이 배터리 79%를 남기고 도착했습니다. 리프트는 내려가 쉬고 있습니다. | 맞음 |

## 70. R2:A
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 78% / 최종 목적지까지 약 0m / 리프트 내려가 쉼 / 도착 뒤 센서 잠듦 / 5초 전 최종 목적지 도착 / 0초 전 도착 뒤 센서 잠듦

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle at the final goal. The lift is down. | 로봇이 최종 목적지에서 대기 중입니다. 리프트는 내려가 있습니다. | 맞음 |
| 1.7B v15b | The robot is idle with 0 m left to the final goal. The battery is normal at 78%. | 로봇이 최종 목적지까지 0m 남은 채 대기 중입니다. 배터리는 정상 78%입니다. | 맞음 |
| 4B v15b | The robot is idle with the lift down and resting, having arrived at the final goal. Sensors are asleep until next command. | 로봇이 리프트를 내리고 쉬는 채로 최종 목적지에 도착해 대기 중입니다. 다음 명령 때까지 센서가 잠들어 있습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with 0 m left to the final goal. The battery is normal at 78%. | 로봇이 최종 목적지까지 0m 남은 채 대기 중입니다. 배터리는 정상 78%입니다. | 맞음 |

## 71. R1:B (드문 경우)
- 상황: 도착 / 주변 사람 0명 / 배터리 정상 40% / 경로 없음 / 26초 전 출발 / 15초 전 앞 사람 때문에 정지, 4초 뒤 풀려 재출발 / 0초 전 도착(경로 상태·동작 성공으로 판단) / 주변 안내: 도착

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has arrived at the final goal. | 로봇이 최종 목적지에 도착했습니다. | 맞음 |
| 1.7B v15b | The robot has arrived with 40% battery remaining. | 로봇이 배터리 40%를 남기고 도착했습니다. | 맞음 |
| 4B v15b | The robot has arrived at the final goal. A person was ahead 0.9 m and cleared after 4 s, causing a stop before resuming movement. | 로봇이 최종 목적지에 도착했습니다. 앞 0.9m에 사람이 있었다가 4초 뒤 비켜, 멈췄다가 다시 움직였습니다.(0.9m는 사실 글에 없음) | 지어냄 · 막힘(틀 문장 나감) |
| 1.7B 세 문장(v18c) | The robot has arrived with 40% battery remaining. | 로봇이 배터리 40%를 남기고 도착했습니다. | 맞음 |

- 메모: L4: "0.9 m" 지어냄(막음)

## 72. R2:D
- 상황: 주행 중 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 13m, 경유지 1개 모두 지남 / 리프트 내려가 쉼 / 26초 전 출발 / 15초 전 경유지 1개 중 1번째 지남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 13 m to the final goal and its only waypoint passed. The lift is down. | 로봇이 최종 목적지까지 약 13m 남기고 주행 중이며 하나뿐인 경유지는 지났습니다. 리프트는 내려가 있습니다. | 맞음 |
| 1.7B v15b | The robot is driving with the lift down and about 13 m to the final goal. The battery is unknown. | 로봇이 리프트를 내린 채 최종 목적지까지 약 13m 남기고 주행 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is driving with the lift down and resting, about 13 m left to the final goal. The battery level is unknown. | 로봇이 리프트를 내리고 쉬는 채로 최종 목적지까지 약 13m 남기고 주행 중입니다. 배터리 잔량은 모릅니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with 1 waypoint left and about 13 m to the final goal. The battery is unknown. | 로봇이 경유지 1개, 최종 목적지까지 약 13m 남기고 주행 중입니다.(실제는 경유지를 모두 지남) 배터리는 모름입니다. | 틀림 |

- 메모: L17c: 경유지 다 지났는데 "1 waypoint left"

## 73. R2:F
- 상황: 7초째 정지 / 정지 원인: 앞 장애물 / 앞 0.6m 장애물(사람) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 리프트 모름 / 7초 전 앞 사람 때문에 정지, 아직 안 풀림(7초째)

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a person is 0.6 m ahead. The lift is unknown. | 앞 0.6m에 사람이 있어 로봇이 멈췄습니다. 리프트는 모름입니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a person is 0.6 m ahead, with the battery unknown. | 앞 0.6m에 사람이 있어 로봇이 멈췄고, 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot has stopped because a person is 0.6 m ahead. Cause unknown. | 앞 0.6m에 사람이 있어 로봇이 멈췄습니다. 원인 모름.(원인이 사람인데 모른다고 함) | 틀림 · 막힘(틀 문장 나감) |
| 1.7B 세 문장(v18c) | The robot has stopped because a person is 0.6 m ahead, with the battery unknown. | 앞 0.6m에 사람이 있어 로봇이 멈췄고, 배터리는 모름입니다. | 맞음 |

## 74. R1:C
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 45% / 최종 목적지까지 약 0m, 경유지 1개 모두 지남 / 0초 전 최종 목적지 도착 / 주변 안내: 도착

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle at the final goal. | 로봇이 최종 목적지에서 대기 중입니다. | 맞음 |
| 1.7B v15b | The robot has arrived at the final goal. | 로봇이 최종 목적지에 도착했습니다. | 맞음 |
| 4B v15b | The robot is idle at the final goal with no people nearby. All waypoints have been passed. | 로봇이 주변에 아무도 없이 최종 목적지에서 대기 중입니다. 경유지는 모두 지났습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has arrived at the final goal. | 로봇이 최종 목적지에 도착했습니다. | 맞음 |

## 75. R2:D
- 상황: 정지 / 정지 원인: 앞 장애물 / 앞 0.9m 장애물(사람) / 주변 사람 1명(가장 가까운 0.9m) / 배터리 모름 / 최종 목적지까지 약 20m / 리프트 내려가 쉼 / 0초 전 앞 사람 때문에 정지, 아직 안 풀림(0초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a person is 0.9 m ahead, with about 20 m to the final goal. The lift is down. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 최종 목적지까지 약 20m입니다. 리프트는 내려가 있습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a person is 0.9 m ahead, with all 3 waypoints passed and about 20 m left to the final goal. The battery is unknown. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 경유지 3개를 모두 지났으며 최종 목적지까지 약 20m 남았습니다.(경유지 3개는 지어냄) 배터리는 모름입니다. | 지어냄 · 막힘(틀 문장 나감) |
| 4B v15b | The robot has stopped because a person is 0.9 m ahead. The lift is down and resting. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. 리프트는 내려가 쉬고 있습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has stopped because a person is 0.9 m ahead, with all 3 waypoints passed and about 20 m left to the final goal. The battery is unknown. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 경유지 3개를 모두 지났으며 최종 목적지까지 약 20m 남았습니다.(경유지 3개는 지어냄) 배터리는 모름입니다. | 지어냄 · 막힘(틀 문장 나감) |

- 메모: L17·L17c: "all 3 waypoints" 지어냄(막음)

## 76. R1:D
- 상황: 주행 중 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 9m, 경유지 1개 모두 지남 / 8초 전 앞 사람 때문에 정지, 8초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 9 m to the final goal and its only waypoint passed. It started again after a stop for a person that lasted 8 s. | 로봇이 최종 목적지까지 약 9m 남기고 주행 중이며 하나뿐인 경유지는 지났습니다. 사람 때문에 8초 멈췄다가 다시 출발했습니다. | 맞음 |
| 1.7B v15b | The robot is driving with 9 m left to the final goal. The battery is unknown. | 로봇이 최종 목적지까지 9m 남기고 주행 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is driving with about 9 m left to the final goal. Cause unknown. | 로봇이 최종 목적지까지 약 9m 남기고 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with 9 m left to the final goal. The battery is unknown. | 로봇이 최종 목적지까지 9m 남기고 주행 중입니다. 배터리는 모름입니다. | 맞음 |

## 77. R1:A
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 45% / 최종 목적지까지 약 50m, 경유지 1개 중 1개 남음 / 15초 전 주행 요청 받음 / 15초 전 센서 깨어남 / 12초 전 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 50 m to the final goal and 1 of 1 waypoint left. | 로봇이 최종 목적지까지 약 50m, 경유지 1개(1개 중) 남기고 주행 중입니다. | 맞음 |
| 1.7B v15b | The robot is driving with 1 waypoint left and about 50 m to the final goal. The battery is normal at 45%. | 로봇이 경유지 1개, 최종 목적지까지 약 50m 남기고 주행 중입니다. 배터리는 정상 45%입니다. | 맞음 |
| 4B v15b | The robot is driving with 1 waypoint left and about 50 m to the final goal. | 로봇이 경유지 1개, 최종 목적지까지 약 50m 남기고 주행 중입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with 1 waypoint left and about 50 m to the final goal. The battery is normal at 45%. | 로봇이 경유지 1개, 최종 목적지까지 약 50m 남기고 주행 중입니다. 배터리는 정상 45%입니다. | 맞음 |

## 78. R1:D (드문 경우)
- 상황: 주행 중 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 5m / 22초 전 앞 사람 때문에 정지, 7초 뒤 풀려 재출발 / 4초 전 앞 사람 때문에 정지, 4초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 5 m to the final goal. It started again after a stop for a person that lasted 4 s. | 로봇이 최종 목적지까지 약 5m 남기고 주행 중입니다. 사람 때문에 4초 멈췄다가 다시 출발했습니다. | 맞음 |
| 1.7B v15b | The robot is driving with about 5 m left to the final goal. The battery is unknown. | 로봇이 최종 목적지까지 약 5m 남기고 주행 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is driving with about 5 m left to the final goal. Cause unknown. | 로봇이 최종 목적지까지 약 5m 남기고 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with about 5 m left to the final goal. The battery is unknown. | 로봇이 최종 목적지까지 약 5m 남기고 주행 중입니다. 배터리는 모름입니다. | 맞음 |

## 79. R1:F (드문 경우)
- 상황: 5초째 정지 / 정지 원인: 앞 장애물 / 앞 0.9m 장애물(사람) / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 23초 전 앞 사람 때문에 정지, 9초 뒤 풀려 재출발 / 5초 전 앞 사람 때문에 정지, 아직 안 풀림(5초째)

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a person is 0.9 m ahead. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a person is 0.9 m ahead, with the battery unknown. The robot is now restarting after 9 s since the obstacle was cleared. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 배터리는 모름입니다. 장애물이 치워진 지 9초가 지나 로봇이 지금 다시 출발하고 있습니다.(실제는 지금 멈춰 있음) | 틀림 |
| 4B v15b | The robot has stopped because a person is 0.9 m ahead. Cause unknown. | 앞 0.9m에 사람이 있어 로봇이 멈췄습니다. 원인 모름.(원인이 사람인데 모른다고 함) | 틀림 · 막힘(틀 문장 나감) |
| 1.7B 세 문장(v18c) | The robot has stopped because a person is 0.9 m ahead, with the battery unknown. The robot is now restarting after 9 s since the obstacle was cleared. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 배터리는 모름입니다. 장애물이 치워진 지 9초가 지나 로봇이 지금 다시 출발하고 있습니다.(실제는 지금 멈춰 있음) | 틀림 |

- 메모: L17·L17c: 정지 중인데 "now restarting"(나감) / L4: "Cause unknown"(막음)

## 80. R1:C
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 44% / 최종 목적지까지 약 40m, 경유지 1개 중 1개 남음 / 3초 전 주행 요청 받음 / 3초 전 새 목적지 받음 / 0초 전 출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 40 m to the final goal and 1 of 1 waypoint left. | 로봇이 최종 목적지까지 약 40m, 경유지 1개(1개 중) 남기고 주행 중입니다. | 맞음 |
| 1.7B v15b | The robot is driving with 1 waypoint left and about 40 m to the final goal. The battery is normal at 44%. | 로봇이 경유지 1개, 최종 목적지까지 약 40m 남기고 주행 중입니다. 배터리는 정상 44%입니다. | 맞음 |
| 4B v15b | The robot is driving with 1 waypoint left and about 40 m to the final goal. | 로봇이 경유지 1개, 최종 목적지까지 약 40m 남기고 주행 중입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with 1 waypoint left and about 40 m to the final goal. The battery is normal at 44%. | 로봇이 경유지 1개, 최종 목적지까지 약 40m 남기고 주행 중입니다. 배터리는 정상 44%입니다. | 맞음 |

## 81. R2:E — 같은 사실 글 4번
- 상황: 주행 중 / 주변 사람 0명 / 배터리 모름 / 경로 없음 / 위치 추정 모름 / 리프트 모름 / 0초 전 출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving. The lift is unknown. | 로봇이 주행 중입니다. 리프트는 모름입니다. | 맞음 |
| 1.7B v15b | The robot is moving. | 로봇이 움직이고 있습니다. | 맞음 |
| 4B v15b | The robot is driving with no route, location, or lift information. Cause unknown. | 로봇이 경로·위치·리프트 정보 없이 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is moving. | 로봇이 움직이고 있습니다. | 맞음 |

## 82. R2:B
- 상황: 주행 중 / 앞 0.9m 장애물(사람) / 주변 사람 1명(가장 가까운 0.9m) / 배터리 정상 80% / 경로 없음 / 리프트 내려가 쉼 / 28초 전 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with a person 0.9 m ahead. The lift is down. | 로봇이 앞 0.9m에 사람을 두고 주행 중입니다. 리프트는 내려가 있습니다. | 맞음 |
| 1.7B v15b | The robot is driving with a person 0.9 m ahead, 1 person near, and the battery at 80% (normal). | 로봇이 앞 0.9m에 사람을 두고, 근처에 1명이 있으며 배터리 80%(정상)인 채 주행 중입니다. | 맞음 |
| 4B v15b | The robot is driving with a person 0.9 m ahead, lift down and resting. The route is none. | 로봇이 앞 0.9m에 사람을 두고 리프트를 내리고 쉬는 채로 주행 중입니다. 경로는 없음입니다.(어색) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with a person 0.9 m ahead, and all waypoints passed. The battery is normal at 80%. | 로봇이 앞 0.9m에 사람을 두고 경유지를 모두 지난 채 주행 중입니다.(경로 정보 없음) 배터리는 정상 80%입니다. | 지어냄 |

- 메모: L17c: 경로 없는데 "all waypoints passed"(나감)

## 83. R1:D
- 상황: 대기 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 0m / 도착 뒤 센서 잠듦 / 20초 전 앞 사람 때문에 정지, 4초 뒤 풀려 재출발 / 5초 전 최종 목적지 도착 / 0초 전 도착 뒤 센서 잠듦

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle at the final goal. | 로봇이 최종 목적지에서 대기 중입니다. | 맞음 |
| 1.7B v15b | The robot is idle with 0 m left to the final goal. The battery is unknown. The robot was stopped because a person is 0.9 m ahead, cleared after 4 s, and then started again. The sensors are asleep after arrival. | 로봇이 최종 목적지까지 0m 남은 채 대기 중입니다. 배터리는 모름입니다. 앞 0.9m의 사람 때문에 멈췄다가 4초 뒤 풀려 다시 출발했습니다.(0.9m 지어냄) 도착 뒤 센서가 잠들었습니다. | 지어냄 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is idle after arriving at the final goal. Sensors are asleep until next command. | 로봇이 최종 목적지에 도착한 뒤 대기 중입니다. 다음 명령 때까지 센서가 잠들어 있습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with no one nearby and about 0 m left to the final goal. The battery is unknown. The robot has cleared an obstacle ahead and is now starting again. | 로봇이 주변에 아무도 없이 최종 목적지까지 약 0m인 채 대기 중입니다. 배터리는 모름입니다. 앞 장애물을 치우고 지금 다시 출발하고 있습니다.(실제는 대기 중) | 틀림 · 막힘(틀 문장 나감) |

- 메모: L17: "0.9 m" 지어냄(막음) / L17c: 대기 중인데 "starting again"(막음)

## 84. R2:B
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 78% / 경로 없음 / 리프트 내려가 쉼 / 도착 뒤 센서 잠듦 / 5초 전 도착(경로 상태·동작 성공으로 판단) / 0초 전 도착 뒤 센서 잠듦

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle. The lift is down. | 로봇이 대기 중입니다. 리프트는 내려가 있습니다. | 맞음 |
| 1.7B v15b | The robot is idle with no route and is resting with the lift down. The battery is normal at 78%. | 로봇이 경로 없이 리프트를 내리고 쉬며 대기 중입니다. 배터리는 정상 78%입니다. | 맞음 |
| 4B v15b | The robot is idle with the lift down and resting. Sensors are asleep after arrival. | 로봇이 리프트를 내리고 쉬며 대기 중입니다. 도착 뒤 센서가 잠들었습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with no one nearby and a normal battery of 78%. The robot has arrived and the sensors were asleep after arrival. | 로봇이 주변에 아무도 없고 배터리 정상 78%인 채 대기 중입니다. 로봇은 도착했고 도착 뒤 센서가 잠들었습니다. | 맞음 |

## 85. R2:B (드문 경우)
- 상황: 리프트 동작 중 / 주변 사람 0명 / 배터리 정상 79% / 경로 없음 / 리프트 내려가는 중 / 29초 전 앞 사람 때문에 정지, 6초 뒤 풀려 재출발 / 2초 전 도착(경로 상태·동작 성공으로 판단) / 0초 전 리프트 내리기 시작 / 주변 안내: 리프트 동작

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is stopped while the lift is going down. | 리프트가 내려가는 동안 로봇은 멈춰 있습니다. | 맞음 |
| 1.7B v15b | The robot is lifting with the lift going down. The battery is normal at 79%. | 로봇이 리프트를 내리며 들어 올리는 중입니다.('lifting'과 '내려감'이 맞지 않음) 배터리는 정상 79%입니다. | 틀림 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is operating the lift going down and has arrived at the destination. The battery is 79% (normal). | 로봇이 리프트를 내리는 중이며 목적지에 도착했습니다. 배터리는 79%(정상)입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is lifting with the lift going down. The battery is normal at 79%. | 로봇이 리프트를 내리며 들어 올리는 중입니다.('lifting'과 '내려감'이 맞지 않음) 배터리는 정상 79%입니다. | 틀림 · 막힘(틀 문장 나감) |

- 메모: L17·L17c: 내리는데 "lifting"(막음)

## 86. R2:B
- 상황: 도착 / 주변 사람 0명 / 배터리 정상 81% / 경로 없음 / 리프트 내려가 쉼 / 10초 전 도착(경로 상태·동작 성공으로 판단) / 8초 전 리프트 내리기 시작

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has arrived at the final goal. The lift is down. | 로봇이 최종 목적지에 도착했습니다. 리프트는 내려가 있습니다. | 맞음 |
| 1.7B v15b | The robot has arrived with 81% battery remaining. The lift is down and resting. | 로봇이 배터리 81%를 남기고 도착했습니다. 리프트는 내려가 쉬고 있습니다. | 맞음 |
| 4B v15b | The robot has arrived at the final goal with the lift down and resting. The battery is normal at 81%. | 로봇이 리프트를 내리고 쉬는 채로 최종 목적지에 도착했습니다. 배터리는 정상 81%입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has arrived with 81% battery remaining. The lift is down and resting. | 로봇이 배터리 81%를 남기고 도착했습니다. 리프트는 내려가 쉬고 있습니다. | 맞음 |

## 87. R1:D — 같은 사실 글 2번
- 상황: 주행 중 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 20m, 경유지 1개 모두 지남 / 15초 전 경유지 1개 중 1번째 지남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 20 m to the final goal and its only waypoint passed. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중이며 하나뿐인 경유지는 지났습니다. | 맞음 |
| 1.7B v15b | The robot is driving with all 1 waypoints passed and about 20 m to the final goal. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 20m 남기고 주행 중입니다. | 맞음 |
| 4B v15b | The robot is driving with about 20 m to the final goal. Cause unknown. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with about 20 m left to the final goal. The battery is unknown. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중입니다. 배터리는 모름입니다. | 맞음 |

## 88. R1:D
- 상황: 주행 중 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 30m, 경유지 1개 모두 지남 / 29초 전 앞 사람 때문에 정지, 6초 뒤 풀려 재출발 / 0초 전 경유지 1개 중 1번째 지남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 30 m to the final goal and its only waypoint passed. It started again after a stop for a person that lasted 6 s. | 로봇이 최종 목적지까지 약 30m 남기고 주행 중이며 하나뿐인 경유지는 지났습니다. 사람 때문에 6초 멈췄다가 다시 출발했습니다. | 맞음 |
| 1.7B v15b | The robot is driving with 0 waypoints left and about 30 m to the final goal. The battery is unknown. | 로봇이 남은 경유지 0개, 최종 목적지까지 약 30m인 채 주행 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is driving with about 30 m left to the final goal. Cause unknown. | 로봇이 최종 목적지까지 약 30m 남기고 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with 0 waypoints left and about 30 m to the final goal. The battery is unknown. The robot passed waypoint 1 of 1. | 로봇이 남은 경유지 0개, 최종 목적지까지 약 30m인 채 주행 중입니다. 배터리는 모름입니다. 로봇은 경유지 1개 중 1개를 지났습니다. | 맞음 · 막힘(틀 문장 나감) |

## 89. R2:C
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 81% / 경로 없음 / 리프트 올라가 쉼 / 7초 전 리프트 올리기 시작

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle. The lift is up. | 로봇이 대기 중입니다. 리프트는 올라가 있습니다. | 맞음 |
| 1.7B v15b | The robot is idle with no route and is currently lifting up. | 로봇이 경로 없이 대기 중이며 지금 리프트를 올리는 중입니다.(실제는 이미 올라가 쉬는 중) | 틀림 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is idle with the lift up and resting. | 로봇이 리프트를 올리고 쉬며 대기 중입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with no one nearby, a normal battery of 81%, and the lift is up and resting. The lift started going up 7 s ago. | 로봇이 주변에 아무도 없고 배터리 정상 81%이며 리프트는 올라가 쉬는 채 대기 중입니다. 리프트는 7초 전 올라가기 시작했습니다. | 맞음 · 막힘(틀 문장 나감) |

- 메모: L17: 쉬는데 "lifting up"(막음)

## 90. R2:D
- 상황: 리프트 동작 중 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 0m, 경유지 1개 모두 지남 / 리프트 내려가는 중 / 29초 전 앞 사람 때문에 정지, 6초 뒤 풀려 재출발 / 2초 전 최종 목적지 도착 / 0초 전 리프트 내리기 시작 / 주변 안내: 리프트 동작

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is stopped while the lift is going down. | 리프트가 내려가는 동안 로봇은 멈춰 있습니다. | 맞음 |
| 1.7B v15b | The robot is lifting with the lift going down and about 0 m to the final goal. The battery is unknown. | 로봇이 리프트를 내리며 들어 올리는 중이고 최종 목적지까지 약 0m입니다.('lifting'과 '내려감'이 맞지 않음) 배터리는 모름입니다. | 틀림 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is operating the lift going down and has arrived at the final goal. The battery level is unknown. | 로봇이 리프트를 내리는 중이며 최종 목적지에 도착했습니다. 배터리 잔량은 모릅니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is in lift operation with the lift going down. The robot has arrived at the final goal. | 로봇이 리프트를 내리는 동작 중입니다. 로봇은 최종 목적지에 도착했습니다. | 맞음 |

- 메모: L17: "lifting … going down"(막음)

## 91. R1:D
- 상황: 대기 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 0m, 경유지 1개 모두 지남 / 도착 뒤 센서 잠듦 / 24초 전 출발 / 5초 전 최종 목적지 도착 / 0초 전 도착 뒤 센서 잠듦

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle at the final goal. | 로봇이 최종 목적지에서 대기 중입니다. | 맞음 |
| 1.7B v15b | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is unknown. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 배터리는 모름입니다. | 맞음 |
| 4B v15b | The robot is idle after arriving at the final goal with all 1 waypoint passed. Sensors are asleep until next command. | 로봇이 경유지 1개를 모두 지나 최종 목적지에 도착한 뒤 대기 중입니다. 다음 명령 때까지 센서가 잠들어 있습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is unknown. | 로봇이 경유지 1개를 모두 지나 최종 목적지까지 약 0m인 채 대기 중입니다. 배터리는 모름입니다. | 맞음 |

## 92. R2:B
- 상황: 대기 / 주변 사람 0명 / 배터리 정상 79% / 경로 없음 / 리프트 올라가 쉼 / 도착 뒤 센서 잠듦 / 7초 전 리프트 올리기 시작

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is idle. The lift is up. | 로봇이 대기 중입니다. 리프트는 올라가 있습니다. | 맞음 |
| 1.7B v15b | The robot is idle with no route and is currently lifting up. The battery is normal at 79%. | 로봇이 경로 없이 대기 중이며 지금 리프트를 올리는 중입니다.(실제는 이미 올라가 쉬는 중) 배터리는 정상 79%입니다. | 틀림 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is idle with the lift up and resting. Sensors are asleep after arrival. | 로봇이 리프트를 올리고 쉬며 대기 중입니다. 도착 뒤 센서가 잠들었습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is idle with no route and no people nearby. The battery is normal at 79%. The lift is starting to go up. | 로봇이 경로 없이, 주변에 아무도 없이 대기 중입니다. 배터리는 정상 79%입니다. 리프트가 올라가기 시작하고 있습니다.(실제는 이미 올라가 쉬는 중) | 틀림 · 막힘(틀 문장 나감) |

- 메모: L17: "lifting up"(막음) / L17c: "starting to go up"(막음)

## 93. R1:B
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 45% / 경로 없음 / 3초 전 주행 요청 받음 / 3초 전 센서 깨어남 / 0초 전 출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving. | 로봇이 주행 중입니다. | 맞음 |
| 1.7B v15b | The robot is moving with 45% battery and tracking. | 로봇이 배터리 45%로 위치를 추적하며 움직이고 있습니다.(어색) | 애매 |
| 4B v15b | The robot is driving with no route set and about 0 m to the final goal. The battery is normal at 45%. | 로봇이 정해진 경로 없이 최종 목적지까지 약 0m로 주행 중입니다.(경로 정보가 없는데 0m) 배터리는 정상 45%입니다. | 틀림 |
| 1.7B 세 문장(v18c) | The robot is moving with no route defined and is tracking. | 로봇이 정해진 경로 없이 움직이며 위치를 추적하고 있습니다.(어색) | 애매 |

- 메모: L4: 경로 없는데 "about 0 m to the final goal"

## 94. R1:D
- 상황: 주행 중 / 주변 사람 0명 / 배터리 모름 / 최종 목적지까지 약 40m, 경유지 1개 중 1개 남음 / 3초 전 주행 요청 받음 / 3초 전 새 목적지 받음 / 3초 전 센서 깨어남 / 0초 전 출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 40 m to the final goal and 1 of 1 waypoint left. | 로봇이 최종 목적지까지 약 40m, 경유지 1개(1개 중) 남기고 주행 중입니다. | 맞음 |
| 1.7B v15b | The robot is driving with 1 waypoint left and about 40 m to the final goal. | 로봇이 경유지 1개, 최종 목적지까지 약 40m 남기고 주행 중입니다. | 맞음 |
| 4B v15b | The robot is driving with 1 waypoint left and about 40 m to the final goal. Cause unknown. | 로봇이 경유지 1개, 최종 목적지까지 약 40m 남기고 주행 중입니다. 원인 모름.(맥락 없는 덧붙임) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with 1 waypoint left and about 40 m to the final goal. | 로봇이 경유지 1개, 최종 목적지까지 약 40m 남기고 주행 중입니다. | 맞음 |

## 95. R2:A — 같은 사실 글 2번
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 79% / 최종 목적지까지 약 20m, 경유지 1개 모두 지남 / 리프트 올라가 쉼 / 28초 전 앞 사람 때문에 정지, 4초 뒤 풀려 재출발 / 15초 전 경유지 1개 중 1번째 지남

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 20 m to the final goal and its only waypoint passed. The lift is up and it started again after a stop for a person that lasted 4 s. | 로봇이 최종 목적지까지 약 20m 남기고 주행 중이며 하나뿐인 경유지는 지났습니다. 리프트는 올라가 있고, 사람 때문에 4초 멈췄다가 다시 출발했습니다. | 맞음 |
| 1.7B v15b | The robot is driving with the lift up and about 20 m to the final goal. The battery is normal at 79%. | 로봇이 리프트를 올린 채 최종 목적지까지 약 20m 남기고 주행 중입니다. 배터리는 정상 79%입니다. | 맞음 |
| 4B v15b | The robot is driving with the lift up and about 20 m left to the final goal. The battery is normal at 79%. | 로봇이 리프트를 올린 채 최종 목적지까지 약 20m 남기고 주행 중입니다. 배터리는 정상 79%입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with the lift up and about 20 m to the final goal. The battery is normal at 79%. | 로봇이 리프트를 올린 채 최종 목적지까지 약 20m 남기고 주행 중입니다. 배터리는 정상 79%입니다. | 맞음 |

## 96. R2:B
- 상황: 정지 / 정지 원인: 앞 장애물 / 앞 0.6m 장애물(사람) / 주변 사람 2명(가장 가까운 0.6m) / 배터리 정상 79% / 경로 없음 / 리프트 올라가 쉼 / 0초 전 앞 사람 때문에 정지, 아직 안 풀림(0초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a person is 0.6 m ahead. The lift is up. | 앞 0.6m에 사람이 있어 로봇이 멈췄습니다. 리프트는 올라가 있습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a person is 0.6 m ahead, with 2 people nearby and the lift up. The battery is normal at 79%. | 앞 0.6m에 사람이 있어 로봇이 멈췄고, 주변에 2명이 있으며 리프트는 올라가 있습니다. 배터리는 정상 79%입니다. | 맞음 |
| 4B v15b | The robot is stopped because a person is 0.6 m ahead. The lift is up and resting. | 앞 0.6m에 사람이 있어 로봇이 멈춰 있습니다. 리프트는 올라가 쉬고 있습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has stopped because a person is 0.6 m ahead, with 2 people nearby and the lift up. | 앞 0.6m에 사람이 있어 로봇이 멈췄고, 주변에 2명이 있으며 리프트는 올라가 있습니다. | 맞음 |

## 97. R2:A — 같은 사실 글 2번
- 상황: 정지 / 정지 원인: 앞 장애물 / 앞 0.9m 장애물(사람) / 주변 사람 1명(가장 가까운 0.9m) / 배터리 정상 78% / 최종 목적지까지 약 20m / 리프트 내려가 쉼 / 0초 전 앞 사람 때문에 정지, 아직 안 풀림(0초째) / 주변 안내: 사람·장애물 때문에 정지

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot has stopped because a person is 0.9 m ahead, with about 20 m to the final goal. The lift is down. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 최종 목적지까지 약 20m입니다. 리프트는 내려가 있습니다. | 맞음 |
| 1.7B v15b | The robot has stopped because a person is 0.9 m ahead, with all 3 waypoints passed and about 20 m left to the final goal. The battery is normal at 78%. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 경유지 3개를 모두 지났으며 최종 목적지까지 약 20m 남았습니다.(경유지 3개는 지어냄) 배터리는 정상 78%입니다. | 지어냄 · 막힘(틀 문장 나감) |
| 4B v15b | The robot is stopped because a person is 0.9 m ahead. The lift is down and resting. | 앞 0.9m에 사람이 있어 로봇이 멈춰 있습니다. 리프트는 내려가 쉬고 있습니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot has stopped because a person is 0.9 m ahead, with all 3 waypoints passed and about 20 m left to the final goal. The battery is normal at 78%. | 앞 0.9m에 사람이 있어 로봇이 멈췄고, 경유지 3개를 모두 지났으며 최종 목적지까지 약 20m 남았습니다.(경유지 3개는 지어냄) 배터리는 정상 78%입니다. | 지어냄 · 막힘(틀 문장 나감) |

- 메모: L17·L17c: "all 3 waypoints" 지어냄(막음)

## 98. R1:B
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 44% / 경로 없음 / 8초 전 앞 사람 때문에 정지, 8초 뒤 풀려 재출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving. It started again after a stop for a person that lasted 8 s. | 로봇이 주행 중입니다. 사람 때문에 8초 멈췄다가 다시 출발했습니다. | 맞음 |
| 1.7B v15b | The robot is driving with no route and 8 s since it started again. The battery is normal at 44%. | 로봇이 경로 없이 주행 중이며 다시 출발한 지 8초가 지났습니다.(실제는 막 다시 출발함) 배터리는 정상 44%입니다. | 틀림 |
| 4B v15b | The robot is driving with no route defined and no place name. The obstacle ahead of a person was cleared 8 s ago. | 로봇이 정해진 경로와 장소 이름 없이 주행 중입니다. 사람 앞 장애물이 8초 전 치워졌습니다.(어색) | 애매 |
| 1.7B 세 문장(v18c) | The robot is driving with no route and no one nearby. The battery is normal at 44%. | 로봇이 경로 없이, 주변에 아무도 없이 주행 중입니다. 배터리는 정상 44%입니다. | 맞음 |

- 메모: L17: 막 다시 출발했는데 "8 s since it started again"

## 99. R2:A
- 상황: 주행 중 / 주변 사람 0명 / 배터리 정상 78% / 최종 목적지까지 약 40m / 리프트 내려가 쉼 / 3초 전 주행 요청 받음 / 3초 전 새 목적지 받음 / 3초 전 센서 깨어남 / 0초 전 출발 / 주변 안내: 출발

| 판 | 영어 | 한국어(Claude 번역) | 판정 |
|---|---|---|---|
| R1 규칙 | The robot is driving with about 40 m to the final goal. The lift is down. | 로봇이 최종 목적지까지 약 40m 남기고 주행 중입니다. 리프트는 내려가 있습니다. | 맞음 |
| 1.7B v15b | The robot is driving with 40 m left to the final goal. The battery is normal at 78%. | 로봇이 최종 목적지까지 40m 남기고 주행 중입니다. 배터리는 정상 78%입니다. | 맞음 |
| 4B v15b | The robot is driving with the lift down and resting, about 40 m left to the final goal. | 로봇이 리프트를 내리고 쉬는 채로 최종 목적지까지 약 40m 남기고 주행 중입니다. | 맞음 |
| 1.7B 세 문장(v18c) | The robot is driving with 40 m left to the final goal. The battery is normal at 78%. | 로봇이 최종 목적지까지 40m 남기고 주행 중입니다. 배터리는 정상 78%입니다. | 맞음 |

