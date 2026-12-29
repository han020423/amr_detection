# 12/23 고장일 때 주변 안내를 원인 문장으로

사용자가 "② 원인만"을 골랐습니다. 그래서 고장일 때 주변(스피커) 안내는 이제 짧은 경고("떨어져 주세요·가까이 오지 마세요")를 내지 않고, 관제 확정 원인 문장을 영어·한국어 그대로 말합니다. 끊어 말하기는 다시 걸지 않습니다. 바뀐 경우는 세 가지입니다: 모터 고장 `motor_fault`, 모터 이상 동작 `motor_abnormal`(두 바퀴 안 돎·한쪽만 안 돎·명령 없이 돎), 주행 중 고장 정지 `fault_stop`(RPM 입력 끊김·속도 입력 끊김·주행 프로그램 종료). `fault_stop`은 원인이 정해지는 고장 0.5초 뒤에 한 번만 말하고, 그 전의 임시 문장("로봇이 문제가 생겨 멈췄습니다.")은 주변에 내지 않습니다. 우선 1과 사건마다 한 번 규칙(같은 문장 간격, 모터 이상은 같은 종류 60초)은 그대로이고, 비상정지·장애물 정지·출발 등 다른 안내는 바꾸지 않았습니다. TTS 미리 만들기 목록(`amr_voice_tts/config/prewarm_ko.txt`)은 46개에서 51개가 됐습니다. 더는 말하지 않는 옛 경고 3개를 빼고 원인 문장 8개를 넣었습니다(AMR-02 원인 모름 1개, 이상 동작 4개, 주행 고장 3개). 코드 번호나 받은 고장 글이 들어가는 문장은 넣지 않았습니다. 시험 결과는 amr_status_voice 128개 통과·1개 건너뜀(새 시험 7개 포함), amr_voice_tts 3개 통과입니다(WSL Ubuntu-24.04 + ROS Jazzy). 녹화 5개를 고치기 전(55097cc)과 같은 설정으로 다시 돌린 결과, 바뀐 것은 고장 bag 3개의 `fault_stop` 안내 한 줄씩뿐입니다. 관제 문장과 다른 안내는 5개 모두 같았습니다. 조그 bag 2개는 고장이 없어 안내가 하나도 바뀌지 않았습니다(1405 23개, 1529 25개 모두 같음).

## 녹화 재생에서 바뀐 주변 안내(`tools/replay_bag.py`, 결과 `fault_voice_cause/before_*·after_*.json`)
| 녹화(설정) | 전: 시각·문장 | 후: 시각·문장 |
|---|---|---|
| bags_1221_faults/rpm_loss (amr01) | 13:22:14.59 "The robot stopped because of a problem, please keep away." (문제가 생겨 멈췄습니다. 가까이 오지 마세요.) | 13:22:15.09 "The robot stopped because the wheel speed commands were lost (RPM input timeout). Restart the drive program." (바퀴 속도 명령이 끊겨 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요.) |
| bags_1221_faults/velocity_loss (amr01) | 13:25:56.73 위와 같은 경고 | 13:25:57.23 "The robot stopped because its velocity commands stopped arriving (stale command)." (속도 명령이 끊겨 로봇이 멈췄습니다.) |
| bags_1221_faults/program_exit (amr01) | 13:27:05.89 위와 같은 경고 | 13:27:06.39 "The drive program shut down and the robot stopped. Restart the drive program." (주행 프로그램이 꺼져 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요.) |
| bags_1218/bag1218_1405_small (amr02) | 23개 | 바뀐 것 없음 |
| bags_1216/bag1529_small (amr02) | 25개 | 바뀐 것 없음 |

## 녹화에 없는 모터 안내(가짜 입력 시험 `test/test_fault_voice_cause_1223.py`로 확인)
| 경우 | 전 주변 안내 | 후 주변 안내(= 관제 확정 문장) |
|---|---|---|
| 모터 고장, 고장 글 없음(AMR-02) | 모터 오류가 생겼으니 로봇에서 떨어져 주세요. | "The robot stopped because of a motor fault. The cause was not received." (모터 오류가 생겨 멈췄습니다. 원인은 받지 못했습니다.) |
| 모터 고장, 고장 글 있음(예: Node 1 Heartbeat stale) | 위와 같음 | 고장 글 표 문장, 예: 왼쪽 모터 응답이 끊겨 멈췄습니다. 왼쪽 모터 통신선과 전원을 확인하세요. |
| 두 바퀴 안 돎 | 로봇이 정상으로 움직이지 않습니다. 로봇에서 떨어져 주세요. | "The wheels are not turning although there is a drive command. Check the motor power and the motor driver." (주행 명령이 있는데 바퀴가 돌지 않습니다. 모터 전원과 구동기를 확인하세요.) |
| 한쪽만 안 돎 | 위와 같음 | "Only the left wheel is not turning. Check the left motor connection." (왼쪽 바퀴만 돌지 않습니다. 왼쪽 모터 연결을 확인하세요.), 오른쪽도 같은 꼴 |
| 명령 없이 돎 | 위와 같음 | "The wheels are turning without a drive command. Press the emergency stop and check the motor driver." (명령이 없는데 바퀴가 돌고 있습니다. 비상정지를 누르고 구동기를 확인하세요.) |

- 감시 시간 초과처럼 고장 글 표를 거치지 않는 모터 오류는 엔진 고장 이름으로 말합니다. 예: "모터 오류(통신 끊김)로 멈췄습니다. 모터 구동기를 확인하세요."
- 고장 앞에 모터 경고 글이 있었으면 관제처럼 "앞서 … 모터 응답 경고가 있었습니다."가 뒤에 붙습니다(관제 문장 그대로).
