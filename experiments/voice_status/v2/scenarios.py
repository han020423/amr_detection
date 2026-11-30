"""v2 시험 상황 61개. 상황마다 시간 순서가 있는 가상 값 흐름(10Hz)과 기대값(돌리기 전 고정).

세계 상태 칸을 at/ramp로 바꾸고, 그 상태에서 토픽 메시지를 만든다(messages). 사건형 토픽은 ev()로 한 번만 낸다.
YOLO 결과는 ../data/yolo_samples.json(11/27 재생 기록의 실제 탐지). 장소 이름 표는 없음(좌표만).
경로: route=[(x,y), …] 마지막이 최종 목적지(ARROW), 앞은 경유지(SPHERE). seg=지금 구간의 끝(/plan 끝점).
"""
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = json.load(open(os.path.join(HERE, '..', 'data', 'yolo_samples.json'), encoding='utf-8'))['samples']

DEFAULT = dict(
    phase='idle', retry_count=0, retry_pending=False, route_msg='', v=0.0, w=0.0, hold=False, awake=True,
    motor_status='ok', fault='', timeout_latched=False, ack_warn=0, enc_warn=0, rpm_timeout=False, enc=None,
    loc='TRACKING', matcher='ACCEPTED overlap=0.91 mean=0.03', icp='TRACKING',
    coll_action=0, coll_poly='', router_mode='nominal', router_stopped=False, path_stop=False, reverse=False,
    path_diag=None, plan_policy=None, can_drive=True, st_msg='', st_ok=True, st_rev=1,
    follow=None, follow_fb=True, nav_fb=None, backup=None, backup_d=0.0, spin=None, spin_rad=0.0, wait=None, wait_left=0.0,
    diag=(), rpy=(0.5, 0.3, 0.0), pct=80.0, charging=False, lift='down', det='empty', vlm=None,
    lidar_f=8.0, lidar_r=8.0, depth_f=None, estop=False, decel=None, depth_valid=True,
    x=0.0, y=0.0, yaw=0.0, route=None, seg=None, plan_on=True)

VLM = {'person': 'A person is standing in the aisle in front of the robot and blocks the path.',
       'kiosk': 'A kiosk is placed in the aisle and blocks the robot path.',
       'boxes': 'Stacked boxes fill the aisle in front of the robot.'}
DRIVING = ('driving', 'rotating', 'stopped')


class Sc:
    def __init__(self, sid, cat, title, dur, lift=False, robot='HA-AMR-002'):
        self.id, self.cat, self.title, self.dur, self.lift, self.robot = sid, cat, title, dur, lift, robot
        self.ops, self.gaps, self.evs, self.expects = [], [], [], []
        self.voice_must, self.voice_must_not, self.voice_text, self.voice_count, self.notice_must = [], [], {}, {}, []

    def at(self, t, **kv):
        self.ops.append(('at', t, kv))
        return self

    def ramp(self, t0, t1, **kv):
        self.ops.append(('ramp', t0, t1, kv))
        return self

    def drive(self, t0, t1, p0, p1, v=0.5, phase='driving'):
        self.at(t0, phase=phase, v=v, w=0.0, follow=2, yaw=math.atan2(p1[1] - p0[1], p1[0] - p0[0]))
        return self.ramp(t0, t1, x=(p0[0], p1[0]), y=(p0[1], p1[1]))

    def halt(self, t, **kv):
        return self.at(t, v=0.0, w=0.0, **kv)

    def ev(self, t, topic, value=None):
        self.evs.append((t, topic, value))
        return self

    def gap(self, t0, t1, *prefixes):
        self.gaps.append((t0, t1, prefixes))
        return self

    def expect(self, t, **kv):
        self.expects.append((t, kv))
        return self

    def voice(self, must=(), must_not=(), text=None, count=None, notice=()):
        self.voice_must += list(must)
        self.voice_must_not += list(must_not)
        self.voice_text.update(text or {})
        self.voice_count.update(count or {})
        self.notice_must += list(notice)
        return self

    def state(self, t):
        s = dict(DEFAULT)
        for op in self.ops:
            if op[0] == 'at' and op[1] <= t + 1e-9:
                s.update(op[2])
            elif op[0] == 'ramp' and op[1] <= t + 1e-9:
                a = min(1.0, (t - op[1]) / (op[2] - op[1])) if op[2] > op[1] else 1.0
                for k, (v0, v1) in op[3].items():
                    s[k] = v0 + (v1 - v0) * a
        return s

    def messages(self, t, tick):
        s = self.state(t)
        lf, lr = s['lidar_f'], s['lidar_r']
        df = s['depth_f'] if s['depth_f'] is not None else min(lf, 6.0)
        moving = abs(s['v']) > 1e-6 or abs(s['w']) > 1e-6
        decel = s['decel'] if s['decel'] is not None else (not moving and s['phase'] in DRIVING and not s['estop'] and (lf < 1.0 or lr < 1.0 or df < 0.8))
        k = 95.5
        enc = s['enc'] if s['enc'] is not None else [round((s['v'] - s['w'] * 0.25) * k, 1), round((s['v'] + s['w'] * 0.25) * k, 1)]
        det = SAMPLES[s['det']]['dets'] if isinstance(s['det'], str) else list(s['det'])
        route = s['route']
        markers = None
        if route:
            markers = [{'id': i, 'type': 0 if i == len(route) - 1 else 2, 'x': p[0], 'y': p[1], 'yaw': 0.0} for i, p in enumerate(route)]
        seg = s['seg'] or (route[-1] if route else None)
        pose = {'x': round(s['x'], 3), 'y': round(s['y'], 3), 'yaw': round(s['yaw'], 3)}
        plan = [(pose['x'], pose['y']), tuple(seg)] if (seg and s['plan_on'] and s['phase'] in DRIVING) else None
        follow = s['follow']
        fb = {'distance_to_goal': round(math.hypot(seg[0] - pose['x'], seg[1] - pose['y']), 2), 'speed': s['v']} \
            if (follow == 2 and seg and s['follow_fb']) else None
        m = [
            ('/real_amr/localization/pose', pose),
            ('/real_amr/saved_map/route_status', {'phase': s['phase'], 'busy': s['phase'] in ('planning', 'replanning', 'driving', 'rotating'),
                                                   'message': s['route_msg'], 'retry_pending': s['retry_pending'], 'retry_count': s['retry_count'],
                                                   'power_state': 'on', 'geometry_ready': True, 'graph_ready': True, 'planning_ready': True}),
            ('/real_amr/saved_map/velocity_status', {'holding': s['hold'], 'stopped': not moving, 'velocity': [s['v'], s['w']]}),
            ('/real_amr/saved_map/geometry_hold', s['hold']), ('/real_amr/saved_map/perception_awake', s['awake']),
            ('/amr_motor_state', {'status': s['motor_status'], 'armed': True, 'fault': s['fault'], 'stop_verified': True,
                                  'timeout_latched': s['timeout_latched'], 'applied': True, 'actual': True, 'encoder_enabled': True,
                                  'actual_rpm_verified': True, 'ack_warning_count': int(s['ack_warn']), 'last_ack_warning': '',
                                  'encoder_warning_count': int(s['enc_warn']), 'last_encoder_warning': ''}),
            ('/rpm_topic_timeout', s['rpm_timeout']), ('/sensor_calibration/encoder_wheel_delta', [t] + enc),
            ('/lidar_icp/odom', [s['v'], s['w']]), ('/real_amr/localization/status', s['loc']),
            ('/real_amr/localization/matcher_status', s['matcher']), ('/lidar_icp/status', s['icp']),
            ('/real_amr/saved_map/localization_status', {'ready': True, 'message': 'initial pose set'}),
            ('/mapex/collision_monitor_state', {'action_type': s['coll_action'], 'polygon_name': s['coll_poly']}),
            ('/mapex/safety_router/status', {'mode': s['router_mode'], 'monitor_stopped': s['router_stopped']}),
            ('/frontier/path_stop_active', s['path_stop']), ('/frontier/reverse_recovery_active', s['reverse']),
            ('/frontier/path_validation_diagnostic', s['path_diag']), ('/frontier/plan_policy', s['plan_policy']),
            ('/amr/safety/deceleration_stopped', bool(decel)), ('/amr/safety/emergency_stopped', bool(s['estop'] and not moving)),
            ('/amr/lidar_front_distance', round(lf, 2)), ('/amr/lidar_rear_distance', round(lr, 2)), ('/amr/lidar_obstacle', lf < 1.0 or lr < 1.0),
            ('/amr/depth_front_distance', round(df, 2)), ('/amr/depth_obstacle', df < 0.8), ('/amr/depth_valid', s['depth_valid']),
            ('/real_amr/saved_map/stations/state', {'editable': False, 'can_drive': s['can_drive'], 'message': s['st_msg'],
                                                    'result': {'success': s['st_ok']}, 'revision': s['st_rev']}),
            ('/amr/imu/rpy', list(s['rpy'])), ('/amr/battery', {'percent': round(s['pct'], 1), 'charging': s['charging']}),
            ('/amr/vision/detections', det),
        ]
        if markers:
            m.append(('/real_amr/saved_map/route_markers', markers))
        if plan:
            m.append(('/plan', plan))
            m.append(('/frontier_sketch/candidate_plan', plan))
        if follow is not None:
            m.append(('/follow_path/_action/status', follow))
        if fb:
            m.append(('/follow_path/_action/feedback', fb))
        if s['nav_fb'] is not None:
            m.append(('/navigate_to_pose/_action/feedback', {'distance_remaining': s['nav_fb'], 'estimated_time_remaining': 0}))
        for name, st, fbk, fv in (('backup', 'backup', 'backup_d', 'distance_traveled'), ('spin', 'spin', 'spin_rad', 'angular_distance_traveled'),
                                  ('wait', 'wait', 'wait_left', 'time_left')):
            if s[st] is not None:
                m.append((f'/{name}/_action/status', s[st]))
                if s[st] == 2:
                    m.append((f'/{name}/_action/feedback', {fv: round(s[fbk], 2)}))
        if self.lift:
            m.append(('/amr/lift_state', s['lift']))
        if tick % 10 == 0:
            m.append(('/diagnostics', [dict(d) for d in s['diag']]))
        if s['vlm']:
            m.append(('/vlm_live/situation', VLM[s['vlm']]))
        for et, topic, value in self.evs:
            if abs(et - t) < 0.05:
                m.append((topic, value))
        return [(tp, v) for tp, v in m if not any(g0 <= t < g1 and any(tp.startswith(p) for p in pre) for g0, g1, pre in self.gaps)]


def go(s, t, route, start, seg=None, v=0.5):
    """t에 경로를 받고 바로 출발(start→첫 구간 끝)."""
    s.at(0, x=start[0], y=start[1], route=route, seg=seg)
    return s


def build():
    S = []
    add = lambda s: S.append(s) or s
    # ===== 정상 주행 7 =====
    s = add(Sc('N01', '정상 주행', '경로 따라 주행(사람 없음)', 30))
    s.at(0, x=0, y=0, route=[(30, 0)]).drive(0, 30, (0, 0), (15, 0))
    s.expect(15, drive='moving', remaining=(20, 30)).voice(must_not=['obstacle_stop', 'estop'])
    s = add(Sc('N02', '정상 주행', '주행 요청 받고 경로 계산 뒤 출발', 30))
    s.at(0, x=0, y=0).at(5, route=[(20, 0)], st_rev=2, phase='planning').drive(8, 30, (0, 0), (11, 0))
    s.expect(3, drive='idle').expect(6, drive='planning').expect(20, drive='moving').voice(must=['start'])
    s = add(Sc('N03', '정상 주행', '목적지 도착', 25))
    s.at(0, x=16, y=0, route=[(20, 0)]).drive(0, 8, (16, 0), (20, 0)).halt(8).at(9, phase='arrived', follow=4)
    s.expect(15, drive='arrived').voice(must=['arrive'], count={'arrive': 1})
    s = add(Sc('N04', '정상 주행', '주행 중 옆에 사람(길 밖 2.2m)', 30))
    s.at(0, route=[(30, 0)]).drive(0, 30, (0, 0), (15, 0)).at(5, det='person_mid').at(20, det='empty')
    s.expect(10, drive='moving', people=1).voice(must_not=['obstacle_stop'])
    s = add(Sc('N05', '정상 주행', '경유지 2곳을 지나 목적지 도착', 50))
    s.at(0, route=[(8, 0), (8, 8), (16, 8)], seg=(8, 0)).drive(0, 16, (0, 0), (8, 0)).at(16, seg=(8, 8)).drive(16, 32, (8, 0), (8, 8))
    s.at(32, seg=(16, 8)).drive(32, 48, (8, 8), (16, 8)).halt(48).at(49, phase='arrived', follow=4)
    s.expect(10, wp_left=2).expect(24, wp_left=1).expect(40, wp_left=0).expect(49.5, drive='arrived')
    s.voice(must=['arrive'], must_not=['obstacle_stop'], notice=['waypoint'])
    s = add(Sc('N06', '정상 주행', '도착 후 휴면 → 다음 명령에 깨어나 출발', 40))
    s.at(0, x=10, y=0, route=[(10, 0)], phase='arrived', follow=4).at(3, phase='idle', awake=False)
    s.at(20, awake=True, route=[(10, 10)], st_rev=2, phase='planning').drive(23, 40, (10, 0), (10, 8))
    s.expect(10, drive='idle', asleep=True).expect(30, drive='moving', asleep=False).voice(must=['start'], notice=['sleep', 'wake'])
    s = add(Sc('N07', '정상 주행', '충전 중 배터리 부족→정상', 60))
    s.at(0, charging=True, pct=38.0).ramp(0, 45, pct=(38.0, 42.5)).at(50, charging=False)
    s.expect(10, drive='charging', level='부족').expect(55, drive='idle', level='정상').voice(must_not=['start'])

    # ===== 장애물 정지 10 =====
    def ob_stop(s, t, det, lf, until, resume_to=None, start=(0, 0), stop_at=(5, 0), phase='driving'):
        s.at(0, route=[(40, 0)]).drive(0, t, start, stop_at).halt(t, det=det, lidar_f=lf, phase=phase)
        if until:
            s.at(until, det='empty', lidar_f=8.0).drive(until, until + 10, stop_at, resume_to or (stop_at[0] + 5, stop_at[1]))
        return s
    s = add(Sc('O01', '장애물 정지', '앞 사람(YOLO 0.9m) 정지 후 비켜서 출발', 40))
    ob_stop(s, 10, 'person_near', 0.9, 25)
    s.expect(15, drive='stopped', reason='obstacle_front', what='person').expect(30, drive='moving')
    s.voice(must=['obstacle_stop', 'start'], text={'obstacle_stop': 'step aside'})
    s = add(Sc('O02', '장애물 정지', '앞 사람 2명 90초 넘게 막힘(+VLM 설명)', 115))
    ob_stop(s, 5, 'persons2', 0.6, 100).at(20, vlm='person').at(100, vlm=None)
    s.expect(50, drive='stopped', what='person', people=2).voice(must=['obstacle_stop'], notice=['blocked_long'])
    s = add(Sc('O03', '장애물 정지', '앞 키오스크(등록 물체) 40초 막힘', 50))
    ob_stop(s, 5, 'reg_kiosk', 0.7, None).at(18, vlm='kiosk')
    s.expect(20, what='kiosk').voice(must=['obstacle_stop'], text={'obstacle_stop': 'kiosk'}, notice=['blocked_long'])
    s = add(Sc('O04', '장애물 정지', '앞 검은 의자 잠깐', 30))
    ob_stop(s, 5, 'reg_black_chair', 0.7, 18)
    s.expect(10, what='black chair').voice(must=['obstacle_stop', 'start'])
    s = add(Sc('O05', '장애물 정지', '앞 지게차(YOLO)', 30))
    ob_stop(s, 5, 'forklift', 0.7, 20)
    s.expect(10, what='forklift').voice(must=['obstacle_stop'], text={'obstacle_stop': 'forklift'})
    s = add(Sc('O06', '장애물 정지', '앞 정체 모를 물체', 30))
    ob_stop(s, 5, 'obstacle_only', 0.7, None, phase='stopped')
    s.expect(10, drive='stopped', reason='obstacle_front', what=None).voice(must=['obstacle_stop'], text={'obstacle_stop': 'obstacle'})
    s = add(Sc('O07', '장애물 정지', '뒤로 붙다 뒤 장애물(카메라 없음)', 30))
    s.at(0, x=5, y=0, route=[(3, 0)]).at(0, phase='driving', follow=2, v=-0.2).ramp(0, 6, x=(5, 4)).halt(6, lidar_r=0.6)
    s.expect(12, drive='stopped', reason='obstacle_rear', what=None).voice(must=['obstacle_stop'], text={'obstacle_stop': 'behind'})
    s = add(Sc('O08', '장애물 정지', '앞 다른 AMR(등록 물체)', 35))
    ob_stop(s, 5, 'reg_our_amr', 0.7, 25)
    s.expect(12, what='another AMR').voice(must=['obstacle_stop'])
    s = add(Sc('O09', '장애물 정지', '안전 구역에 사람이 들어와 안전 검사 정지', 35))
    s.at(0, route=[(40, 0)]).drive(0, 8, (0, 0), (4, 0)).halt(8, det='person_near', lidar_f=1.2, coll_action=1, coll_poly='front_stop')
    s.at(22, det='empty', lidar_f=8.0, coll_action=0, coll_poly='').drive(22, 35, (4, 0), (10, 0))
    s.expect(12, drive='stopped', reason='safety_stop').voice(must=['obstacle_stop', 'start'])
    s = add(Sc('O10', '장애물 정지', '앞길이 막혀 재계획 후 다른 길로 출발', 40))
    s.at(0, route=[(20, 10)]).drive(0, 8, (0, 0), (4, 0)).halt(8, path_stop=True, det='obstacle_only', lidar_f=1.5)
    s.ev(10, '/frontier/replan_now').at(10, phase='replanning', path_stop=False, retry_count=1)
    s.at(13, phase='driving', seg=(4, 10), det='empty', lidar_f=8.0).drive(13, 33, (4, 0), (4, 10))
    s.expect(9.5, drive='stopped', reason='path_brake').expect(11, drive='replanning', replans=1).expect(20, drive='moving').voice(must=['start'])

    # ===== 막혀서 빠져나오기 5 =====
    s = add(Sc('R01', '빠져나오기', '뒤로 0.5m 물러나 다시 출발', 35))
    s.at(0, route=[(30, 0)]).drive(0, 6, (0, 0), (3, 0)).halt(6, lidar_f=0.5, det='obstacle_only', phase='stopped')
    s.at(10, backup=2, reverse=True, v=-0.1, lidar_f=0.6).ramp(10, 15, x=(3, 2.5), backup_d=(0.0, 0.5))
    s.at(15, backup=4, reverse=False, v=0.0, lidar_f=8.0, det='empty').ev(16, '/frontier/replan_now').at(16, phase='replanning', seg=(2.5, 3))
    s.drive(18, 35, (2.5, 0), (2.5, 6))
    s.expect(12, drive='recovering', recovery='backup').expect(25, drive='moving').voice(must=['backup', 'start'], text={'backup': 'backward'})
    s = add(Sc('R02', '빠져나오기', '제자리 90° 회전 뒤 출발', 30))
    s.at(0, route=[(0, 20)]).drive(0, 6, (0, 0), (3, 0)).halt(6, path_stop=True)
    s.at(9, spin=2, w=0.4, path_stop=False).ramp(9, 13, spin_rad=(0.0, 1.57)).at(13, spin=4, w=0.0).drive(14, 30, (3, 0), (3, 8))
    s.expect(11, drive='recovering', recovery='spin').expect(20, drive='moving').voice(must=['start'], must_not=['backup'])
    s = add(Sc('R03', '빠져나오기', '5초 기다린 뒤 길이 열려 출발', 30))
    s.at(0, route=[(30, 0)]).drive(0, 6, (0, 0), (3, 0)).halt(6, det='persons2', lidar_f=0.6, phase='stopped')
    s.at(9, wait=2, wait_left=5.0).ramp(9, 14, wait_left=(5.0, 0.0)).at(14, wait=4, det='empty', lidar_f=8.0).drive(15, 30, (3, 0), (10, 0))
    s.expect(11, drive='recovering', recovery='wait').expect(20, drive='moving').voice(must=['obstacle_stop', 'start'])
    s = add(Sc('R04', '빠져나오기', '재계획 3번 해도 길이 없어 실패', 45))
    s.at(0, route=[(20, 0)]).drive(0, 6, (0, 0), (3, 0)).halt(6, path_stop=True, det='obstacle_only', lidar_f=1.4)
    for k, t in enumerate([8, 16, 24]):
        s.ev(t, '/frontier/replan_now').at(t, phase='replanning', retry_count=k + 1, retry_pending=True).at(t + 4, phase='stopped')
    s.at(32, phase='failed', follow=6, retry_pending=False, route_msg='no collision-free path',
         path_diag={'failed': True, 'reason': 'no collision-free path to goal', 'collision_xy': [4.2, 0.1]})
    s.expect(26, drive='replanning', replans=3).expect(38, drive='failed').voice(notice=['replan_repeat', 'path_fail'], must_not=['start'])
    s = add(Sc('R05', '빠져나오기', '후진 복구 뒤 출발했다 다시 막혀 재계획', 50))
    s.at(0, route=[(30, 0)]).drive(0, 6, (0, 0), (3, 0)).halt(6, lidar_f=0.5, det='obstacle_only', phase='stopped')
    s.at(9, backup=2, reverse=True, v=-0.1).ramp(9, 13, x=(3, 2.6), backup_d=(0.0, 0.4)).at(13, backup=4, reverse=False, v=0.0, lidar_f=8.0, det='empty')
    s.drive(14, 24, (2.6, 0), (7.6, 0)).halt(24, path_stop=True, lidar_f=1.3).ev(27, '/frontier/replan_now').at(27, phase='replanning', path_stop=False, retry_count=1)
    s.at(30, seg=(7.6, 5), lidar_f=8.0).drive(30, 50, (7.6, 0), (7.6, 9))
    s.expect(11, recovery='backup').expect(28, drive='replanning').expect(40, drive='moving').voice(must=['backup', 'start'], count={'backup': 1})

    # ===== 오류·비상 8 =====
    s = add(Sc('E01', '오류·비상', '비상정지', 30))
    s.at(0, route=[(30, 0)]).drive(0, 5, (0, 0), (2.5, 0)).halt(5, estop=True, phase='stopped')
    s.expect(12, drive='stopped', reason='estop').voice(must=['estop'], must_not=['obstacle_stop'], count={'estop': 1})
    s = add(Sc('E02', '오류·비상', '모터 오류(과전류)', 30))
    s.at(0, route=[(30, 0)]).drive(0, 5, (0, 0), (2.5, 0)).halt(5, motor_status='fault', fault='overcurrent', phase='stopped',
                                                               diag=({'name': 'motor driver', 'level': 2, 'message': 'overcurrent'},))
    s.expect(12, drive='stopped', reason='motor_fault').voice(must=['motor_fault'])
    s = add(Sc('E03', '오류·비상', '주행 보류(geometry_hold)', 30))
    s.at(0, route=[(30, 0)]).drive(0, 5, (0, 0), (2.5, 0)).halt(5, hold=True).at(20, hold=False).drive(20, 30, (2.5, 0), (7.5, 0))
    s.expect(12, drive='stopped', reason='hold').expect(25, drive='moving').voice(must=['start'], must_not=['obstacle_stop'])
    s = add(Sc('E04', '오류·비상', '주행 중 진단 경고(왼쪽 모터 온도)', 30))
    s.at(0, route=[(30, 0)]).drive(0, 30, (0, 0), (15, 0)).at(5, diag=({'name': 'left motor', 'level': 1, 'message': 'temperature high'},))
    s.expect(15, drive='moving', anomaly='diag').voice(must_not=['obstacle_stop', 'estop'])
    s = add(Sc('E05', '오류·비상', '비상정지 → 해제 → 출발', 40))
    s.at(0, route=[(30, 0)]).drive(0, 5, (0, 0), (2.5, 0)).halt(5, estop=True, phase='stopped').at(20, estop=False)
    s.at(26, phase='driving').drive(26, 40, (2.5, 0), (9.5, 0))
    s.expect(12, reason='estop').expect(23, drive='stopped', reason='unknown').expect(32, drive='moving').voice(must=['estop', 'start'])
    s = add(Sc('E06', '오류·비상', '위치를 잃었다 되찾고 출발', 40))
    s.at(0, route=[(30, 0)]).drive(0, 8, (0, 0), (4, 0)).at(8, loc='STALE_LOCALIZATION_TF', matcher='REJECTED overlap=0.31').halt(8, phase='stopped')
    s.at(20, loc='TRACKING', matcher='ACCEPTED overlap=0.88 mean=0.04').at(23, phase='driving').drive(23, 40, (4, 0), (12, 0))
    s.expect(14, drive='stopped', reason='loc_lost').expect(30, drive='moving').voice(must=['start'], notice=['loc_lost', 'loc_regained'])
    s = add(Sc('E07', '오류·비상', '주행 중 모터 경고 누적(1→4번)', 40))
    s.at(0, route=[(30, 0)]).drive(0, 40, (0, 0), (20, 0))
    for k, t in enumerate([5, 12, 20, 28]):
        s.at(t, ack_warn=k + 1 if k < 2 else 2, enc_warn=0 if k < 2 else k - 1)
    s.expect(35, drive='moving', anomaly='motor_warn').voice(must_not=['motor_fault'])
    s = add(Sc('E08', '오류·비상', '속도 명령이 끊겨 멈춤(stale_zero)', 30))
    s.at(0, route=[(30, 0)]).drive(0, 6, (0, 0), (3, 0)).halt(6, router_mode='stale_zero')
    s.expect(12, drive='stopped', reason='stale_cmd').voice(must_not=['obstacle_stop', 'estop'])

    # ===== 배터리 4 =====
    s = add(Sc('B01', '배터리', '주행 중 정상→부족', 40))
    s.at(0, route=[(40, 0)], pct=41.0).drive(0, 40, (0, 0), (20, 0)).ramp(5, 35, pct=(41.0, 38.0))
    s.expect(38, level='부족').voice(must_not=['estop'])
    s = add(Sc('B02', '배터리', '주행 중 부족→위험', 40))
    s.at(0, route=[(40, 0)], pct=21.0).drive(0, 40, (0, 0), (20, 0)).ramp(5, 35, pct=(21.0, 18.0))
    s.expect(38, level='위험')
    s = add(Sc('B03', '배터리', '40% 경계에서 흔들림', 50))
    s.at(0, route=[(40, 0)]).drive(0, 50, (0, 0), (25, 0))
    for i, p in enumerate([40.2, 39.8, 40.3, 39.7, 40.4, 39.9]):
        s.at(i * 8, pct=p)
    s.expect(45, level='부족')
    s = add(Sc('B04', '배터리', '충전: 위험→부족→정상', 90))
    s.at(0, charging=True, pct=18.0).ramp(0, 80, pct=(18.0, 44.0))
    s.expect(5, drive='charging', level='위험').expect(85, level='정상')

    # ===== 리프트 4 (1호기) =====
    s = add(Sc('L01', '리프트', '랙 들어 올린 뒤 출발', 35, lift=True, robot='HA-AMR-001'))
    s.at(0, route=[(20, 0)]).at(5, lift='raising').at(12, lift='up').at(14, st_rev=2, phase='planning').drive(16, 35, (0, 0), (9, 0))
    s.expect(8, drive='lift').expect(25, drive='moving').voice(must=['lift', 'start'])
    s = add(Sc('L02', '리프트', '도착 후 랙 내림', 35, lift=True, robot='HA-AMR-001'))
    s.at(0, x=17, lift='up', route=[(20, 0)]).drive(0, 6, (17, 0), (20, 0)).halt(6).at(7, phase='arrived', follow=4)
    s.at(9, lift='lowering').at(17, lift='down').at(18, phase='idle')
    s.expect(12, drive='lift').expect(25, drive='idle').voice(must=['arrive', 'lift'])
    s = add(Sc('L03', '리프트', '랙 올리다 리프트 오류', 30, lift=True, robot='HA-AMR-001'))
    s.at(0, route=[(20, 0)]).at(5, lift='raising').at(9, lift='error', diag=({'name': 'lift motor', 'level': 2, 'message': 'over rated load'},))
    s.expect(15, anomaly='diag').voice(must=['lift'], count={'lift': 2})
    s = add(Sc('L04', '리프트', '랙 실은 채 경유지 지나 도착 → 내림', 45, lift=True, robot='HA-AMR-001'))
    s.at(0, lift='up', route=[(5, 0), (10, 0)], seg=(5, 0)).drive(0, 10, (0, 0), (5, 0)).at(10, seg=(10, 0)).drive(10, 20, (5, 0), (10, 0))
    s.halt(20).at(21, phase='arrived', follow=4).at(24, lift='lowering').at(32, lift='down')
    s.expect(15, wp_left=0).expect(28, drive='lift').voice(must=['arrive', 'lift'], notice=['waypoint'])

    # ===== 주행 요청 문제 3 =====
    s = add(Sc('Q01', '주행 요청', '주행 요청 거절(스테이션에 갈 수 없음)', 25))
    s.at(5, can_drive=False, st_ok=False, st_msg='station is not reachable from the current map', st_rev=2)
    s.expect(10, drive='idle').voice(must_not=['start'], notice=['request_rejected'])
    s = add(Sc('Q02', '주행 요청', '주행 중 최종 목적지가 바뀜', 40))
    s.at(0, route=[(30, 0)]).drive(0, 15, (0, 0), (7.5, 0)).at(15, route=[(7.5, 12)], st_rev=2).drive(15, 40, (7.5, 0), (7.5, 10))
    s.expect(10, remaining=(20, 25)).expect(20, remaining=(5, 12)).voice(notice=['goal_changed'])
    s = add(Sc('Q03', '주행 요청', '주행 취소', 30))
    s.at(0, route=[(30, 0)]).drive(0, 10, (0, 0), (5, 0)).halt(10, phase='canceled', follow=5)
    s.expect(18, drive='canceled').voice(notice=['canceled'], must_not=['obstacle_stop'])

    # ===== 여러 정보 겹침 14 =====
    s = add(Sc('X01', '겹침', '같은 자리에서 사람 때문에 10분 안에 3번 정지', 420))
    s.at(0, route=[(40, 0)])
    for k, t in enumerate([20, 160, 300]):
        if k:
            s.drive(t - 125, t - 65, (10, 0), (10, 15)).drive(t - 65, t, (10, 15), (10, 0))
        else:
            s.drive(0, 20, (0, 0), (10, 0))
        s.halt(t, det='person_near', lidar_f=0.9).at(t + 15, det='empty', lidar_f=8.0)
    s.drive(315, 420, (10, 0), (30, 0))
    s.expect(305, drive='stopped', repeat=3).voice(must=['obstacle_stop'])
    s = add(Sc('X02', '겹침', '같은 통로에서 재계획 반복 + 사람이 근처에', 90))
    s.at(0, route=[(30, 0)], det='person_mid').drive(0, 10, (0, 0), (5, 0))
    for k, t in enumerate([10, 30, 50]):
        s.halt(t, path_stop=True).ev(t + 2, '/frontier/replan_now').at(t + 2, phase='replanning', path_stop=False, retry_count=k + 1)
        s.drive(t + 5, t + 20, (5, 0), (5, 0.5))
        s.at(t + 19, x=5, y=0)
    s.drive(70, 90, (5, 0), (14, 0))
    s.expect(54, drive='replanning', replans=3, people=1).voice(notice=['replan_repeat'])
    s = add(Sc('X03', '겹침', '배터리 부족 23%인데 남은 거리 180m', 40))
    s.at(0, route=[(185, 0)], pct=23.0).drive(0, 40, (0, 0), (20, 0)).ramp(0, 40, pct=(23.0, 22.2))
    s.expect(20, drive='moving', level='부족', remaining=(160, 180))
    s = add(Sc('X04', '겹침', '후진 복구 중 사람이 앞에서 다가옴', 30))
    s.at(0, route=[(30, 0)]).drive(0, 6, (0, 0), (3, 0)).halt(6, lidar_f=0.5, det='obstacle_only', phase='stopped')
    s.at(9, backup=2, reverse=True, v=-0.1).ramp(9, 16, x=(3, 2.3), backup_d=(0.0, 0.7)).at(11, det='person_near')
    s.at(16, backup=4, reverse=False, v=0.0, det='empty', lidar_f=8.0).drive(18, 30, (2.3, 0), (8, 0))
    s.expect(13, drive='recovering', people=1).voice(must=['backup'])
    s = add(Sc('X05', '겹침', '기울어짐 12.5° 뒤 모터 오류 정지', 30))
    s.at(0, route=[(30, 0)]).drive(0, 7, (0, 0), (3.5, 0)).at(5, rpy=(12.5, 1.0, 0.0))
    s.halt(7, motor_status='fault', fault='overload', phase='stopped', diag=({'name': 'motor driver', 'level': 2, 'message': 'overload'},))
    s.expect(15, drive='stopped', reason='motor_fault', anomaly='tilt').voice(must=['motor_fault'])
    s = add(Sc('X06', '겹침', '사람 3명 옆을 지나다 사람 2명에 막힘', 45))
    s.at(0, route=[(40, 0)], det='persons3').drive(0, 15, (0, 0), (7.5, 0)).halt(15, det='persons2', lidar_f=0.6)
    s.at(35, det='empty', lidar_f=8.0).drive(35, 45, (7.5, 0), (12.5, 0))
    s.expect(10, people=3).expect(25, what='person', people=2).voice(must=['obstacle_stop'], text={'obstacle_stop': 'step aside'})
    s = add(Sc('X07', '겹침', '비상정지 + 배터리 위험 17% + 사람 0.9m', 30))
    s.at(0, route=[(30, 0)], pct=17.0).drive(0, 5, (0, 0), (2.5, 0)).at(3, det='person_near').halt(5, estop=True, phase='stopped')
    s.expect(12, reason='estop', level='위험', people=1).voice(must=['estop'])
    s = add(Sc('X08', '겹침', '키오스크 70초 막힘 + 배터리 33% + VLM 설명', 80))
    s.at(0, route=[(30, 0)], pct=33.0).drive(0, 5, (0, 0), (2.5, 0)).halt(5, det='reg_kiosk', lidar_f=0.7).at(20, vlm='kiosk')
    s.expect(60, drive='stopped', what='kiosk', level='부족').voice(must=['obstacle_stop'], notice=['blocked_long'])
    s = add(Sc('X09', '겹침', '리프트 올리는 중 사람이 0.9m로 다가옴', 30, lift=True, robot='HA-AMR-001'))
    s.at(0, route=[(20, 0)]).at(5, lift='raising').at(7, det='person_near').at(18, lift='up').at(22, det='empty')
    s.expect(10, drive='lift', people=1).voice(must=['lift'])
    s = add(Sc('X10', '겹침', '같은 자리에서 3번 정지 + 배터리 위험', 330))
    s.at(0, route=[(40, 0)], pct=19.5).ramp(0, 330, pct=(19.5, 17.0))
    for k, t in enumerate([20, 150, 280]):
        if k:
            s.drive(t - 115, t - 60, (10, 0), (10, 15)).drive(t - 60, t, (10, 15), (10, 0))
        else:
            s.drive(0, 20, (0, 0), (10, 0))
        s.halt(t, det='obstacle_only', lidar_f=0.7).at(t + 15, det='empty', lidar_f=8.0)
    s.drive(295, 330, (10, 0), (25, 0))
    s.expect(285, repeat=3, level='위험')
    s = add(Sc('X11', '겹침', '주행 중 기울어짐 11° + 깊이 카메라 경고 + 깊이 무효', 30))
    s.at(0, route=[(30, 0)]).drive(0, 30, (0, 0), (15, 0)).at(5, rpy=(0.5, 11.0, 0.0))
    s.at(6, diag=({'name': 'depth camera', 'level': 1, 'message': 'frame late'},)).at(7, depth_valid=False)
    s.expect(15, drive='moving', anomaly='tilt').voice(must_not=['obstacle_stop'])
    s = add(Sc('X12', '겹침', '정체 모를 물체 → 사람으로 바뀜', 45))
    s.at(0, route=[(30, 0)]).drive(0, 5, (0, 0), (2.5, 0)).halt(5, det='obstacle_only', lidar_f=0.7).at(15, det='person_near', lidar_f=0.9)
    s.at(30, det='empty', lidar_f=8.0).drive(30, 45, (2.5, 0), (10, 0))
    s.expect(10, what=None).expect(20, what='person').voice(must=['obstacle_stop'], count={'obstacle_stop': 2})
    s = add(Sc('X13', '겹침', '위치 잃음 + 재계획 + 모터 경고 누적', 60))
    s.at(0, route=[(30, 0)]).drive(0, 10, (0, 0), (5, 0)).at(4, ack_warn=3)
    s.at(10, loc='INVALID_LOCALIZATION_POSE', matcher='REJECTED overlap=0.22').halt(10, phase='stopped')
    s.at(22, loc='TRACKING').ev(24, '/frontier/replan_now').at(24, phase='replanning', retry_count=1).drive(28, 60, (5, 0), (20, 0))
    s.expect(15, reason='loc_lost', anomaly='motor_warn').expect(26, drive='replanning').expect(40, drive='moving').voice(notice=['loc_lost', 'loc_regained'])
    s = add(Sc('X14', '겹침', '경유지 지나 안전 구역 정지 중 안전 검사 노드 꺼짐', 50))
    s.at(0, route=[(5, 0), (15, 0)], seg=(5, 0)).drive(0, 10, (0, 0), (5, 0)).at(10, seg=(15, 0)).drive(10, 14, (5, 0), (7, 0))
    s.halt(14, coll_action=1, coll_poly='front_stop', det='person_near', lidar_f=1.2)
    s.ev(20, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'inactive'})
    s.ev(32, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'active'}).at(32, coll_action=0, coll_poly='', det='empty', lidar_f=8.0)
    s.drive(34, 50, (7, 0), (15, 0))
    s.expect(25, drive='stopped', reason='safety_stop', anomaly='node_down', wp_left=0).voice(must=['obstacle_stop'], notice=['waypoint', 'node_down'])

    # ===== 값 빠짐 6 =====
    s = add(Sc('M01', '값 빠짐', '실제 바퀴 RPM 끊김 + RPM 시간 초과(주행 단계는 있음)', 25))
    s.at(0, route=[(30, 0)]).drive(0, 25, (0, 0), (12.5, 0)).at(10, rpm_timeout=True).gap(10, 25, '/sensor_calibration/')
    s.expect(18, drive='moving', anomaly='rpm_timeout')
    s = add(Sc('M02', '값 빠짐', '주행 단계(route_status) 끊김 → 바퀴로 판단', 30))
    s.at(0, route=[(30, 0)]).drive(0, 12, (0, 0), (6, 0)).halt(12).gap(5, 30, '/real_amr/saved_map/route_status')
    s.expect(9, drive='moving', anomaly='sensor_lost').expect(20, drive='stopped', reason='unknown')
    s = add(Sc('M03', '값 빠짐', 'AI 결과 없음 중 앞 장애물 정지', 25))
    s.at(0, route=[(30, 0)]).drive(0, 5, (0, 0), (2.5, 0)).halt(5, lidar_f=0.8).gap(0, 25, '/amr/vision/')
    s.expect(12, reason='obstacle_front', what=None, people='모름').voice(must=['obstacle_stop'])
    s = add(Sc('M04', '값 빠짐', '배터리·위치(pose) 없음', 25))
    s.at(0, route=[(30, 0)]).drive(0, 25, (0, 0), (12.5, 0)).gap(0, 25, '/amr/battery', '/real_amr/localization/pose')
    s.expect(12, drive='moving', level='모름', remaining=(15, 25))
    s = add(Sc('M05', '값 빠짐', '정지 신호 토픽 끊김 중 사람 앞 정지', 25))
    s.at(0, route=[(30, 0)]).drive(0, 5, (0, 0), (2.5, 0)).halt(5, det='person_near', lidar_f=0.9).gap(0, 25, '/amr/safety/')
    s.expect(12, reason='obstacle_front', what='person', anomaly='sensor_lost').voice(must=['obstacle_stop'])
    s = add(Sc('M06', '값 빠짐', '이유 없이 정지 + 깊이 없는 사람', 25))
    s.at(0, route=[(30, 0)]).drive(0, 5, (0, 0), (2.5, 0)).halt(5, det='person_nodepth', phase='stopped')
    s.expect(12, drive='stopped', reason='unknown', people=1).voice(must_not=['obstacle_stop'])
    return S


CATS = ['정상 주행', '장애물 정지', '빠져나오기', '오류·비상', '배터리', '리프트', '주행 요청', '겹침', '값 빠짐']

if __name__ == '__main__':
    from collections import Counter
    S = build()
    print(len(S), Counter(s.cat for s in S))
