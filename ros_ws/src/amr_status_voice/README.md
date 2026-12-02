# amr_status_voice: AMR 상태 안내 노드 (WBS 4.2.4)

AMR 토픽을 받아 세 가지 문장을 낸다. 엔진은 개발 PC 가상 시험 v6(태그 `voice-v6-20261201`)에 v8 문장 품질 고침(사실 글 표현·지시문, `RESULT_20261202_v8.md`)을 더한 것이다. 사실 정리·말할 순간·지시문·검사·틀 문장은 고치지 않았다.

| 내는 토픽 | 내용 |
|---|---|
| `/amr/voice/text` | 주변 안내(출발·도착·리프트·사람/장애물 정지·비상정지·모터 오류·후진). 말할 순간에 한 번 |
| `/amr/voice/text_plain` | 위와 같은 문장, 글만(제어 3.3.7 음성용) |
| `/amr/status/text` | 관제 실시간 상태 문장(상태가 바뀌면 틀 문장 먼저, LLM 문장이 오면 바꿈) |
| `/amr/status/summary` | 관제 구간 요약(도착 때) + 이동 중 5분마다 |

- 형식은 `std_msgs/String`이다(글만 토픽은 빼고). data는 JSON `{"text", "lang": "en", "kind", "priority", "mode": "llm"|"template", "stamp"(ns), "t"}`이고, 틀 문장으로 바뀐 이유가 있으면 `why`가 붙는다.
- `kind`
  - 주변 안내: `estop`, `motor_fault`, `backup`, `obstacle_stop`, `start`, `arrive`, `lift`
  - 상태: `status`
  - 요약: `leg_done`, `progress`, `leg_end`(도착 확인 안 됨)
- `priority`는 주변 안내만 쓴다. 1 비상정지·모터 오류, 2 후진, 3 사람/장애물 정지, 4 출발·도착·리프트 순이다.

## 받는 토픽

- 엔진 입력 층(`engine_v6/v5/inputs5.py` TOPICS) 65개 전부를 실제 타입으로 받는다. 변환은 `amr_status_voice/convert.py`에 있다.
- 메시지 패키지가 없는 토픽(예: nav2_msgs 미설치)은 그 구독만 건너뛰고 경고 한 줄을 남긴다. 노드는 계속 돈다.
- 오지 않는 토픽은 엔진이 "없음(모름)"으로 처리한다(v5·v6 규칙).

| 묶음 | 토픽 | 타입 |
|---|---|---|
| 경로·위치 | `/real_amr/localization/pose` | geometry_msgs/PoseStamped |
| | `/real_amr/saved_map/route_markers` | visualization_msgs/MarkerArray |
| | `/plan`, `/frontier_sketch/candidate_plan` | nav_msgs/Path |
| 주행 | `/real_amr/saved_map/route_status`, `velocity_status`, `/amr_motor_state` | std_msgs/String(JSON) |
| | `geometry_hold`, `perception_awake`, `/rpm_topic_timeout` | std_msgs/Bool |
| | `/sensor_calibration/encoder_wheel_delta` | std_msgs/Float64MultiArray |
| | `/lidar_icp/odom` | nav_msgs/Odometry |
| | `/wheel_rpm_left·right` | std_msgs/Float64 |
| 위치 상태 | `/real_amr/localization/status`, `matcher_status`, `/lidar_icp/status` | std_msgs/String |
| | `localization_status` | std_msgs/String(JSON) |
| 안전 | `/mapex/collision_monitor_state` | nav2_msgs/CollisionMonitorState |
| | `/mapex/safety_router/status`, `/frontier/path_validation_diagnostic`, `/frontier/plan_policy` | String(JSON) |
| | `/frontier/path_stop_active`, `/frontier/reverse_recovery_active` | Bool |
| | `/frontier/path_stop_decelerate` | std_msgs/Header |
| | `/frontier/replan_now` | std_msgs/Empty |
| | `/amr/safety/deceleration_stopped`, `/amr/safety/emergency_stopped` | Bool |
| | `/amr/lidar_front·rear_distance`, `/amr/depth_front_distance` | Float64 |
| | `/amr/lidar_obstacle`, `/amr/depth_obstacle`, `/amr/depth_valid` | Bool |
| 스테이션·동작 | `/real_amr/saved_map/stations/state` | String(JSON) |
| | `/follow_path`, `/real_amr/saved_map/navigate_to_pose`, `navigate_through_poses`, `/compute_path_*`, `/backup`, `/spin`, `/wait` 의 `/_action/status` | action_msgs/GoalStatusArray |
| | 같은 액션들의 `/_action/feedback` | nav2_msgs/action/*_FeedbackMessage |
| 진단 | `/diagnostics` | diagnostic_msgs/DiagnosticArray |
| | `/rosout` | rcl_interfaces/Log(ERROR 이상만) |
| | 노드 9개 `/<노드>/transition_event` | lifecycle_msgs/TransitionEvent |
| | `/amr/imu/rpy` | Float64MultiArray(deg) |
| 가칭 | `/amr/battery` | sensor_msgs/BatteryState(또는 String JSON {percent, charging}) |
| | `/amr/lift_state` | String(down\|up\|raising\|lowering\|error) |
| AI | `/amr/vision/detections` | vision_msgs/Detection2DArray |
| | `/vlm_live/situation` | String(JSON, answer.situation) |

- 이름이 다르면 `topics.remap`, 타입이 다르면 `topics.types`로 바꾼다. 예: 배터리를 String(JSON)으로 받을 때 `["/amr/battery=std_msgs/msg/String"]`.
- QoS 기본은 BEST_EFFORT·VOLATILE 구독이다. RELIABLE 발행과 BEST_EFFORT 발행을 둘 다 받는다. 토픽별로 바꿀 때는 `qos.overrides`를 쓴다.
- route_status·velocity_status는 기본 latched다. 마지막 값을 유지하고 60초가 넘으면 모름으로 보며, 끊김(이상)으로 세지 않는다. v6 시험 결론대로이고 `change_only.*`로 바꾼다.

## 설치·실행 (개발 PC WSL Ubuntu-24.04, ROS 2 Jazzy)

```bash
source /opt/ros/jazzy/setup.bash
```
```bash
mkdir -p ~/amr_status_voice_ws && cd ~/amr_status_voice_ws && colcon build --base-paths /mnt/c/Users/RND-001/prj/amr_detection/.claude/worktrees/voice-status-20261130-37edbd/ros_ws/src/amr_status_voice
```
```bash
source ~/amr_status_voice_ws/install/setup.bash && ros2 launch amr_status_voice status_voice.launch.py
```
LLM을 켤 때(개발 PC). WSL 파이썬에는 transformers가 없고 WSL에서 Windows 프로그램 실행 연동도 꺼져 있다. 그래서 Windows 쪽 `.venv`에서 LLM 서버를 먼저 띄우고(Git Bash 또는 PowerShell), 노드가 127.0.0.1:39511로 접속한다(WSL 미러 네트워크라 localhost가 같음).
```bash
/c/Users/RND-001/prj/amr_detection/.venv/Scripts/python.exe ros_ws/src/amr_status_voice/amr_status_voice/llm_worker.py --model C:/Users/RND-001/llm_models/Qwen3-4B-Instruct-2507 --listen 127.0.0.1:39511
```
```bash
ros2 launch amr_status_voice status_voice.launch.py config:=$HOME/amr_status_voice_ws/install/amr_status_voice/share/amr_status_voice/config/status_voice_devpc_llm.yaml
```
- WSL에 transformers를 깔면 `llm.backend: hf_inproc`(노드 안)나 `hf_worker`(노드가 띄우는 별도 프로세스, `worker_cmd` 비움)도 쓸 수 있다. 이때 `model_path`는 `/mnt/c/Users/RND-001/llm_models/Qwen3-4B-Instruct-2507`이다.
- LLM은 콜백을 막지 않는다. 실시간·요약 요청은 일꾼 스레드에서 차례로 돌고, 답이 오면 다음 판단(0.1초) 때 반영한다. LLM 서버가 없거나 끊기면 틀 문장으로 계속 간다.
- 출력 확인:
```bash
ros2 topic echo /amr/status/text
```

### 재생 시험(가상 운행을 실제 메시지로)

- 개발 PC WSL은 Hyper-V 방화벽이 들어오는 통신을 막고 도메인 61 포트(UDP 22650–22859)만 열어 둔다. 그래서 다른 도메인(시험용 79)에서는 같은 WSL 안 프로세스끼리도 ROS 통신이 안 된다.
- 도메인 61은 IPC·젯슨과 이어져 있어 시험에 쓰지 않는다. 그래서 노드와 재생기를 한 프로세스(같은 DDS 참여자)에 넣는 `replay_check`로 시험한다. 메시지 타입·QoS·변환·구독·발행은 실제와 같다.
```bash
bash tools/replay_check.sh <결과 폴더> R1 A
```
- 단계는 A, B, C, E, F, A_stream, A_latched다. LLM은 `--param llm.backend=llm_server`로 켜고, `--param llm.sync=true`면 오프라인처럼 LLM을 기다린다. 실제 시간으로 돌릴 때는 `--mode realtime --until 200`을 붙인다.
- 노드 기록과 오프라인 v6 결과(`experiments/voice_status/v6/run6.py`)를 비교한다. 시험 결과는 `experiments/voice_status/RESULT_20261201_v7_ros.md`에 있다.
```bash
python tools/compare_offline.py <노드 runs.jsonl> <오프라인 runs.jsonl>
```
- 노드와 재생기를 다른 프로세스로 돌릴 수 있는 곳(방화벽이 열린 장비)에서는 아래처럼 띄운다. 노드에는 `-p tick_mode:=lockstep`을 준다.
```bash
ros2 run amr_status_voice replay --exp <experiments/voice_status> --run R1 --stage A
```
- `test/test_convert_roundtrip.py`: 가상 운행 65개의 모든 토픽 값(+ 운행에 없는 토픽은 예시 값)이 실제 메시지를 거쳐도 같은지 확인한다.
- `test/test_engine_copy.py`: `engine_v6/`가 experiments v6과 같은지 확인한다. 엔진을 고칠 때는 experiments 쪽을 고친 뒤 `python tools/sync_engine.py`로 복사한다.

## LLM 백엔드

| backend | 상태 |
|---|---|
| none | 틀 문장만 |
| hf_inproc | 노드 안 transformers(v6 시험 코드 그대로). 노드 파이썬에 torch·transformers 필요 |
| hf_worker | 노드가 띄우는 별도 프로세스 일꾼(`llm_worker.py`, 줄 단위 JSON). 노드 쪽 파이썬에 transformers 필요 |
| llm_server | 이미 떠 있는 일꾼 서버(`llm_worker.py --listen`)에 TCP로 접속. 개발 PC 기본, 다른 장비(젯슨)에 LLM을 둘 때도 같은 방식 |
| fixed | 시험용. 늘 빈 답을 바로 돌려줘 LLM 없이 사실 글이 오프라인과 같은지 비교할 때 쓴다(문장은 틀 문장) |
| jetson_edge_llm | 젯슨에서 `sv_llm_server.py`(Edge-LLM, Qwen3-4B INT4)를 띄우고 노드가 TCP로 접속(`llm.server: 192.168.0.26:39511`). 규약은 llm_server와 같다 |
| openvino | 자리만(TOP800B). 아직 연결하지 않아 틀 문장만 낸다 |

## IPC에서 확인할 것

| # | 확인할 것 | 왜 |
|---|---|---|
| 1 | 각 토픽의 실제 타입이 위 표와 같은지(`ros2 topic info -v`) | String(JSON)·Bool·Float64는 가정이다. 다르면 `topics.types`로 바꾼다 |
| 2 | 발행 QoS(RELIABLE/BEST_EFFORT, TRANSIENT_LOCAL 여부) | 바뀔 때만 오는 토픽(route_markers·stations·액션 status 등)이 TRANSIENT_LOCAL이면, 노드 시작 전 값을 받으려고 `qos.overrides`에 transient_local을 넣을지 정한다 |
| 3 | route_status·velocity_status가 주기 발행인지 바뀔 때만인지 | 바뀔 때만이면 latched 60초를 유지할지, 60초 값을 바꿀지 정한다 |
| 4 | route_markers의 Marker.type(0=목적지, 2=경유지 가정), DELETEALL 쓰는지 | 남은 거리·경유지·도착 판단에 쓴다 |
| 5 | `/amr/vision/detections` 위치 좌표(광학 z=앞, x=옆) | 카메라를 뒤집어 달아도 엔진은 \|x\|만 써서 괜찮다. z가 앞거리인지만 본다 |
| 6 | 배터리·리프트 실제 토픽 이름과 타입 | 지금은 가칭이다. `topics.remap`·`topics.types`로 바꾼다 |
| 7 | `/wheel_rpm_left·right`, `/amr/imu/rpy` 타입 | Float64·Float64MultiArray 가정 |
| 8 | 노드 CPU·메모리(LLM 없이), LLM을 어디서 돌릴지 | 시험용 IPC(0.250) 기준으로는 GPU가 없다. 실제 TOP800B는 Arc 내장 GPU가 있어 OpenVINO 백엔드 후보다. 젯슨 Edge-LLM도 후보다(둘 다 지금 자리만) |
| 9 | ROS_DOMAIN_ID·DDS(Fast DDS/Cyclone) | 제어·AI 통합 원안(AI Fast DDS)과 맞춘다 |
| 10 | 노드가 내는 토픽을 제어 3.3.7(음성)·ACS가 받는지 | `/amr/voice/text_plain`은 글만, 나머지는 JSON |
