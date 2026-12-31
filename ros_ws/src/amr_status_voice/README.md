# amr_status_voice: AMR 상태 안내 노드 (WBS 4.2.4)

AMR 토픽을 받아 세 가지 문장을 낸다. 엔진은 개발 PC 가상 시험 v6(태그 `voice-v6-20261201`)에 v8 문장 품질 고침(사실 글 표현·지시문, `RESULT_20261202_v8.md`)을 더한 것이다. 사실 정리·말할 순간·틀 문장은 v6·v8 그대로다.

**12/07 바뀐 점(v23 B′ 반영, `experiments/voice_status/RESULT_20261207_v23_options.md`)**
- 관제·주변 문장 만들기: 기본 판이 `v23_bprime`이다.
  - 주변과 관제를 따로 부른다(나눠 부르기). 문장만 출력한다.
  - 관제 사실 글을 짧은 영어 문장으로 바꿔 넘긴다(④). 정지 문장은 "It started again after a 6 s stop for a person ahead; that stop began 11 s ago."
  - 판단거리 없는 줄 빼기(D), ★ 3줄(S), 예시(E), v19 검사 보강(C)을 쓴다.
  - 상황이 비슷한 예시 2개를 예시 모음(56개, 패키지 안 `engine_v6/v22/examples22.json`)에서 골라 넣는다(①).
  - 주변 안내는 같은 입력이면 앞 답을 다시 쓴다(64개).
- 검사 추가: 관제 문장이 "N s ago"(정지 시각)를 정지 길이로 쓰면("after a 28 s stop") 틀 문장으로 낸다(`llm.ago_check`).
- 요약: 배터리 줄이 없으면 배터리를 말하지 않게 했다(규칙 + 배터리 없는 예시, `llm.summary_no_battery_example`).
- AI 입력: `/amr/vision/detections`(YOLO 종류·등록 이름)만 받는다. VLM 설명(`/vlm_live/situation`)은 기본으로 구독하지 않는다(`inputs.vlm: true`로 켬).
- 판 바꾸기: `llm.prompt_version`으로 고른다(아래 표). 젯슨 LLM은 1.7B INT4 AWQ(`--context-cache`)를 기본으로 한다.

**12/07 리허설 뒤 고침 3가지(결과 `experiments/voice_status/RESULT_20261207_v23_opts.md`)**
- 0.27.0(12/09, 구조 변경 A): LLM 연결을 TCP 서버에서 ROS 2 액션으로 바꿨다.
  - 액션 정의는 새 패키지 `ros_ws/src/amr_llm_msgs`(GenerateText)이고, 젯슨 노드는 VLM 저장소 `scripts/jetson_llm.py`(jetson.launch `llm_enable:=true`, 브랜치 llm-action-20261209)다.
  - 노드 쪽은 `llm.backend: ros_action`(실제 AMR 설정 기본)이며 지시문으로 우선순위를 붙인다(주변 0 > 관제 1 > 요약 2).
  - 상태가 바뀌어 필요 없어진 관제 요청은 취소한다. 젯슨에서 대기 중이면 바로 빠지고, 생성 중이면 끝까지 만든 뒤 버린다(Edge-LLM 생성은 중간에 못 끊음).
  - 예전 TCP(`jetson_edge_llm`)는 설정으로 남겼다. 0.26.1은 태그 `voice-v0.26.1-20261209`.
  - 정지 신호 바로 쓰기 `drive.stop_signal_immediate`(기본 켬): 비상정지·감속정지 신호가 True면 바퀴 0 1초 확인 없이 정지로 본다.
    엔진 복사본은 그대로 두고 core.LiveEngine이 판단 직전에 fb.zero_since를 당겨 원래 규칙이 정지·이유를 정한다.
    오프라인(experiments/voice_status/v23/stop_signal_offline.py)에서 정지 안내 31건 1.0초 당김, 잘못 켜짐 0. 실제 신호 뜻은 rosbag으로 확인해야 한다.
- 0.26.1(12/09): 실제 AMR 배치 준비.
  - IPC 실행 스크립트 `tools/ipc/`(env.sh 하나로 설정, start/stop/status, 설치 시 share/amr_status_voice/ipc). 12/09부터 임시 — 표준은 `ros2 launch`, 자동 시작은 systemd(`tools/systemd/`, INSTALL_AMR.md 5·7절).
  - 설치 전 점검 `ros2 run amr_status_voice preflight`(읽기만: 토픽·타입·DDS·젯슨 LLM, rosbag도).
  - launch 인자 `llm_server`·`lift_present`.
  - 노드가 LLM 서버보다 먼저 떠도 서버가 뜨면 자동 접속.
  - 안전 확인 시험 `test/test_safety.py`.
  - 안내서 `INSTALL_AMR.md`, 제어 쪽 전달 `CONTROL_HANDOFF.md`.
- 0.26.0(12/08): "다시 출발" 안내를 정지 안내 뒤에 세운다(`voice.restart_after_stop`, 기본 켬, 끄려면 false). 예전에는 정지 안내가 LLM을 기다리는 중에 온 출발 안내를 버렸다. 이제는 그 뒤에 말하되, 그때도 주행 중일 때만 낸다. 젯슨 LLM 서버는 요청 없이 30초가 지나면 연결을 끊고 새 접속을 우선한다. 노드는 끊긴 연결로 보낸 요청을 한 번 다시 접속해 재전송한다.
- 0.25.0부터 1·2·3은 기본으로 켠다(12/08 사용자 결정). 노드 기본값과 config/*.yaml 모두 같다. 끄려면 설정에서 `people_debounce: false`·`min_interval_s: 0.0`·`ai_rosout_separate: false`·`voice_first: false`로 바꾼다. 미리 만들기는 꺼져 있다.
| 고침 | 설정 | 하는 일 |
|---|---|---|
| 1 관제 요청 줄이기 | `llm.people_debounce: true`, `llm.min_interval_s: 5.0` | 사람 수는 2초 넘게 유지돼야 바뀐 것으로, 거리는 1m 경계를 넘을 때만 바꾼다. 큰 상태(주행·정지 이유·장애물·배터리 단계·고장·리프트·경로 실패·복구)가 같으면 관제 LLM 요청 사이를 5초 띄운다(그 사이는 틀 문장). 큰 상태가 바뀌거나 주변 안내를 기다리면 바로 부른다. |
| 2 AI 노드 오류 따로 | `inputs.ai_rosout_separate: true` | `/rosout` ERROR 중 AI 노드(`amr_vision`, `ipc_vlm`, `event_translator`, `jetson_*`, `vlm_*`, `camera*`)는 로봇 사건(사실 글 Event)에서 뺀다. 대신 관제 상태 JSON에 `ai_delay {"state": "AI processing delay"|"ok", "errors_30s", "last"}`를 붙인다(바뀌면 상태를 다시 냄). |
| 3 주변 안내를 줄 맨 앞에 | `llm.voice_first: true` | 주변 안내가 생기면 다음 관제 요청에 묶지 않고 주변 호출만 따로 LLM 일꾼 줄 맨 앞(우선 0)에 넣는다. 대기 중인 관제·요약보다 먼저 돌고, 이미 돌고 있는 호출은 끊지 않는다(그 기다린 시간은 기록 `llm` 항목 `kind: voice`의 `wait_running_ms`). |
| (나중 후보, 12/07 시험 안 함) 주변 안내 미리 만들기 | `llm.voice_prebuilt: true`(`llm.voice_seeds`) | 노드 시작 때 출발·도착·리프트 올림/내림·사람/키오스크/장애물 정지 문장을 LLM(B′ 주변 지시문)으로 7개 만들어 두고(약 7초), 그 순간에 LLM을 기다리지 않고 바로 낸다(지금 사실로 주변 검사 통과할 때). 없는 조합(다른 등록 이름·뒤쪽 장애물 등)은 예전처럼 LLM을 부르고, 검사를 통과한 숫자 없는 답은 저장해 다음부터 쓴다. 비상정지·모터 오류·후진은 원래 틀 문장이라 바로 나간다. |

| `llm.prompt_version` | 내용 | 새 표본 나간 관제 틀린 말 | 결과 문서 |
|---|---|---|---|
| `v23_bprime`(기본) | ④ 문장형(정지 문장 w1) + ① 예시 골라 넣기 + D·S·E·C, 나눠 부르기 | 0.6% | RESULT_20261207_v23_options.md |
| `v22_a` | ④ 문장형(v22 정지 문장) + D·S·E·C, 고정 예시 4 | 2.8% | RESULT_20261207_v22_facts_examples.md |
| `v15b` | 나눠 부르기 + 사실 글 쉽게 + 예시 3 | — | RESULT_20261203_v15_best.md |
| `v8` | 한 번 부르기(JSON), 노드 v8·v9 판(요약도 예전 것) | — | RESULT_20261202_v8.md |

| 내는 토픽 | 내용 |
|---|---|
| `/amr/voice/text` | 주변 안내(출발·도착·리프트·사람/장애물 정지·비상정지·모터 오류·후진). 말할 순간에 한 번. 장애물 정지만 12/22부터 정지가 풀릴 때까지 같은 글을 계속 반복(JSON `repeat`·`repeat_of`, 아래) |
| `/amr/voice/text_plain` | 위와 같은 문장, 글만(제어 3.3.7 음성용) |
| `/amr/voice/text_plain_ko` | 위 안내의 한국어 문장, 글만(12/14, 한국어 TTS용, `ko.enable`) |
| `/amr/status/text` | 관제 실시간 상태 문장(상태가 바뀌면 틀 문장 먼저, LLM 문장이 오면 바꿈) |
| `/amr/status/summary` | 관제 구간 요약(도착 때) + 이동 중 5분마다 |

- 형식은 `std_msgs/String`이다(글만 토픽은 빼고). data는 JSON `{"text", "lang": "en", "kind", "priority", "mode": "llm"|"template", "stamp"(ns), "t"}`이고, 틀 문장으로 바뀐 이유가 있으면 `why`가 붙는다. 12/14부터 `ko.enable: true`(기본)면 `text_ko`(한국어 문장)·`mode_ko`(`"template"` | `"translate"`)도 붙는다(한국어 틀: `amr_status_voice/ko.py` + 엔진 `templates.py`의 `ko`, 시험 `test/test_korean.py`). `ko.translate_model`에 번역 모델(ft3) 폴더를 넣으면 LLM 문장은 번역(`translate.py`, 스레드 2) 후 검사(`ko_check.py`, 낱말 표 `ko_glossary.json`)를 통과할 때만 번역을 쓴다(시험 `test/test_translate.py`, 학습·평가 `experiments/voice_status/translate_ft3`).
- `kind`
  - 주변 안내: `estop`, `motor_fault`, `backup`, `obstacle_stop`, `start`, `arrive`, `lift` (12/24 `device_error` 장치 오류, 우선 2)
  - 상태: `status`
  - 요약: `leg_done`, `progress`, `leg_end`(도착 확인 안 됨)
- `priority`는 주변 안내만 쓴다. 1 비상정지·모터 오류, 2 후진, 3 사람/장애물 정지, 4 출발·도착·리프트 순이다.
- 12/22 모터 고장·이상 동작(`motor_watch.py`, 결과 `experiments/voice_status/RESULT_20261222_motor_fault.md`) — 받는 것은 지금의 `/amr_motor_state`(applied·actual [왼, 오])뿐
  - 고장(`fault` 참): 고장 글(`fault_reason`·`first_error`·`last_error`·`motor_error_codes`)을 종류·어느 쪽(Node 1 왼, 2 오)으로 옮긴 관제 확정 문장, 주변도 같은 문장(12/23). 글이 없으면 "원인은 받지 못했습니다"("True"가 글에 안 나옴).
  - 이상 동작: 두 바퀴 다 안 돎(목표 ≥100rpm·실제 <10rpm 1초), 한쪽만 안 돎(다른 쪽 실제 ≥50rpm), 명령 없이 돎(목표 0·실제 ≥50rpm 2초) → 주변 `motor_abnormal`(우선 1, 관제와 같은 원인 문장, 한 번), 관제 원인별 확정 문장(풀릴 때까지). 장애물·비상정지·명령 끊김 고장 정지·감시 시간 초과·엔코더 꺼짐·신호 끊김 때는 판단 안 함. 값은 `motor_check.*`(AMR-02 yaml 주석).
  - 12/23 고장 주변 안내는 원인만(사용자 "② 원인만", 결과 `experiments/voice_status/RESULT_20261223_fault_voice_cause.md`): 모터 고장 `motor_fault`·이상 동작 `motor_abnormal`·주행 중 고장 정지 `fault_stop`은 "떨어져 주세요·가까이 오지 마세요" 대신 관제 확정 원인 문장(영어·한국어 그대로, 끊어 말하기 안 함). `fault_stop`은 원인이 정해지는 고장 0.5초 뒤에 한 번(임시 문장 "로봇이 문제가 생겨 멈췄습니다."는 주변에 안 냄). 우선 1·한 번 규칙은 그대로.
  - 관제 2단계: `motor_check.llm_delay_s`(2초) 뒤 LLM이 앞뒤 기록(하던 일·출발 뒤 초·직전 일·경고·배터리)과 묶어 다시 씀. 확정 사실(종류·쪽·코드)이 빠지거나 사실에 없는 숫자·부품 이름, "It appears that" 꼴이 아닌 추정, 늦음이면 확정 문장 그대로(`motor_check.llm_guess` 기본 끔: 12/22 시험에서 추정이 틀리거나 사실을 추정으로 바꾼 것이 많아 상황 묶기만). 이 LLM 문장의 한국어는 기본으로 번역하지 않고 확정 한국어 문장(`motor_check.llm_ko_translate: false`, true면 ft3 번역 + 번역 검사). 번역 모델 ft4(`models/quickmt_en_ko_voice_ft4_20261222`, 모터 사건 문장 더 배움)와 번역 검사의 모터 문장 검사(명령 있음/없음·돌지 않음·쪽·확정 사실 빠짐)는 `experiments/voice_status/RESULT_20261222_motor_ko.md`. ft4로 바꾸는 것은 `ko.translate_model` 경로만(지금은 ft3 그대로).
- 12/24 경고·오류 목록(AMR-02, `config/warn_list_amr02.yaml`, 설정 `warn_list.*`, 결과 `experiments/voice_status/RESULT_20261224_warn_list.md`)
  - 장치 진단(`/diagnostics` level ≥ 1)·카메라 끊김을 표 항목으로: 앞·뒤 라이다 경고·오류(State), 스캔(topic status: error 끊김·warning 주기 불안정), 카메라 끊김, 젯슨 온도·LLM·물체 인식, 장치별 기본 줄, 표에 없는 장치(장치 이름만).
  - LLM에는 표의 "LLM에 넘길 말"만(문장꼴, 예 "The rear lidar reports a warning."), 그것도 켜짐 알림 뒤에는 빼고 같은 쪽 장애물 정지 때만 넣음(상태 열쇠·요약 입력도 같음). 진단 원문은 기록(`warn_log`, 노드 로그)에만.
  - 경고는 3초(`anomaly.warn_on_s`), 오류는 1초(`warn_list.error_on_s`) 넘게 이어지면 켜짐, 5초(`anomaly.warn_off_s`) 넘게 없으면 풀림. 켜짐·풀림 때 관제 문장 한 번(`warn_list.notice_hold_s` 동안 유지),
    켜진 채면 `warn_list.remind_s`(600초)마다 다시 알림, 다른 관제 문장 "참고:"에는 안 붙임. 같은 쪽 장애물 정지면 관제 정지 문장 뒤에 붙이는 말.
  - 오류는 주변 문장 한 번(`device_error`, 우선 2: 멈춰 있으면 "뒤 라이다 오류로 멈췄습니다.", 움직이면 "뒤 라이다에 오류가 생겼습니다.").
  - 장치마다 따로 오는 `/diagnostics` 배열은 이름별로 합침(`anomaly.diag_keep_s` 3초, 0이면 예전처럼 마지막 메시지만).
- 12/30 경로 안전 제동 정지 안내(map_ 프로필, 15:47 테스트 15:53 사람 앞 정지에 안내 없던 것)
  - 제동(route_status 'SLAM 경로 안전 제동')으로 선 뒤 주행 단계가 정지·재계획(REPLANNING)·경로 계산(PLANNING·VALIDATING)인 동안은 같은 정지로 본다.
    바퀴가 실제로 `voice.path_brake_still_s`(1초) 넘게 멈춰 있으면 장애물 정지 안내(반복·움직이면 끊기는 12/22 규칙 그대로).
  - `voice.path_stop_as_front`(AMR-02 켬): `/frontier/path_stop_active`가 참이면 `/frontier/front_stop_active`처럼 바로 장애물 정지로 본다.
    route_status busy이고 이번 주행 시작 뒤 참이 된 것만(임무 취소·끝난 뒤 참으로 남은 신호는 안 씀), 위치 추정 복구 중(`localization_recovering`)은 장애물 아님.
  - 엔진 물체에 이름이 없으면(AMR-02 자율주행은 라이다 거리 토픽이 없음) 앞쪽 AI 감지(`voice.obstacle_cause_range_m` 2m 안, 사람 먼저)로 주변 안내 원인 이름. 관제 문장은 그대로.
- 12/28 12/24 테스트 고침(결과 `experiments/voice_status/RESULT_20261228_voice_fixes.md`): LLM 사실 글에 "(registered object)" 안 넣음·물체 이름 전체("a black chair"), 이름 빠진 LLM 문장은 틀 문장으로,
  관제 원인 붙잡기(`status.cause_hold_s` 2초·`status.move_hold_s` 1초, 관제만), 정지 신호가 켜진 채 누른 키 쪽이 가까우면 그 방향, AMR-02 `drive.rpm_moving` 3.5.
- 12/24 물체 이름 "다른 AMR" → "AMR"(영어 LLM 이름 "an AMR", 한국어 틀·요약, 번역 결과도 마지막에 고침 `ko.fix_ko`).
- 12/22 장애물 정지 안내 반복(사용자 결정 "원인이 사라질 때까지 반복", 실험 기록 `experiments/voice_status/RESULT_20261222_obstacle_hold.md`)
  - 처음 말한 글(한국어 최종 포함)을 붙잡아 말이 끝나고 `voice.obstacle_repeat_gap_s`(2초) 뒤 다시 낸다. 반복은 LLM·번역을 부르지 않는다(TTS도 같은 글).
  - 말이 끝난 때는 TTS 노드 `/amr/voice/speaking`(노드 `voice.tts_speaking_topic`)으로 본다. 없으면 글 길이 어림.
  - 정지 중 다른 물체가 와도 글은 그대로. 처음 원인 물체(`/amr/vision/detections` 추적 번호 `t`·`o`, 없으면 같은 이름)가 앞에서 `voice.obstacle_cause_gone_s`(3초) 연속 없어지면 그때 원인으로 새 문장 한 번.
  - 바퀴가 `voice.obstacle_release_s`(1초) 넘게 돌면 정지가 풀린 것(다음 정지는 새 문장). 그보다 짧게 움직였다 다시 서면 같은 정지로 같은 글을 처음부터 다시 말한다.
  - 움직이기 시작한 순간 말하던 장애물 정지 문장을 끊는다: `/amr/voice/cancel`(노드 `out.voice_cancel`, JSON `{"kinds": ["obstacle_stop"], "stamp", "hold"}`)을 내고, TTS 노드(`cancel_topic`)가 그 stamp 전에 받은 장애물 정지 문장을 줄에서 빼고 재생 중이면 끊는다. 다른 안내 끊기 규칙(우선 1)은 그대로. 우선 1·2 안내는 먼저 나오고 장애물 정지로 돌아오면 반복 재개.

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
  - 12/07부터 `engine_v6/`에는 문장 판 파일(v12~v23의 prompts·`examples22.json`·`check23.py`)도 들어 있다.
- `test/test_writer23.py`: v23 문장 만들기를 확인한다(ROS 필요 없음, 8개).
  - 검사에 걸리면 틀 문장(전→동안·지어낸 배터리·못 읽는 답)
  - 판 바꾸기
  - 주변 재사용
  - 요약 예시
- `tools/compare_v23.py`: 확인 (1) 오프라인 글자 비교다.
  - v23 시험 기록에서 꺼낸 사례(`experiments/voice_status/v23/dump_cases23.py`)를 노드 `Writer23.write_facts`에 넣는다.
  - 시험 때 LLM 원문을 그대로 돌려주며 관제 입력 글·LLM 문장·검사·나가는 문장·주변 문장이 같은지 본다.
  - 12/07 결과: 583개 모두 같았다. `--ago`(전→동안 검사 켬)로 돌리면 4개만 달랐고, 넷 다 시험에서 틀린 문장이 나갔던 곳이다.

### 젯슨에서 시험(12/07, 개발 PC WSL에 ROS가 없어짐)
- 개발 PC WSL이 Ubuntu 26.04로 올라가며 `/opt/ros/jazzy`와 시험 작업공간이 없어졌다. 그래서 12/07 확인 (2)·(3)은 젯슨(ROS 2 Jazzy)에서 돌렸다.
  - 시험 폴더: `~/Desktop/llm_c30/sv_ws`(운영 VLM 폴더 아님)
  - 패키지 소스와 `experiments/voice_status`의 v2~v6·data를 복사해 colcon 없이 PYTHONPATH로 돌렸다.
  - 도메인 87, localhost만 썼다.
- `tools/jetson/run_check.sh`를 `sv_ws`에 복사해 쓴다.
```bash
cd ~/Desktop/llm_c30/sv_ws && bash run_check.sh out/live2 R1 A --mode realtime --speed 1 --until 400 --param llm.backend=\"jetson_edge_llm\" --param llm.server=\"192.168.0.26:39511\"
```
- 확인 (2), R1 운행 400초 실제 시간
  - 받은 메시지 13만 개, 출력 토픽 4개 모두 나왔다(상태 79, 주변 4, 요약 1).
  - LLM 요청 39개가 모두 v23 B′ LLM 문장으로 나갔다(검사 탈락 0).
  - LLM 시간은 중앙 0.59초, 90% 1.08초, 최대 1.33초였다. 판단 간격은 최대 0.11초였다.
- 확인 (3), 95초쯤 LLM 서버를 끔
  - 다음 요청부터 관제·주변·요약이 모두 틀 문장으로 바뀌었다(`why` = 연결 끊김/거부).
  - 노드는 끝까지 돌았다. 서버가 다시 뜨면 다음 요청 때 다시 접속한다.
- 기록: `experiments/voice_status/results/v23/node/`(git 제외)

## LLM 백엔드

| backend | 상태 |
|---|---|
| none | 틀 문장만 |
| hf_inproc | 노드 안 transformers(v6 시험 코드 그대로). 노드 파이썬에 torch·transformers 필요 |
| hf_worker | 노드가 띄우는 별도 프로세스 일꾼(`llm_worker.py`, 줄 단위 JSON). 노드 쪽 파이썬에 transformers 필요 |
| llm_server | 이미 떠 있는 일꾼 서버(`llm_worker.py --listen`)에 TCP로 접속. 개발 PC 기본, 다른 장비(젯슨)에 LLM을 둘 때도 같은 방식 |
| fixed | 시험용. 늘 빈 답을 바로 돌려줘 LLM 없이 사실 글이 오프라인과 같은지 비교할 때 쓴다(문장은 틀 문장) |
| jetson_edge_llm | 젯슨에서 `tools/jetson/sv_llm_server.py`(Edge-LLM)를 띄우고 노드가 TCP로 접속(`llm.server: 192.168.0.26:39511`, 설정 예 `config/status_voice_jetson_llm.yaml`). 규약은 llm_server와 같다. 12/07 기본 모델은 Qwen3-1.7B INT4 AWQ + `--context-cache`(띄우는 법 아래) |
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

## 젯슨 LLM 서버 띄우는 법(12/07, 1.7B INT4)
- 서버 파일은 `tools/jetson/sv_llm_server.py`를 젯슨 `~/Desktop/llm_c30/`에 둔다(`experiments/voice_status/v10/jetson`과 같은 것).
- 모델은 `~/Desktop/llm_c30/models/Qwen3-1.7B_int4_awq`(11/30 양자화본)이다.
- 엔진 캐시는 `~/Desktop/llm_c30/engines`이다. 운영 VLM 엔진·설정과 따로 있다.
- 첫 실행 때 엔진을 만들고, 그 뒤에는 약 5초 만에 뜬다. 메모리는 약 1.0GB 늘어난다.
```bash
cd ~/Desktop/vlm && PYTHONPATH=~/Desktop/vlm/.cache/video/python .venv-edgellm/bin/python ~/Desktop/llm_c30/sv_llm_server.py --model ~/Desktop/llm_c30/models/Qwen3-1.7B_int4_awq --context-cache --listen 0.0.0.0:39511
```
- 노드는 `config/status_voice_jetson_llm.yaml`(backend `jetson_edge_llm`, server `192.168.0.26:39511`)로 띄운다. 서버가 없거나 끊기면 틀 문장으로 계속 간다.
- 끌 때는 서버 프로세스만 끈다(PID). 요청 중에 노드 쪽 접속을 끊으면 서버가 BrokenPipe로 죽는다. 그때는 다시 띄운다.
