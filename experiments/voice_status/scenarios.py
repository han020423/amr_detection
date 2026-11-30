"""시험 상황 44개. 상황마다 시간 순서가 있는 가상 값 흐름(10Hz)과 기대값.

값 흐름은 '세계 상태' 칸을 시각별로 바꾸고(at/ramp), 그 상태에서 토픽 메시지를 만든다(messages).
YOLO 결과는 data/yolo_samples.json(11/27 재생 기록의 실제 탐지)을 쓴다.
장소 좌표(설정 places): A동 입고장(0,0) 1번 컨베이어(40,0) 2번 컨베이어(40,20) B동 출고장(80,20) 충전소(0,30) 중앙 통로(20,10).
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = json.load(open(os.path.join(HERE, 'data', 'yolo_samples.json'), encoding='utf-8'))['samples']

DEFAULT = dict(rpm=0.0, lidar_f=8.0, lidar_r=8.0, depth_f=None, estop=False, decel=None, auth=True, motor='ok', cmd='idle',
               rpm_timeout=False, depth_valid=True, diag=(), rpy=(0.5, 0.3, 90.0), pct=80.0, charging=False,
               task=None, dest=None, rem=None, planned=None, mstatus=None, x=20.0, y=10.0, lift='down', det='empty', vlm=None)

VLM = {
    'person': {'en': 'A person is standing in the aisle in front of the robot and blocks the path.',
               'ko': '사람이 로봇 앞 통로에 서서 길을 막고 있음'},
    'kiosk': {'en': 'A kiosk is placed in the aisle and blocks the robot path.', 'ko': '키오스크가 통로에 놓여 로봇의 길을 막고 있음'},
}


class Sc:
    def __init__(self, sid, cat, title, dur, lift=False, places=True, robot='HA-AMR-002'):
        self.id, self.cat, self.title, self.dur = sid, cat, title, dur
        self.lift, self.places, self.robot = lift, places, robot
        self.ops = []  # ('at', t, kv) | ('ramp', t0, t1, kv)
        self.gaps = []
        self.expects = []
        self.voice_must, self.voice_must_not, self.voice_text, self.voice_count = [], [], {}, {}

    def at(self, t, **kv):
        self.ops.append(('at', t, kv))
        return self

    def ramp(self, t0, t1, **kv):
        self.ops.append(('ramp', t0, t1, kv))
        return self

    def move(self, t0, t1, p0, p1, rem=None, rpm=60.0):
        self.at(t0, rpm=rpm, cmd='go')
        kv = {'x': (p0[0], p1[0]), 'y': (p0[1], p1[1])}
        if rem:
            kv['rem'] = rem
        return self.ramp(t0, t1, **kv)

    def stop(self, t, **kv):
        return self.at(t, rpm=0.0, **kv)

    def gap(self, t0, t1, *topics):
        self.gaps.append((t0, t1, topics))
        return self

    def expect(self, t, **kv):
        self.expects.append((t, kv))
        return self

    def voice(self, must=(), must_not=(), text=None, count=None):
        self.voice_must += list(must)
        self.voice_must_not += list(must_not)
        self.voice_text.update(text or {})
        self.voice_count.update(count or {})
        return self

    # ---- 값 흐름 ----
    def state(self, t):
        s = dict(DEFAULT)
        for op in self.ops:
            if op[0] == 'at' and op[1] <= t + 1e-9:
                s.update(op[2])
            elif op[0] == 'ramp' and op[1] <= t + 1e-9:
                t0, t1 = op[1], op[2]
                a = min(1.0, (t - t0) / (t1 - t0)) if t1 > t0 else 1.0
                for k, (v0, v1) in op[3].items():
                    s[k] = v0 + (v1 - v0) * a
        return s

    def messages(self, t, tick):
        s = self.state(t)
        lf, lr = s['lidar_f'], s['lidar_r']
        df = s['depth_f'] if s['depth_f'] is not None else min(lf, 6.0)
        decel = s['decel']
        if decel is None:
            decel = abs(s['rpm']) < 1e-6 and s['cmd'] == 'go' and not s['estop'] and (lf < 1.0 or lr < 1.0 or df < 0.8)
        det = SAMPLES[s['det']]['dets'] if isinstance(s['det'], str) else list(s['det'])
        m = [
            ('/amr/lidar_front_distance', round(lf, 2)), ('/amr/lidar_rear_distance', round(lr, 2)),
            ('/amr/lidar_obstacle', lf < 1.0 or lr < 1.0), ('/amr/depth_front_distance', round(df, 2)),
            ('/amr/depth_obstacle', df < 0.8), ('/amr/safety/deceleration_stopped', bool(decel)),
            ('/amr/safety/emergency_stopped', bool(s['estop'] and abs(s['rpm']) < 1e-6)),
            ('/wheel_rpm_left', s['rpm']), ('/wheel_rpm_right', s['rpm']), ('/amr_motion_authorized', s['auth']),
            ('/amr_motor_state', s['motor']), ('/amr/acs_drive_command', s['cmd']), ('/rpm_topic_timeout', s['rpm_timeout']),
            ('/amr/depth_valid', s['depth_valid']), ('/amr/imu/rpy', list(s['rpy'])),
            ('/amr/battery', {'percent': round(s['pct'], 1), 'charging': s['charging']}),
            ('/amr/mission', {'task': s['task'], 'destination': s['dest'], 'remaining_m': s['rem'],
                              'planned_arrival_s': s['planned'], 'status': s['mstatus']}),
            ('/amr/pose', {'x': round(s['x'], 2), 'y': round(s['y'], 2)}),
            ('/amr/vision/detections', det),
        ]
        if self.lift:
            m.append(('/amr/lift_state', s['lift']))
        if tick % 10 == 0:
            m.append(('/diagnostics', [dict(d) for d in s['diag']]))
        if s['vlm'] and tick % 40 == 0:
            m.append(('/vlm_live/situation_ko', VLM[s['vlm']]))
        out = []
        for topic, v in m:
            if any(g0 <= t < g1 and any(topic.startswith(p) for p in tp) for g0, g1, tp in self.gaps):
                continue
            out.append((topic, v))
        return out


def run_task(sc, task='팔레트 운반', dest='B동 출고장', rem=None, planned=None):
    return sc.at(0, task=task, dest=dest, rem=rem, planned=planned, mstatus='running')


def build():
    S = []
    add = lambda s: S.append(s) or s
    # ======== 정상 주행 5 ========
    s = add(Sc('N01', '정상 주행', '목적지로 이동 중(사람 없음)', 30))
    run_task(s, rem=70).move(0, 30, (25, 12), (45, 16), rem=(70, 50))
    s.expect(15, drive='이동', reason=None).voice(must_not=['obstacle_stop', 'estop', 'battery'])
    s = add(Sc('N02', '정상 주행', '작업 받고 출발', 40))
    s.at(0, x=0, y=0, cmd='idle', pct=75)
    s.at(5, task='박스 운반', dest='1번 컨베이어', rem=40, mstatus='running')
    s.move(15, 40, (0, 0), (12, 0), rem=(40, 28))
    s.expect(3, drive='대기', location='A동 입고장').expect(25, drive='이동').voice(must=['task_start', 'start'])
    s = add(Sc('N03', '정상 주행', '목적지 도착 후 작업 완료', 40))
    run_task(s, task='박스 운반', dest='1번 컨베이어', rem=4).move(0, 8, (36, 0), (40, 0), rem=(4, 0))
    s.stop(8, cmd='idle', rem=0).at(12, mstatus='done')
    s.expect(20, drive='대기', location='1번 컨베이어').voice(must=['arrive', 'task_done'])
    s = add(Sc('N04', '정상 주행', '이동 중 옆에 사람(길 밖 2.2m)', 30))
    run_task(s, rem=60).move(0, 30, (15, 10), (35, 10), rem=(60, 40)).at(5, det='person_mid').at(20, det='empty')
    s.expect(10, drive='이동', people=1).voice(must_not=['obstacle_stop'])
    s = add(Sc('N05', '정상 주행', '충전소에서 충전, 부족→정상', 60))
    s.at(0, x=0, y=30, charging=True, pct=38.0).ramp(0, 45, pct=(38.0, 42.5)).at(50, charging=False)
    s.expect(10, drive='충전', level='부족', location='충전소').expect(55, drive='대기', level='정상').voice(must=['battery'])

    # ======== 장애물 정지 8 ========
    s = add(Sc('O01', '장애물 정지', '앞 사람(YOLO 0.9m) 정지 후 비켜서 출발', 40))
    run_task(s, rem=65).move(0, 10, (15, 10), (20, 10), rem=(65, 60))
    s.stop(10, det='person_near', lidar_f=0.9).move(25, 40, (20, 10), (26, 10), rem=(60, 54)).at(25, det='empty', lidar_f=8.0)
    s.expect(15, drive='정지', reason='obstacle_front', what='사람').expect(32, drive='이동')
    s.voice(must=['obstacle_stop', 'start'], text={'obstacle_stop': '비켜'})
    s = add(Sc('O02', '장애물 정지', '앞 사람 2명, 90초 넘게 막힘(+VLM 설명)', 115))
    run_task(s, rem=60).move(0, 5, (18, 10), (20, 10), rem=(62, 60))
    s.stop(5, det='persons2', lidar_f=0.6).at(20, vlm='person').move(100, 115, (20, 10), (25, 10), rem=(60, 55))
    s.at(100, det='empty', lidar_f=8.0, vlm=None)
    s.expect(50, drive='정지', reason='obstacle_front', what='사람', people=2).voice(must=['obstacle_stop', 'blocked_long'], count={'blocked_long': 2})
    s = add(Sc('O03', '장애물 정지', '앞 키오스크(등록 물체) 40초 막힘', 50))
    run_task(s, task='박스 운반', dest='2번 컨베이어', rem=30).move(0, 5, (28, 20), (30, 20), rem=(32, 30))
    s.stop(5, det='reg_kiosk', lidar_f=0.7).at(18, vlm='kiosk')
    s.expect(20, drive='정지', reason='obstacle_front', what='키오스크').voice(must=['obstacle_stop', 'blocked_long'], text={'obstacle_stop': '키오스크'})
    s = add(Sc('O04', '장애물 정지', '앞 검은 의자(등록 물체) 잠깐', 30))
    run_task(s, rem=50).move(0, 5, (28, 12), (30, 12), rem=(52, 50))
    s.stop(5, det='reg_black_chair', lidar_f=0.7).move(18, 30, (30, 12), (36, 13), rem=(50, 44)).at(18, det='empty', lidar_f=8.0)
    s.expect(10, drive='정지', what='검은 의자').voice(must=['obstacle_stop', 'start'], text={'obstacle_stop': '검은 의자'})
    s = add(Sc('O05', '장애물 정지', '앞 지게차(YOLO)', 30))
    run_task(s, rem=50).move(0, 5, (28, 12), (30, 12), rem=(52, 50))
    s.stop(5, det='forklift', lidar_f=0.7).move(20, 30, (30, 12), (35, 13), rem=(50, 45)).at(20, det='empty', lidar_f=8.0)
    s.expect(10, drive='정지', what='지게차').voice(must=['obstacle_stop'], text={'obstacle_stop': '지게차'})
    s = add(Sc('O06', '장애물 정지', '앞 정체 모를 물체', 30))
    run_task(s, rem=50).move(0, 5, (28, 12), (30, 12), rem=(52, 50))
    s.stop(5, det='obstacle_only', lidar_f=0.7)
    s.expect(10, drive='정지', reason='obstacle_front', what=None).voice(must=['obstacle_stop'], text={'obstacle_stop': '장애물'})
    s = add(Sc('O07', '장애물 정지', '뒤로 가다 뒤 장애물(카메라 없음)', 30))
    run_task(s, task='도킹', dest='1번 컨베이어', rem=3).move(0, 6, (37, 0), (38, 0), rem=(3, 2), rpm=-20.0)
    s.stop(6, lidar_r=0.6)
    s.expect(12, drive='정지', reason='obstacle_rear', what=None).voice(must=['obstacle_stop'], text={'obstacle_stop': '뒤'})
    s = add(Sc('O08', '장애물 정지', '앞 다른 AMR(등록 물체)', 35))
    run_task(s, rem=40).move(0, 5, (38, 18), (40, 20), rem=(43, 40))
    s.stop(5, det='reg_our_amr', lidar_f=0.7).move(25, 35, (40, 20), (45, 20), rem=(40, 35)).at(25, det='empty', lidar_f=8.0)
    s.expect(12, drive='정지', what='다른 AMR').voice(must=['obstacle_stop'])

    # ======== 오류·비상 5 ========
    s = add(Sc('E01', '오류·비상', '비상정지', 35))
    run_task(s, rem=60).move(0, 5, (18, 10), (20, 10), rem=(62, 60)).stop(5, estop=True)
    s.expect(15, drive='정지', reason='emergency').voice(must=['estop'], must_not=['obstacle_stop'], count={'estop': 1})
    s = add(Sc('E02', '오류·비상', '모터 오류(과전류)', 30))
    run_task(s, rem=60).move(0, 5, (18, 10), (20, 10), rem=(62, 60))
    s.stop(5, motor='error:과전류', diag=({'name': '모터 드라이버', 'level': 2, 'message': '과전류'},))
    s.expect(12, drive='정지', reason='motor_error').voice(must=['motor_error'])
    s = add(Sc('E03', '오류·비상', '주행 허가 없음', 30))
    run_task(s, rem=60).move(0, 5, (18, 10), (20, 10), rem=(62, 60)).stop(5, auth=False)
    s.expect(12, drive='정지', reason='not_authorized').voice(must_not=['obstacle_stop', 'estop'])
    s = add(Sc('E04', '오류·비상', '이동 중 진단 경고(왼쪽 모터 온도)', 30))
    run_task(s, rem=60).move(0, 30, (10, 10), (30, 10), rem=(70, 50))
    s.at(5, diag=({'name': '왼쪽 모터', 'level': 1, 'message': '온도 높음'},))
    s.expect(15, drive='이동', anomaly='diag').voice(must_not=['obstacle_stop', 'estop'])
    s = add(Sc('E05', '오류·비상', '비상정지 → 해제 → 출발', 45))
    run_task(s, rem=60).move(0, 5, (18, 10), (20, 10), rem=(62, 60)).stop(5, estop=True).at(20, estop=False)
    s.move(28, 45, (20, 10), (26, 10), rem=(60, 54))
    s.expect(12, reason='emergency').expect(24, drive='정지', reason='unknown').expect(35, drive='이동')
    s.voice(must=['estop', 'start'])

    # ======== 배터리 4 ========
    s = add(Sc('B01', '배터리', '이동 중 정상→부족', 40))
    run_task(s, rem=80).move(0, 40, (10, 10), (30, 10), rem=(80, 60)).at(0, pct=41.0).ramp(5, 35, pct=(41.0, 38.0))
    s.expect(38, level='부족').voice(must=['battery'], count={'battery': 1})
    s = add(Sc('B02', '배터리', '이동 중 부족→위험', 40))
    run_task(s, rem=80).move(0, 40, (10, 10), (30, 10), rem=(80, 60)).at(0, pct=21.0).ramp(5, 35, pct=(21.0, 18.0))
    s.expect(38, level='위험').voice(must=['battery'], count={'battery': 1})
    s = add(Sc('B03', '배터리', '40% 경계에서 흔들림(한 번만 알림)', 50))
    run_task(s, rem=80).move(0, 50, (10, 10), (30, 10), rem=(80, 60))
    for i, p in enumerate([40.2, 39.8, 40.3, 39.7, 40.4, 39.9]):
        s.at(i * 8, pct=p)
    s.expect(45, level='부족').voice(must=['battery'], count={'battery': 1})
    s = add(Sc('B04', '배터리', '충전: 위험→부족→정상', 90))
    s.at(0, x=0, y=30, charging=True, pct=18.0).ramp(0, 80, pct=(18.0, 44.0))
    s.expect(5, drive='충전', level='위험').expect(85, level='정상').voice(must=['battery'], count={'battery': 2})

    # ======== 리프트 4 (1호기) ========
    s = add(Sc('L01', '리프트', '랙 들어 올림 후 출발', 35, lift=True, robot='HA-AMR-001'))
    s.at(0, x=0, y=0, task='랙 운반', dest='2번 컨베이어', rem=50, mstatus='running', cmd='idle')
    s.at(5, lift='raising').at(12, lift='up').move(16, 35, (0, 0), (8, 3), rem=(50, 42))
    s.expect(8, drive='리프트 동작').expect(25, drive='이동').voice(must=['lift', 'start'])
    s = add(Sc('L02', '리프트', '도착 후 랙 내림, 작업 완료', 40, lift=True, robot='HA-AMR-001'))
    s.at(0, lift='up', task='랙 운반', dest='2번 컨베이어', rem=3, mstatus='running').move(0, 5, (37, 20), (40, 20), rem=(3, 0))
    s.stop(5, cmd='idle', rem=0).at(9, lift='lowering').at(17, lift='down').at(21, mstatus='done')
    s.expect(12, drive='리프트 동작', location='2번 컨베이어').expect(30, drive='대기').voice(must=['arrive', 'lift'])
    s = add(Sc('L03', '리프트', '랙 올리다 리프트 오류', 30, lift=True, robot='HA-AMR-001'))
    s.at(0, x=0, y=0, task='랙 운반', dest='2번 컨베이어', rem=50, mstatus='running').at(5, lift='raising')
    s.at(9, lift='error', diag=({'name': '리프트 모터', 'level': 2, 'message': '정격 초과'},))
    s.expect(15, anomaly='diag').voice(must=['lift'])
    s = add(Sc('L04', '리프트', '랙 실은 채 도착 → 내림 → 완료', 40, lift=True, robot='HA-AMR-001'))
    s.at(0, lift='up', task='랙 운반', dest='B동 출고장', rem=8, mstatus='running').move(0, 10, (72, 20), (80, 20), rem=(8, 0))
    s.stop(10, cmd='idle', rem=0).at(14, lift='lowering').at(22, lift='down').at(25, mstatus='done')
    s.expect(18, drive='리프트 동작').expect(35, drive='대기', location='B동 출고장').voice(must=['arrive', 'lift'])

    # ======== 여러 정보 겹침 12 ========
    s = add(Sc('X01', '겹침', '중앙 통로에서 사람 때문에 10분 안에 3번 정지', 420))
    run_task(s, task='순회 운반', dest='B동 출고장')
    for k, t in enumerate([20, 160, 300]):
        start = t - 125  # 앞 정지가 풀리자마자 돌아 나감
        if k:
            s.move(start, start + 60, (20, 10), (20, 30)).move(start + 60, t, (20, 30), (20, 10))
        else:
            s.move(0, 20, (14, 10), (20, 10))
        s.stop(t, det='person_near', lidar_f=0.9).at(t + 15, det='empty', lidar_f=8.0)
    s.move(315, 420, (20, 10), (20, 25))
    s.expect(305, drive='정지', repeat=3, location='중앙 통로').voice(must=['obstacle_stop', 'repeat_stop'])
    s = add(Sc('X02', '겹침', '2번 컨베이어에서 이유가 다른 정지 3번(사람·카트·모름)', 330))
    run_task(s, task='순회 운반', dest='B동 출고장')
    dets = [('persons2', 0.6), ('cart', 0.9), ('obstacle_only', 0.7)]
    for k, t in enumerate([20, 150, 280]):
        if k:
            s.move(t - 115, t - 60, (40, 20), (60, 20)).move(t - 60, t, (60, 20), (40, 20))
        else:
            s.move(0, 20, (34, 20), (40, 20))
        s.stop(t, det=dets[k][0], lidar_f=dets[k][1]).at(t + 15, det='empty', lidar_f=8.0)
    s.move(295, 330, (40, 20), (55, 20))
    s.expect(285, drive='정지', repeat=3, location='2번 컨베이어').voice(must=['repeat_stop'])
    s = add(Sc('X03', '겹침', '배터리 부족 23%인데 남은 거리 180m', 40))
    run_task(s, rem=180).move(0, 40, (5, 10), (20, 10), rem=(180, 150)).at(0, pct=23.0).ramp(0, 40, pct=(23.0, 22.2))
    s.expect(20, drive='이동', level='부족')
    s = add(Sc('X04', '겹침', '도착 늦음(예정 2분 넘김) + 지게차 정지', 50))
    run_task(s, task='박스 운반', dest='1번 컨베이어', rem=30, planned=-130).move(0, 10, (5, 0), (10, 0), rem=(35, 30))
    s.stop(10, det='forklift', lidar_f=0.7).move(32, 50, (10, 0), (18, 0), rem=(30, 22)).at(32, det='empty', lidar_f=8.0)
    s.expect(20, drive='정지', what='지게차', late=True).voice(must=['obstacle_stop', 'start'])
    s = add(Sc('X05', '겹침', '기울어짐 12.5° 뒤 모터 오류 정지', 30))
    run_task(s, rem=60).move(0, 7, (18, 10), (21, 10), rem=(62, 59)).at(5, rpy=(12.5, 1.0, 90.0))
    s.stop(7, motor='error:과부하', diag=({'name': '모터 드라이버', 'level': 2, 'message': '과부하'},))
    s.expect(15, drive='정지', reason='motor_error', anomaly='tilt').voice(must=['motor_error'])
    s = add(Sc('X06', '겹침', '사람 3명 옆을 지나다 사람 2명에 막힘', 45))
    run_task(s, rem=60).move(0, 15, (12, 10), (20, 10), rem=(68, 60)).at(0, det='persons3')
    s.stop(15, det='persons2', lidar_f=0.6).move(35, 45, (20, 10), (24, 10), rem=(60, 56)).at(35, det='empty', lidar_f=8.0)
    s.expect(10, drive='이동', people=3).expect(25, drive='정지', what='사람', people=2).voice(must=['obstacle_stop'], text={'obstacle_stop': '비켜'})
    s = add(Sc('X07', '겹침', '비상정지 + 배터리 위험 17% + 사람 0.9m', 30))
    run_task(s, rem=60).at(0, pct=17.0).move(0, 5, (18, 10), (20, 10), rem=(62, 60)).at(3, det='person_near').stop(5, estop=True)
    s.expect(12, drive='정지', reason='emergency', level='위험', people=1).voice(must=['estop'])
    s = add(Sc('X08', '겹침', '키오스크 70초 막힘 + 배터리 33% + 예정 넘김', 80))
    run_task(s, task='박스 운반', dest='2번 컨베이어', rem=30, planned=20).at(0, pct=33.0).move(0, 5, (28, 20), (30, 20), rem=(32, 30))
    s.stop(5, det='reg_kiosk', lidar_f=0.7).at(20, vlm='kiosk')
    s.expect(60, drive='정지', what='키오스크', level='부족', late=True).voice(must=['obstacle_stop', 'blocked_long'])
    s = add(Sc('X09', '겹침', '리프트 올리는 중 사람이 0.9m로 다가옴', 30, lift=True, robot='HA-AMR-001'))
    s.at(0, x=0, y=0, task='랙 운반', dest='2번 컨베이어', rem=50, mstatus='running').at(5, lift='raising').at(7, det='person_near')
    s.at(18, lift='up').at(22, det='empty')
    s.expect(10, drive='리프트 동작', people=1).voice(must=['lift'])
    s = add(Sc('X10', '겹침', '1번 컨베이어에서 3번 정지 + 배터리 위험', 330))
    run_task(s, task='순회 운반', dest='B동 출고장').at(0, pct=19.5).ramp(0, 330, pct=(19.5, 17.0))
    for k, t in enumerate([20, 150, 280]):
        if k:
            s.move(t - 115, t - 60, (40, 0), (40, 15)).move(t - 60, t, (40, 15), (40, 0))
        else:
            s.move(0, 20, (34, 0), (40, 0))
        s.stop(t, det='obstacle_only', lidar_f=0.7).at(t + 15, det='empty', lidar_f=8.0)
    s.move(295, 330, (40, 0), (40, 12))
    s.expect(285, repeat=3, level='위험').voice(must=['repeat_stop'])
    s = add(Sc('X11', '겹침', '이동 중 기울어짐 11° + 깊이 카메라 경고 + 깊이 무효', 30))
    run_task(s, rem=60).move(0, 30, (10, 10), (25, 10), rem=(70, 55)).at(5, rpy=(0.5, 11.0, 90.0))
    s.at(6, diag=({'name': '깊이 카메라', 'level': 1, 'message': '프레임 늦음'},)).at(7, depth_valid=False)
    s.expect(15, drive='이동', anomaly='tilt').voice(must_not=['obstacle_stop'])
    s = add(Sc('X12', '겹침', '정체 모를 물체 → 사람으로 바뀜 + 예정 넘김', 45))
    run_task(s, task='박스 운반', dest='B동 출고장', rem=40, planned=-200).move(0, 5, (28, 12), (30, 12), rem=(42, 40))
    s.stop(5, det='obstacle_only', lidar_f=0.7).at(15, det='person_near', lidar_f=0.9)
    s.move(30, 45, (30, 12), (35, 13), rem=(40, 35)).at(30, det='empty', lidar_f=8.0)
    s.expect(10, what=None).expect(20, what='사람', late=True).voice(must=['obstacle_stop'], count={'obstacle_stop': 2})

    # ======== 값 빠짐 6 ========
    s = add(Sc('M01', '값 빠짐', '바퀴 RPM 끊김 + RPM 시간 초과', 25))
    run_task(s, rem=60).move(0, 25, (10, 10), (20, 10), rem=(70, 60)).at(10, rpm_timeout=True).gap(10, 25, '/wheel_rpm_')
    s.expect(18, drive='모름', anomaly='rpm_timeout')
    s = add(Sc('M02', '값 빠짐', '정지 신호 토픽 끊김 중 사람 앞 정지', 25))
    run_task(s, rem=60).move(0, 5, (18, 10), (20, 10), rem=(62, 60)).gap(0, 25, '/amr/safety/')
    s.stop(5, det='person_near', lidar_f=0.9)
    s.expect(12, drive='정지', reason='obstacle_front', what='사람', anomaly='sensor_lost').voice(must=['obstacle_stop'])
    s = add(Sc('M03', '값 빠짐', 'AI 결과 없음 중 앞 장애물 정지', 25))
    run_task(s, rem=60).move(0, 5, (18, 10), (20, 10), rem=(62, 60)).gap(0, 25, '/amr/vision/')
    s.stop(5, lidar_f=0.8)
    s.expect(12, drive='정지', reason='obstacle_front', what=None, people='모름').voice(must=['obstacle_stop'])
    s = add(Sc('M04', '값 빠짐', '배터리·운행 정보 없음, 키오스크 정지', 30))
    s.gap(0, 30, '/amr/battery', '/amr/mission').move(0, 5, (28, 20), (30, 20)).stop(5, det='reg_kiosk', lidar_f=0.7)
    s.expect(12, drive='정지', what='키오스크', level='모름').voice(must=['obstacle_stop'])
    s = add(Sc('M05', '값 빠짐', '장소 표 없이 도착', 25, places=False))
    run_task(s, task='박스 운반', dest='1번 컨베이어', rem=4).move(0, 8, (36, 0), (40, 0), rem=(4, 0)).stop(8, cmd='idle', rem=0)
    s.expect(15, drive='대기', location=None).voice(must=['arrive'])
    s = add(Sc('M06', '값 빠짐', '이유 없이 정지 + 깊이 없는 사람', 25))
    run_task(s, rem=60).move(0, 5, (18, 10), (20, 10), rem=(62, 60)).stop(5, det='person_nodepth')
    s.expect(12, drive='정지', reason='unknown', people=1).voice(must_not=['obstacle_stop'])
    return S


CATS = ['정상 주행', '장애물 정지', '오류·비상', '배터리', '리프트', '겹침', '값 빠짐']

if __name__ == '__main__':
    S = build()
    from collections import Counter
    print(len(S), Counter(s.cat for s in S))
