# 제어 쪽 전달 — 상태 안내 노드(amr_status_voice 0.28.0) 출력·입력 (3.3.7 음성 안내 연동용, 12/09, 한국어 12/14)

> 12/14(0.28.0): **한국어 안내를 더했다.** 새 토픽 `/amr/voice/text_plain_ko`(한국어 글만, TTS용)와 JSON 필드 `text_ko`·`mode_ko`가 생겼다.
> 기존 토픽 이름·필드는 그대로다(영어 `text`는 바뀌지 않음). 한국어는 기본이 틀 문장이다(`mode_ko: "template"`). 번역 모델(ft3)을 켜면(`ko.translate_model`) LLM 문장은 번역해서 검사를 통과한 것만 쓴다(`mode_ko: "translate"`). 끄려면 설정 `ko.enable: false`.

> 12/09 구조 변경 A: 노드와 젯슨 LLM 사이가 TCP에서 ROS 2 액션(`/amr/llm/generate_text`, amr_llm_msgs/GenerateText)으로 바뀌었다.
> **제어 쪽에서 받는 출력 4개는 이름·형식이 그대로다.** 젯슨은 `jetson.launch ... llm_enable:=true`로 LLM 노드를 같이 켠다.

## 1. 노드가 내는 토픽(5개뿐. 이 밖의 발행·서비스 호출은 없고, 액션은 젯슨 LLM 문장 만들기 하나만 부름)
| 토픽 | 타입 | 내용 | 언제 |
|---|---|---|---|
| `/amr/voice/text` | std_msgs/String(JSON) | 주변 사람에게 말할 한 문장 | 출발·도착·리프트 올림/내림·사람/장애물 정지·비상정지·모터 오류·후진 순간에 한 번 |
| `/amr/voice/text_plain` | std_msgs/String(글만) | 위와 같은 문장, JSON 없이 글만 — **음성 출력(TTS)은 이것을 받으면 된다** | 위와 같음 |
| `/amr/voice/text_plain_ko` | std_msgs/String(글만) | 위 안내의 **한국어** 문장, 글만 — 한국어 TTS는 이것을 받으면 된다(12/14) | 위와 같음(`ko.enable: true`일 때) |
| `/amr/status/text` | std_msgs/String(JSON) | 관제 화면용 실시간 상태 1~2문장 | 상태가 바뀔 때(먼저 틀 문장, 1~3초 뒤 LLM 문장으로 바뀜) |
| `/amr/status/summary` | std_msgs/String(JSON) | 관제용 구간 요약 | 도착 때 + 주행 중 5분마다 |

- 발행 QoS: RELIABLE, VOLATILE, depth 10. 받는 쪽은 RELIABLE·BEST_EFFORT 모두 된다. 지난 메시지는 다시 내지 않는다.
- 통신(12/15): AMR-02처럼 제어가 Cyclone + loopback 전용이면 노드만 Fast DDS "G안"(127.0.0.1·IPC 주소를 둘 다 알림)으로 켠다. **제어 쪽 설정은 바꾸지 않는다** — 제어 Cyclone 환경(lo)에서도 노드 입력·출력 토픽이 그대로 통한다(INSTALL_AMR 2-2, 제어 저장소 `ai_status_voice/`).
- 영어 문장은 `text`(`lang: "en"`), 한국어 문장은 같은 JSON의 `text_ko`에 함께 넣는다(12/14). 한국어 글만은 `/amr/voice/text_plain_ko`.
- 한국어는 지금 종류별 틀 문장이다(숫자·장애물 종류·방향만 끼움, 짧은 존댓말). 번역 모델(ft3, `ko.translate_model`에 폴더를 넣을 때)은 LLM 영어 문장을 옮겨 검사(숫자 같음·낱말 규칙 lift→리프트 등·영어 남음·길이)를 통과한 것만 쓰고, 걸리면 틀 문장으로 낸다(`mode_ko`로 구분, 걸린 이유는 `why_ko`).

### JSON 필드(`/amr/voice/text`, `/amr/status/text`, `/amr/status/summary`)
| 필드 | 값 | 설명 |
|---|---|---|
| `text` | 글 | 말할·보일 문장 |
| `lang` | `"en"` | 언어 |
| `kind` | 주변: `estop`·`motor_fault`·`backup`·`obstacle_stop`·`start`·`arrive`·`lift` / 상태: `status` / 요약: `leg_done`·`progress`·`leg_end` | 종류 |
| `priority` | 1·2·3·4(주변만, 상태·요약은 null) | 1 비상정지·모터 오류, 2 후진, 3 사람/장애물 정지, 4 출발·도착·리프트 |
| `mode` | `"llm"` 또는 `"template"` | LLM 문장인지, 틀 문장인지(LLM이 없거나 검사에 걸리면 틀 문장) |
| `why` | 글(있을 때만) | 틀 문장으로 바뀐 이유 |
| `text_ko` | 글(`ko.enable: true`일 때) | 같은 안내의 한국어 문장(12/14) |
| `mode_ko` | `"template"` 또는 `"translate"` | 한국어가 틀 문장인지, 번역 모델 문장인지 |
| `why_ko` | 글(있을 때만) | 번역이 검사에 걸려 틀 문장으로 바꾼 이유(예: `번역 검사: 숫자 [30]≠[3]`) |
| `stamp` | 정수(ns) | 발행 시각(ROS 시계) |
| `t` | 실수(초) | 노드 안 시각(노드 시작부터, 단조 시계) |
| `ai_delay` | `{"state": "AI processing delay"\|"ok", "errors_30s", "last"}` | 상태 토픽에만. AI 노드(amr_vision·ipc_vlm 등) 오류가 최근 30초에 있으면 "AI processing delay" |

예:
```json
{"text": "The robot has stopped because a person is in front, please step aside.", "lang": "en", "kind": "obstacle_stop", "priority": 3, "mode": "llm", "text_ko": "앞에 사람이 있어 멈췄습니다. 길을 비켜 주세요.", "mode_ko": "template", "stamp": 1796691234567890123, "t": 117.1}
```
(Claude 번역: "앞에 사람이 있어 로봇이 멈췄습니다, 비켜 주세요." — `text_ko`는 번역이 아니라 같은 상황의 한국어 틀 문장)

### 우선순위·순서
- 노드 안에서 한 번에 하나씩 낸다. 더 급한 안내(숫자가 작은 것)가 오면 덜 급한 대기 안내는 버린다.
- 정지 안내가 LLM 문장을 기다리는 동안 온 "다시 출발"은 그 뒤에 세워 두고, 그때도 주행 중일 때만 낸다.
- 비상정지·모터 오류·후진은 늘 틀 문장이라 바로 나간다. 출발·도착·리프트·정지는 LLM 문장이다(12/08 측정: 사건 → 안내 중앙 1.2~2.3초, 정지 안내는 정지 확인 1초를 포함해 약 2.4초).
- 노드는 문장 길이로 말하는 시간을 어림(글자당 0.07초)해 다음 안내를 내보낸다. 음성 쪽에서 실제로 말하는 중인지 알려 줄 방법은 아직 없다(필요하면 협의).

## 2. 노드가 받는 토픽(설계 65개, 읽기만)
- 위치·경로: `/real_amr/localization/pose`, `/real_amr/saved_map/route_status`·`velocity_status`·`route_markers`·`stations/state`·`geometry_hold`·`perception_awake`, `/plan`, `/frontier_sketch/candidate_plan`
- 주행·안전: `/amr_motor_state`, `/rpm_topic_timeout`, `/wheel_rpm_left`·`right`, `/sensor_calibration/encoder_wheel_delta`, `/lidar_icp/odom`·`status`, `/amr/safety/emergency_stopped`·`deceleration_stopped`, `/amr/lidar_front_distance`·`rear_distance`·`lidar_obstacle`, `/amr/depth_*`, `/mapex/collision_monitor_state`·`safety_router/status`, `/frontier/*`(path_stop_active·reverse_recovery_active·replan_now 등)
- 위치 상태: `/real_amr/localization/status`·`matcher_status`, `/real_amr/saved_map/localization_status`
- nav2 액션 상태·피드백(follow_path, navigate_to_pose/through_poses, compute_path, backup, spin, wait), lifecycle transition_event, `/diagnostics`, `/rosout`
- 기타: `/amr/imu/rpy`, `/amr/battery`(가칭), `/amr/lift_state`(가칭), `/amr/vision/detections`(AI 쪽)
- 전체 표: README "받는 토픽". 이름·타입이 다르면 설정(yaml) `topics.remap`·`types`로 맞춘다(코드 수정 없음).

## 3. 제어 쪽에 확인할 것
1. **배터리 토픽**: ROS 토픽 이름·타입(지금 MQTT vda5050에만 있는지). 없으면 퍼센트·충전 여부를 담은 토픽 하나 필요(예: `std_msgs/String` JSON `{percent, charging}` 또는 `sensor_msgs/BatteryState`).
2. **리프트 토픽**: 이름·값(올림/내림/움직이는 중/오류를 어떻게 내는지).
3. `route_status`: 주기와 phase 값 목록(planning·driving·arrived 등).
4. `/wheel_rpm_*`가 지령값인지 실측값인지(지금은 지령값으로 봄).
4-1. `/amr/safety/emergency_stopped`·`/amr/safety/deceleration_stopped`가 **속도 0으로 완전히 멈췄을 때만 True**인지(11/27 답). 0.27.0부터 이 신호가 True면 바로 정지로 보고 정지 안내를 약 1초 당긴다(설정 `drive.stop_signal_immediate`). rosbag으로 확인.
5. QoS: transient_local로 내는 토픽(예: route_markers)이 있으면 알려 주기(노드 설정 `qos.overrides`로 맞춤).
6. **rosbag 요청**: 평소 운행 30분(출발·정지·도착·리프트 포함), 위 받는 토픽 전부. 받으면 `preflight --bag`과 재생 시험으로 실제 토픽에 맞춘다.
7. 음성 쪽: `/amr/voice/text_plain`을 받을지, 우선순위·끊기(급한 안내가 오면 말하던 것을 멈출지)를 음성 쪽에서 할지.

## 4. 운용
- IPC에서 `ros2 launch amr_status_voice status_voice.launch.py config:=<yaml> lift_present:=true|false`(VLM과 같은 방식, Ctrl+C로 끔). 부팅 때 자동 시작은 systemd(INSTALL_AMR.md 7절). 주행 중 켜고 꺼도 제어에 영향이 없다(읽기만, 출력 4개만).
- 젯슨 LLM 노드(`jetson_llm`)가 꺼져도 노드는 틀 문장으로 계속 내고, 다시 뜨면 자동으로 LLM 문장으로 돌아온다. 젯슨 VLM은 LLM이 꺼져도 계속 돈다.
- 설치·점검 순서: `INSTALL_AMR.md`.
