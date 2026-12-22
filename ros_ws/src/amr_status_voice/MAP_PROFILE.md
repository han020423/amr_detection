# map_ 프로필(12/16) — 제어팀 표 기준 토픽 해석

- 근거: 제어팀 표 `acs_map_slam_interfaces.xlsx`(12/16 코드 기준, 시트 17개)의 "조건·주기"와 "예시 핵심 데이터" 칸
- 사용자 결정: "파일(표)에 있는 토픽만으로 설계". 표에 없는 것(비상정지 버튼, 배터리, IMU, YOLO, 컨베이어 등)은 기대하지 않는다.
- 켜는 법: 엔진 설정 `map_profile=true`(yaml `engine_overrides`)와 yaml의 `topics.disable`·`qos.overrides`
  - 켜는 곳: `status_voice_amr02.yaml`, `status_voice_amr01.yaml`(리프트형)
  - 설정이 없으면 예전과 똑같다.
- AMR-02 조그 규칙(제어 정지 신호, 움직인 방향)과 같이 켜도 된다. 조그 녹화 재생 결과가 바뀌지 않음을 확인했다.

## 받는 토픽 분류
종류: stream = 계속 옴(3초 넘게 안 오면 모름), latched = 바뀔 때만 옴(마지막 값 유지), event = 사건(온 것만).

| 토픽 | 종류(전 → map_) | 표 근거(시트: 조건·주기) |
|---|---|---|
| /real_amr/saved_map/route_status | latched(바뀔 때만 60초) → **stream** + transient-local 구독 | 저장지도 상태: "기본 250ms + 일부 상태 변경 직후", transient-local |
| /real_amr/saved_map/velocity_status | latched → **stream** | 저장지도 상태: "velocity gate가 50ms마다" |
| /real_amr/saved_map/geometry_hold | latched → **stream** | 저장지도 상태: "geometry tick 기본 50ms" |
| /mapex/collision_monitor_state | latched → **stream** | 저장지도 상태: "명령 유효성 monitor가 입력을 검사할 때" |
| /real_amr/localization/status | stream → **latched** | 위치 지도 센서: "pose observer 상태가 바뀔 때" |
| /frontier/reverse_recovery_active | latched → **stream** | SLAM 상태: "후진 복구 동안 lease true 갱신 100ms, 종료/해제 false" |
| /real_amr/saved_map/localization_status | latched + **transient-local 구독** | 위치 지도 센서: transient-local, 초기 GCSM 상태 |
| /frontier/path_stop_active | latched + **transient-local 구독** | 저장지도 상태: "전이 시. 20Hz heartbeat 아님", transient-local |
| /mapex/safety_router/status | latched(그대로) | 저장지도 상태: "router 모드가 바뀔 때만" |
| /rpm_topic_timeout | stream(그대로) | 휠 명령: "true 100ms 반복, 해제 후 false 1회, heartbeat 아님". true만 쓰므로 3초 넘게 안 오면 false와 같다 |
| /real_amr/localization/pose | stream | 위치 지도 센서: "100ms, 600ms 이내 유효 TF가 있을 때만" |
| /sensor_calibration/encoder_wheel_delta | stream | 휠 명령: "새 피드백, 50ms" [시각, 전진 기준 왼 RPM, 오 RPM] |
| /amr_motor_state | stream | 휠 명령: "LOCAL CAN 상태 루프 100ms" |
| /wheel_rpm_left·right | stream | 휠 명령: "relay 50Hz" |
| /lidar_icp/odom | stream | 위치 지도 센서: "유효한 새 LiDAR 입력 처리 시" |
| /real_amr/localization/matcher_status, /lidar_icp/status | latched | 위치 지도 센서: "판정·상태가 바뀔 때" |
| /plan | latched | 위치 지도 센서: "갱신할 때. heartbeat 아님" |
| /real_amr/saved_map/route_markers | latched | 저장지도 상태: "편집 목표·경유지가 변경될 때" |
| /frontier/path_stop_decelerate, /frontier/replan_now | event | 저장지도 상태: 요청할 때 |
| /follow_path/_action/status·feedback, /compute_path_to_pose/_action/status | latched·stream | 서비스 액션 |
| /rosout | event | Fallback 재계획(로그 SAVED_MAP_NAV) |
| **새** /frontier/front_stop_active | latched + transient-local 구독 | 저장지도 상태: "보호영역 침범 판정이 바뀔 때", 전진 앞·후진 뒤 |
| **새** /real_amr/saved_map/selected_route | latched | 저장지도 상태: "경로 선택 때 및 통과 index가 바뀔 때" nodes [graph index,x,y] |
| **새** /real_amr/saved_map/acs_destination/request·result | event | 저장지도 상태: "1회", op·requestId / accepted·errorType |
| **새** /frontier/path_stop_target | latched | 저장지도 상태: "정지 경로 끝 목표를 정할 때" |
| **새** /mapex/rotation_path_guard | stream | 저장지도 상태: "Shim이 각 제어 출력을 보고할 때" rotating |
| **새** /lift/state·moving·ready_for_motion·command | latched | 리프트 연계: status 수신·연결 해제 때. command 1=상승 2=하강 0=정지 |

## 바뀐 해석
| 무엇 | 전 | map_ |
|---|---|---|
| route_status phase | 소문자만 앎(RUNNING 모름 → 바퀴로만 판단) | RUNNING=주행, STOPPING=정지, PLANNING·REPLANNING 그대로 |
| collision_monitor_state action_type=1 | 안전 구역 정지(safety_stop) → 장애물 정지 안내 | 주행 명령 이상(cmd_invalid) 정지. 주변 안내 없음 |
| safety_router monitor_stopped | 안전 구역 정지 | 정지 이유로 안 씀(모드가 같으면 새 메시지가 없을 수 있음). mode stale_zero는 '오래된 속도 명령' 그대로. recovery는 정지 이유 아님 |
| front_stop_active true | 없음 | 정지 이유 obstacle_<진행 방향>. 거리 추정·경로 제동보다 먼저 |
| 리프트 | /amr/lift_state(가칭) | /lift/moving + /lift/command(없으면 지금 위치)로 올림·내림, TOP·BOTTOM, ready_for_motion false면 관제에 "리프트가 주행 준비되지 않았습니다" |
| 주행 요청 결과 | /real_amr/saved_map/stations/state | ACS acs_destination result(requestId로 op 연결) |

## 받지 않는 토픽(표에 없음, map_ 설정의 topics.disable)
- 12/18 D: `/diagnostics`와 Nav2 노드 9개 `transition_event`는 표에 없지만 ROS 기본 신호라 다시 받는다(사용자 결정).
- `/frontier_sketch/candidate_plan`, `/real_amr/saved_map/perception_awake`, `/frontier/path_validation_diagnostic`, `/frontier/plan_policy`
- `/real_amr/saved_map/stations/state`
- `/real_amr/saved_map/navigate_to_pose`·`navigate_through_poses` 액션 status·feedback, `/compute_path_through_poses` status
- `/backup`·`/spin`·`/wait` 액션 status·feedback
- `/amr/imu/rpy`, `/amr/battery`, `/amr/lift_state`(AMR-01만)

코드는 그대로 남겨 두었다. 다른 설정에서는 예전처럼 받는다.

AMR-02 제어 토픽(`/amr/safety/*`, `/amr/lidar_*`, `/amr/depth_*`, `/amr/acs_drive_command`)과 우리 AI 토픽(`/amr/vision/detections`)은 이 표 밖이다. 하지만 AMR-02 제어팀·우리 쪽 토픽이라 그대로 받는다.

## 12/18 안내 고침(B·C·E·F)
- E: 자율주행 제자리 회전 안내(rotation_path_guard)는 한 번 주행에 첫 회전 때만 낸다. 한 번 주행의 기준은 아래 순서다.
  - 수락된 ACS 출발의 routeSessionId(없으면 actionId)
  - 최종 목적지
  - 마지막 출발 시각
  - 회전이 출발 안내와 겹치면 회전 안내가 출발 안내를 대신한다.
- F: ACS 출발 수락(acs_destination result accepted)은 관제에만 남긴다("ACS 출발 요청을 받았습니다."). 주변 출발 안내는 바퀴가 실제로 돌 때 낸다.
- C(`voice.speak_only_if_moving`): 출발·후진·회전 안내는 말할 차례에 아직 움직이고 있을 때만 낸다. 조작 키가 있으면 키가 눌린 채여야 한다.
