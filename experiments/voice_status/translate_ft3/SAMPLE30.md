# ft3 정답 번역 표본 30쌍 (12/14, 사용자 확인용)

정답 1,132쌍(직접 씀) 중 무작위 30쌍. 낱말 규칙: lift→리프트, kiosk→키오스크, waypoint→경유지, final goal→최종 목적지, leg→구간,
emergency stop→비상정지, motor fault→모터 오류, overcurrent→과전류 등(glossary.json). 숫자·단위는 영어와 같게(0.9m, 23%, 7초).

| # | 종류 | 영어 | 한국어 정답 |
|---|---|---|---|
| 1 | 주변 | The robot is moving, please step aside if needed. | 로봇이 움직이니 필요하면 비켜 주세요. |
| 2 | 주변 | The robot has arrived at its destination, please stay clear if moving nearby. | 로봇이 목적지에 도착했습니다. 근처를 지나실 때 떨어져 주세요. |
| 3 | 주변 | The robot is now moving, please stay clear. | 로봇이 지금 움직이니 떨어져 주세요. |
| 4 | 주변 | The robot is backing up to recover from an obstacle ahead, please stay clear. | 로봇이 앞의 장애물에서 빠져나오려고 뒤로 움직이니 비켜 서 주세요. |
| 5 | 주변 | The robot has stopped because a kiosk is 0.7 m ahead, please avoid the area. | 앞 0.7m에 키오스크가 있어 멈췄습니다. 이 근처를 피해 주세요. |
| 6 | 주변 | The robot is starting to move again, please wait. | 로봇이 다시 출발하니 기다려 주세요. |
| 7 | 주변 | The robot has stopped for an obstacle behind, please clear the path. | 뒤에 장애물이 있어 멈췄습니다. 길을 비워 주세요. |
| 8 | 주변 | The robot is lifting; please stay clear. | 로봇이 리프트를 올리는 중이니 떨어져 주세요. |
| 9 | 관제 | The robot is driving with the lift up and resting, 0.6 m ahead of the path, about 40 m to the final goal, and 1 waypoint left. No person or known object is detected. | 로봇이 리프트를 올린 채 주행 중이며 경로 앞 0.6m, 최종 목적지까지 약 40m, 경유지 1곳이 남았습니다. 사람이나 알려진 물체는 감지되지 않았습니다. |
| 10 | 관제 | The robot is stopped for an obstacle ahead, cause is a person 0.9 m in front, not cleared yet. | 로봇이 앞의 장애물 때문에 멈춰 있으며 원인은 앞 0.9m의 사람이고 아직 풀리지 않았습니다. |
| 11 | 관제 | The robot is driving with the battery low at 28%. There is no route. It started again after a 6 s stop for a person ahead, which began 23 s ago. | 로봇이 주행 중이며 배터리가 28%로 부족합니다. 경로는 없습니다. 23초 전 시작된 앞의 사람 때문에 6초 멈춘 뒤 다시 출발했습니다. |
| 12 | 관제 | The robot has stopped due to invalid localization pose. The current distance to the final goal is about 20 m. | 위치 값이 잘못되어 로봇이 멈췄습니다. 지금 최종 목적지까지 약 20m입니다. |
| 13 | 관제 | The robot is driving with a drive phase signal lost fault. Route status was last updated 27 s ago. | 로봇이 주행 중이며 주행 단계 신호가 끊기는 고장이 있습니다. 주행 단계는 27초 전에 마지막으로 갱신되었습니다. |
| 14 | 관제 | The robot has stopped for 30 s because a kiosk is 0.7 m ahead, with the second stop at this spot in 10 min. The battery is low at 29%. The camera shows a white kiosk with cables and monitor, fixed and without people or equipment moving. | 앞 0.7m에 키오스크가 있어 로봇이 30초째 멈춰 있으며 10분 안에 이 자리에서 두 번째 정지입니다. 배터리가 29%로 부족합니다. 카메라에는 케이블과 모니터가 있는 흰 키오스크가 보이며 고정되어 있고 움직이는 사람이나 장비는 없습니다. |
| 15 | 관제 | The robot is probably driving again, but this is assumed without wheel speed or route status data. There is no route. | 로봇이 다시 주행 중인 것으로 보이지만 바퀴 속도와 주행 단계 정보 없이 추정한 것입니다. 경로는 없습니다. |
| 16 | 관제 | The robot has stopped for 13 s because an object 0.6 m ahead is detected, with two stops at this spot in the last 10 min. The battery is low at 21%. The camera shows a black chair target with people and chairs nearby, people working and chairs stationary. | 앞 0.6m에서 물체가 감지되어 로봇이 13초째 멈춰 있으며 최근 10분 동안 이 자리에서 두 번 멈췄습니다. 배터리가 21%로 부족합니다. 카메라에는 검은 의자와 근처의 사람들과 의자가 보이며 사람들은 일하고 있고 의자는 그대로 있습니다. |
| 17 | 관제 | The robot is idle with all 1 waypoints passed and about 0 m to the final goal. The battery is unknown. The lift is down and resting. The sensors are asleep after arrival. Three motor warnings are present. | 로봇이 경유지 1곳을 모두 지나 대기 중이며 최종 목적지까지 약 0m입니다. 배터리는 알 수 없습니다. 리프트는 내려간 채 멈춰 있습니다. 도착 뒤 센서가 쉬고 있습니다. 모터 경고가 세 번 있습니다. |
| 18 | 관제 | The robot is driving with 14 m left to the final goal and has completed all waypoints. | 로봇이 주행 중이며 최종 목적지까지 14m 남았고 경유지를 모두 지났습니다. |
| 19 | 관제 | The robot has arrived at the final goal. A person was ahead 0.9 m and cleared after 4 s, causing a stop before resuming movement. | 로봇이 최종 목적지에 도착했습니다. 앞 0.9m에 사람이 있어 멈췄다가 4초 뒤 풀려 다시 움직였습니다. |
| 20 | 관제 | The robot is driving with all 3 waypoints passed and about 20 m to the final goal, after a 7 s stop for a person 26 s ago. The battery is low at 21%. | 로봇이 26초 전 사람 때문에 7초 멈춘 뒤 다시 주행 중이며 경유지 3곳을 모두 지났고 최종 목적지까지 약 20m입니다. 배터리가 21%로 부족합니다. |
| 21 | 관제 | The robot has stopped because a person is 0.9 m ahead, with the only waypoint passed and about 20 m to the final goal. The battery is low at 37%. | 앞 0.9m에 사람이 있어 로봇이 멈췄으며 하나뿐인 경유지는 지났고 최종 목적지까지 약 20m입니다. 배터리가 37%로 부족합니다. |
| 22 | 관제 | The robot is driving with no route and the lift up. Localization was lost 0 s ago. | 로봇이 경로 없이 리프트를 올린 채 주행 중입니다. 0초 전 위치를 잃었습니다. |
| 23 | 요약 | The robot has driven 40 m in 1 min 32 s and has completed the leg with two stops, one cleared after 5 s and one cleared after 4 s; the battery went from 41% to 40%. | 로봇이 1분 32초 동안 40m를 주행해 구간을 마쳤고 두 번 멈췄습니다. 하나는 5초, 다른 하나는 4초 뒤 풀렸고 배터리는 41%에서 40%로 줄었습니다. |
| 24 | 요약 | The robot has driven 40 m in 1 min 27 s, with a stop for a person that cleared after 5 s; the battery remained at 78%. | 로봇이 1분 27초 동안 40m를 주행했고 사람 때문에 멈췄다가 5초 뒤 풀렸습니다. 배터리는 78%로 그대로였습니다. |
| 25 | 요약 | The leg was completed after 47 s and 20 m driven, with 1 stop(s) (person: 1). | 구간 완료: 47초 동안 20m 주행, 정지 1번(사람 1번). |
| 26 | 요약 | The robot has completed a leg with 2 stops, 84 s and 37 s ago respectively, and a battery of 53% at start and now. | 로봇이 정지 2번으로 구간을 마쳤으며 각각 84초 전과 37초 전이었고 배터리는 시작과 지금 모두 53%입니다. |
| 27 | 요약 | The leg ended (arrival not confirmed) after 47 s (distance unknown), with 1 stop(s) (person: 1). | 구간 끝(도착 확인 안 됨): 47초 동안(거리 모름), 정지 1번(사람 1번). |
| 28 | 요약 | The robot completed a 20 m leg in 54 s with three stops: one for a person cleared after 7 s, one for a person cleared after 4 s, and one with unknown cause not yet cleared; the battery remained at 40%. | 로봇이 54초 동안 20m 구간을 마쳤고 세 번 멈췄습니다. 사람 때문에 7초 뒤 풀림, 사람 때문에 4초 뒤 풀림, 원인 모름으로 아직 풀리지 않음이며 배터리는 40%로 그대로였습니다. |
| 29 | 요약 | The robot has completed a leg with 2 stops, including an obstacle ahead (person) cleared after 5 s and another obstacle ahead (person) cleared after 6 s; the battery remained at 45% throughout the leg. | 로봇이 정지 2번으로 구간을 마쳤으며 앞의 장애물(사람)이 5초 뒤, 또 다른 앞의 장애물(사람)이 6초 뒤 풀렸습니다. 배터리는 구간 내내 45%로 그대로였습니다. |
| 30 | 요약 | The robot has driven 60 m in 2 min 46 s and has completed the leg with 2 stops, including an obstacle ahead (person) cleared in 6 s and an obstacle ahead (kiosk) cleared in 37 s; the battery remains at 28%. | 로봇이 2분 46초 동안 60m를 주행해 구간을 마쳤고 정지 2번 중 앞의 장애물(사람)은 6초, 앞의 장애물(키오스크)은 37초 만에 풀렸습니다. 배터리는 28%로 그대로입니다. |
