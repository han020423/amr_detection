"""v5 입력 층(v2 복사본을 받은 토픽 목록 기준으로 고침):
- navigate_to_pose·navigate_through_poses status·feedback은 /real_amr/saved_map/ 아래, compute_path_* status 추가
- 노드 수명주기는 노드마다 <노드>/transition_event
- 첫 목록의 /wheel_rpm_left·right(지령값)는 실제 RPM(encoder_wheel_delta)이 없을 때만 대신 씀
- 처음부터 한 번도 안 온 토픽은 '끊김'이 아니라 '없음(모름)'. 받다가 끊긴 것만 이상으로 본다
- 배터리·리프트는 아직 가칭
v2 원래 설명:
v2 입력 층: 토픽 → 칸 이름, 받은 시각, 종류별 '모름' 규칙.

종류
- stream: 계속 오는 값. stale_s(3초) 넘게 안 오면 모름.
- latched: 가끔(바뀔 때) 오는 값. 마지막 값을 유지한다(QoS·주기는 AMR 답을 받으면 고침).
- event: 사건(Empty·Header·transition). 온 시각 목록만 남긴다.
메시지 형식은 가정이다. CONVERT만 바꾸면 사실 정리는 그대로 쓴다. String(JSON)은 data를 json.loads 한 dict로 받는다고 본다.
"""

S, L, E = 'stream', 'latched', 'event'
TOPICS = {
    # 경로·위치
    '/frontier_sketch/candidate_plan': ('candidate_plan', L, 'nav_msgs/Path → [(x,y)] (채택 안 될 수 있음, 계산에 안 씀)'),
    '/plan': ('plan', L, 'nav_msgs/Path → [(x,y)] 현재 구간'),
    '/real_amr/saved_map/route_markers': ('markers', L, 'MarkerArray → [{id, type 0=목적지 2=경유지, x, y, yaw}]'),
    '/real_amr/localization/pose': ('pose', S, 'PoseStamped → {x, y, yaw}'),
    # 주행
    '/real_amr/saved_map/route_status': ('route_status', S, 'JSON phase·busy·message·retry_pending·retry_count·power_state·*_ready (주기 가정 2Hz)'),
    '/real_amr/saved_map/velocity_status': ('velocity_status', S, 'JSON holding·stopped·velocity[v, w]'),
    '/real_amr/saved_map/geometry_hold': ('geometry_hold', L, 'Bool 주행 보류'),
    '/real_amr/saved_map/perception_awake': ('perception_awake', L, 'Bool false=도착 후 휴면'),
    '/amr_motor_state': ('motor', S, 'JSON status·armed·fault·stop_verified·timeout_latched·…·*_warning_count'),
    '/rpm_topic_timeout': ('rpm_timeout', S, 'Bool'),
    '/sensor_calibration/encoder_wheel_delta': ('encoder', S, 'Float64MultiArray [시각, 좌 실제 RPM, 우 실제 RPM]'),
    '/lidar_icp/odom': ('odom', S, 'Odometry twist → [v, w]'),
    # 위치 상태
    '/real_amr/localization/status': ('loc_status', S, 'String TRACKING | WAITING_FOR_MAP_TO_BASE_TF | STALE_LOCALIZATION_TF | INVALID_LOCALIZATION_POSE …'),
    '/real_amr/localization/matcher_status': ('matcher', L, 'String 정합 성공·거부·대기'),
    '/lidar_icp/status': ('icp', L, 'String 초기화·추정·거부'),
    '/real_amr/saved_map/localization_status': ('loc_init', L, 'JSON ready·message (시작 때만)'),
    # 안전
    '/mapex/collision_monitor_state': ('collision', L, 'CollisionMonitorState {action_type 0 없음 1 정지 2 감속 3 접근, polygon_name}'),
    '/mapex/safety_router/status': ('safety_router', L, 'JSON mode nominal|recovery|stale_zero, monitor_stopped'),
    '/frontier/path_stop_active': ('path_stop', L, 'Bool 경로 제동'),
    '/frontier/path_stop_decelerate': ('decel_req', E, 'Header 감속 요청(정지 완료 아님)'),
    '/frontier/replan_now': ('replan_req', E, 'Empty 재계획 요청'),
    '/frontier/reverse_recovery_active': ('reverse_active', L, 'Bool 후진 복구 중'),
    '/frontier/path_validation_diagnostic': ('path_diag', L, 'JSON 실패 원인·충돌 위치(필드 가변)'),
    '/frontier/plan_policy': ('plan_policy', L, 'JSON 경로 유지·교체 판단과 사유'),
    '/amr/safety/deceleration_stopped': ('decel_stopped', S, 'Bool 감속으로 정지 완료'),
    '/amr/safety/emergency_stopped': ('estop_stopped', S, 'Bool 비상정지 후 정지 완료'),
    '/amr/lidar_front_distance': ('lidar_front_m', S, 'Float64'),
    '/amr/lidar_rear_distance': ('lidar_rear_m', S, 'Float64'),
    '/amr/lidar_obstacle': ('lidar_obstacle', S, 'Bool'),
    '/amr/depth_front_distance': ('depth_front_m', S, 'Float64'),
    '/amr/depth_obstacle': ('depth_obstacle', S, 'Bool'),
    '/amr/depth_valid': ('depth_valid', S, 'Bool'),
    # 스테이션·동작
    '/real_amr/saved_map/stations/state': ('stations', L, 'JSON editable·can_drive·message·result{success}·revision'),
    '/follow_path/_action/status': ('follow_status', L, 'GoalStatusArray → 마지막 status (2 실행 4 성공 5 취소 6 실패)'),
    '/follow_path/_action/feedback': ('follow_fb', S, '{distance_to_goal, speed}'),
    '/real_amr/saved_map/navigate_to_pose/_action/feedback': ('nav_fb', S, '{distance_remaining, estimated_time_remaining} (오면 씀)'),
    '/real_amr/saved_map/navigate_to_pose/_action/status': ('nav_status', L, '마지막 status'),
    '/real_amr/saved_map/navigate_through_poses/_action/feedback': ('nav_fb', S, '{distance_remaining, number_of_poses_remaining} (오면 씀)'),
    '/real_amr/saved_map/navigate_through_poses/_action/status': ('nav_status', L, '마지막 status'),
    '/compute_path_to_pose/_action/status': ('compute_status', L, '마지막 status(지금은 안 씀)'),
    '/compute_path_through_poses/_action/status': ('compute_status', L, '마지막 status(지금은 안 씀)'),
    '/backup/_action/status': ('backup_status', L, '마지막 status'),
    '/backup/_action/feedback': ('backup_fb', S, '{distance_traveled}'),
    '/spin/_action/status': ('spin_status', L, '마지막 status'),
    '/spin/_action/feedback': ('spin_fb', S, '{angular_distance_traveled} rad'),
    '/wait/_action/status': ('wait_status', L, '마지막 status'),
    '/wait/_action/feedback': ('wait_fb', S, '{time_left} s'),
    # 진단
    '/diagnostics': ('diagnostics', L, 'DiagnosticArray → [{name, level, message}]'),
    '/rosout': ('rosout', E, 'ERROR만 → {name, msg}'),
    '/controller_server/transition_event': ('transition', E, 'lifecycle_msgs/TransitionEvent → {node: controller_server, goal_state}'),
    '/planner_server/transition_event': ('transition', E, 'lifecycle_msgs/TransitionEvent → {node: planner_server, goal_state}'),
    '/behavior_server/transition_event': ('transition', E, 'lifecycle_msgs/TransitionEvent → {node: behavior_server, goal_state}'),
    '/bt_navigator/transition_event': ('transition', E, 'lifecycle_msgs/TransitionEvent → {node: bt_navigator, goal_state}'),
    '/collision_monitor/transition_event': ('transition', E, 'lifecycle_msgs/TransitionEvent → {node: collision_monitor, goal_state}'),
    '/map_server/transition_event': ('transition', E, 'lifecycle_msgs/TransitionEvent → {node: map_server, goal_state}'),
    '/localization_map_server/transition_event': ('transition', E, 'lifecycle_msgs/TransitionEvent → {node: localization_map_server, goal_state}'),
    '/global_costmap/global_costmap/transition_event': ('transition', E, 'lifecycle_msgs/TransitionEvent → {node: global_costmap, goal_state}'),
    '/local_costmap/local_costmap/transition_event': ('transition', E, 'lifecycle_msgs/TransitionEvent → {node: local_costmap, goal_state}'),
    '/wheel_rpm_left': ('wheel_cmd_left', S, '첫 목록, 지령값. 실제 RPM이 없을 때만 씀'),
    '/wheel_rpm_right': ('wheel_cmd_right', S, '첫 목록, 지령값. 실제 RPM이 없을 때만 씀'),
    '/amr/imu/rpy': ('imu_rpy', S, '[roll, pitch, yaw] deg'),
    # 12/16 map_ 표(acs_map_slam_interfaces.xlsx) 토픽 — 사실 정리는 설정 map_profile일 때만 씀
    '/frontier/front_stop_active': ('front_stop', L, 'Bool transient-local, 진행 방향 보호영역 침범 판정이 바뀔 때(전진 앞/후진 뒤)'),
    '/real_amr/saved_map/selected_route': ('selected_route', L, 'JSON {nodes:[[graph index,x,y]], passed} 경로 선택·통과 index 바뀔 때(ACS node_id 아님)'),
    '/real_amr/saved_map/acs_destination/request': ('acs_req', E, 'JSON {op: stage_destination|start_driving|cancel_driving, requestId, actionId} 1회'),
    '/real_amr/saved_map/acs_destination/result': ('acs_res', E, 'JSON {requestId, actionId, accepted, errorType, errorDescription} 1회'),
    '/frontier/path_stop_target': ('stop_target', L, 'PoseStamped 안전 정지 경로 끝 목표(정할 때)'),
    '/mapex/rotation_path_guard': ('rot_guard', S, 'JSON {rotating, source, ...} Shim이 제어 출력마다'),
    '/lift/state': ('lift_state_raw', L, 'String TOP|BOTTOM|IDLE|DISCONNECTED (lift status 수신·연결 해제 때)'),
    '/lift/moving': ('lift_moving', L, 'Bool (연결 해제에도 false → false만으로 정지 판단 안 함)'),
    '/lift/ready_for_motion': ('lift_ready', L, 'Bool 주행 준비 상태'),
    '/lift/command': ('lift_cmd', L, 'UInt8 1=상승 2=하강 0=정지(ACS lift_actions 0=하강과 다름)'),
    '/amr/acs_drive_command': ('drive_cmd', S, '12/16 AMR-02 ACS 조작 명령 String forward|reverse|left|right|forward_left|forward_right|reverse_left|reverse_right|idle'),
    # 가칭(지난번과 같음)
    '/amr/battery': ('battery', S, '가칭(이름 미정) {percent, charging}'),
    '/amr/lift_state': ('lift', S, '가칭(이름 미정) 1호기 down|up|raising|lowering|error'),
    '/amr/vision/detections': ('detections', S, '[{cls, name, dist_m, x_m}]'),
    '/vlm_live/situation': ('vlm_text', L, 'VLM 4B 막힘 설명(영어 원문)'),
}
KIND = {v[0]: v[1] for v in TOPICS.values()}
# 끊기면 '이상'으로 보일 계속 값(액션 피드백·odom·AI·VLM은 늘 오는 값이 아니라 뺌)
WATCH = ['pose', 'route_status', 'motor', 'encoder', 'loc_status', 'battery', 'lidar_front_m', 'estop_stopped']
SLOW_STALE_S = {'follow_fb': 1.5, 'nav_fb': 1.5, 'backup_fb': 1.5, 'spin_fb': 1.5, 'wait_fb': 1.5, 'detections': 3.0}
CONVERT = {k: (lambda v: v) for k in TOPICS}


class Inputs:
    def __init__(self, stale_s=3.0, lift_present=False):
        self.stale_s, self.lift_present = stale_s, lift_present
        self.val, self.at, self.events = {}, {}, {}
        self.real_encoder_seen = set()
        self.flags = {}  # 12/21 고장 bag 1: 짧게(0.1초) 켜지는 신호를 받은 시각(rpm_loss·stale_zero) — 판단 시각 사이에 꺼져도 남김
        self.motor_fallback = False  # 12/21 ④: 엔코더 토픽이 없으면 /amr_motor_state actual로 바퀴 실제 RPM을 대신(설정 drive.motor_actual_fallback)
        self.kind_over = {}  # 12/16 map_ 프로필: 칸 → 종류(stream/latched) 바꾸기(표의 발행 조건 기준)

    def update(self, topic, msg, now):
        key, kind, _ = TOPICS[topic]
        v = CONVERT[topic](msg)
        if kind == E:
            if key == 'transition' and isinstance(v, dict) and 'node' not in v:
                v = dict(v, node=topic.strip('/').split('/transition_event')[0].split('/')[-1])
            self.events.setdefault(key, []).append((now, v))
        else:
            self.val[key], self.at[key] = v, now
        if (key == 'motor' and isinstance(v, dict) and (v.get('timeout_latched') or v.get('status') == 'WATCHDOG_TIMEOUT')) \
                or (key == 'rpm_timeout' and v is True):
            self.flags['rpm_loss'] = now
        if key == 'safety_router' and isinstance(v, dict) and v.get('mode') == 'stale_zero':
            self.flags['stale_zero'] = now
        if key == 'motor' and self.motor_fallback and 'encoder' not in self.real_encoder_seen and isinstance(v, dict):
            a = v.get('actual')
            if isinstance(a, (list, tuple)) and len(a) == 2 and all(isinstance(x, (int, float)) for x in a):
                # actual은 구동기 raw 부호(왼쪽이 반대): encoder_wheel_delta(전진 기준) = [-actual[0], actual[1]], 단위는 같은 모터축 RPM
                self.val['encoder'], self.at['encoder'] = [now, -float(a[0]), float(a[1])], now
                self.real_encoder_seen.add('motor_actual')
        if key in ('wheel_cmd_left', 'wheel_cmd_right') and 'encoder' not in self.real_encoder_seen \
                and 'motor_actual' not in self.real_encoder_seen:
            l, r = self.val.get('wheel_cmd_left'), self.val.get('wheel_cmd_right')
            if l is not None and r is not None:
                self.val['encoder'], self.at['encoder'] = [now, l, r], now  # 실제 RPM이 없으면 지령값으로 대신
        if key == 'encoder':
            self.real_encoder_seen.add('encoder')

    def get(self, key, now):
        if key not in self.at:
            return None
        if self.kind_over.get(key, KIND[key]) == L:
            return self.val[key]
        return self.val[key] if now - self.at[key] <= SLOW_STALE_S.get(key, self.stale_s) else None

    def since(self, key, now, window):
        return [(t, v) for t, v in self.events.get(key, []) if now - t <= window]

    def new(self, key, t0, t1):
        return [(t, v) for t, v in self.events.get(key, []) if t0 < t <= t1]

    def missing(self, now):
        """받다가 끊긴 것만. 한 번도 안 온 토픽은 '없음'으로 보고 이상에 넣지 않는다."""
        keys = WATCH + (['lift'] if self.lift_present else [])
        return [k for k in keys if k in self.at and self.get(k, now) is None]
