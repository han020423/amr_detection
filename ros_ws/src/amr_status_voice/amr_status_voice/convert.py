"""토픽별 실제 메시지 타입과 변환: ROS 메시지 ↔ v6 엔진이 받는 값(v5/v6 입력 층 설명과 같은 모양).

from_msg: 노드가 받을 때. 값이 None이면 '이 메시지는 넘김'(예: ERROR 아닌 rosout)을 뜻하는 SKIP을 돌려줄 수 있다.
to_msg:   재생기(시험)가 가상 운행 값을 실제 메시지로 낼 때.
메시지 패키지가 없으면 그 토픽만 건너뛴다(load_type이 None).

가정(IPC에서 확인할 것, README 표):
- route_markers: Marker.type 0(ARROW)=목적지, 2(SPHERE)=경유지, action ADD만
- /amr/vision/detections: vision_msgs/Detection2DArray, results[0].class_id = YOLO 종류 / obstacle / registered:<이름>,
  results[0].pose.pose.position = 원본 광학 좌표(m, z 앞, x 옆). 카메라를 뒤집어 달았으면 x 부호만 바뀜(엔진은 |x|만 씀)
- /vlm_live/situation: String(JSON) answer.situation, JSON이 아니면 글 그대로
- 배터리(가칭): sensor_msgs/BatteryState(percentage 0~1 또는 0~100, power_supply_status 1=충전) 또는 String(JSON {percent, charging})
- 리프트(가칭): String(down|up|raising|lowering|error)
- /wheel_rpm_left·right: Float64, /amr/imu/rpy: Float64MultiArray [roll, pitch, yaw] deg
"""
import importlib
import json
import math

SKIP = object()


def load_type(type_str):
    """'std_msgs/msg/String' 또는 'nav2_msgs/action/FollowPath_FeedbackMessage' → 클래스. 없으면 None."""
    try:
        pkg, kind, name = type_str.split('/')
        mod = importlib.import_module(f'{pkg}.{kind}')
        if kind == 'action' and '_' in name:
            act, part = name.split('_', 1)
            return getattr(getattr(getattr(mod, act), 'Impl'), part)
        return getattr(mod, name)
    except Exception:
        return None


def _yaw(q):
    return math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))


def _set_yaw(q, yaw):
    q.x = q.y = 0.0
    q.z, q.w = math.sin(yaw / 2), math.cos(yaw / 2)


def _num(x):
    """정수로 떨어지는 값은 정수로(가상 운행 값과 같은 모양). 계산에는 영향 없음."""
    return int(x) if float(x).is_integer() else float(x)


# ---------- 받을 때(메시지 → 값) ----------
def f_json(m):
    try:
        return json.loads(m.data)
    except (ValueError, TypeError):
        return m.data


def f_str(m):
    return m.data


def f_bool(m):
    return bool(m.data)


def f_float(m):
    return float(m.data)


def f_int(m):
    return int(m.data)


def f_array(m):
    return [float(x) for x in m.data]


def f_path(m):
    return [[_num(p.pose.position.x), _num(p.pose.position.y)] for p in m.poses]


def f_pose(m):
    p = m.pose
    return {'x': _num(p.position.x), 'y': _num(p.position.y), 'yaw': _yaw(p.orientation)}


def f_markers(m):
    out = []
    for k in m.markers:
        if k.action != 0 or k.type not in (0, 2):
            continue
        out.append({'id': k.id, 'type': k.type, 'x': _num(k.pose.position.x), 'y': _num(k.pose.position.y), 'yaw': _yaw(k.pose.orientation)})
    return out


def f_odom(m):
    return [float(m.twist.twist.linear.x), float(m.twist.twist.angular.z)]


def f_goal_status(m):
    return int(m.status_list[-1].status) if m.status_list else None


def f_collision(m):
    return {'action_type': int(m.action_type), 'polygon_name': m.polygon_name}


def f_event(m):
    return None  # 사건은 온 시각만 쓴다


def f_diag(m):
    return [{'name': s.name, 'level': s.level if isinstance(s.level, int) else ord(s.level), 'message': s.message} for s in m.status]


def f_rosout(m):
    lv = m.level if isinstance(m.level, int) else ord(m.level)
    if lv < 40:
        return SKIP
    return {'name': m.name, 'msg': m.msg}


def f_transition(m):
    return {'goal_state': m.goal_state.label}


def f_battery(m):
    if hasattr(m, 'percentage'):
        p = float(m.percentage)
        return {'percent': round(p * 100 if p <= 1.0 else p, 2), 'charging': int(m.power_supply_status) == 1}  # float32 오차 정리(floor 전에)
    return f_json(m)


def f_detections(m):
    out = []
    for d in m.detections:
        if not d.results:
            continue
        r0 = d.results[0]
        cid = r0.hypothesis.class_id
        pos = r0.pose.pose.position
        z = float(pos.z)
        ok = math.isfinite(z) and z > 0
        if cid.startswith('registered:'):
            name = cid.split(':', 1)[1]
            cls = d.results[1].hypothesis.class_id if len(d.results) > 1 else 'registered'
        else:
            name, cls = None, cid
        e = {'cls': cls, 'name': name, 'dist_m': _num(round(z, 3)) if ok else None,
             'x_m': _num(round(float(pos.x), 3)) if ok else None, 'score': _num(round(float(r0.hypothesis.score), 3))}
        if d.id[:1] in ('t', 'o'):  # 12/22: 추적 번호(t<YOLO 추적>·o<장애물 추적>)만 남김, f<자리>는 프레임마다 바뀜
            e['id'] = d.id
        out.append(e)
    return out


def f_vlm(m):
    try:
        d = json.loads(m.data)
    except (ValueError, TypeError):
        return m.data
    if isinstance(d, dict):
        a = d.get('answer')
        if isinstance(a, dict):
            return a.get('situation') or None
        if isinstance(a, str):
            return a
        return d.get('situation')
    return m.data


def fb(*fields):
    def conv(m):
        out = {}
        for k in fields:
            v = getattr(m.feedback, k)
            if hasattr(v, 'sec'):
                v = v.sec + v.nanosec / 1e9
            out[k] = _num(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v
        return out
    return conv


# ---------- 낼 때(값 → 메시지, 시험용) ----------
def t_json(cls, v):
    return cls(data=json.dumps(v))


def t_str(cls, v):
    return cls(data=str(v))


def t_bool(cls, v):
    return cls(data=bool(v))


def t_float(cls, v):
    return cls(data=float(v))


def t_int(cls, v):
    return cls(data=int(v))


def t_array(cls, v):
    return cls(data=[float(x) for x in v])


def t_path(cls, v):
    from geometry_msgs.msg import PoseStamped
    m = cls()
    m.header.frame_id = 'map'
    for x, y in v:
        p = PoseStamped()
        p.pose.position.x, p.pose.position.y = float(x), float(y)
        p.pose.orientation.w = 1.0
        m.poses.append(p)
    return m


def t_pose(cls, v):
    m = cls()
    m.header.frame_id = 'map'
    m.pose.position.x, m.pose.position.y = float(v['x']), float(v['y'])
    _set_yaw(m.pose.orientation, float(v.get('yaw', 0.0)))
    return m


def t_markers(cls, v):
    from visualization_msgs.msg import Marker
    m = cls()
    for k in v:
        mk = Marker()
        mk.header.frame_id = 'map'
        mk.id, mk.type, mk.action = int(k['id']), int(k['type']), 0
        mk.pose.position.x, mk.pose.position.y = float(k['x']), float(k['y'])
        _set_yaw(mk.pose.orientation, float(k.get('yaw', 0.0)))
        m.markers.append(mk)
    return m


def t_odom(cls, v):
    m = cls()
    m.twist.twist.linear.x, m.twist.twist.angular.z = float(v[0]), float(v[1])
    return m


def t_goal_status(cls, v):
    from action_msgs.msg import GoalStatus
    m = cls()
    if v is not None:
        m.status_list.append(GoalStatus(status=int(v)))
    return m


def t_collision(cls, v):
    return cls(action_type=int(v['action_type']), polygon_name=v.get('polygon_name', ''))


def t_event(cls, v):
    return cls()


def t_diag(cls, v):
    from diagnostic_msgs.msg import DiagnosticStatus
    m = cls()
    for d in v:
        m.status.append(DiagnosticStatus(name=d['name'], level=bytes([int(d['level'])]), message=d.get('message', '')))
    return m


def t_rosout(cls, v):
    return cls(level=40, name=v['name'], msg=v['msg'])


def t_transition(cls, v):
    from lifecycle_msgs.msg import State
    return cls(goal_state=State(label=v['goal_state']))


def t_battery(cls, v):
    if hasattr(cls, 'get_fields_and_field_types') and 'percentage' in cls.get_fields_and_field_types():
        return cls(percentage=float(v['percent']) / 100.0, power_supply_status=1 if v.get('charging') else 2)
    return t_json(cls, v)


def t_detections(cls, v):
    from vision_msgs.msg import Detection2D, ObjectHypothesisWithPose
    m = cls()
    for k, d in enumerate(v):
        det = Detection2D(id=d.get('id') or f'd{k}')
        reg = d['name'] is not None
        r0 = ObjectHypothesisWithPose()
        r0.hypothesis.class_id = f"registered:{d['name']}" if reg else d['cls']
        r0.hypothesis.score = float(d.get('score', 1.0))
        p = r0.pose.pose.position
        if d['dist_m'] is None:
            p.x = p.y = p.z = float('nan')
        else:
            p.x, p.z = float(d['x_m']), float(d['dist_m'])
        det.results.append(r0)
        if reg and d['cls'] != 'registered':
            r1 = ObjectHypothesisWithPose()
            r1.hypothesis.class_id, r1.hypothesis.score = d['cls'], float(d.get('score', 1.0))
            det.results.append(r1)
        m.detections.append(det)
    return m


def t_vlm(cls, v):
    return cls(data=json.dumps({'answer': {'situation': v}, 'status': 'ok'}))


def tb(cls, v):
    """액션 FeedbackMessage."""
    m = cls()
    for k, x in v.items():
        f = getattr(m.feedback, k)
        if hasattr(f, 'sec'):
            f.sec, f.nanosec = int(x), int(round((x - int(x)) * 1e9))
        else:
            setattr(m.feedback, k, type(f)(x))
    return m


S, B, F, A, J = 'std_msgs/msg/String', 'std_msgs/msg/Bool', 'std_msgs/msg/Float64', 'std_msgs/msg/Float64MultiArray', 'std_msgs/msg/String'
GS = 'action_msgs/msg/GoalStatusArray'
TR = 'lifecycle_msgs/msg/TransitionEvent'
# 칸 이름 → (메시지 타입, 받기, 내기). 같은 칸을 쓰는 토픽은 같은 변환.
BY_KEY = {
    'candidate_plan': ('nav_msgs/msg/Path', f_path, t_path),
    'plan': ('nav_msgs/msg/Path', f_path, t_path),
    'markers': ('visualization_msgs/msg/MarkerArray', f_markers, t_markers),
    'pose': ('geometry_msgs/msg/PoseStamped', f_pose, t_pose),
    'route_status': (J, f_json, t_json), 'velocity_status': (J, f_json, t_json),
    'geometry_hold': (B, f_bool, t_bool), 'perception_awake': (B, f_bool, t_bool),
    'motor': (J, f_json, t_json), 'rpm_timeout': (B, f_bool, t_bool),
    'encoder': (A, f_array, t_array), 'odom': ('nav_msgs/msg/Odometry', f_odom, t_odom),
    'loc_status': (S, f_str, t_str), 'matcher': (S, f_str, t_str), 'icp': (S, f_str, t_str), 'loc_init': (J, f_json, t_json),
    'collision': ('nav2_msgs/msg/CollisionMonitorState', f_collision, t_collision),
    'safety_router': (J, f_json, t_json), 'path_stop': (B, f_bool, t_bool),
    'decel_req': ('std_msgs/msg/Header', f_event, t_event), 'replan_req': ('std_msgs/msg/Empty', f_event, t_event),
    'reverse_active': (B, f_bool, t_bool), 'path_diag': (J, f_json, t_json), 'plan_policy': (J, f_json, t_json),
    'decel_stopped': (B, f_bool, t_bool), 'estop_stopped': (B, f_bool, t_bool),
    'lidar_front_m': (F, f_float, t_float), 'lidar_rear_m': (F, f_float, t_float), 'lidar_obstacle': (B, f_bool, t_bool),
    'depth_front_m': (F, f_float, t_float), 'depth_obstacle': (B, f_bool, t_bool), 'depth_valid': (B, f_bool, t_bool),
    'stations': (J, f_json, t_json),
    'follow_status': (GS, f_goal_status, t_goal_status), 'nav_status': (GS, f_goal_status, t_goal_status),
    'compute_status': (GS, f_goal_status, t_goal_status), 'backup_status': (GS, f_goal_status, t_goal_status),
    'spin_status': (GS, f_goal_status, t_goal_status), 'wait_status': (GS, f_goal_status, t_goal_status),
    'follow_fb': ('nav2_msgs/action/FollowPath_FeedbackMessage', fb('distance_to_goal', 'speed'), tb),
    'backup_fb': ('nav2_msgs/action/BackUp_FeedbackMessage', fb('distance_traveled'), tb),
    'spin_fb': ('nav2_msgs/action/Spin_FeedbackMessage', fb('angular_distance_traveled'), tb),
    'wait_fb': ('nav2_msgs/action/Wait_FeedbackMessage', fb('time_left'), tb),
    'diagnostics': ('diagnostic_msgs/msg/DiagnosticArray', f_diag, t_diag),
    'rosout': ('rcl_interfaces/msg/Log', f_rosout, t_rosout),
    'transition': (TR, f_transition, t_transition),
    'wheel_cmd_left': (F, f_float, t_float), 'wheel_cmd_right': (F, f_float, t_float),
    'imu_rpy': (A, f_array, t_array),
    'drive_cmd': (S, f_str, t_str),  # 12/16 AMR-02 /amr/acs_drive_command
    # 12/16 map_ 표 토픽
    'front_stop': (B, f_bool, t_bool), 'selected_route': (J, f_json, t_json), 'acs_req': (J, f_json, t_json), 'acs_res': (J, f_json, t_json),
    'stop_target': ('geometry_msgs/msg/PoseStamped', f_pose, t_pose), 'rot_guard': (J, f_json, t_json),
    'lift_state_raw': (S, f_str, t_str), 'lift_moving': (B, f_bool, t_bool), 'lift_ready': (B, f_bool, t_bool),
    'lift_cmd': ('std_msgs/msg/UInt8', f_int, t_int),
    'battery': ('sensor_msgs/msg/BatteryState', f_battery, t_battery),
    'lift': (S, f_str, t_str),
    'detections': ('vision_msgs/msg/Detection2DArray', f_detections, t_detections),
    'vlm_text': (S, f_vlm, t_vlm),
}
# navigate 피드백은 토픽마다 타입이 다름
BY_TOPIC = {
    '/real_amr/saved_map/navigate_to_pose/_action/feedback':
        ('nav2_msgs/action/NavigateToPose_FeedbackMessage', fb('distance_remaining', 'estimated_time_remaining'), tb),
    '/real_amr/saved_map/navigate_through_poses/_action/feedback':
        ('nav2_msgs/action/NavigateThroughPoses_FeedbackMessage', fb('distance_remaining', 'number_of_poses_remaining'), tb),
}
CONV_BY_TYPE = {  # 설정에서 타입을 바꿀 때 쓸 수 있는 변환(배터리 String(JSON) 등)
    'std_msgs/msg/String': (f_json, t_json),
}


def table(topics, type_override=None):
    """엔진 토픽 목록 → {토픽: (칸, 타입, 받기, 내기)}. type_override {토픽: 타입}."""
    out = {}
    for tp, (key, _, _) in topics.items():
        typ, fm, tm = BY_TOPIC.get(tp) or BY_KEY[key]
        o = (type_override or {}).get(tp)
        if o and o != typ:
            if key == 'battery' and o == 'std_msgs/msg/String':
                fm, tm = f_json, t_json
            elif o in CONV_BY_TYPE and key not in ('lift', 'loc_status', 'matcher', 'icp', 'vlm_text'):
                fm, tm = CONV_BY_TYPE[o]
            typ = o
        out[tp] = (key, typ, fm, tm)
    return out
