"""12/16 map_ 프로필 시험(제어팀 표 acs_map_slam_interfaces.xlsx 12/16 코드 기준 예시 값, ROS 필요 없음).
설정 map_profile=true일 때만 바뀌고, 없으면 예전과 같다(앞 시험들이 그대로 통과).
"""
import json

from amr_status_voice import core

MAP = ['map_profile=true']
RS = '/real_amr/saved_map/route_status'
ENC = '/sensor_calibration/encoder_wheel_delta'
POSE = '/real_amr/localization/pose'


def run(steps, dur, ov=MAP, lift=False, watch=None):
    cfg = core.load_config(None, {k: json.loads(v) for k, v in (x.split('=', 1) for x in ov)})
    e = core.LiveEngine(cfg, None, lift_present=lift, sync_llm=True, log=lambda *a: None, people_debounce=True, min_interval_s=5.0,
                        ai_rosout_separate=True, restart_after_stop=True, stop_signal_immediate=True)
    for i in range(int(dur * 10)):
        t = i / 10
        for tp, v in steps(t).items():
            e.feed(tp, v, t)
        e.tick(t)
        if watch:
            watch(t, e.f)
    return e


def driving(t, l=954.0, r=956.0, phase='RUNNING'):
    """표 예시: route_status {"busy":true,"phase":"RUNNING",...} 250ms, encoder [시각, 왼, 오] 50ms, pose 100ms."""
    return {RS: {'busy': True, 'phase': phase, 'retry_pending': False, 'retry_count': 0, 'geometry_ready': True,
                 'free_space_fallback': False, 'power_state': 'awake'},
            ENC: [1797390000.0 + t, l, r], POSE: {'x': 1.2 + (t * 0.1 if l else 0), 'y': -0.4, 'yaw': 0.1}}


def kinds(e):
    return [v['kind'] for v in e.voice_log]


def ko_status(e):
    return [s['tmpl_ko'] for s in e.status_log]


def test_phase_running_is_driving():
    e = run(lambda t: driving(t), 3)
    assert e.f['drive'] == 'moving' and e.f['drive_src'] == 'phase'


def test_cmd_invalid_not_obstacle():
    """collision_monitor_state {"action_type":1,"polygon_name":"invalid command"} → 명령 이상 정지, 장애물 안내 없음."""
    def s(t, phase='RUNNING'):
        d = driving(t, *(954.0, 956.0) if t < 3 else (0.0, 0.0), phase=phase)
        if t >= 3:
            d['/mapex/collision_monitor_state'] = {'action_type': 1, 'polygon_name': 'invalid command'}
        return d
    e = run(s, 7)
    assert e.f['reason'] == 'cmd_invalid' and 'obstacle_stop' not in kinds(e)
    assert any('주행 명령 이상' in x for x in ko_status(e))
    old = run(lambda t: s(t, 'driving'), 7, ov=[])  # 설정 없음(예전 소문자 단계): 예전처럼 안전 구역 정지 + 장애물 정지 안내
    assert old.f['reason'] == 'safety_stop' and 'obstacle_stop' in kinds(old)


def test_router_monitor_stopped_ignored_stale_zero_kept():
    def s(t):
        d = driving(t, *(954.0, 956.0) if t < 2 else (0.0, 0.0))
        d['/mapex/safety_router/status'] = {'mode': 'stale_zero', 'monitor_stopped': True}
        return d
    e = run(s, 5)
    assert e.f['reason'] == 'fault_velocity'  # 12/21 고장 bag: 주행 중(busy) stale_zero = 속도 입력 끊김 고장 정지(예전 stale_cmd)
    old = run(s, 5, ov=['map_profile=true'])
    assert old.f['reason'] == 'fault_velocity'


def test_localization_status_latched():
    """localization/status는 바뀔 때만 → 30초 안 와도 '위치 상태 신호 끊김'이 아님."""
    def s(t):
        d = driving(t, 0.0, 0.0, 'IDLE')
        if t == 0:
            d['/real_amr/localization/status'] = 'TRACKING'
        return d
    e = run(s, 30)
    assert e.f['loc'] == 'TRACKING' and not e.f['loc_lost']
    assert 'loc_status' not in [a['what'] for a in e.f['anomalies'] if a['kind'] == 'sensor_lost']
    old = run(s, 30, ov=[])
    assert 'loc_status' in [a['what'] for a in old.f['anomalies'] if a['kind'] == 'sensor_lost']


def test_front_stop_active_front_and_rear():
    for sign, side, word in ((1, 'front', '앞에'), (-1, 'rear', '뒤에')):
        def s(t, sign=sign):
            d = driving(t, *((954.0 * sign, 956.0 * sign) if t < 3 else (0.0, 0.0)))
            d['/frontier/front_stop_active'] = t >= 2.5
            d['/frontier/path_stop_active'] = t >= 2.5  # 경로 제동이 같이 켜져도 보호영역 침범이 먼저
            d['/amr/lidar_front_distance'], d['/amr/lidar_rear_distance'] = 0.8, 0.9
            return d
        e = run(s, 6)
        assert e.f['reason'] == 'obstacle_' + side and e.f['obstacle']['signal'] == 'front stop zone'
        assert [v['text_ko_tmpl'] for v in e.voice_log if v['kind'] == 'obstacle_stop'][0].startswith(word)


def test_selected_route_progress():
    def s(t):
        d = driving(t)
        d['/real_amr/saved_map/selected_route'] = {'pathStampNs': 1797390000000000000,
                                                    'nodes': [[0, 0.0, 0.0], [3, 2.0, 1.0], [5, 3.0, 1.0], [7, 4.0, 2.0]], 'from': None,
                                                    'passed': 0 if t < 2 else 2}
        return d
    e = run(s, 9)
    assert e.f['route_nodes'] == {'n': 4, 'passed': 2}
    assert core._control_map(e.f, 'ko').endswith('선택 경로 노드 4개 중 2개를 지났습니다.')
    assert core._control_map(e.f, 'en').endswith('It has passed 2 of 4 selected route nodes.')


def test_acs_rejected_and_start_accepted():
    req = {'op': 'start_driving', 'actionId': 'drive-01', 'destinationActionId': 'dest-01', 'requestId': 'r-01', 'mapId': 'map-a'}

    def rej(t):
        d = driving(t, 0.0, 0.0, 'IDLE')
        if t == 1.0:
            d['/real_amr/saved_map/acs_destination/request'] = req
        if t == 1.2:
            d['/real_amr/saved_map/acs_destination/result'] = {'requestId': 'r-01', 'actionId': 'drive-01', 'accepted': False,
                                                               'errorType': 'DRIVE_BUSY', 'errorDescription': '...'}
        return d
    e = run(rej, 4)
    ev = [x for x in e.fb.events if x['kind'] == 'request_rejected']
    assert ev and ev[0]['detail'] == 'drive start request rejected: DRIVE_BUSY'
    assert '주행 요청 거절(다른 주행 중)' in core._control_map(e.f, 'ko')

    def ok(t):
        d = driving(t, *((0.0, 0.0, 'IDLE') if t < 3 else (954.0, 956.0, 'RUNNING')))
        if t == 1.0:
            d['/real_amr/saved_map/acs_destination/request'] = req
        if t == 1.2:
            d['/real_amr/saved_map/acs_destination/result'] = {'requestId': 'r-01', 'actionId': 'drive-01', 'accepted': True,
                                                               'routeSessionId': 'route-s1'}
        return d
    seen = []
    e = run(ok, 6, watch=lambda t, f: seen.append(core._control_map(f, 'ko')) if t == 1.5 else None)
    assert [(v['kind'], v['t']) for v in e.voice_log] == [('start', 3.0)]  # 12/18 F: 수락은 관제에만, 출발 안내는 바퀴가 돌 때 한 번
    assert seen[0].endswith('ACS 출발 요청을 받았습니다.')


def test_rotation_guard_voice():
    def s(t):
        d = driving(t, 300.0, -300.0)
        d['/mapex/rotation_path_guard'] = {'rotating': t >= 2, 'source': 'ROTATION_SHIM', 'issuedNs': 1, 'pathStampNs': 1, 'frameId': 'map'}
        return d
    e = run(s, 5)
    r = [v for v in e.voice_log if v['kind'] == 'rotate']
    assert r and r[0]['text_ko_tmpl'] == '로봇이 제자리에서 도니 떨어져 주세요.' and r[0]['text'] == 'The robot is turning in place, please keep clear.'


def test_path_stop_target_distance():
    def s(t):
        d = driving(t)
        d[POSE] = {'x': 0.4, 'y': 0.0, 'yaw': 0.0}
        d['/frontier/path_stop_active'] = True
        d['/frontier/path_stop_target'] = {'x': 1.4, 'y': 0.0, 'yaw': 0.0}
        return d
    e = run(s, 3)
    assert e.f['stop_target_m'] == 1.0
    assert '장애물 앞 정지 지점까지 1.0m 남았습니다.' in core._control_map(e.f, 'ko')


def test_lift_topics():
    def s(t):
        d = driving(t, 0.0, 0.0, 'IDLE')
        d['/lift/state'] = 'BOTTOM'
        d['/lift/moving'] = t >= 2
        d['/lift/ready_for_motion'] = False
        if t == 1.9:
            d['/lift/command'] = 1  # 1=상승(ACS lift_actions 0=하강과 다름)
        return d
    e = run(s, 4, lift=True)
    assert e.f['lift'] == 'raising' and 'lift' in kinds(e)
    assert '리프트가 주행 준비되지 않았습니다.' in core._control_map(e.f, 'ko')
