"""사실 정리(규칙, 10Hz). Inputs → facts dict, 그리고 최근 10분 사건 기록.

정지 이유 순서: 비상정지 → 감속정지(장애물 방향) → 앞·뒤 장애물 → 허가 없음 → 모터 오류 → 모름.
값을 모르면 None. 문장 쪽은 None을 '모름'으로 쓴다.
"""
import math

NAMES = {'kiosk': '키오스크', 'black_chair': '검은 의자', 'our_amr': '다른 AMR', 'AMR': '다른 AMR', 'forklift': '지게차',
         'cart': '카트', 'palletjack': '핸드 파렛트', 'person': '사람'}
REASON_KO = {'emergency': '비상정지', 'obstacle_front': '앞 장애물', 'obstacle_rear': '뒤 장애물', 'decel': '감속정지(장애물 위치 모름)',
             'not_authorized': '주행 허가 없음', 'motor_error': '모터 오류', 'unknown': '모름'}
SENSOR_KO = {'lidar_front_m': '라이다 앞 거리', 'lidar_rear_m': '라이다 뒤 거리', 'lidar_obstacle': '라이다 장애물', 'depth_front_m': '깊이 앞 거리',
             'depth_obstacle': '깊이 장애물', 'decel_stopped': '감속정지 신호', 'estop_stopped': '비상정지 신호', 'rpm_left': '왼쪽 바퀴 RPM',
             'rpm_right': '오른쪽 바퀴 RPM', 'motion_authorized': '주행 허가', 'motor_state': '모터 상태', 'drive_command': 'ACS 주행 명령',
             'rpm_timeout': 'RPM 시간 초과 신호', 'depth_valid': '깊이 유효 신호', 'imu_rpy': 'IMU', 'battery': '배터리', 'mission': '운행 정보',
             'pose': '현재 위치', 'lift': '리프트 상태'}
LIFT_KO = {'down': '내림', 'up': '올림', 'raising': '올리는 중', 'lowering': '내리는 중', 'error': '오류'}


def _round_rem(m):
    """남은 거리: 20m 넘으면 10m 단위(문장이 1m마다 바뀌지 않게), 아니면 1m 단위."""
    if m is None:
        return None
    return int(round(m / 10.0) * 10) if m > 20 else int(round(m))


def clock(t, start_hms=(14, 0, 0)):
    s = int(start_hms[0] * 3600 + start_hms[1] * 60 + start_hms[2] + t)
    return f'{s // 3600 % 24:02d}:{s // 60 % 60:02d}:{s % 60:02d}'


class FactBuilder:
    def __init__(self, cfg, lift_present=False, places=True):
        self.cfg = cfg
        self.lift_present = lift_present
        self.places = cfg['places']['table'] if places else None
        self.zero_since = None
        self.drive = None
        self.stop_since = None
        self.level = None
        self.events = []
        self.prev = None

    # --- 작은 판단들 ---
    def _place(self, pose):
        if not self.places or not pose:
            return None
        best = min(self.places, key=lambda p: math.hypot(p['x'] - pose['x'], p['y'] - pose['y']))
        return best['name'] if math.hypot(best['x'] - pose['x'], best['y'] - pose['y']) <= self.cfg['places']['radius_m'] else None

    def _battery_level(self, pct):
        b = self.cfg['battery']
        raw = '정상' if pct >= b['low_pct'] else ('부족' if pct >= b['critical_pct'] else '위험')
        if self.level is None or raw == self.level:
            return raw
        # 경계에서 흔들림 막기: 단계를 올릴 때만 hysteresis 만큼 더 넘어야 바꾼다.
        order = ['위험', '부족', '정상']
        if order.index(raw) > order.index(self.level):
            edge = b['critical_pct'] if self.level == '위험' else b['low_pct']
            return raw if pct >= edge + b['hysteresis_pct'] else self.level
        return raw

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
        d, dist, src = min(cand, key=lambda c: c[1])
        return {'dir': d, 'dist_m': round(dist, 1), 'src': src, 'what': None, 'what_src': None}

    def _identify(self, ob, dets):
        """앞 장애물의 정체를 AI 결과로. 사람 > 등록 이름 > YOLO 종류. 뒤는 카메라가 없어 모름."""
        if ob is None or ob['dir'] != 'front':
            return
        if dets is None:
            ob['what_src'] = 'AI 결과 없음'
            return
        o = self.cfg['obstacle']
        hits = [d for d in dets if d['dist_m'] is not None and abs(d['dist_m'] - ob['dist_m']) <= o['ai_match_m'] and abs(d['x_m']) <= o['ai_lateral_m']]
        for test, src in ((lambda d: d['cls'] == 'person', 'YOLO'), (lambda d: d['cls'] == 'registered', '등록 물체'),
                          (lambda d: d['cls'] in NAMES, 'YOLO')):
            m = [d for d in hits if test(d)]
            if m:
                d = min(m, key=lambda d: d['dist_m'])
                ob['what'] = NAMES.get(d['name'] or d['cls'], d['name'] or d['cls'])
                ob['what_src'] = src
                return

    # --- 한 번 계산 ---
    def build(self, inp, now):
        c = self.cfg
        g = lambda k: inp.get(k, now)
        rl, rr = g('rpm_left'), g('rpm_right')
        bat = g('battery')
        lift = g('lift') if self.lift_present else None
        mission = g('mission')
        estop, decel, auth, motor = g('estop_stopped'), g('decel_stopped'), g('motion_authorized'), g('motor_state')
        cmd = g('drive_command')
        ob = self._obstacle(g)
        dets = g('detections')
        self._identify(ob, dets)
        motor_err = isinstance(motor, str) and motor.startswith('error')
        # 주행 상태
        if rl is None or rr is None:
            drive = '모름'
            self.zero_since = None
        elif max(abs(rl), abs(rr)) > c['drive']['rpm_moving']:
            drive = '이동'
            self.zero_since = None
        else:
            self.zero_since = now if self.zero_since is None else self.zero_since
            if now - self.zero_since < c['drive']['rpm_zero_hold_s'] and self.drive == '이동':
                drive = '이동'
            elif bat and bat.get('charging'):
                drive = '충전'
            elif lift in ('raising', 'lowering'):
                drive = '리프트 동작'
            elif estop or decel or ob or auth is False or motor_err or (cmd == 'go' and mission and mission.get('remaining_m', 0) > 0.5):
                drive = '정지'
            else:
                drive = '대기'
        # 정지 이유
        reason = None
        if drive == '정지':
            if estop:
                reason = 'emergency'
            elif decel:
                reason = ('obstacle_' + ob['dir']) if ob else 'decel'
            elif ob:
                reason = 'obstacle_' + ob['dir']
            elif auth is False:
                reason = 'not_authorized'
            elif motor_err:
                reason = 'motor_error'
            else:
                reason = 'unknown'
        if drive == '정지':
            self.stop_since = now if self.drive != '정지' or self.stop_since is None else self.stop_since
        else:
            self.stop_since = None
        # 사람
        people = None
        if dets is not None:
            ps = [d for d in dets if d['cls'] == 'person']
            ds = [d['dist_m'] for d in ps if d['dist_m'] is not None]
            people = {'count': len(ps), 'nearest_m': round(min(ds), 1) if ds else None}
        # 배터리
        battery = None
        if bat and bat.get('percent') is not None:
            self.level = self._battery_level(bat['percent'])
            battery = {'pct': int(math.floor(bat['percent'])), 'level': self.level, 'charging': bool(bat.get('charging'))}
        # 진행
        progress = None
        if mission:
            progress = {'task': mission.get('task'), 'destination': mission.get('destination'), 'status': mission.get('status'),
                        'remaining_m': _round_rem(mission.get('remaining_m')),
                        'late_min': None}
            pa = mission.get('planned_arrival_s')
            if pa is not None and (mission.get('remaining_m') or 0) > 0.5 and now > pa:
                progress['late_min'] = max(1, int((now - pa) // 60))
        pose = g('pose')
        place = self._place(pose)
        # 이상
        anomalies = []
        for k in inp.missing(now):
            anomalies.append({'kind': 'sensor_lost', 'what': SENSOR_KO.get(k, k)})
        if g('rpm_timeout'):
            anomalies.append({'kind': 'rpm_timeout', 'what': 'RPM 토픽 시간 초과'})
        if g('depth_valid') is False:
            anomalies.append({'kind': 'depth_invalid', 'what': '깊이 값 무효'})
        if motor_err:
            anomalies.append({'kind': 'motor_error', 'what': '모터 ' + motor.split(':', 1)[-1].strip()})
        for d in g('diagnostics') or []:
            if d.get('level', 0) >= 1:
                anomalies.append({'kind': 'diag', 'what': f"{d['name']} {'오류' if d['level'] >= 2 else '경고'}: {d.get('message', '')}".strip()})
        rpy = g('imu_rpy')
        tilt = None
        if rpy is not None:
            r, p = rpy[0], rpy[1]
            if c['imu_unit'] == 'rad':
                r, p = math.degrees(r), math.degrees(p)
            tilt = round(max(abs(r), abs(p)), 1)
            if tilt >= c['tilt_deg']:
                anomalies.append({'kind': 'tilt', 'what': f'기울어짐 {tilt}°'})
        f = {
            't': now, 'clock': clock(now), 'drive': drive,
            'stopped_s': None if self.stop_since is None else int(now - self.stop_since),
            'stop_reason': reason, 'obstacle': ob, 'people': people, 'battery': battery, 'progress': progress,
            'location': place, 'pose': pose, 'lift': lift, 'lift_present': self.lift_present, 'anomalies': anomalies,
            'vlm_text': (g('vlm_text') or {}).get('ko'), 'vlm_text_en': (g('vlm_text') or {}).get('en'), 'tilt_deg': tilt,
        }
        self._events(f)
        f['events'] = [e for e in self.events if now - e['t'] <= c['events']['window_s']]
        f['stop_repeat'] = self._repeat(f)
        self.drive = drive
        self.prev = f
        return f

    # --- 사건 기록 ---
    def _add(self, f, kind, detail):
        self.events.append({'t': f['t'], 'clock': f['clock'], 'kind': kind, 'detail': detail, 'place': f['location'], 'pose': f['pose']})

    def _events(self, f):
        p = self.prev
        if p is None:
            if f['battery'] and f['battery']['level'] != '정상':
                self._add(f, 'battery', f"배터리 {f['battery']['level']} {f['battery']['pct']}%")
            return
        if f['drive'] == '정지' and p['drive'] != '정지':
            what = f['obstacle']['what'] if f['obstacle'] and f['obstacle']['what'] else None
            self._add(f, 'stop', REASON_KO[f['stop_reason']] + (f'({what})' if what else ''))
        if f['drive'] == '정지' and p['drive'] == '정지' and f['stop_reason'] != p['stop_reason']:
            self.events[-1]['detail'] = REASON_KO[f['stop_reason']]  # 같은 정지 안에서 이유가 정해짐
        if f['drive'] == '이동' and p['drive'] in ('정지', '대기', '충전', '리프트 동작'):
            self._add(f, 'start', '출발')
        pr, pp = f['progress'], p['progress']
        if pr and pp:
            if pr['task'] and pr['task'] != pp['task']:
                self._add(f, 'task_start', f"작업 시작: {pr['task']}")
            if pr['status'] == 'done' and pp['status'] != 'done':
                self._add(f, 'task_done', f"작업 완료: {pr['task']}")
            if (pr['remaining_m'] is not None and pr['remaining_m'] <= 0.5 and (pp['remaining_m'] or 0) > 0.5):
                self._add(f, 'arrive', f"도착: {pr['destination'] or '목적지'}")
        elif pr and not pp and pr['task']:
            self._add(f, 'task_start', f"작업 시작: {pr['task']}")
        if f['battery'] and p['battery'] and f['battery']['level'] != p['battery']['level']:
            self._add(f, 'battery', f"배터리 {f['battery']['level']} {f['battery']['pct']}%")
        if f['battery'] and p['battery'] and f['battery']['charging'] != p['battery']['charging']:
            self._add(f, 'charge', '충전 시작' if f['battery']['charging'] else '충전 끝')
        if f['lift_present'] and f['lift'] != p['lift'] and f['lift'] in ('raising', 'lowering', 'error'):
            self._add(f, 'lift' if f['lift'] != 'error' else 'error', '리프트 ' + LIFT_KO[f['lift']])
        old = {(a['kind'], a['what']) for a in p['anomalies']}
        for a in f['anomalies']:
            if (a['kind'], a['what']) not in old and a['kind'] in ('motor_error', 'diag', 'tilt', 'rpm_timeout', 'sensor_lost', 'depth_invalid'):
                self._add(f, 'error', a['what'])
        if f['stop_reason'] == 'emergency' and p['stop_reason'] != 'emergency':
            self._add(f, 'error', '비상정지')

    def _repeat(self, f):
        """최근 10분 안에 지금 정지 장소에서 멈춘 횟수. 장소 이름이 없으면 좌표 1.5m 안."""
        if f['drive'] != '정지':
            return None
        stops = [e for e in f['events'] if e['kind'] == 'stop']
        if not stops:
            return None
        cur = stops[-1]
        same = []
        for e in stops:
            if cur['place'] and e['place']:
                ok = e['place'] == cur['place']
            elif cur['pose'] and e['pose']:
                ok = math.hypot(e['pose']['x'] - cur['pose']['x'], e['pose']['y'] - cur['pose']['y']) <= self.cfg['events']['same_place_m']
            else:
                ok = False
            if ok:
                same.append(e)
        return {'count': len(same), 'place': cur['place'], 'details': [e['detail'] for e in same], 'clocks': [e['clock'][:5] for e in same]}
