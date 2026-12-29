"""v6 사실 정리(v2 복사본 + 토픽이 일부만 있을 때 고침, 2026-12-01).
고친 것
- 경로(마커)가 없어도 주행 단계 arrived 또는 follow_path·navigate 액션 SUCCEEDED로 도착 사건을 만든다.
- 주행 단계가 없을 때: 목적지 근처(0.5m)이거나 이미 도착한 목적지에서 바퀴가 멈추고 정지 신호가 없으면 '대기'(전에는 '원인 모를 정지').
  새 경로를 받고 아직 한 번도 움직이지 않은 때(출발 전 경로 계산)도 '대기'.
- 바퀴 RPM과 주행 단계가 둘 다 없을 때: 감속정지·비상정지 신호가 True면 '정지', False로 1초 지나면 '주행'(신호 뜻: 다시 움직이면 False),
  그 뒤 resume_window_s(30초) 동안 '주행', 지나면 '모름'.
12/16 AMR-02 ACS 조그 녹화 뒤 고침(설정으로 켬, 없으면 예전 그대로 — AMR-02 설정 status_voice_amr02.yaml engine_overrides):
- obstacle.motion_gate: 가까운 물체로 '정지'는 최근(obstacle.motion_recent_s) 실제로 움직였을 때만(바퀴 실제 RPM 또는 바퀴 명령).
  물체는 움직인 방향만 본다(제어 amr_ws_to_ros_acs.py와 같게): 전진 → 앞(라이다·카메라·앞 0.5m 막힘·카메라 막힘),
  후진 → 뒤, 제자리 회전 → 앞뒤 obstacle.pivot_m 안. 서 있는데 뒤로 사람이 지나가도 정지로 보지 않는다.
  장애물로 멈춘 뒤에는 그 물체가 남아 있는 동안 정지를 유지한다.
- obstacle.depth_with_lidar: 앞 거리 = 라이다와 카메라(depth_valid가 true일 때만) 중 가까운 값.
- obstacle.dist_hold_m: 같은 방향 물체 거리가 이만큼 넘게 바뀔 때만 새 거리(관제 문장이 0.6/0.7/0.8m로 흔들리지 않게).
- anomaly.depth_invalid=false: depth_valid=false(앞이 비면 늘 false)를 이상으로 치지 않음. 카메라 토픽이 끊기면 '깊이 카메라 신호 끊김'.
12/16 오후 AMR-02 제어 정지 토픽(/amr/safety/deceleration_stopped·emergency_stopped, 10Hz, '요청된 정지' — 다시 움직이면 false):
- safety.emergency_is_obstacle: emergency_stopped=true는 비상정지 버튼이 아니라 장애물 즉시 정지(라이다 0.5m·카메라 막힘·회전 1.0m)
  → 정지 이유 obstacle_<방향>(estop 아님). 감속 정지(deceleration_stopped)와 같게 다룬다.
- safety.stop_signal_first: 두 신호가 오면(3초 안) 거리·바퀴 추정보다 신호를 먼저 쓴다. true면 움직이던 방향의 장애물로 정지
  (전진 앞·후진 뒤·회전은 가까운 쪽, 거리는 그 방향 라이다·카메라 중 가까운 값), false면 장애물 정지 아님. 신호가 없거나 끊기면 위 추정 규칙.
  방향은 신호가 켜진 순간 누른 조작 키(/amr/acs_drive_command) 방향, 키가 없으면 움직이던 방향(서 있다가 막힌 앞으로 키를 눌러도 E가 켜짐).
- safety.idle_release_s: 조작 키가 이 초 넘게 idle이면 장애물 정지를 풀고 대기로 본다(신호는 다시 움직일 때까지 true로 남아
  "N분째 장애물로 정지"가 이어지는 것을 막음, 추정 규칙의 정지 유지도 같음). 조작 명령을 한 번도 못 받았으면 쓰지 않는다.
  12/18 고침 A: 풀린 상태는 신호가 꺼질 때뿐 아니라 신호 종류가 바뀔 때(E↔D, 제어는 false를 거치지 않고 바로 바꿈), 그리고 풀린 뒤
  새로 누른 조작 키로 0.5초 안에 못 움직일 때도 리셋한다(방향은 그 키). bag_1216_1529 15:32:28.98 후진 키 → 뒤 막힘을 놓치던 것.
12/16 저녁 map_ 프로필(설정 map_profile, 제어팀 표 acs_map_slam_interfaces.xlsx 12/16 코드 기준 — 표에 있는 토픽만으로):
- route_status phase는 대문자(RUNNING·PLANNING·REPLANNING·STOPPING) → 소문자, RUNNING=driving, STOPPING=stopped.
- /mapex/collision_monitor_state action_type=1(polygon "invalid command")은 map_에서 명령 유효성·신선도 감시 → 장애물 안전 정지가 아니라
  정지 이유 cmd_invalid(주행 명령 이상). safety_router monitor_stopped는 모드가 같으면 새 메시지가 없을 수 있어 정지 이유로 안 씀
  (mode stale_zero는 그대로 stale_cmd).
- /frontier/front_stop_active true = 진행 방향 보호영역 침범 → 정지 이유 obstacle_<방향>(전진 앞·후진 뒤), 거리 추정·경로 제동보다 먼저.
- /real_amr/saved_map/selected_route nodes·passed → route_nodes(경로 노드 진행, graph index라 ACS node_id로 말하지 않음).
- /real_amr/saved_map/acs_destination/request·result → 요청 op를 requestId로 이어 수락(acs_ok)·거절(request_rejected, errorType) 사건.
- /frontier/path_stop_target + 위치 → 경로 제동 중 정지 목표까지 거리(stop_target_m).
- /mapex/rotation_path_guard rotating → rot_guard(제자리 회전 안내용).
- 리프트형: /lift/state·moving·command(1=상승 2=하강)로 lift 값(raising·lowering·up·down), ready_for_motion → lift_ready.
12/21 자율주행 bag 두 개(RESULT_20261221_map_bag*.md) 뒤 고침(map_ 프로필에서만):
- ① 단계 표: VALIDATING·WAKING = 주행 준비(planning), EDITING = 대기, CANCELING = 취소. 표에 없는 새 단계는 busy면 주행 준비, 아니면 대기.
  출발 사건은 한 주행(route_status busy false → true)에 처음 움직일 때, 또는 그 주행에서 실제로 멈춘(정지 사건·재계획) 뒤 다시 움직일 때만.
- ② STOPPING은 최대 1초 앞 단계로 둔다(구간 전환 정지 확인 → 정지 사건 아님). message에 "안전 제동"이 있으면 바로 경로 제동 정지.
  RUNNING·ROTATING이 막 시작한 1초 동안은 바퀴 0을 정지로 보지 않는다(단계 바뀜 직후 바퀴가 아직 안 돎).
- ③ 모터 WATCHDOG_TIMEOUT·timeout_latched인데 fault가 false이고 주행 중이 아니면(busy false 또는 휴면) 모터 고장으로 보지 않는다.
- ⑥ 새 주행이 시작되면 앞 주행 사건을 사실(events·recent·재계획 수)에서 뺀다.
12/21 고장 상황 bag 3개(RESULT_20261221_fault_bags.md) 뒤 고침(map_ 프로필, route_status를 받을 때만):
- 주행 중(busy) 고장 정지: 짧은 신호(구동기 감시 시간 초과·rpm_topic_timeout = RPM 입력 끊김, safety_router stale_zero = 속도 입력 끊김)를
  받은 시각(Inputs.flags)으로 보거나 route_status·velocity_status가 0.5초 안에 함께 끊기면(주행 프로그램 종료) 고장 정지 시작.
  0.5초 뒤 원인을 정해(종료 > 속도 > RPM) 그 주행이 끝날 때까지 정지 이유 fault_*로 둔다. 이 동안 감시 시간 초과는 모터 고장이 아님.
- 주행 끝난 뒤 시간 초과 규칙(③)은 마지막 단계가 ARRIVED·EDITING·CANCELING·CANCELED·IDLE일 때만.
- message에 "Nav2 drive 종료"·"주행 프로그램을 다시 실행하세요"가 있으면(고장 정지가 아니면) 재계획이 아니라 주행 실패(drive_aborted).
- 모터 actual로 바퀴를 볼 때 route_status 단계가 없으면 주행 기준 10rpm(정지 뒤 actual이 약 5rpm 남음, 954rpm ≈ 0.48m/s라 10rpm ≈ 5mm/s).
  단계(RUNNING 등)가 있을 때는 그대로(회전 전 3~8rpm으로 서 있는 몇 초를 '원인 모를 정지'로 세지 않게).
  route_status를 받다가 끊기면 바퀴만으로 새 '주행'을 만들지 않는다(주행 프로그램 종료 뒤 가짜 출발 방지).
- 경로 사실: route_status waypoints·"다음 정지 지점까지 N m"(1m 단위) → map_route.
v2 원래 설명:
v2 사실 정리(규칙, 10Hz).

주행 상태: route_status.phase 우선, 없으면 실제 바퀴 RPM(encoder_wheel_delta). 충전·리프트·복구는 phase보다 앞.
phase가 주행·회전인데 실제 바퀴가 1초 넘게 0이면 '정지'로 본다.
정지 이유 순서: 비상정지 > 모터 오류 > 위치 잃음 > 안전 검사 정지 > 경로 제동 > 장애물 > 주행 보류 > 오래된 명령(stale_zero) > 모름.
남은 거리: follow_path 피드백 > navigate 피드백 > /plan 길이 > 직선. 뒤 구간(남은 경유지→목적지)은 직선으로 더한다.
"""
import math
import re

PHASE = {'idle': 'idle', 'planning': 'planning', 'rotating': 'rotating', 'driving': 'moving', 'stopped': 'stopped',
         'replanning': 'replanning', 'arrived': 'arrived', 'canceled': 'canceled', 'failed': 'failed'}
NAMES = {'kiosk': 'kiosk', 'black_chair': 'black chair', 'our_amr': 'AMR', 'AMR': 'AMR', 'forklift': 'forklift',
         'cart': 'cart', 'palletjack': 'pallet jack', 'person': 'person'}
NODE_DOWN = {'inactive', 'unconfigured', 'finalized', 'errorprocessing'}
GOAL_EXEC, GOAL_OK, GOAL_CANCEL, GOAL_ABORT = 2, 4, 5, 6


def clock(t, start=(14, 0, 0)):
    s = int(start[0] * 3600 + start[1] * 60 + start[2] + t)
    return f'{s // 3600 % 24:02d}:{s // 60 % 60:02d}:{s % 60:02d}'


def round_m(m):
    if m is None:
        return None
    return int(round(m / 10.0) * 10) if m > 20 else int(round(m))


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def path_len_from(path, p):
    """경로 위 가장 가까운 점부터 끝까지 길이(+현재 위치에서 그 점까지)."""
    if not path:
        return None
    i = min(range(len(path)), key=lambda k: dist(path[k], p))
    return dist(p, path[i]) + sum(dist(path[k], path[k + 1]) for k in range(i, len(path) - 1))


class FactBuilder:
    def __init__(self, cfg, lift_present=False, places=None):
        self.cfg = cfg
        self.lift_present = lift_present
        self.places = places or []
        self.zero_since = None
        self.drive = None
        self.stop_since = None
        self.level = None
        self.events = []
        self.prev = None
        self.passed = set()
        self.route_sig = None
        self.arrived_sig = None
        self.last_t = -1.0
        self.warn_total = 0
        self.down_nodes = set()
        self.warn_seen = {}  # 12/23 경고류 깜빡임 거르기: (종류, 글) → [처음 본 시각, 마지막 본 시각, 이상]
        self.warn_map = None  # 12/24 경고·오류 목록(노드 warn_list): 이상 목록 → 표 항목(진단 원문은 'raw'에만, 'what'은 표의 LLM 말)
        self.flag_stop = False
        self.moved_sig = None
        self.flag_false_since = None
        self.flag_clear_t = None
        self.arrived_noroute = False
        self.move_t = None  # 12/16 마지막으로 실제 움직인 시각(motion_gate)
        self.move_dir = None  # forward | reverse | pivot
        self.sig_dir = None  # 12/16 오후: 정지 신호가 켜진 순간의 방향(조작 키 → 움직임, 신호가 꺼질 때까지 유지)
        self.cmd_idle_since = None  # 조작 키가 idle(또는 끊김)이 된 시각
        self.cmd_on_since = None  # 조작 키를 누르기 시작한 시각
        self.acs_ops, self.acs_err = {}, None  # 12/16 map_: requestId → op, 마지막 ACS 거절 사유
        self.map_busy, self.session_t = None, -1e9  # 12/21 ⑥: route_status busy, 이번 주행 시작 시각
        self.map_started, self.map_restop = False, False  # 12/21 ①: 이번 주행에서 출발 사건을 냈는지, 그 뒤 실제로 멈췄는지
        self.stopping_since, self.map_phase_prev, self.phase_since, self.phase_raw = None, None, -1e9, None  # 12/21 ②
        self.fault_t, self.fault_cause, self.drive_aborted = None, None, False  # 12/21 고장 bag: 고장 정지 시작 시각·원인, 주행 실패
        self.acs_session = None  # 12/18 E: 수락된 ACS 출발의 routeSessionId(없으면 actionId) = 한 번 주행
        self.prev_cause = None  # 12/18 A: 지난 판단의 정지 신호 종류(E↔D 바뀜 확인)
        self.sig_released = False  # 켜진 채 남은 정지 신호를 idle_release_s로 푼 상태(신호가 꺼지거나 키를 1초 넘게 눌러도 못 움직이면 다시 씀)

    # ---------- 작은 판단 ----------
    def _battery_level(self, pct):
        b = self.cfg['battery']
        raw = '정상' if pct >= b['low_pct'] else ('부족' if pct >= b['critical_pct'] else '위험')
        if self.level is None or raw == self.level:
            return raw
        order = ['위험', '부족', '정상']
        if order.index(raw) > order.index(self.level):
            edge = b['critical_pct'] if self.level == '위험' else b['low_pct']
            return raw if pct >= edge + b['hysteresis_pct'] else self.level
        return raw

    def _place(self, p):
        if not self.places or not p:
            return None
        best = min(self.places, key=lambda q: dist((q['x'], q['y']), p))
        return best['name'] if dist((best['x'], best['y']), p) <= self.cfg['places']['radius_m'] else None

    def _obstacle(self, g):
        near = self.cfg['obstacle']['near_m']
        lf, lr, lo = g('lidar_front_m'), g('lidar_rear_m'), g('lidar_obstacle')
        df, do, dv = g('depth_front_m'), g('depth_obstacle'), g('depth_valid')
        cand = []
        if lf is not None and (lf < near or (lo and (lr is None or lf <= lr))):
            cand.append(('front', lf, 'lidar'))
        elif lf is None and df is not None and dv is not False and (df < near or do):
            cand.append(('front', df, 'depth'))
        if lr is not None and (lr < near or (lo and lf is not None and lr < lf)):
            cand.append(('rear', lr, 'lidar'))
        if not cand:
            return None
        d, m, src = min(cand, key=lambda c: c[1])
        return {'dir': d, 'dist_m': round(m, 1), 'src': src, 'what': None, 'what_src': None}

    def _motion(self, g, enc, now):
        """12/16: 실제 움직임과 방향(바퀴 실제 RPM → 없으면 바퀴 명령). 움직이면 move_t·move_dir를 새로 적는다."""
        th = self.cfg['drive']['rpm_moving']

        def side(lv, rv):
            if lv is None or rv is None:
                return None
            if lv > th and rv > th:
                return 'forward'
            if lv < -th and rv < -th:
                return 'reverse'
            if (lv > th and rv < -th) or (lv < -th and rv > th):
                return 'pivot'
            if abs(lv) > th or abs(rv) > th:
                return 'forward' if lv + rv > 0 else 'reverse'
            return None
        d = side(enc[1], enc[2]) if enc is not None else None
        if d is None:
            d = side(g('wheel_cmd_left'), g('wheel_cmd_right'))
        if d is not None:
            self.move_t, self.move_dir = now, d

    def _obstacle_motion(self, g, now, released=False):
        """12/16 motion_gate: 최근 움직인 방향의 물체만(제어 정지 규칙과 같게). 안 움직였으면 None."""
        o = self.cfg['obstacle']
        p = self.prev
        keep = p is not None and p['drive'] == 'stopped' and p['reason'] in ('obstacle_front', 'obstacle_rear') and not released
        if self.move_dir is None or not (keep or now - self.move_t <= o.get('motion_recent_s', 3.0)):
            return None
        near, piv = o['near_m'], o.get('pivot_m', o['near_m'])
        lf, lr, lo = g('lidar_front_m'), g('lidar_rear_m'), g('lidar_obstacle')
        df, do, dv = g('depth_front_m'), g('depth_obstacle'), g('depth_valid')
        ok = lambda x: x is not None and math.isfinite(x)  # noqa: E731
        front, fsrc = (lf, 'lidar') if ok(lf) else (None, None)
        if o.get('depth_with_lidar') and dv is True and ok(df) and (front is None or df < front):
            front, fsrc = df, 'depth'
        rear = lr if ok(lr) else None
        md = self.move_dir
        lim = piv if md == 'pivot' else near
        cand = []
        if md in ('forward', 'pivot') and ((front is not None and front <= lim) or lo or (md == 'forward' and do)):
            if front is None or (do and not lo and front > lim):  # 카메라 막힘으로만 선 경우: 카메라 거리(없으면 기준 거리)
                cand.append(('front', df if ok(df) else lim, 'depth'))
            else:
                cand.append(('front', front, fsrc))
        if md in ('reverse', 'pivot') and rear is not None and rear <= lim:
            cand.append(('rear', rear, 'lidar'))
        if not cand:
            return None
        d, m, src = min(cand, key=lambda c: c[1])
        return {'dir': d, 'dist_m': round(m, 1), 'src': src, 'what': None, 'what_src': None}

    def _obstacle_signal(self, g, cause):
        """12/16 오후 stop_signal_first: 제어가 장애물 정지를 요청함(cause 'D' 감속 / 'E' 즉시). 방향은 움직이던 방향."""
        o = self.cfg['obstacle']
        lf, lr = g('lidar_front_m'), g('lidar_rear_m')
        df, do, dv = g('depth_front_m'), g('depth_obstacle'), g('depth_valid')
        ok = lambda x: x is not None and math.isfinite(x)  # noqa: E731
        front, fsrc = (lf, 'lidar') if ok(lf) else (None, None)
        if o.get('depth_with_lidar') and dv is True and ok(df) and (front is None or df < front):
            front, fsrc = df, 'depth'
        if front is None and do and ok(df):
            front, fsrc = df, 'depth'
        rear = lr if ok(lr) else None
        md = self.sig_dir  # 신호가 켜진 순간 방향(다시 출발할 때 신호가 꺼지기 전 한순간 방향이 바뀌어도 그대로)
        if md == 'forward' or (md != 'reverse' and (rear is None or (front is not None and front <= rear))):
            side, dist, src = 'front', front, fsrc or 'lidar'
        else:
            side, dist, src = 'rear', rear, 'lidar'
        return {'dir': side, 'dist_m': None if dist is None else round(dist, 1), 'src': src, 'what': None, 'what_src': None,
                'signal': {'D': 'deceleration stop', 'E': 'immediate stop'}[cause]}

    def _side_near(self, g, side):
        """12/28: 그쪽(앞 라이다·카메라 / 뒤 라이다) 거리가 obstacle.near_m 안인지."""
        front, _, rear = self._front_rear(g)
        d = front if side == 'front' else rear
        return d is not None and d <= self.cfg['obstacle']['near_m']

    def _front_rear(self, g):
        """앞 거리(라이다, depth_with_lidar면 유효한 카메라 중 가까운 값)·뒤 거리."""
        lf, lr = g('lidar_front_m'), g('lidar_rear_m')
        df, dv = g('depth_front_m'), g('depth_valid')
        ok = lambda x: x is not None and math.isfinite(x)  # noqa: E731
        front, fsrc = (lf, 'lidar') if ok(lf) else (None, None)
        if self.cfg['obstacle'].get('depth_with_lidar') and dv is True and ok(df) and (front is None or df < front):
            front, fsrc = df, 'depth'
        return front, fsrc, (lr if ok(lr) else None)

    def _obstacle_front_stop(self, g):
        """12/16 map_ /frontier/front_stop_active: 진행 방향(전진 앞·후진 뒤) 보호영역 침범."""
        front, fsrc, rear = self._front_rear(g)
        side = 'rear' if self.move_dir == 'reverse' else 'front'
        d, src = (front, fsrc or 'lidar') if side == 'front' else (rear, 'lidar')
        return {'dir': side, 'dist_m': None if d is None else round(d, 1), 'src': src, 'what': None, 'what_src': None,
                'signal': 'front stop zone'}

    def _lift_map(self, g):
        """12/16 map_ 리프트: moving이면 /lift/command(1 상승, 2 하강), 없으면 지금 위치로 방향. 멈춰 있으면 TOP=up, BOTTOM=down."""
        st, mv, cmd = g('lift_state_raw'), g('lift_moving'), g('lift_cmd')
        st = st.upper() if isinstance(st, str) else None
        if mv:
            return {1: 'raising', 2: 'lowering'}.get(cmd) or {'BOTTOM': 'raising', 'TOP': 'lowering'}.get(st)
        return {'TOP': 'up', 'BOTTOM': 'down'}.get(st)  # IDLE·DISCONNECTED → 모름

    def _hold_dist(self, ob):
        """12/16 dist_hold_m: 이미 서 있고 같은 방향 물체면 거리가 기준 넘게 바뀔 때만 새 값(멈추는 순간은 실제 거리)."""
        h = self.cfg['obstacle'].get('dist_hold_m')
        po = self.prev['obstacle'] if self.prev and self.prev['drive'] == 'stopped' else None
        if h and ob and po and po['dir'] == ob['dir'] and abs(ob['dist_m'] - po['dist_m']) < h:
            ob['dist_m'] = po['dist_m']

    def _identify(self, ob, dets):
        if ob is None or ob['dir'] != 'front':
            return
        if dets is None:
            ob['what_src'] = 'no AI result'
            return
        o = self.cfg['obstacle']
        hits = [d for d in dets if d['dist_m'] is not None and abs(d['dist_m'] - ob['dist_m']) <= o['ai_match_m'] and abs(d['x_m']) <= o['ai_lateral_m']]
        for test, src in ((lambda d: d['cls'] == 'person', 'YOLO'), (lambda d: d['cls'] == 'registered', 'registered object'),
                          (lambda d: d['cls'] in NAMES, 'YOLO')):
            m = [d for d in hits if test(d)]
            if m:
                d = min(m, key=lambda d: d['dist_m'])
                ob['what'] = NAMES.get(d['name'] or d['cls'], d['name'] or d['cls'])
                ob['what_src'] = src
                ob['what_id'] = d.get('id')  # 12/22: 정지 원인 물체 추적 번호(없으면 None) — 같은 원인이 아직 앞에 있는지 볼 때
                return

    def _route(self, g, pose):
        mk = g('markers')
        if not mk:
            return None
        mk = sorted(mk, key=lambda m: m['id'])
        wps = [m for m in mk if m['type'] == 2]
        fin = [m for m in mk if m['type'] == 0]
        final = (fin[-1]['x'], fin[-1]['y']) if fin else (wps[-1]['x'], wps[-1]['y'])
        sig = (round(final[0], 2), round(final[1], 2))
        if sig != self.route_sig:
            self.passed = set()
        r = self.cfg['route']['waypoint_radius_m']
        newly = []
        if pose:
            for k, w in enumerate(wps):
                if w['id'] not in self.passed and dist((w['x'], w['y']), (pose['x'], pose['y'])) <= r:
                    # 앞 경유지도 지나간 것으로 본다
                    for w2 in wps[:k + 1]:
                        if w2['id'] not in self.passed:
                            self.passed.add(w2['id'])
                            newly.append(wps.index(w2) + 1)
        left = [w for w in wps if w['id'] not in self.passed]
        targets = [(w['x'], w['y']) for w in left] + [final]
        rem, src = None, None
        tail = sum(dist(targets[k], targets[k + 1]) for k in range(len(targets) - 1))
        ff, nf, plan = g('follow_fb'), g('nav_fb'), g('plan')
        # 지금 구간(/plan) 끝이 다음 목표점과 다르면(재계획한 우회 길) 그 사이를 직선으로 더한다
        link = dist(plan[-1], targets[0]) if plan else 0.0
        if ff and ff.get('distance_to_goal') is not None:
            rem, src = ff['distance_to_goal'] + link + tail, 'follow_path feedback'
        elif nf and nf.get('distance_remaining') is not None:
            rem, src = nf['distance_remaining'], 'navigate feedback'
        elif plan and pose:
            rem, src = path_len_from(plan, (pose['x'], pose['y'])) + link + tail, 'path'
        elif pose:
            rem, src = dist((pose['x'], pose['y']), targets[0]) + tail, 'straight line'
        near_final = pose is not None and dist(final, (pose['x'], pose['y'])) <= self.cfg['route']['arrive_radius_m']
        return {'final': final, 'sig': sig, 'n_wp': len(wps), 'wp_left': len(left), 'passed_now': newly,
                'remaining_m': round_m(rem), 'remaining_src': src, 'near_final': near_final,
                'final_name': self._place(final), 'changed': self.route_sig is not None and sig != self.route_sig}

    # ---------- 한 번 계산 ----------
    def build(self, inp, now):
        c = self.cfg
        g = lambda k: inp.get(k, now)
        rs = g('route_status') or None
        phase = rs.get('phase') if rs else None
        enc = g('encoder')
        rpm = None if enc is None else max(abs(enc[1]), abs(enc[2]))
        bat = g('battery')
        lift = g('lift') if self.lift_present else None
        mp = bool(c.get('map_profile'))  # 12/16 map_ 프로필
        brake = False
        if mp:
            raw = phase.upper() if isinstance(phase, str) else None
            if rs and raw != self.phase_raw:  # route_status가 끊기면 마지막 단계 유지
                self.phase_raw, self.phase_since = raw, now
            msg = str(rs.get('message') or '') if rs else ''
            if rs:
                self.drive_aborted = 'Nav2 drive 종료' in msg or '주행 프로그램을 다시 실행하세요' in msg
            if isinstance(phase, str):
                low = phase.lower()
                phase = MAP_PHASE.get(low, low)
                if phase not in PHASE:  # ① 표에 없는 새 단계
                    phase = 'planning' if rs.get('busy') else 'idle'
            if raw == 'STOPPING':  # ② 구간 전환 정지 확인은 최대 1초 앞 단계로
                brake = '안전 제동' in str(rs.get('message') or '')
                self.stopping_since = now if self.stopping_since is None else self.stopping_since
                if not brake and now - self.stopping_since < 1.0 and self.map_phase_prev is not None:
                    phase = self.map_phase_prev
            else:
                self.stopping_since = None
                if isinstance(phase, str):
                    self.map_phase_prev = phase
            if rs:  # route_status가 끊기면 마지막 값 유지(③ 주행 끝난 뒤 판단)
                busy = bool(rs.get('busy'))
                if busy and not self.map_busy:  # ⑥ 새 주행 시작
                    self.session_t, self.map_started, self.map_restop = now, False, False
                    self.fault_t, self.fault_cause = None, None
                self.map_busy = busy
            # 12/21 고장 bag: 주행 중 고장 정지
            fl, at = inp.flags, inp.at
            seen = lambda k, since: k in fl and fl[k] >= since  # noqa: E731
            dead = ('route_status' in at and 'velocity_status' in at and now - at['route_status'] > 0.5 and now - at['velocity_status'] > 0.5
                    and abs(at['route_status'] - at['velocity_status']) <= 0.5)
            if self.fault_t is None and self.map_busy and (seen('rpm_loss', now - 1.0) or seen('stale_zero', now - 1.0) or dead):
                self.fault_t = now
            if self.fault_t is not None and self.fault_cause is None and now - self.fault_t >= 0.5:
                self.fault_cause = 'exit' if dead else 'velocity' if seen('stale_zero', self.fault_t - 1.0) else 'rpm'
            if self.drive_aborted and self.fault_t is None and isinstance(phase, str):
                phase = 'failed'  # 재계획이 아니라 주행 실패
            if self.lift_present:
                lift = self._lift_map(g)
        motor = g('motor')
        pose = g('pose')
        estop, decel = g('estop_stopped'), g('decel_stopped')
        coll, router = g('collision'), g('safety_router')
        sf = c.get('safety', {})
        cause = None  # 12/16 오후: 제어 정지 신호 'D' | 'E' | False(정지 요청 없음) | None(신호 없음·끊김)
        if sf.get('emergency_is_obstacle') or sf.get('stop_signal_first'):
            if estop is not None or decel is not None:
                cause = 'E' if estop else 'D' if decel else False
            if sf.get('emergency_is_obstacle'):
                decel, estop = bool(estop) or bool(decel), False  # 즉시 정지도 장애물 정지(비상정지 버튼 아님)
        if c['obstacle'].get('motion_gate'):  # 12/16
            self._motion(g, enc, now)
            dc = g('drive_cmd')
            if dc is None or dc == 'idle':
                self.cmd_idle_since = now if self.cmd_idle_since is None else self.cmd_idle_since
                self.cmd_on_since = None
            else:
                self.cmd_idle_since = None
                self.cmd_on_since = now if self.cmd_on_since is None else self.cmd_on_since
            rel_s = sf.get('idle_release_s')
            released = (rel_s is not None and 'drive_cmd' in inp.at and self.cmd_idle_since is not None
                        and now - self.cmd_idle_since >= rel_s)
            if cause and self.prev_cause and cause != self.prev_cause:
                self.sig_released, self.sig_dir = False, None  # 12/18 A: E↔D 바뀜 = 새 정지 요청(방향은 지금 키)
            if not cause:
                self.sig_released = False
            elif released:
                self.sig_released, self.sig_dir = True, None
            elif self.sig_released and self.cmd_on_since is not None and now - self.cmd_on_since >= 0.5 and (rpm or 0) <= c['drive']['rpm_moving']:
                self.sig_released = False  # 12/18 A: 풀린 뒤 새로 누른 키로 0.5초 안에 못 움직임 = 다시 막힘(방향은 이번 키)
            self.prev_cause = cause
            kd = CMD_DIR.get(dc)
            if not cause or self.sig_released:
                self.sig_dir = None
            elif kd in ('forward', 'reverse') and kd != self.sig_dir and self._side_near(g, 'front' if kd == 'forward' else 'rear'):
                self.sig_dir = kd  # 12/28: 신호가 켜진 채 누른 키 쪽이 가까우면 그 방향(12/24 후진 키인데 앞 장애물로 나오던 것). 키 쪽이 멀면(물러나기) 그대로
            else:
                self.sig_dir = self.sig_dir or kd or self.move_dir
            if sf.get('stop_signal_first') and cause is not None:
                ob = self._obstacle_signal(g, cause) if cause and not self.sig_released else None
            else:
                ob = self._obstacle_motion(g, now, released)
        else:
            ob = self._obstacle(g)
        self._hold_dist(ob)
        if mp and not c['obstacle'].get('motion_gate'):
            self._motion(g, enc, now)  # 진행 방향(front_stop 방향용)
        fs = mp and bool(g('front_stop'))
        if fs:
            ob = self._obstacle_front_stop(g)  # 거리 추정보다 먼저
        dets = g('detections')
        self._identify(ob, dets)
        # 복구
        rec = None
        for name, st, fb in (('backup', 'backup_status', 'backup_fb'), ('spin', 'spin_status', 'spin_fb'), ('wait', 'wait_status', 'wait_fb')):
            if g(st) == GOAL_EXEC:
                f = g(fb) or {}
                if name == 'backup':
                    rec = {'kind': 'backup', 'dist_m': round(abs(f.get('distance_traveled', 0)), 1)}
                elif name == 'spin':
                    rec = {'kind': 'spin', 'deg': int(round(math.degrees(abs(f.get('angular_distance_traveled', 0)))))}
                else:
                    rec = {'kind': 'wait', 'left_s': int(round(f.get('time_left', 0)))}
        if rec is None and g('reverse_active'):
            rec = {'kind': 'backup', 'dist_m': None}
        # 모터
        m_fault = None
        m_warn = 0
        if motor:
            if motor.get('fault') or motor.get('status') == 'fault':
                fv = motor.get('fault')  # 12/22: 바퀴 프로그램 fault는 참/거짓 → 고장 글(fault_reason·first_error·last_error), 없으면 'fault'("True"가 글에 안 나오게)
                m_fault = fv if isinstance(fv, str) else next((motor[k].strip() for k in ('fault_reason', 'first_error', 'last_error')
                                                                if isinstance(motor.get(k), str) and motor[k].strip()), 'fault')
            elif motor.get('timeout_latched'):
                m_fault = 'communication timeout'
                idle = self.phase_raw in ('ARRIVED', 'EDITING', 'CANCELING', 'CANCELED', 'IDLE')  # 12/21: 주행이 끝난 단계에서만
                if mp and (idle or self.fault_t is not None):  # 고장 정지 중이면 정지 이유(fault_*)로 말함(모터 오류로 두 번 말하지 않음)
                    m_fault = None  # ③ 주행이 끝난 뒤 명령이 없어 생긴 구동기 감시 시간 초과(고장 아님, RPM 시간 초과로만 남음)
            m_warn = int(motor.get('ack_warning_count', 0)) + int(motor.get('encoder_warning_count', 0))
        # 위치
        loc = g('loc_status')
        loc_lost = loc is not None and loc != 'TRACKING'
        # 주행 상태
        rpm_moving = c['drive']['rpm_moving']
        if mp and rs is None and 'motor_actual' in inp.real_encoder_seen and 'encoder' not in inp.real_encoder_seen:
            rpm_moving = max(rpm_moving, 10.0)  # 12/21: 모터 actual은 정지 뒤 약 5rpm이 남음(route_status 단계가 없을 때만, 있으면 단계가 정함)
        if rpm is not None and rpm > rpm_moving:
            self.zero_since = None
        elif rpm is not None:
            self.zero_since = now if self.zero_since is None else self.zero_since
        wheels_zero = rpm is not None and self.zero_since is not None and now - self.zero_since >= c['drive']['rpm_zero_hold_s']
        route = self._route(g, pose)  # v6: 주행 상태 판단에 쓰려고 앞으로 옮김
        flag = bool(estop) or bool(decel)
        drive_src = 'phase' if phase in PHASE else 'rpm' if rpm is not None else None
        if bat and bat.get('charging'):
            drive = 'charging'
        elif lift in ('raising', 'lowering'):
            drive = 'lift'
        elif rec:
            drive = 'recovering'
        elif phase in PHASE:
            drive = PHASE[phase]
            if drive in ('moving', 'rotating') and wheels_zero and not (mp and now - self.phase_since < c['drive']['rpm_zero_hold_s']):
                drive = 'stopped'
        elif rpm is None:
            # v6: 바퀴·주행 단계가 둘 다 없으면 정지 신호로만 판단
            if flag:
                drive, self.flag_stop, self.flag_false_since = 'stopped', True, None
            elif self.flag_stop:
                self.flag_false_since = now if self.flag_false_since is None else self.flag_false_since
                if now - self.flag_false_since >= 1.0:
                    drive, self.flag_stop, self.flag_clear_t = 'moving', False, now
                else:
                    drive = 'stopped'
            elif self.flag_clear_t is not None and now - self.flag_clear_t <= c.get('resume_window_s', 30):
                drive = 'moving'
            else:
                drive = 'unknown'
            if drive != 'unknown':
                drive_src = 'stop_signal'
        elif not wheels_zero and (rpm > rpm_moving or self.drive == 'moving'):
            drive = 'moving'
        else:
            route_active = bool(g('markers')) and self.arrived_sig is None
            if route is not None and route['sig'] != self.moved_sig:
                route_active = False  # v6: 새 경로를 받고 아직 출발 전(경로 계산 중)은 정지가 아니라 대기
            at_goal = route is not None and (route['near_final'] or self.arrived_sig == route['sig'])
            if at_goal and not (estop or decel or ob):
                drive = 'idle'  # v6: 목적지 근처에서 멈춤 = 대기(주행 단계가 없을 때 도착을 원인 모를 정지로 세던 것)
            else:
                drive = 'stopped' if (route_active or estop or ob) else 'idle'
        if mp and self.map_busy is not None and rs is None and drive == 'moving' and self.drive not in ('moving', 'rotating'):
            drive = 'idle'  # 12/21: route_status가 끊긴 뒤 바퀴만으로 새 주행을 만들지 않음
        if mp and self.fault_t is not None:
            drive = 'stopped'  # 12/21 고장 정지(그 주행이 끝날 때까지)
        if drive in ('moving', 'rotating') and route is not None:
            self.moved_sig = route['sig']
        reason = None
        if drive == 'stopped':
            if mp and self.fault_t is not None:
                reason = 'fault_' + (self.fault_cause or 'pending')
            elif estop:
                reason = 'estop'
            elif m_fault:
                reason = 'motor_fault'
            elif loc_lost:
                reason = 'loc_lost'
            elif fs:
                reason = 'obstacle_' + ob['dir']
            elif brake:
                reason = 'path_brake'  # ② "SLAM 경로 안전 제동"
            elif mp and coll and coll.get('action_type') == 1:
                reason = 'cmd_invalid'  # map_: 명령 유효성·신선도 감시 STOP(장애물 아님)
            elif not mp and ((coll and coll.get('action_type') == 1) or (router and router.get('monitor_stopped'))):
                reason = 'safety_stop'
            elif g('path_stop'):
                reason = 'path_brake'
            elif ob or decel:
                reason = ('obstacle_' + ob['dir']) if ob else 'obstacle_front'
            elif g('geometry_hold'):
                reason = 'hold'
            elif router and router.get('mode') == 'stale_zero':
                reason = 'stale_cmd'
            else:
                reason = 'unknown'
            if drive_src == 'stop_signal' and not flag and self.prev and self.prev['drive'] == 'stopped':
                reason = self.prev['reason']  # v6: 신호가 꺼지고 1초 기다리는 동안은 앞 이유·물체 유지
                ob = ob or self.prev['obstacle']  # (라이다가 먼저 비면 '다른 물체로 정지'로 보여 정지 안내가 다시 나가고 출발 안내가 밀림)
        self.stop_since = (now if self.drive != 'stopped' or self.stop_since is None else self.stop_since) if drive == 'stopped' else None
        # 경로(위에서 계산)
        p = None
        if dets is not None:
            ps = [d for d in dets if d['cls'] == 'person']
            ds = [d['dist_m'] for d in ps if d['dist_m'] is not None]
            p = {'count': len(ps), 'nearest_m': round(min(ds), 1) if ds else None}
        battery = None
        if bat and bat.get('percent') is not None:
            self.level = self._battery_level(bat['percent'])
            battery = {'pct': int(math.floor(bat['percent'])), 'level': self.level, 'charging': bool(bat.get('charging'))}
        # 이상
        an = []
        for k in inp.missing(now):
            an.append({'kind': 'sensor_lost', 'what': k})
        if g('rpm_timeout'):
            an.append({'kind': 'rpm_timeout', 'what': 'RPM topic timeout'})
        if g('depth_valid') is False and c.get('anomaly', {}).get('depth_invalid', True):
            an.append({'kind': 'depth_invalid', 'what': 'depth invalid'})
        if not c.get('anomaly', {}).get('depth_invalid', True) and 'depth_valid' in inp.at and g('depth_valid') is None:
            an.append({'kind': 'sensor_lost', 'what': 'depth_valid'})  # 12/16: 카메라 토픽이 받다가 끊김
        if m_fault:
            an.append({'kind': 'motor_fault', 'what': f'motor {m_fault}'})
        if m_warn >= c['motor_warn_count']:
            an.append({'kind': 'motor_warn', 'what': f'{m_warn} motor warnings'})
        if loc_lost:
            an.append({'kind': 'loc_lost', 'what': f'localization {loc}'})
        for d in g('diagnostics') or []:
            if d.get('level', 0) >= 1:
                an.append({'kind': 'diag', 'what': f"{d['name']} {'error' if d['level'] >= 2 else 'warning'}: {d.get('message', '')}", 'src': d})
        rpy = g('imu_rpy')
        if rpy is not None and max(abs(rpy[0]), abs(rpy[1])) >= c['tilt_deg']:
            an.append({'kind': 'tilt', 'what': f'tilt {round(max(abs(rpy[0]), abs(rpy[1])), 1)}°'})
        for tr_t, tr in inp.since('transition', now, 1e9):
            if tr['goal_state'] in NODE_DOWN:
                self.down_nodes.add(tr['node'])
            elif tr['goal_state'] == 'active':
                self.down_nodes.discard(tr['node'])
        for n in sorted(self.down_nodes):
            an.append({'kind': 'node_down', 'what': f'{n} node down'})
        if self.warn_map:
            an = self.warn_map(an)
        an = self._warn_hold(an, now)
        st = g('stations') or {}
        diag = g('path_diag')
        f = {
            't': now, 'clock': clock(now), 'phase': phase, 'drive': drive, 'reason': reason, 'recovery': rec,
            'stopped_s': None if self.stop_since is None else int(now - self.stop_since),
            'safety_zone': (coll or {}).get('polygon_name') if reason == 'safety_stop' else None,
            'obstacle': ob, 'people': p, 'battery': battery, 'route': route, 'pose': pose,
            'location': self._place((pose['x'], pose['y'])) if pose else None,
            'lift': lift, 'lift_present': self.lift_present, 'anomalies': an,
            'motor_fault': m_fault, 'motor_warn': m_warn, 'loc': loc, 'loc_lost': loc_lost,
            'asleep': g('perception_awake') is False, 'retry_count': (rs or {}).get('retry_count'),
            'route_message': (rs or {}).get('message'), 'path_fail': None,
            'request_ok': st.get('can_drive', True) and (st.get('result') or {}).get('success', True),
            'request_message': self.acs_err if mp else (st.get('message') or None), 'stations_rev': st.get('revision'),
            'vlm_text': g('vlm_text'), 'hold': bool(g('geometry_hold')),
            'drive_src': drive_src, 'drive_cmd': g('drive_cmd'), 'move_dir': self.move_dir, 'stop_cause': cause,
            'sig_dir': self.sig_dir,  # 12/18 3): 정지 신호가 켜진 방향(조작 키/움직임, 풀렸으면 None)
            'goal_status': g('follow_status') if g('follow_status') is not None else g('nav_status'),
            'map_profile': mp, 'front_stop': fs, 'route_nodes': None, 'stop_target_m': None, 'rot_guard': False,
            'lift_ready': g('lift_ready') if mp and self.lift_present else None, 'acs_session': self.acs_session,
        }
        if mp:
            sr = g('selected_route')
            if isinstance(sr, dict) and sr.get('nodes'):
                f['route_nodes'] = {'n': len(sr['nodes']), 'passed': int(sr.get('passed') or 0)}
            tg = g('stop_target')
            if g('path_stop') and tg and pose:
                f['stop_target_m'] = round(dist((tg['x'], tg['y']), (pose['x'], pose['y'])), 1)
            rg = g('rot_guard')
            f['rot_guard'] = isinstance(rg, dict) and bool(rg.get('rotating'))
            f['map_session'] = self.session_t if self.map_busy is not None else None
            f['fault'] = {'t': self.fault_t, 'cause': self.fault_cause} if self.fault_t is not None else None
            f['drive_aborted'] = self.drive_aborted and self.fault_t is None  # route_status를 받을 때만(조그 AMR-02는 없음)
            if rs and rs.get('busy'):  # 경로 사실(⑤): 경유지 수·다음 정지 지점까지 거리(1m 단위)
                m = re.search(r'다음 정지 지점까지 ([0-9.]+) ?m', str(rs.get('message') or ''))
                f['map_route'] = {'waypoints': rs.get('waypoints'), 'next_stop_m': int(round(float(m.group(1)))) if m else None}
        if drive == 'failed' or (diag and diag.get('failed')):
            f['path_fail'] = 'drive aborted, restart needed' if f.get('drive_aborted') else \
                ((diag or {}).get('reason') or f['route_message'] or 'path failed')
        self._events(f, inp, now)
        f['events'] = [e for e in self.events if now - e['t'] <= c['events']['window_s'] and (not mp or e['t'] >= self.session_t)]  # ⑥
        f['replans_10min'] = sum(1 for e in f['events'] if e['kind'] == 'replan')
        f['stop_repeat'] = self._repeat(f)
        f['recent'] = [e for e in f['events'] if now - e['t'] <= c['events']['recent_s'] and e['kind'] in NOTICE_KINDS]
        self.drive = drive
        self.prev = f
        self.last_t = now
        return f

    # ---------- 사건 ----------
    def _add(self, f, kind, detail):
        self.events.append({'t': f['t'], 'clock': f['clock'], 'kind': kind, 'detail': detail, 'pose': f['pose'], 'place': f['location']})

    def _events(self, f, inp, now):
        p = self.prev
        t0 = self.last_t
        for _ in inp.new('replan_req', t0, now):
            if not (self.events and self.events[-1]['kind'] == 'replan' and now - self.events[-1]['t'] < 2):
                self._add(f, 'replan', 'replan requested')
        for _, e in inp.new('rosout', t0, now):
            self._add(f, 'error', f"{e['name']}: {e['msg']}")
        if f.get('map_profile'):  # 12/16 map_: ACS 목적지 요청 op를 requestId로 이어 결과를 사건으로
            for _, q in inp.new('acs_req', t0, now):
                if isinstance(q, dict) and q.get('requestId'):
                    self.acs_ops[q['requestId']] = q.get('op')
            for _, r in inp.new('acs_res', t0, now):
                if not isinstance(r, dict) or 'accepted' not in r:
                    continue
                op = self.acs_ops.get(r.get('requestId'))
                name = ACS_OP_EN.get(op, 'ACS request')
                if r['accepted']:
                    f['request_ok'] = True
                    self._add(f, 'acs_ok', f'{name} accepted')
                    if op == 'start_driving':  # 12/18 F: 수락은 관제에만(acs_ok 사건), 출발 안내는 바퀴가 돌 때
                        self.acs_session = f['acs_session'] = r.get('routeSessionId') or r.get('actionId') or r.get('requestId')
                else:
                    self.acs_err = r.get('errorType') or 'no reason given'
                    f['request_ok'], f['request_message'] = False, self.acs_err
                    self._add(f, 'request_rejected', f'{name} rejected: {self.acs_err}')
        for _, tr in inp.new('transition', t0, now):
            if tr['goal_state'] in NODE_DOWN:
                self._add(f, 'node_down', f"{tr['node']} node went {tr['goal_state']}")
            elif tr['goal_state'] == 'active':
                self._add(f, 'node_up', f"{tr['node']} node active again")
        if p is None:
            if f['route']:
                self.route_sig = f['route']['sig']
                if f['drive'] == 'arrived' or f['route']['near_final']:
                    self.arrived_sig = f['route']['sig']  # 도착한 채로 시작하면 도착 사건을 만들지 않음
            return
        d, pd = f['drive'], p['drive']
        if d == 'replanning' and pd != 'replanning' and not (self.events and self.events[-1]['kind'] == 'replan' and now - self.events[-1]['t'] < 2):
            self._add(f, 'replan', 'replanning')
        if d == 'stopped' and pd != 'stopped':
            what = f['obstacle']['what'] if f['obstacle'] and f['obstacle']['what'] else None
            self._add(f, 'stop', REASON_EN[f['reason']] + (f' ({what})' if what else ''))
        elif d == 'stopped' and pd == 'stopped' and f['reason'] != p['reason'] and self.events and self.events[-1]['kind'] == 'stop':
            self.events[-1]['detail'] = REASON_EN[f['reason']]
        mp = f.get('map_profile') and self.map_busy is not None  # route_status를 받는 자율주행만(조그 AMR-02는 예전 규칙)
        if d == 'moving' and pd in START_FROM and (not mp or not self.map_started or self.map_restop):
            self._add(f, 'start', 'started moving')  # 12/21 ①: map_은 한 주행에 처음, 또는 실제로 멈춘 뒤 다시 움직일 때만
            self.map_started, self.map_restop = True, False
        if mp and ((d == 'stopped' and pd != 'stopped') or (d == 'replanning' and pd != 'replanning')):
            self.map_restop = True
        if f['recovery'] and not p['recovery']:
            r = f['recovery']['kind']
            self._add(f, 'recovery_start', {'backup': 'backing up', 'spin': 'rotating in place', 'wait': 'waiting'}[r] + ' to recover')
        if p['recovery'] and not f['recovery']:
            self._add(f, 'recovery_end', 'recovery finished')
        if f['path_fail'] and not p['path_fail']:
            self._add(f, 'path_fail', f"path failed: {f['path_fail']}")
        if f['loc_lost'] and not p['loc_lost']:
            self._add(f, 'loc_lost', f"localization lost ({f['loc']})")
        if p['loc_lost'] and not f['loc_lost'] and f['loc'] == 'TRACKING':
            self._add(f, 'loc_regained', 'localization regained')
        if f['asleep'] and not p['asleep']:
            self._add(f, 'sleep', 'sensors asleep after arrival')
        if p['asleep'] and not f['asleep']:
            self._add(f, 'wake', 'sensors awake')
        if f['stations_rev'] != p['stations_rev'] and f['stations_rev'] is not None:
            if not f['request_ok']:
                self._add(f, 'request_rejected', f"drive request rejected: {f['request_message'] or 'no reason given'}")
            else:
                self._add(f, 'request_ok', 'drive request accepted')
        if d == 'canceled' and pd != 'canceled':
            self._add(f, 'canceled', 'drive canceled')
        r, pr = f['route'], p['route']
        if r is None:
            # v6: 경로가 없을 때 도착 = 주행 단계 arrived 또는 액션 SUCCEEDED(4)로 바뀜
            succeeded = f['goal_status'] == GOAL_OK and p.get('goal_status') != GOAL_OK
            if (d == 'arrived' and pd != 'arrived') or succeeded:
                if not self.arrived_noroute:
                    self.arrived_noroute = True
                    self._add(f, 'arrive', 'arrived (route status or action succeeded)')
            if d == 'moving':
                self.arrived_noroute = False
        if r and r['changed']:
            self._add(f, 'goal_changed', 'final goal changed')
        if r:
            for k in r['passed_now']:
                self._add(f, 'waypoint', f"passed waypoint {k} of {r['n_wp']}")
            if (r['near_final'] and f['drive'] not in ('moving', 'rotating') and self.zero_since is not None) or d == 'arrived':
                if self.arrived_sig != r['sig']:
                    self.arrived_sig = r['sig']
                    self._add(f, 'arrive', 'arrived at final goal')
            if r['sig'] != self.route_sig:
                if self.route_sig is not None:
                    self.arrived_sig = None
                self.route_sig = r['sig']
        if f['motor_warn'] > p['motor_warn']:
            self._add(f, 'motor_warning', f"motor warnings {f['motor_warn']}")
        if f['motor_fault'] and not p['motor_fault']:
            self._add(f, 'error', f"motor {f['motor_fault']}")
        if f['reason'] == 'estop' and p['reason'] != 'estop':
            self._add(f, 'error', 'emergency stop')
        if f['battery'] and p['battery'] and f['battery']['level'] != p['battery']['level']:
            self._add(f, 'battery', f"battery {LEVEL_EN[f['battery']['level']]} {f['battery']['pct']}%")
        if f['lift_present'] and f['lift'] != p['lift'] and f['lift'] in ('raising', 'lowering', 'error'):
            self._add(f, 'lift', 'lift ' + f['lift'])
        old = {(a['kind'], a['what']) for a in p['anomalies']}
        for a in f['anomalies']:
            if (a['kind'], a['what']) not in old and a['kind'] in ('diag', 'tilt', 'rpm_timeout', 'sensor_lost', 'depth_invalid'):
                self._add(f, 'error', a['what'])

    WARN_HOLD_KINDS = ('diag', 'sensor_lost', 'depth_invalid', 'rpm_timeout', 'motor_warn', 'tilt', 'node_down', 'warn')

    def _warn_hold(self, an, now):
        """12/23 경고류(진단 경고·신호 끊김 등)가 1초마다 켜졌다 꺼지면 관제 상태가 계속 바뀌어 LLM 요청이 다 취소됨(IPC 12/22 뒤 라이다 창 오염 경고).
        켜짐: 같은 경고가 anomaly.warn_off_s보다 짧은 틈으로 이어지는 동안을 한 번으로 보고, 그 시작부터 anomaly.warn_on_s 넘으면 '있음'.
        꺼짐: anomaly.warn_off_s 넘게 안 보여야 '없음'(깜빡이는 동안은 있음으로 남음). 모터 고장·위치 잃음과 정지 이유·주변 안내는 거르지 않음.
        둘 다 0이면 예전처럼 바로. 12/24 표 항목(kind warn)은 항목의 켜짐 초(a['on_s'], 오류 1초)를 씀."""
        a_cfg = self.cfg.get('anomaly', {})
        on_s, off_s = float(a_cfg.get('warn_on_s', 3.0)), float(a_cfg.get('warn_off_s', 5.0))
        if on_s <= 0 and off_s <= 0:
            return an
        out, seen = [], self.warn_seen
        now_keys = set()
        for a in an:
            if a['kind'] not in self.WARN_HOLD_KINDS:
                out.append(a)
                continue
            k = (a['kind'], a['what'])
            now_keys.add(k)
            s = seen.get(k)
            if s is None or now - s[1] >= off_s:
                seen[k] = [now, now, a]
            else:
                s[1], s[2] = now, a
        for k, s in list(seen.items()):
            if k not in now_keys and now - s[1] >= off_s:
                del seen[k]  # 끄기 시간 넘게 안 보임 → 없음
            elif s[1] - s[0] >= s[2].get('on_s', on_s):
                out.append(s[2])  # 처음 본 때부터 마지막 본 때까지 켜짐 시간 넘게 이어짐(깜빡임 포함) → 있음
        return out

    def _repeat(self, f):
        if f['drive'] != 'stopped':
            return None
        stops = [e for e in f['events'] if e['kind'] == 'stop']
        if not stops or not stops[-1]['pose']:
            return None
        cur = stops[-1]
        same = [e for e in stops if e['pose'] and dist((e['pose']['x'], e['pose']['y']), (cur['pose']['x'], cur['pose']['y'])) <= self.cfg['events']['same_place_m']]
        return {'count': len(same), 'clocks': [e['clock'][:5] for e in same]}


MAP_PHASE = {'running': 'driving', 'stopping': 'stopped', 'validating': 'planning', 'waking': 'planning', 'editing': 'idle',
             'canceling': 'canceled'}  # 12/16 map_ route_status phase(대문자) → 엔진 단계
ACS_OP_EN = {'stage_destination': 'destination request', 'start_driving': 'drive start request', 'cancel_driving': 'drive cancel request'}
CMD_DIR = {'forward': 'forward', 'forward_left': 'forward', 'forward_right': 'forward', 'reverse': 'reverse',
           'reverse_left': 'reverse', 'reverse_right': 'reverse', 'left': 'pivot', 'right': 'pivot'}  # 12/16 조작 키 → 방향
REASON_EN = {'fault_rpm': 'wheel speed commands lost (RPM input timeout)', 'fault_velocity': 'velocity commands lost (stale command)',
             'fault_exit': 'drive program shut down', 'fault_pending': 'a drive problem', 
             'estop': 'emergency stop', 'motor_fault': 'motor fault', 'loc_lost': 'localization lost', 'safety_stop': 'safety zone stop',
             'path_brake': 'path brake', 'obstacle_front': 'obstacle ahead', 'obstacle_rear': 'obstacle behind', 'hold': 'drive on hold',
             'stale_cmd': 'stale velocity command', 'cmd_invalid': 'invalid drive command', 'unknown': 'cause unknown'}
START_FROM = {'stopped', 'idle', 'arrived', 'charging', 'lift', 'recovering', 'canceled', 'failed', 'planning', 'replanning'}
LEVEL_EN = {'정상': 'normal', '부족': 'low', '위험': 'critical'}
NOTICE_KINDS = {'path_fail', 'loc_lost', 'loc_regained', 'sleep', 'wake', 'node_down', 'node_up', 'request_rejected', 'goal_changed',
                'canceled', 'waypoint', 'recovery_end'}
