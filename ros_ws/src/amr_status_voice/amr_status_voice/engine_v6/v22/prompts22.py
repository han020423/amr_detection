"""v22: v20 DSE+C 위에
 ④ 사실 글 문장형(A): D로 줄을 뺀 뒤 남은 줄을 규칙이 짧은 영어 문장으로 바꿔 넘긴다. ★ 표시는 줄에서 문장으로 그대로 옮긴다.
    짝 사건은 한 문장으로 묶는다(위치 잃음+되찾음, 노드 꺼짐+켜짐, 정지+풀림+재출발). 규칙이 모르는 줄은 그대로 넘긴다.
 ① 예시 골라 넣기(B): 다듬기 표본으로 만든 예시 모음(examples22.json)에서 상황 특징 겹침이 가장 많은 2개를 고정 예시 뒤에 넣는다.
 ② 생각하고 쓰기(C): 첫 줄에 "Say: …" 계획을 쓰고 다음 줄에 문장을 쓰게 한 뒤 계획 줄은 버린다.
방법 이름: 'b'(v20 DSE 그대로), 'A', 'B', 'C'.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v20'))
import prompts20 as P20  # noqa: E402
P15, P12, P19 = P20.P15, P20.P12, P20.P19

STAR = '★ '
EV = re.compile(r'^Event (\d+) (s|min) ago: (.*)$')


def _sec(n, unit):
    return int(n) * (60 if unit == 'min' else 1)


def _obj(ob):
    m = re.search(r'type (\w+)', ob or '')
    t = m.group(1) if m else 'unknown'
    return 'a person' if t == 'person' else ('an obstacle' if t == 'unknown' else f'a {t}')


def _dist(ob):
    m = re.search(r'(ahead|behind) ([\d.]+) m', ob or '')
    return (m.group(2), m.group(1)) if m else (None, None)


def sentences(lines):
    """D(·S) 뒤 줄 목록 → [(문장, ★여부)]. 줄 이름 순서는 그대로 두되 묶이는 줄은 한 문장."""
    items = [(l[len(STAR):], True) if l.startswith(STAR) else (l, False) for l in lines]
    d, star, used = {}, {}, set()
    for i, (l, s) in enumerate(items):
        if ': ' in l and not EV.match(l):
            k, v = l.split(': ', 1)
            d[k], star[k] = (v, i), s
    out, skip_ev = [], set()

    def take(*keys):
        for k in keys:
            if k in d:
                used.add(d[k][1])
        return any(star.get(k) for k in keys if k in d)

    # 1) 주행 상태 + 정지 원인 + 장애물 + 막힘
    st = d.get('Drive state', ('', -1))[0]
    ob = d.get('Obstacle', ('', -1))[0]
    reason = d.get('Stop reason', ('', -1))[0]
    dist, side = _dist(ob)
    if 'Drive state' in d:
        dur = re.match(r'stopped for (\d+) s', st)
        if st.startswith('stopped'):
            head = f'The robot has been stopped for {dur.group(1)} s' if dur else 'The robot has stopped'
            if reason == 'cause unknown':
                s = head + ', and the cause is unknown.'
                keys = ('Drive state', 'Stop reason')
            elif reason.startswith('localization'):
                s = head + ' because localization is lost.'
                keys = ('Drive state', 'Stop reason')
            elif ob and dist:
                s = f'{head} because {_obj(ob)} is {dist} m {side}.'
                keys = ('Drive state', 'Stop reason', 'Obstacle')
            else:
                s = f'{head} ({reason or "reason not given"}).'
                keys = ('Drive state', 'Stop reason')
        elif st == 'driving':
            s = f'The robot is driving with {_obj(ob)} {dist} m {side}.' if ob and dist else 'The robot is driving.'
            keys = ('Drive state', 'Obstacle')
        elif st.startswith('driving (assumed'):
            s = 'The robot is probably driving (' + st[len('driving ('):].rstrip(')') + ').'
            keys = ('Drive state',)
        else:
            s = {'idle': 'The robot is idle.', 'arrived': 'The robot has arrived at the final goal.', 'planning a path': 'The robot is planning a path.',
                 'lift in operation (not driving)': 'The robot is not driving while the lift is operating.', 'unknown': "The robot's drive state is unknown.",
                 'rotating in place': 'The robot is rotating in place.'}.get(st)
            if s is None and st.startswith('waiting to start'):
                s = 'The robot has accepted a drive request and has not started moving yet.'
            if s is None:
                s = f'Drive state: {st}.'  # 규칙이 모르는 상태: 그대로
            keys = ('Drive state',)
        if ob and not any(k == 'Obstacle' for k in keys):
            out.append((f'There is {_obj(ob)} {dist} m {side}.' if dist else f'Obstacle: {ob}.', take('Obstacle')))
        out.insert(0, (s, take(*keys)))
    if 'Blocked for' in d and not re.match(r'stopped for \d+ s', st):
        out.append((f"It has been blocked for {d['Blocked for'][0].split(' (')[0]}.", take('Blocked for')))
    elif 'Blocked for' in d:
        take('Blocked for')
    # 2) 사람
    if 'People nearby' in d:
        m = re.match(r'(\d+), nearest ([\d.]+) m', d['People nearby'][0])
        if m and not (m.group(1) == '1' and 'person' in ob and m.group(2) == dist):
            n = int(m.group(1))
            out.append((f'There {"is 1 person" if n == 1 else f"are {n} people"} nearby, the nearest {m.group(2)} m away.', take('People nearby')))
        else:
            take('People nearby')
    # 3) 배터리
    if 'Battery' in d:
        v = d['Battery'][0]
        m = re.match(r'(\d+)% \((low|critical|normal)\)', v)
        out.append((f'The battery is {m.group(2)} at {m.group(1)}%.' if m else ('The battery level is unknown.' if v == 'unknown' else f'Battery: {v}.'), take('Battery')))
    # 4) 경로·경유지
    if 'Route' in d:
        r = d['Route'][0]
        left = re.search(r'about ([\d.]+) m left', r)
        wp = d.get('Waypoints', ('', -1))[0]
        wl = re.match(r'(\d+) left, (\d+) passed \((\d+) in total\)', wp)
        wa = re.match(r'all (\d+) passed', wp)
        if r == 'none':
            s = 'There is no route.'
        elif left and left.group(1) == '0' and st in ('idle', 'arrived'):
            s = None  # 다듬기 2: 대기·도착이면 상태 문장에 묶음("The robot is idle at the final goal."), 따로 두면 상태를 빼고 이 문장만 베낌
            out[0] = (out[0][0].replace('The robot is idle.', 'The robot is idle at the final goal.'), out[0][1] or take('Route', 'Waypoints'))
            take('Route', 'Waypoints')
        elif left and left.group(1) == '0':
            s = 'The robot is at the final goal (about 0 m left).'
        elif left:
            s = f'The final goal is about {left.group(1)} m away'
            if wl:
                s += f", with {wl.group(1)} of {wl.group(3)} waypoint{'s' if wl.group(3) != '1' else ''} left"
            elif wa:
                s += ', and the only waypoint has been passed' if wa.group(1) == '1' else f', and all {wa.group(1)} waypoints have been passed'
            s += '.'
        else:
            s = f'Route: {r}.'
        if s:
            out.append((s, take('Route', 'Waypoints')))
    elif 'Waypoints' in d:
        out.append((f"Waypoints: {d['Waypoints'][0]}.", take('Waypoints')))
    if 'Location' in d:
        out.append((f"The robot is at {d['Location'][0]}.", take('Location')))
    # 5) 위치 추정·리프트·고장
    if 'Localization' in d:
        out.append((f"Localization is lost ({d['Localization'][0]}).", take('Localization')))
    if 'Lift' in d:
        v = d['Lift'][0]
        s = {'up, resting': 'The lift is up and resting.', 'down, resting': 'The lift is down and resting.', 'going up': 'The lift is going up.',
             'going down': 'The lift is going down.'}.get(v, f'Lift: {v}.')
        out.append((s, take('Lift')))
    if 'Faults' in d:
        v = d['Faults'][0]
        m = re.match(r'(\d+) motor warnings', v)
        if m:
            s = f'There {"is 1 motor warning" if m.group(1) == "1" else f"are {m.group(1)} motor warnings"}'
            ev = next(((i, _sec(e.group(1), e.group(2))) for i, (l, _) in enumerate(items) if (e := EV.match(l)) and e.group(3) == f'motor warnings {m.group(1)}'), None)
            if ev:  # 고장 줄과 같은 수의 모터 경고 사건은 한 문장으로
                s += f', the last reported {ev[1]} s ago'
                skip_ev.add(ev[0])
            s += '.'
        elif v.endswith('node down'):
            node = v[:-len(' node down')]
            ev = next(((i, _sec(e.group(1), e.group(2))) for i, (l, _) in enumerate(items) if (e := EV.match(l)) and e.group(3) == f'{node} node went inactive'), None)
            s = f'The {node} node is down' + (f'; it went inactive {ev[1]} s ago.' if ev else '.')
            if ev:
                skip_ev.add(ev[0])
        elif v.startswith('localization') and 'Localization' in d:
            s = None
        else:
            s = f'Fault: {v}.'
        if s:
            out.append((s, take('Faults')))
        else:
            take('Faults')
    # 6) 사건(짝 묶기)
    evs = [(i, _sec(m.group(1), m.group(2)), m.group(3), s) for i, (l, s) in enumerate(items) if (m := EV.match(l))]
    done = set()
    for i, sec, v, s in evs:
        if i in done or i in skip_ev:
            continue
        if v.startswith('localization lost'):
            reg = next(((j, sj, ss) for j, sj, vj, ss in evs if vj.startswith('localization regained') and j not in done), None)
            if reg:
                out.append((f'Localization was lost {sec} s ago and regained {reg[1]} s ago.', s or reg[2]))
                done.add(reg[0])
            else:
                out.append((f'Localization was lost {sec} s ago.', s))
        elif v.startswith('localization regained'):
            out.append((f'Localization was regained {sec} s ago after being lost.', s))
        elif v.endswith('node went inactive'):
            node = v.split(' node')[0]
            up = next(((j, sj, ss) for j, sj, vj, ss in evs if vj.endswith('node active again') and j not in done), None)
            if up:
                out.append((f'The {node} node went inactive {sec} s ago and became active again {up[1]} s ago.', s or up[2]))
                done.add(up[0])
            else:
                out.append((f'The {node} node went inactive {sec} s ago.', s))
        elif v.endswith('node active again'):
            out.append((f"The {v.split(' node')[0]} node became active again {sec} s ago.", s))
        elif (m := re.match(r'stopped: obstacle ahead(?: \((\w+)\))?, cleared after (\d+) s, robot started again', v)):
            what = 'a person' if m.group(1) == 'person' else (f'a {m.group(1)}' if m.group(1) else 'an obstacle')
            out.append((f'It stopped {sec} s ago because of {what} ahead and started again after {m.group(2)} s.', s))
        elif (m := re.match(r'motor warnings (\d+)', v)):
            out.append((f'The motor warnings rose to {m.group(1)} {sec} s ago.', s))
        elif (m := re.match(r'battery (low|critical) (\d+)%', v)):
            out.append((f'The battery became {m.group(1)} ({m.group(2)}%) {sec} s ago.', s))
        else:
            out.append((items[i][0], s))  # 규칙이 모르는 사건: 그대로
        done.add(i)
    # 7) 남은 줄(규칙이 모르는 줄): 그대로
    for i, (l, s) in enumerate(items):
        if i in used or EV.match(l):
            continue
        k = l.split(': ', 1)[0] if ': ' in l else l
        if k in ('Drive state', 'Obstacle', 'Stop reason', 'Blocked for', 'People nearby', 'Battery', 'Route', 'Waypoints', 'Location', 'Localization', 'Lift', 'Faults'):
            continue
        if (m := re.match(r'Stops at this same spot: (\d+) in the last 10 min', l)):
            out.append((f'This is stop number {m.group(1)} at this same spot in the last 10 min.', s))
        else:
            out.append((l, s))
    return out


def to_text(lines):
    return '\n'.join((STAR if s else '') + t for t, s in sentences(lines))


def facts22(facts):
    lines = P20.star(P20.drop(P20.lines15(P12.no_ann(P15.facts15(facts)))))
    return to_text(lines)


RULE_A = ('9. Each line of [Facts] is one short fact. Join the most important facts into at most two sentences of your own; '
          'you do not need to repeat every line.')
RULE_C_OUT = ('10. First write one plan line that starts with "Say:" and lists the facts you will mention, '
              'then on the next line write only the control sentences.')


def sys_c(method):
    s = P20.sys_c('DSE')
    old = '\n9. Output only the control sentences, nothing else.'
    if method in ('A', 'B'):
        s = s.replace(old, '\n' + RULE_A + '\n10. Output only the control sentences, nothing else.')
    elif method == 'C':
        s = s.replace(old, '\n' + RULE_A + '\n' + RULE_C_OUT)
    return s


def fixed_shots(method):
    out = []
    for u, a in P20.shots_c('DSE'):
        lines = u.replace('[Facts]\n', '').split('\n')
        out.append(['[Facts]\n' + to_text(lines), a])
    return out


# ---------- ① 예시 고르기 ----------
EXP = os.path.join(HERE, 'examples22.json')


def features(facts):
    f = P15.facts15(facts)
    st = (re.search(r'^Drive state: (.*)$', f, re.M) or [None, ''])[1]
    feat = set()
    feat.add('drive:' + ('stopped' if st.startswith('stopped') else 'assumed' if 'assumed' in st else st.split(' (')[0]))
    if re.search(r'type person', f):
        feat.add('ob:person')
    if re.search(r'registered object', f):
        feat.add('ob:registered')
    if re.search(r'type unknown', f):
        feat.add('ob:unknown')
    if 'cause unknown' in f:
        feat.add('reason:unknown')
    if re.search(r'^Stop reason: localization', f, re.M):
        feat.add('reason:localization')
    if 'Blocked for' in f:
        feat.add('blocked')
    if re.search(r'^Route: none', f, re.M):
        feat.add('route:none')
    if re.search(r'^Battery: unknown', f, re.M):
        feat.add('bat:unknown')
    if re.search(r'\((low|critical)\)', f):
        feat.add('bat:lowcrit')
    if re.search(r'localization lost', f):
        feat.add('ev:loc_lost')
    if re.search(r'localization regained', f):
        feat.add('ev:loc_regained')
    if 'motor warnings' in f:
        feat.add('motor')
    if 'node' in f:
        feat.add('node')
    if re.search(r'^Lift: (up|down)', f, re.M):
        feat.add('lift:rest')
    if re.search(r'^Lift: going', f, re.M):
        feat.add('lift:moving')
    if re.search(r'cleared after \d+ s, robot started again', f):
        feat.add('ev:restart')
    if re.search(r'^People nearby: [2-9]', f, re.M):
        feat.add('people:2+')
    if re.search(r'^Waypoints: \d+ left', f, re.M):
        feat.add('wp:left')
    if 'Localization: unknown' in f:
        feat.add('loc:unknown')
    return feat


_POOL = None


def pool():
    global _POOL
    if _POOL is None:
        _POOL = json.load(open(EXP, encoding='utf-8'))
    return _POOL


def pick(facts, k=2):
    """겹치는 특징 수가 가장 많은 예시 k개(같은 점수면 모음 순서). 같은 사실 글은 빼고(다듬기 표본 자기 자신)."""
    ft = features(facts)
    sc = sorted(((len(ft & set(e['feat'])), -i, e) for i, e in enumerate(pool()) if e['facts'] != facts), key=lambda x: (x[0], x[1]), reverse=True)
    return [e for _, _, e in sc[:k]]


def shots_c(method, facts=None):
    shots = fixed_shots(method)
    if method in ('B', 'C') and facts is not None:
        for e in pick(facts):
            shots.append(['[Facts]\n' + facts22(e['facts']), e['answer']])
    if method == 'C':
        shots = [[u, plan_of(u, a) + '\n' + a] for u, a in shots]
    return shots


def plan_of(user, answer):
    """예시 답의 계획 줄: 답에 담긴 ★ 줄 순서대로 짧은 이름."""
    names = []
    for l in user.split('\n')[1:]:
        t = l.replace(STAR, '')
        key = ('stop cause' if 'stopped' in t else 'drive state' if t.startswith('The robot') else 'battery' if 'battery' in t
               else 'route' if 'final goal' in t or 'route' in t else 'localization' if 'ocalization' in t else 'lift' if 'lift' in t
               else 'people' if 'nearby' in t else 'warnings' if 'warning' in t else 'event')
        if key not in names and (l.startswith(STAR) or key in ('battery', 'route')):
            names.append(key)
    return 'Say: ' + ', '.join(names)


def build(method, facts, purpose):
    if method == 'b':
        return P20.build('DSE', facts, purpose)
    out = []
    for name, sys_, user, shots, mt in P15.build('v15b', facts, purpose):
        if name == 'control':
            sys_, user, shots = sys_c(method), '[Facts]\n' + facts22(facts), shots_c(method, facts)
            mt = 160 if method == 'C' else mt
        out.append((name, sys_, user, shots, mt))
    return out


def parse(method, outs):
    if method == 'C' and outs.get('control'):
        lines = [l.strip() for l in outs['control'].strip().split('\n') if l.strip()]
        body = [l for l in lines if not l.lower().startswith('say:')]
        outs = dict(outs, control=(body[0] if body else ''))
    return P15.parse('v15b', outs)
