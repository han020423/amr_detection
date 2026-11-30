"""틀 문장. 주변 사람용(1문장, 할 일 위주)과 관제용(2문장 이내, 원인과 숫자). 사실에 있는 값만 넣는다."""
from facts import LIFT_KO, REASON_KO


def josa(word, a, b):
    """받침 있으면 a, 없으면 b (이/가, 을/를, 으로/로)."""
    ch = word[-1]
    if '가' <= ch <= '힣':
        jong = (ord(ch) - 0xAC00) % 28
        if a == '으로':
            return word + ('로' if jong in (0, 8) else '으로')
        return word + (a if jong else b)
    if ch.isdigit():
        return word + (a if ch in '0136789' else b) if a != '으로' else word + ('로' if ch in '2459' else '으로')
    return word + b


def _what(ob):
    if ob is None:
        return '장애물'
    return ob['what'] or ('물체' if ob['dir'] == 'front' else '장애물')


def _dir(ob):
    return '앞' if ob and ob['dir'] == 'front' else '뒤'


# ---------- 관제용 ----------
def control(f):
    s1 = _control_state(f)
    s2 = _control_second(f)
    return s1 + (' ' + s2 if s2 else '')


def _control_state(f):
    d = f['drive']
    pr = f['progress'] or {}
    at = f"{f['location']}에서 " if f['location'] else ''
    if d == '이동':
        if pr.get('destination'):
            rem = f", 남은 거리 {pr['remaining_m']}m" if pr.get('remaining_m') is not None else ''
            return f"{josa(pr['destination'], '으로', '로')} 이동 중입니다{rem}."
        return '이동 중입니다.'
    if d == '정지':
        r = f['stop_reason']
        sec = f" 정지 {f['stopped_s']}초째입니다." if f['stopped_s'] else ' 정지했습니다.'
        if r == 'emergency':
            return f'{at}비상정지 상태입니다.'
        if r in ('obstacle_front', 'obstacle_rear'):
            ob = f['obstacle']
            return f"{at}{_dir(ob)} {ob['dist_m']}m {_what(ob)} 때문에{sec}"
        if r == 'decel':
            return f'{at}장애물 감속정지{sec}'
        if r == 'not_authorized':
            return f'{at}주행 허가가 없어{sec}'
        if r == 'motor_error':
            return f'{at}모터 오류로{sec}'
        return f'{at}원인 확인 중,{sec}'
    if d == '대기':
        return f'{at}대기 중입니다.'
    if d == '충전':
        b = f['battery']
        return f"{at}충전 중입니다(배터리 {b['pct']}%)." if b else f'{at}충전 중입니다.'
    if d == '리프트 동작':
        return f"{at}리프트를 {'올리는' if f['lift'] == 'raising' else '내리는'} 중입니다." if f['lift'] in ('raising', 'lowering') else f'{at}리프트 동작 중입니다.'
    return '주행 상태를 알 수 없습니다(바퀴 RPM 없음).'


def _control_second(f):
    parts = []
    an = f['anomalies']
    order = ['motor_error', 'tilt', 'diag', 'rpm_timeout', 'depth_invalid', 'sensor_lost']
    an = sorted(an, key=lambda a: order.index(a['kind']) if a['kind'] in order else 9)
    if an and not (f['stop_reason'] == 'motor_error' and len(an) == 1):
        lost = [a['what'] for a in an if a['kind'] == 'sensor_lost']
        other = [a['what'] for a in an if a['kind'] != 'sensor_lost']
        txt = other[:2] + ([f"{'·'.join(lost[:3])} 끊김"] if lost else [])
        parts.append('이상: ' + '·'.join(txt[:2]))
    b = f['battery']
    if b and b['level'] != '정상' and f['drive'] != '충전':
        parts.append(f"배터리 {b['level']}({b['pct']}%)")
    rp = f['stop_repeat']
    if rp and rp['count'] >= 3:
        parts.append(f"10분 안에 같은 곳 정지 {rp['count']}번")
    pr = f['progress']
    if pr and pr.get('late_min'):
        parts.append(f"예정보다 {pr['late_min']}분 늦음")
    p = f['people']
    if p and p['count'] and len(parts) < 2:
        near = f"(가장 가까운 사람 {p['nearest_m']}m)" if p['nearest_m'] is not None else ''
        parts.append(f"주변 사람 {p['count']}명{near}")
    if not parts and b and f['drive'] != '충전':
        parts.append(f"배터리 {b['pct']}%")
    return ', '.join(parts[:2]) + '.' if parts else ''


# ---------- 주변 사람용 (사건별) ----------
def public(kind, f, detail=None):
    ob = f['obstacle']
    pr = f['progress'] or {}
    if kind == 'estop':
        return '비상정지 중이니 로봇에서 떨어져 주세요.'
    if kind == 'motor_error':
        return '로봇 고장으로 멈췄으니 가까이 오지 마세요.'
    if kind == 'obstacle_stop':
        if ob and ob['what'] == '사람':
            return f'{_dir(ob)}에 사람이 있어 멈췄으니 길을 비켜 주세요.'
        if ob and ob['what']:
            return f"{_dir(ob)}에 {josa(ob['what'], '이', '가')} 있어 멈췄으니 치워 주세요."
        return f'{_dir(ob)}에 장애물이 있어 멈췄으니 길을 비워 주세요.'
    if kind == 'blocked_long':
        return '길이 막혀 계속 멈춰 있으니 길을 비워 주세요.'
    if kind == 'battery':
        lv = f['battery']['level'] if f['battery'] else None
        return {'정상': '배터리가 정상으로 돌아왔습니다.', '부족': '로봇 배터리가 부족합니다.', '위험': '로봇 배터리가 매우 부족합니다.'}.get(lv, '배터리 상태가 바뀌었습니다.')
    if kind == 'start':
        return '로봇이 출발하니 주의해 주세요.'
    if kind == 'arrive':
        return f"{josa(pr['destination'], '에', '에')} 도착했습니다." if pr.get('destination') else '목적지에 도착했습니다.'
    if kind == 'task_start':
        return '작업을 시작합니다.'
    if kind == 'task_done':
        return '작업을 마쳤습니다.'
    if kind == 'lift':
        if f['lift'] == 'raising':
            return '리프트를 올리니 가까이 오지 마세요.'
        if f['lift'] == 'lowering':
            return '리프트를 내리니 가까이 오지 마세요.'
        return '리프트에 이상이 있으니 가까이 오지 마세요.'
    if kind == 'repeat_stop':
        return '이곳에서 자주 멈추니 통로를 비워 주세요.'
    return '로봇이 움직이니 주의해 주세요.'
