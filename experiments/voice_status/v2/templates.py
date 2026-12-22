"""v2 틀 문장. 영어가 기준, 한국어는 같은 뜻으로 직접 옮긴 것(번역 모델 아님). 모두 완전한 문장.

control(f, lang): 관제 2문장 이내. public(kind, f, lang): 주변 1문장.
"""

WHAT_KO = {'person': '사람', 'kiosk': '키오스크', 'black chair': '검은 의자', 'another AMR': '다른 AMR', 'forklift': '지게차',
           'cart': '카트', 'pallet jack': '핸드 파렛트'}
LEVEL_EN = {'정상': 'normal', '부족': 'low', '위험': 'critical'}


def josa(word, a, b):
    ch = word[-1]
    if '가' <= ch <= '힣':
        return word + (a if (ord(ch) - 0xAC00) % 28 else b)
    return word + b


def _goal(f, lang):
    r = f['route']
    if r and r['final_name']:
        return r['final_name'] if lang == 'ko' else r['final_name']
    return '최종 목적지' if lang == 'ko' else 'the final goal'


def _rem(f, lang):
    r = f['route']
    if not r or r['remaining_m'] is None:
        return ''
    straight = r['remaining_src'] == 'straight line'
    wp = ''
    if r['n_wp'] and r['wp_left'] == 0:
        wp = '(경유지 모두 지남)' if lang == 'ko' else ', with all waypoints passed'
    elif r['n_wp']:
        wp = (f"(경유지 {r['n_wp']}곳 중 {r['wp_left']}곳 남음)" if lang == 'ko' else
              f", with {r['wp_left']} of {r['n_wp']} waypoints left")
    if r['remaining_m'] < 1:
        return ' 1m 안 남았습니다' + wp if lang == 'ko' else ' less than 1 m away' + wp
    if lang == 'ko':
        return f" 약 {r['remaining_m']}m{' (직선)' if straight else ''} 남았습니다{wp}"
    return f" about {r['remaining_m']} m{' (straight line)' if straight else ''} away{wp}"


def _ob(f, lang):
    ob = f['obstacle'] or {'dir': 'front', 'dist_m': None, 'what': None}
    what = ob['what']
    side = ('앞' if ob['dir'] == 'front' else '뒤') if lang == 'ko' else ('ahead' if ob['dir'] == 'front' else 'behind')
    d = f" {ob['dist_m']}m" if ob['dist_m'] is not None else ''
    if lang == 'ko':
        return f"{side}{d}의 {WHAT_KO.get(what, '장애물') if what else '장애물'}"
    return f"{'a ' + what if what and what != 'another AMR' else (what or 'an obstacle')}{(' ' + str(ob['dist_m']) + ' m') if ob['dist_m'] is not None else ''} {side}"


def _reason(f, lang):
    r = f['reason']
    if lang == 'ko':
        return {'estop': '비상정지', 'motor_fault': f"모터 오류({f['motor_fault']})", 'loc_lost': f"위치 잃음({f['loc']})",
                'safety_stop': f"안전 구역 정지({f['safety_zone'] or '구역 이름 없음'})", 'path_brake': '경로 제동',
                'obstacle_front': _ob(f, lang), 'obstacle_rear': _ob(f, lang), 'hold': '주행 보류',
                'stale_cmd': '오래된 속도 명령', 'cmd_invalid': '주행 명령 이상(명령이 잘못되었거나 끊김)',
                'fault_rpm': '바퀴 속도 명령 끊김', 'fault_velocity': '속도 명령 끊김', 'fault_exit': '주행 프로그램 종료', 'fault_pending': '주행 문제',
                'unknown': '원인 모름'}[r]
    return {'estop': 'an emergency stop', 'motor_fault': f"a motor fault ({f['motor_fault']})", 'loc_lost': f"lost localization ({f['loc']})",
            'safety_stop': f"a safety zone stop ({f['safety_zone'] or 'zone name unknown'})", 'path_brake': 'the path brake',
            'obstacle_front': _ob(f, lang), 'obstacle_rear': _ob(f, lang), 'hold': 'a drive hold',
            'stale_cmd': 'a stale velocity command', 'cmd_invalid': 'an invalid or expired drive command',
            'fault_rpm': 'lost wheel speed commands', 'fault_velocity': 'lost velocity commands', 'fault_exit': 'the drive program shutting down',
            'fault_pending': 'a drive problem', 'unknown': None}[r]


def control(f, lang='en'):
    s1 = _state(f, lang)
    s2 = _second(f, lang)
    return s1 + (' ' + s2 if s2 else '')


def _state(f, lang):
    d = f['drive']
    ko = lang == 'ko'
    if d == 'moving':
        if ko:
            return f"{_goal(f, lang)}까지 주행 중이며{_rem(f, lang)}." if _rem(f, lang) else f"{_goal(f, lang)}까지 주행 중입니다."
        return (f"The robot is driving to {_goal(f, lang)},{_rem(f, lang) or ' distance unknown'}.").replace(',.', '.')
    if d == 'rotating':
        return '로봇이 제자리에서 회전 중입니다.' if ko else 'The robot is rotating in place.'
    if d == 'planning':
        return '로봇이 경로를 계산 중입니다.' if ko else 'The robot is planning a path.'
    if d == 'replanning':
        n = f['replans_10min']
        return (f'로봇이 경로를 재계획하고 있습니다(10분 안에 {n}번째 재계획).' if ko else f'The robot is replanning its path (replan {n} in the last 10 minutes).')
    if d == 'stopped':
        s = f['stopped_s'] or 0
        why = _reason(f, lang)
        if ko:
            when = f"{s}초째 멈춰 있습니다" if s else '방금 멈췄습니다'
            return f"로봇이 {why} 때문에 {when}." if f['reason'] != 'unknown' else (f"로봇이 {s}초째 멈춰 있고 원인은 모릅니다." if s else '로봇이 방금 멈췄고 원인은 모릅니다.')
        if not s:
            return f"The robot has just stopped because of {why}." if why else 'The robot has just stopped, cause unknown.'
        return f"The robot has been stopped for {s} s because of {why}." if why else f"The robot has been stopped for {s} s, cause unknown."
    if d == 'recovering':
        r = f['recovery']
        if r['kind'] == 'backup':
            dm = r['dist_m'] if r['dist_m'] else None
            x = f" {dm}m" if dm else ''
            return (f'로봇이 빠져나오려고 뒤로{x} 물러나는 중입니다.' if ko else f"The robot is backing up to recover{(' and has moved ' + str(dm) + ' m') if dm else ''}.")
        if r['kind'] == 'spin':
            return f"로봇이 빠져나오려고 제자리에서 {r['deg']}° 돌았습니다." if ko else f"The robot is rotating in place to recover and has turned {r['deg']}°."
        return f"로봇이 빠져나오려고 기다리는 중이며 {r['left_s']}초 남았습니다." if ko else f"The robot is waiting to recover, with {r['left_s']} s left."
    if d == 'idle':
        return ('로봇이 대기 중이며 센서가 쉬고 있습니다.' if f['asleep'] else '로봇이 대기 중입니다.') if ko else \
            ('The robot is idle and its sensors are asleep.' if f['asleep'] else 'The robot is idle.')
    if d == 'arrived':
        return f"로봇이 {_goal(f, lang)}에 도착했습니다." if ko else f"The robot has arrived at {_goal(f, lang)}."
    if d == 'canceled':
        return '주행이 취소되어 로봇이 멈췄습니다.' if ko else 'The drive was canceled and the robot has stopped.'
    if d == 'failed':
        return f"경로를 찾지 못해 주행이 실패했습니다({f['path_fail']})." if ko else f"The drive failed because no path was found ({f['path_fail']})."
    if d == 'charging':
        b = f['battery']
        return (f"로봇이 충전 중이며 배터리는 {b['pct']}%입니다." if b else '로봇이 충전 중입니다.') if ko else \
            (f"The robot is charging and the battery is at {b['pct']}%." if b else 'The robot is charging.')
    if d == 'lift':
        up = f['lift'] == 'raising'
        return ('로봇이 리프트를 올리는 중입니다.' if up else '로봇이 리프트를 내리는 중입니다.') if ko else \
            ('The robot is raising its lift.' if up else 'The robot is lowering its lift.')
    return '바퀴와 주행 단계 정보가 없어 주행 상태를 모릅니다.' if ko else 'The drive state is unknown because wheel and route data are missing.'


NOTE_KO = {'path_fail': '경로 실패', 'loc_lost': '위치 잃음', 'loc_regained': '위치를 되찾음', 'sleep': '도착 후 센서 휴면',
           'wake': '센서 깨어남', 'node_down': '노드 꺼짐', 'node_up': '노드 다시 켜짐', 'request_rejected': '주행 요청 거절',
           'goal_changed': '최종 목적지 바뀜', 'canceled': '주행 취소', 'waypoint': '경유지 통과', 'recovery_end': '복구 끝'}
NOTE_EN = {'path_fail': 'the path failed', 'loc_lost': 'localization was lost', 'loc_regained': 'localization was regained',
           'sleep': 'the sensors went to sleep after arrival', 'wake': 'the sensors woke up', 'node_down': 'a node went down',
           'node_up': 'a node came back', 'request_rejected': 'a drive request was rejected', 'goal_changed': 'the final goal changed',
           'canceled': 'the drive was canceled', 'waypoint': 'a waypoint was passed', 'recovery_end': 'the recovery finished'}


SIG_EN = {'pose': 'position', 'route_status': 'drive phase', 'motor': 'motor state', 'encoder': 'wheel encoder',
          'loc_status': 'localization status', 'battery': 'battery', 'lidar_front_m': 'front lidar', 'estop_stopped': 'safety stop',
          'lift': 'lift state', 'depth_valid': 'depth camera'}
SIG_KO = {'pose': '위치', 'route_status': '주행 단계', 'motor': '모터 상태', 'encoder': '바퀴 엔코더', 'loc_status': '위치 상태',
          'battery': '배터리', 'lidar_front_m': '앞 라이다', 'estop_stopped': '안전 정지', 'lift': '리프트 상태',
          'depth_valid': '깊이 카메라'}


def _second(f, lang):
    ko = lang == 'ko'
    items = []
    if f['motor_fault'] and f['reason'] != 'motor_fault':
        items.append(f"모터 오류({f['motor_fault']})" if ko else f"there is a motor fault ({f['motor_fault']})")
    if f['motor_warn'] >= 3:
        items.append(f"모터 경고 {f['motor_warn']}건 누적" if ko else f"{f['motor_warn']} motor warnings have built up")
    if f['loc_lost'] and f['reason'] != 'loc_lost':
        items.append(f"위치 잃음({f['loc']})" if ko else f"localization is lost ({f['loc']})")
    for a in f['anomalies']:
        if a['kind'] == 'node_down':
            items.append(a['what'].replace(' node down', ' 노드 꺼짐') if ko else a['what'].replace('node down', 'node is down'))
    rq = [e for e in f['recent'] if e['kind'] == 'request_rejected']
    if rq:
        items.append(f"주행 요청 거절({f['request_message'] or '사유 없음'})" if ko else f"the drive request was rejected ({f['request_message'] or 'no reason given'})")
    if f['replans_10min'] >= 3 and f['drive'] != 'replanning':
        items.append(f"10분 안에 재계획 {f['replans_10min']}번" if ko else f"the path was replanned {f['replans_10min']} times in 10 minutes")
    rp = f['stop_repeat']
    if rp and rp['count'] >= 3:
        items.append(f"10분 안에 같은 곳 정지 {rp['count']}번" if ko else f"it stopped {rp['count']} times at the same spot in 10 minutes")
    b = f['battery']
    if b and b['level'] != '정상' and f['drive'] != 'charging':
        items.append(f"배터리 {b['level']}({b['pct']}%)" if ko else f"the battery is {LEVEL_EN[b['level']]} ({b['pct']}%)")
    for a in f['anomalies']:
        if a['kind'] in ('tilt', 'diag', 'rpm_timeout', 'depth_invalid'):
            items.append(('the robot reports ' + a['what']) if not ko else a['what'].replace('tilt', '기울어짐').replace('warning', '경고').replace('error', '오류')
                         .replace('RPM topic timeout', 'RPM 시간 초과').replace('depth invalid', '깊이 무효'))
    lost = [a['what'] for a in f['anomalies'] if a['kind'] == 'sensor_lost']
    if lost:
        items.append(f"{'·'.join(SIG_KO.get(x, x) for x in lost)} 신호 끊김" if ko else f"the {', '.join(SIG_EN.get(x, x) for x in lost)} signal is lost")
    down = any(a['kind'] == 'node_down' for a in f['anomalies'])
    for e in reversed(f['recent']):
        if (e['kind'] == 'node_down' and down) or (e['kind'] == 'loc_lost' and f['loc_lost']):
            continue
        if e['kind'] == 'canceled' and f['drive'] == 'canceled':
            continue  # 12/21 ⑦: 상태 문장이 이미 취소를 말함
        if e['kind'] not in ('request_rejected',) and e['kind'] in NOTE_KO:
            items.append(NOTE_KO[e['kind']] if ko else NOTE_EN[e['kind']])
            break
    if f['vlm_text'] and f['drive'] == 'stopped' and (f['stopped_s'] or 0) >= 30:
        items.append('VLM 설명 있음' if ko else 'a VLM description is available')
    p = f['people']
    if p and p['count'] and len(items) < 2:
        items.append((f"주변 사람 {p['count']}명" + (f"(가장 가까운 사람 {p['nearest_m']}m)" if p['nearest_m'] is not None else '')) if ko else
                     (f"{p['count']} {'person is' if p['count'] == 1 else 'people are'} nearby" + (f", the nearest at {p['nearest_m']} m" if p['nearest_m'] is not None else '')))
    if not items:
        return ''
    items = items[:2]
    if ko:
        return '참고: ' + ', '.join(items) + '.'
    s = ' and '.join(items)
    return 'Also, ' + s + '.'


def public(kind, f, lang='en'):
    ko = lang == 'ko'
    ob = f['obstacle']
    if kind == 'estop':
        return '비상정지 중이니 로봇에서 떨어져 주세요.' if ko else 'The robot is in emergency stop, please keep away from it.'
    if kind == 'motor_fault':
        # 12/15: 고장 신호만으로는 멈췄는지 모름(CAN 고장 중에도 계속 움직인 일이 있음) → "멈췄다"고 말하지 않음
        return '모터 오류가 생겼으니 로봇에서 떨어져 주세요.' if ko else 'The robot has a motor fault, please keep away from it.'
    if kind == 'backup':
        return '로봇이 뒤로 움직이니 비켜 서 주세요.' if ko else 'The robot is moving backward, please stand clear.'
    if kind == 'obstacle_stop':
        rear = ob and ob['dir'] == 'rear'
        if ob and ob['what'] == 'person':
            return (f"{'뒤' if rear else '앞'}에 사람이 있어 멈췄으니 길을 비켜 주세요." if ko else
                    f"The robot has stopped for a person {'behind' if rear else 'in front'}, please step aside.")
        if ob and ob['what']:
            return (f"앞에 {josa(WHAT_KO.get(ob['what'], ob['what']), '이', '가')} 있어 멈췄으니 치워 주세요." if ko else
                    f"The robot has stopped for {'a ' if ob['what'] != 'another AMR' else ''}{ob['what']} in front, please clear the path.")
        if f['reason'] == 'safety_stop':
            return '로봇 가까이에 사람이 있어 멈췄으니 떨어져 주세요.' if ko else 'The robot has stopped because someone is too close, please step back.'
        return (f"{'뒤' if rear else '앞'}에 장애물이 있어 멈췄으니 길을 비워 주세요." if ko else
                f"The robot has stopped for an obstacle {'behind' if rear else 'in front'}, please clear the path.")
    if kind == 'fault_stop':  # 12/21 주행 중 고장 정지(RPM·속도 입력 끊김, 주행 프로그램 종료), 끊어 말하기면 "문제가 생겨 멈췄습니다. 가까이 오지 마세요."
        return '로봇이 문제가 생겨 멈췄으니 가까이 오지 마세요.' if ko else 'The robot stopped because of a problem, please keep away.'
    if kind == 'cancel':  # 12/21 ⑧ 자율주행 취소로 멈춤(끊어 말하기면 "주행을 멈춥니다.")
        return '로봇이 주행을 멈춥니다.' if ko else 'The robot is stopping its drive.'
    if kind == 'rotate':  # 12/16 map_ /mapex/rotation_path_guard rotating
        return '로봇이 제자리에서 도니 떨어져 주세요.' if ko else 'The robot is turning in place, please keep clear.'
    if kind == 'start':
        return '로봇이 출발하니 주의해 주세요.' if ko else 'The robot is starting to move, please watch out.'
    if kind == 'arrive':
        return '로봇이 목적지에 도착했습니다.' if ko else 'The robot has arrived at its destination.'
    if kind == 'lift':
        if f['lift'] == 'raising':
            return '리프트를 올리니 가까이 오지 마세요.' if ko else 'The lift is going up, please keep away.'
        if f['lift'] == 'lowering':
            return '리프트를 내리니 가까이 오지 마세요.' if ko else 'The lift is going down, please keep away.'
        return '리프트에 이상이 있으니 가까이 오지 마세요.' if ko else 'The lift has a problem, please keep away.'
    return '로봇이 움직이니 주의해 주세요.' if ko else 'The robot is moving, please watch out.'
