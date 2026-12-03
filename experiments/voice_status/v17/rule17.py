"""v17 R1: 규칙(알고리즘)으로 잘 만든 상태 안내 문장. LLM과 같은 사실 글(v8 표현)을 읽어 문장을 조립한다.
다듬기 표본(TUNE8·TUNE15)만 보고 만들었다(시험 표본은 보지 않음). 다듬기 표본에 없는 줄·사건은 일반 규칙(사건 글 그대로)으로 처리.
우선순위(관제): 상태·원인 → 장애물/사람 → 남은 거리·경유지 → 배터리 low/critical → 리프트 → 고장 → 지금 상태를 설명하는 최근 사건.
관제는 최대 두 문장: 1) 상태·원인·장애물·거리·경유지  2) 배터리·리프트·고장·최근 사건.
다듬기 1회(다듬기 표본으로만): 쉼표·with 겹침, 단수형, 0 m 말 안 함(리프트 동작), 대기면 "at the final goal", "once".
"""
import re

# ---------- 사실 글 읽기 ----------
EV_RE = re.compile(r'Event (\d+) (s|min) ago: (.*)$')


def parse(facts):
    d = {'events': []}
    for l in facts.split('\n'):
        if l.startswith('[Facts]') or not l.strip():
            continue
        m = EV_RE.match(l)
        if m:
            sec = int(m.group(1)) * (60 if m.group(2) == 'min' else 1)
            d['events'].append((sec, m.group(3)))
            continue
        if ': ' in l:
            k, v = l.split(': ', 1)
            d[k.strip()] = v.strip()
    return d


def num(s, pat):
    m = re.search(pat, s or '')
    return m.group(1) if m else None


# ---------- 관제 ----------
def state_clause(d):
    st = d.get('Drive state', 'unknown')
    ob = d.get('Obstacle', '')
    obj = num(ob, r'type (\w+)') or 'obstacle'
    dist = num(ob, r'(?:ahead|behind) ([\d.]+) m')
    side = 'ahead' if 'ahead' in ob else 'behind'
    if st.startswith('stopped'):
        reason = d.get('Stop reason', 'cause unknown')
        if ob and dist:
            what = 'a person' if obj == 'person' else ('an obstacle' if obj == 'unknown' else f'a {obj}')
            return f'The robot has stopped because {what} is {dist} m {side}'
        if reason == 'cause unknown':
            return 'The robot has stopped, cause unknown'
        return f'The robot has stopped ({reason})'
    if st == 'driving':
        s = 'The robot is driving'
        if ob and dist:
            s += f" with {'a person' if obj == 'person' else 'an obstacle'} {dist} m {side}"
        return s
    if st == 'idle':
        r = d.get('Route', 'none')
        return 'The robot is idle at the final goal' if re.search(r'about 0 m left', r) else 'The robot is idle'
    if st == 'arrived':
        return 'The robot has arrived at the final goal'
    if st.startswith('waiting to start'):
        return 'The robot has accepted a drive request and has not started moving yet'
    if st == 'planning a path':
        return 'The robot is planning a path'
    if st == 'lift operating':
        lift = d.get('Lift', '')
        return 'The robot is stopped while the lift is ' + ('going up' if lift == 'raising' else 'going down' if lift == 'lowering' else 'moving')
    return f'The robot is {st}'  # 다듬기 표본에 없는 상태: 사실 글 그대로


def route_clause(d):
    r = d.get('Route', 'none')
    if r == 'none':
        return ''
    left = num(r, r'about ([\d.]+) m left')
    wl = re.search(r'(\d+) of (\d+) waypoints left', r)
    wa = num(r, r'all (\d+) waypoints passed')
    parts = []
    st = d.get('Drive state', '')
    still = st in ('arrived', 'idle', 'lift operating')
    if left is not None and not (still and left == '0'):
        parts.append(f'about {left} m to the final goal')
    if wl:
        parts.append(f"{wl.group(1)} of {wl.group(2)} waypoint{'s' if wl.group(2) != '1' else ''} left")
    elif wa and not still:
        parts.append('its only waypoint passed' if wa == '1' else f'all {wa} waypoints passed')
    return parts


def extra_parts(d):
    out = []
    b = d.get('Battery', '')
    lv = num(b, r'^(low|critical)')
    if lv:
        out.append(f'the battery is {lv} at {num(b, r"(\d+)%")}%')
    lift = d.get('Lift')
    if lift and d.get('Drive state') != 'lift operating':
        out.append({'raised (resting up)': 'the lift is up', 'lowered (resting down)': 'the lift is down',
                    'raising': 'the lift is going up', 'lowering': 'the lift is going down'}.get(lift, f'the lift is {lift}'))
    fa = d.get('Faults', 'none')
    if fa != 'none':
        out.append(f'fault: {fa}')
    # 지금 상태를 설명하는 최근 사건(30초 안): 사람·물체가 비켜 다시 출발
    st = d.get('Drive state', '')
    for sec, ev in sorted(d['events']):
        if sec > 30:
            continue
        m = re.match(r'stopped: obstacle ahead \((\w+)\), cleared after (\d+) s, robot started again', ev)
        if m and st == 'driving':
            out.append(f'it started again after a stop for a {m.group(1)} that lasted {m.group(2)} s')
            break
        if not ev.startswith(('drive request', 'new destination', 'sensors', 'started moving', 'passed waypoint', 'arrived', 'lift ',
                              'stopped: obstacle ahead', 'battery critical')):
            out.append(f'{ev} {sec} s ago')  # 다듬기 표본에 없는 사건: 사건 글 그대로
            break
    return out


def control(facts):
    d = parse(facts)
    sc, rp = state_clause(d), route_clause(d)  # 다듬기 1: "driving, with" 쉼표·"with … with" 겹침 고침
    s1 = sc + ((' and ' if ' with ' in sc else ', with ' if sc.startswith('The robot has stopped') else ' with ') + ' and '.join(rp) if rp else '') + '.'
    ex = extra_parts(d)
    if not ex:
        return s1
    s2 = ', '.join(ex[:-1]) + (' and ' if len(ex) > 1 else '') + ex[-1]
    return s1 + ' ' + s2[0].upper() + s2[1:] + '.'


# ---------- 주변 ----------
def public(facts):
    d = parse(facts)
    a = d.get('Announcement for people nearby', '')
    if a.startswith('robot starts moving'):
        return 'The robot is starting to move, please stay clear of its path.'
    if a == 'robot arrived':
        return 'The robot has arrived at its destination.'
    if a.startswith('stopped by'):
        obj = num(d.get('Obstacle', ''), r'type (\w+)')
        return 'The robot has stopped because a person is in front, please step aside.' if obj == 'person' else \
            'The robot has stopped because something is in front, please clear the path.'
    if a == 'lift operation':
        lift = d.get('Lift', '')
        return 'The lift is ' + ('going up' if lift == 'raising' else 'going down' if lift == 'lowering' else 'moving') + ', please stay clear.'
    if a.startswith('none'):
        return ''
    return 'The robot has a problem, please keep away.'  # 비상정지·고장·후진 등 다듬기 표본에 없는 안내


# ---------- 요약 ----------
def summary(lines):
    d = parse('\n'.join(l for l in lines if not l.startswith('- ')))
    stops = [l for l in lines if l.startswith('- stop')]
    done = d.get('Summary type', '').startswith('leg completed')
    s = f"The robot has driven {num(d.get('Distance driven in this leg'), r'([\d.]+) m')} m in {d.get('Time since this leg started')}"
    s += ' and completed the leg' if done else f" and has about {num(d.get('Remaining to the final goal', ''), r'([\d.]+) m')} m to go"
    wp = d.get('Waypoints passed in this leg')
    if wp:
        s += f", passing {wp} waypoint{'s' if not wp.endswith(' 1') else ''}"
    if stops:
        sec = [num(l, r'cleared after (\d+) s') for l in stops]
        kinds = [num(l, r'\((\w+)\)') or 'obstacle' for l in stops]
        what = kinds[0] if len(set(kinds)) == 1 else 'obstacle'
        s += f"; it stopped {'once' if len(stops) == 1 else str(len(stops)) + ' times'} for a {what}" + \
            (f", cleared after {' and '.join(x + ' s' for x in sec if x)}" if any(sec) else '')
    b = d.get('Battery', '')
    m = re.match(r'(\d+)% at leg start, (\d+)% now', b)
    if m:
        s += f'; the battery {"stayed at " + m.group(1) + "%" if m.group(1) == m.group(2) else "went from " + m.group(1) + "% to " + m.group(2) + "%"}'
    rp = num(d.get('Replans in this leg', '0'), r'(\d+)')
    if rp and rp != '0':
        s += f'; it replanned {rp} times'
    fa = d.get('Faults now', 'none')
    if fa != 'none':
        s += f'; fault now: {fa}'
    return s + '.'
