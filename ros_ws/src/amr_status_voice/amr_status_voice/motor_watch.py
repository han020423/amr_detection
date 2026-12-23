"""모터 고장·이상 동작 감지와 안내(12/22, 사용자 "모터 상태등을 파악해서 고장이나 이상 동작을 감지해서 멘트하는거도 추가해야할거같음" → "ㅇㅇ 진행해").

받는 것은 지금 받는 /amr_motor_state 하나(applied·actual = [왼, 오] rpm, 같은 바퀴끼리 부호 같음). 새 입력 토픽 없음.
감지(규칙)
1. 고장: fault 참(또는 status 'fault') → 고장 글(fault_reason·first_error·last_error·motor_error_codes)을 종류·어느 쪽으로 옮김
2. 두 바퀴 다 안 돎: 두 바퀴 목표 ≥cmd_rpm인데 실제 <still_rpm가 stall_s 이어짐
3. 한쪽만 안 돎: 한쪽이 2의 조건, 다른 쪽은 실제 ≥follow_rpm(목표를 따라감)
4. 명령 없이 돎: 두 바퀴 목표 0인데 어느 쪽이든 실제 ≥spin_rpm가 spin_s 이어짐
2~4를 건너뛰는 때: 알려진 정지 원인(장애물·비상정지·명령 끊김 고장 정지·모터 고장)이 살아 있음, fault 참, timeout_latched·WATCHDOG_TIMEOUT,
encoder_enabled 거짓, actual·applied 없음, 모터 신호가 stale_s보다 오래됨. encoder_enabled 키가 없으면(AMR-02) actual이 한 번이라도 바뀐 뒤부터.
잡힌 이상은 조건이 clear_s 동안 풀려 있어야 지움. 같은 종류는 지운 뒤 reannounce_s 안에 다시 잡혀도 주변 안내를 다시 하지 않음.
목표·실제 차이가 크다는 것만으로는 판단하지 않는다(정상 가속·감속에서 오탐이 커서).
"""
import re

DEF = {'enable': True, 'cmd_rpm': 100.0, 'still_rpm': 10.0, 'follow_rpm': 50.0, 'stall_s': 1.0, 'spin_rpm': 50.0, 'spin_s': 2.0,
       'clear_s': 1.0, 'stale_s': 1.0, 'reannounce_s': 60.0,
       'llm_rewrite': True, 'llm_guess': False, 'llm_ko_translate': False, 'llm_delay_s': 2.0, 'llm_timeout_s': 15.0}
SIDE_KO = {'left': '왼쪽', 'right': '오른쪽'}
NODE_SIDE = {'1': 'left', '2': 'right'}  # 주행 바퀴 프로그램 CAN Node 1 = 왼쪽, 2 = 오른쪽
STOP_REASONS = ('estop', 'motor_fault', 'obstacle_front', 'obstacle_rear', 'safety_stop', 'path_brake')

PUBLIC_ABNORMAL = ('The robot is not moving normally, please keep away from it.', '로봇이 정상으로 움직이지 않습니다. 로봇에서 떨어져 주세요.')


def settings(cfg):
    d = dict(DEF)
    d.update((cfg or {}).get('motor_check') or {})
    return d


# ---- 1 고장 글 ----
FAULT_RULES = [  # (글 꼴, 종류) — 주행 바퀴 프로그램 코드에 나오는 글. 위에서부터 먼저 맞는 것
    (re.compile(r'RPDO zero stop: actual RPM verification timeout', re.I), 'zero_verify'),
    (re.compile(r'STOP verification timeout', re.I), 'stop_verify'),
    (re.compile(r'(?:Heartbeat|TPDO1) stale', re.I), 'no_response'),
    (re.compile(r'TPDO1 vendor fault', re.I), 'vendor_fault'),
    (re.compile(r'\bEMCY\b'), 'emcy'),
    (re.compile(r'not NMT Operational', re.I), 'not_operational'),
    (re.compile(r'serial (?:RX|framing) backlog', re.I), 'serial_backlog'),
    (re.compile(r'unexpected external CAN command|command echo', re.I), 'external_cmd'),
    (re.compile(r'error code (0x[0-9A-Fa-f]+)', re.I), 'error_code'),
    (re.compile(r'fault during Enable', re.I), 'enable_fault'),
]
NODE_RE = re.compile(r'\bNode (\d+)\b', re.I)
# (영어, 한국어) — {s}: 'the left '·'왼쪽 ' 꼴(어느 쪽인지 모르면 빈칸), {S}: 영어 문장 첫머리용, {code}: 받은 번호
FAULT_TEXT = {
    'no_response': ('{S}motor stopped responding and the robot stopped. Check the {s}motor cable and power.',
                    '{k}모터 응답이 끊겨 멈췄습니다. {k}모터 통신선과 전원을 확인하세요.'),
    'vendor_fault': ('{S}motor driver reported a fault and the robot stopped. Check the {s}motor driver.',
                     '{k}모터 구동기가 고장을 알려 멈췄습니다. {k}모터 구동기를 확인하세요.'),
    'emcy': ('{S}motor driver sent an emergency message (EMCY) and the robot stopped. Check the {s}motor driver.',
             '{k}모터 구동기가 비상 신호(EMCY)를 보내 멈췄습니다. {k}모터 구동기를 확인하세요.'),
    'not_operational': ('{S}motor driver is not in the operational state and the robot stopped. Check the motor driver power and communication.',
                        '{k}모터 구동기가 동작 상태가 아니어서 멈췄습니다. 모터 구동기 전원과 통신을 확인하세요.'),
    'stop_verify': ('The stop could not be confirmed in time and the robot stopped. Check the wheels and the motor driver.',
                    '정지 확인이 제때 끝나지 않아 멈췄습니다. 바퀴와 모터 구동기를 확인하세요.'),
    'zero_verify': ('The wheel speed could not be confirmed after the stop command and the robot stopped. Check the encoder and the motor driver.',
                    '정지 명령 뒤 바퀴 속도 확인이 끝나지 않아 멈췄습니다. 엔코더와 모터 구동기를 확인하세요.'),
    'serial_backlog': ('Motor communication data backed up and the robot stopped. Check the motor communication cable and the wheel program.',
                       '모터 통신 데이터가 밀려 멈췄습니다. 모터 통신선과 바퀴 프로그램을 확인하세요.'),
    'external_cmd': ('An unexpected motor command came from elsewhere and the robot stopped. Check whether another program is sending motor commands.',
                     '다른 곳에서 모터 명령이 들어와 멈췄습니다. 모터에 명령을 보내는 다른 프로그램이 있는지 확인하세요.'),
    'error_code': ('{S}motor driver reported an error (code {code}) and the robot stopped. Look up the code in the motor driver manual.',
                   '{k}모터 구동기 오류(코드 {code})로 멈췄습니다. 모터 구동기 설명서에서 코드를 확인하세요.'),
    'enable_fault': ('{S}motor failed while being enabled and the robot stopped. Check the {s}motor driver.',
                     '{k}모터를 켜는 중 고장이 나 멈췄습니다. {k}모터 구동기를 확인하세요.'),
    'other': ('The robot stopped because of a motor fault ({text}). Check the motor driver.',
              '모터 오류({text})로 멈췄습니다. 모터 구동기를 확인하세요.'),
    'none': ('The robot stopped because of a motor fault. The cause was not received.',
             '모터 오류가 생겨 멈췄습니다. 원인은 받지 못했습니다.'),
}
WARN_KO = {'ack': '응답', 'encoder': '엔코더'}


def _texts(motor):
    out = []
    for k in ('fault_reason', 'first_error', 'last_error'):
        v = motor.get(k)
        if isinstance(v, str) and v.strip():
            out.append(v.strip())
    fv = motor.get('fault')
    if isinstance(fv, str) and fv.strip() and fv.strip().lower() not in ('true', 'fault'):
        out.append(fv.strip())  # 시나리오·예전 꼴(고장 이름 글)
    return out


def _codes(motor):
    """motor_error_codes: {"1": 0x…} · [{node, code}] · [0x…, 0x…](왼·오) 등 어떤 꼴이든 (쪽, '0x…') 목록으로."""
    v = motor.get('motor_error_codes')
    out = []

    def hx(x):
        if isinstance(x, (int, float)) and not isinstance(x, bool):
            return '0x%04X' % int(x) if int(x) else None
        if isinstance(x, str) and x.strip() and x.strip() not in ('0', '0x0', '0x0000'):
            return x.strip()
        return None
    if isinstance(v, dict):
        for k, x in v.items():
            if hx(x):
                out.append((NODE_SIDE.get(str(k)) or ({'left': 'left', 'right': 'right'}.get(str(k).lower())), hx(x)))
    elif isinstance(v, (list, tuple)):
        for i, x in enumerate(v):
            if isinstance(x, dict):
                c = hx(x.get('code'))
                if c:
                    out.append((NODE_SIDE.get(str(x.get('node'))), c))
            elif hx(x) and len(v) == 2:
                out.append((('left', 'right')[i], hx(x)))
    return out


def _warning(motor):
    """고장 앞 경고(AMR-01 last_ack_warning·last_encoder_warning·경고 수) → [{'kind', 'side', 'text', 'count'}]."""
    out = []
    for kind in ('ack', 'encoder'):
        t, n = motor.get(f'last_{kind}_warning'), motor.get(f'{kind}_warning_count')
        if (isinstance(t, str) and t.strip()) or (isinstance(n, (int, float)) and n > 0):
            m = NODE_RE.search(t or '')
            out.append({'kind': kind, 'side': NODE_SIDE.get(m.group(1)) if m else None, 'text': (t or '').strip() or None, 'count': int(n or 0)})
    return out


def fault_info(motor):
    """fault 참(또는 status 'fault')이면 {'cls', 'side', 'code', 'text', 'warnings'}, 아니면 None. 글에 'True'가 들어가지 않음."""
    if not isinstance(motor, dict) or not (motor.get('fault') or motor.get('status') == 'fault'):
        return None
    texts = _texts(motor)
    info = {'cls': 'none', 'side': None, 'code': None, 'text': texts[0] if texts else None, 'warnings': _warning(motor)}
    for t in texts:
        for pat, cls in FAULT_RULES:
            m = pat.search(t)
            if m:
                n = NODE_RE.search(t)
                info.update(cls=cls, text=t, side=NODE_SIDE.get(n.group(1)) if n else None, code=m.group(1) if cls == 'error_code' else None)
                return info
    codes = _codes(motor)
    if codes:
        side, code = codes[0]
        info.update(cls='error_code', side=side if len(codes) == 1 else None, code=code if len(codes) == 1 else ', '.join(c for _, c in codes))
        return info
    if texts:
        info['cls'] = 'other'
    return info


def fault_sentence(info, lang='en', ko_value=None):
    en, ko = FAULT_TEXT[info['cls']]
    side = info.get('side')
    if lang == 'ko':
        text = info.get('text') or ''
        s = ko.format(k=(SIDE_KO[side] + ' ') if side else '', code=info.get('code') or '', text=(ko_value or {}).get(text, text))
        for w in info.get('warnings') or []:
            if w['side'] or w['text']:
                s += f" 앞서 {(SIDE_KO[w['side']] + ' ') if w['side'] else ''}모터 {WARN_KO[w['kind']]} 경고가 있었습니다."
                break
        return s
    S = f'The {side} ' if side else 'The '
    s = en.format(S=S, s=f'{side} ' if side else '', code=info.get('code') or '', text=info.get('text') or '')
    for w in info.get('warnings') or []:
        if w['side'] or w['text']:
            s += f" Before this there was a {(w['side'] + ' ') if w['side'] else ''}motor {w['kind']} warning."
            break
    return s


# ---- 2~4 이상 동작 ----
ISSUE_TEXT = {
    'no_turn': ('The wheels are not turning although there is a drive command. Check the motor power and the motor driver.',
                '주행 명령이 있는데 바퀴가 돌지 않습니다. 모터 전원과 구동기를 확인하세요.'),
    'one_side': ('Only the {s} wheel is not turning. Check the {s} motor connection.',
                 '{k} 바퀴만 돌지 않습니다. {k} 모터 연결을 확인하세요.'),
    'spin': ('The wheels are turning without a drive command. Press the emergency stop and check the motor driver.',
             '명령이 없는데 바퀴가 돌고 있습니다. 비상정지를 누르고 구동기를 확인하세요.'),
}


def issue_sentence(issue, lang='en'):
    en, ko = ISSUE_TEXT[issue['kind']]
    side = issue.get('side')
    return ko.format(k=SIDE_KO.get(side, '')) if lang == 'ko' else en.format(s=side or '')


class MotorWatch:
    def __init__(self, cfg):
        self.c = settings(cfg)
        self.cand, self.issue, self.clear_t, self.n = None, None, None, 0
        self.last_act, self.act_changed = None, False
        self.cleared = {}  # 종류 → 지운 시각(같은 종류 다시 안내 막기)
        self.skip_why = None

    def _cond(self, f, motor, at, now):
        """(종류, 쪽) | None(정상) | 'skip'(판단 안 함)."""
        c = self.c
        if not isinstance(motor, dict) or at is None or now - at > c['stale_s']:
            return self._skip('no motor')
        ap, ac = motor.get('applied'), motor.get('actual')
        if not (isinstance(ap, (list, tuple)) and isinstance(ac, (list, tuple)) and len(ap) == 2 and len(ac) == 2) \
                or any(not isinstance(x, (int, float)) for x in list(ap) + list(ac)):
            return self._skip('no applied/actual')
        ac = [float(x) for x in ac]
        if self.last_act is not None and ac != self.last_act:
            self.act_changed = True
        self.last_act = ac
        if motor.get('fault') or motor.get('status') == 'fault':
            return self._skip('fault')
        if motor.get('timeout_latched') or motor.get('status') == 'WATCHDOG_TIMEOUT':
            return self._skip('watchdog')
        if 'encoder_enabled' in motor:
            if motor.get('encoder_enabled') is False:
                return self._skip('encoder off')
        elif not self.act_changed:
            return self._skip('actual never changed')
        r = f.get('reason') or ''
        if f.get('fault') or r in STOP_REASONS or r.startswith('fault_') or r.startswith('obstacle'):
            return self._skip('known stop: ' + r if r else 'known stop')
        self.skip_why = None
        a, w = [abs(float(x)) for x in ap], [abs(x) for x in ac]
        if all(x >= c['cmd_rpm'] for x in a) and all(x < c['still_rpm'] for x in w):
            return ('no_turn', None)
        for i, side in enumerate(('left', 'right')):
            if a[i] >= c['cmd_rpm'] and w[i] < c['still_rpm'] and w[1 - i] >= c['follow_rpm']:
                return ('one_side', side)
        if all(x < 1.0 for x in a) and max(w) >= c['spin_rpm']:
            return ('spin', None)
        return None

    def _skip(self, why):
        self.skip_why = why
        return 'skip'

    def update(self, f, motor, at, now):
        """잡혀 있는 이상 {'id', 'kind', 'side', 't', 'since', 'applied', 'actual', 'announce'} 또는 None."""
        if not self.c['enable']:
            return None
        cond = self._cond(f, motor, at, now)
        key = cond if isinstance(cond, tuple) else None
        if self.issue is not None:
            if key == (self.issue['kind'], self.issue['side']):
                self.clear_t = None
            else:
                self.clear_t = now if self.clear_t is None else self.clear_t
                if now - self.clear_t >= self.c['clear_s']:
                    self.cleared[self.issue['kind']] = now
                    self.issue, self.clear_t = None, None
            if self.issue is not None:
                return self.issue
        if key is None:
            self.cand = None
            return None
        if self.cand is None or self.cand[0] != key:
            self.cand = (key, now)
        need = self.c['spin_s'] if key[0] == 'spin' else self.c['stall_s']
        if now - self.cand[1] + 1e-6 >= need:
            self.n += 1
            last = self.cleared.get(key[0])
            self.issue = {'id': self.n, 'kind': key[0], 'side': key[1], 't': now, 'since': self.cand[1],
                          'applied': list(motor['applied']), 'actual': list(motor['actual']),
                          'announce': last is None or now - last >= self.c['reannounce_s']}
            self.cand, self.clear_t = None, None
        return self.issue


# ---- LLM 2단계(관제에만): 확정 사실 + 앞뒤 기록을 묶고(설정 llm_guess면) 추정 원인·확인할 것 ----
CHECK_ITEMS = {  # 사실 글 "Things the operator can check" — LLM이 이름 댈 수 있는 부품은 이것뿐(검사가 나머지 부품 이름을 막음)
    'no_turn': ['motor power', 'motor driver', 'motor cables', 'emergency stop state'],
    'one_side': ['{s} motor connection', '{s} motor cable', '{s} motor driver'],
    'spin': ['emergency stop', 'motor driver', 'wheel program'],
    'no_response': ['{s} motor cable', '{s} motor power', '{s} motor driver'],
    'vendor_fault': ['{s} motor driver', '{s} motor'],
    'emcy': ['{s} motor driver', '{s} motor'],
    'not_operational': ['motor driver power', 'motor driver communication'],
    'stop_verify': ['wheels', 'motor driver'],
    'zero_verify': ['encoder', 'motor driver'],
    'serial_backlog': ['motor communication cable', 'wheel program'],
    'external_cmd': ['other programs that send motor commands'],
    'error_code': ['{s} motor driver manual for the code', '{s} motor driver'],
    'enable_fault': ['{s} motor driver', '{s} motor power'],
    'other': ['motor driver'],
    'none': ['motor driver', 'wheel program'],
}
FAULT_EN = {'no_response': 'the {s}motor stopped responding ({text})', 'vendor_fault': 'the {s}motor driver reported a fault ({text})',
            'emcy': 'the {s}motor driver sent an emergency message EMCY ({text})', 'not_operational': 'the motor driver is not operational ({text})',
            'stop_verify': 'the stop could not be confirmed in time ({text})', 'zero_verify': 'the wheel speed could not be confirmed after a stop command ({text})',
            'serial_backlog': 'motor communication data backed up ({text})', 'external_cmd': 'an unexpected motor command came from elsewhere ({text})',
            'error_code': 'the {s}motor driver reported error code {code}', 'enable_fault': 'the {s}motor failed while being enabled ({text})',
            'other': 'motor fault: {text}', 'none': 'motor fault, cause not received'}
DRIVE_EN = {'moving': 'driving', 'rotating': 'turning in place', 'stopped': 'stopped', 'idle': 'idle', 'planning': 'planning a path',
            'recovering': 'backing up', 'arrived': 'arrived'}


EVENT_EN = {'start': 'drive started', 'rotate': 'turned in place', 'arrive': 'arrived', 'obstacle_stop': 'stopped for an obstacle',
            'replan': 'replanned the path', 'acs_ok': 'ACS request accepted', 'new_goal': 'new destination received'}  # 사건 이름 그대로("obstacle_stop") 말하지 않게


def _round(x):
    return int(round(abs(float(x))))


def context(hist, f, events, now):
    """사건 바로 앞 사실(모터 사건이 없던 마지막 판단)과 앞뒤 기록."""
    before = next((h for t, h in reversed(hist) if not h.get('motor_fault_info') and not h.get('motor_issue')), None) or f
    starts = [e for e in events if e['kind'] == 'start' and e['t'] <= now]
    prev = [e for e in events if e['t'] < now - 0.05 and e['kind'] != 'error' and not str(e.get('detail', '')).startswith('motor')]
    return {'drive': before.get('drive'), 'location': before.get('location'),
            'wp_left': (before.get('route') or {}).get('wp_left'), 'since_start_s': int(now - starts[-1]['t']) if starts else None,
            'prev_event': (prev[-1]['kind'], prev[-1].get('detail'), int(now - prev[-1]['t'])) if prev else None,
            'battery': (f.get('battery') or {}).get('pct')}


def llm_facts(f, ev, ctx, guess=True):
    lines = []
    if ev['type'] == 'issue':
        i = ev['issue']
        ap, ac = [_round(x) for x in i['applied']], [_round(x) for x in i['actual']]
        if i['kind'] == 'no_turn':
            what = (f'both wheels are not turning although there is a drive command '
                    f'(command left {ap[0]} rpm, right {ap[1]} rpm; actual left {ac[0]} rpm, right {ac[1]} rpm)')
        elif i['kind'] == 'one_side':
            s = i['side']
            o = 'right' if s == 'left' else 'left'
            k, ko_ = (0, 1) if s == 'left' else (1, 0)
            what = (f'only the {s} wheel is not turning (command {s} {ap[k]} rpm, actual {s} {ac[k]} rpm); '
                    f'the {o} wheel follows its command (actual {o} {ac[ko_]} rpm)')
        else:
            what = f'the wheels are turning without a drive command (command 0 rpm; actual left {ac[0]} rpm, right {ac[1]} rpm)'
        lines.append('Confirmed problem: ' + what + '.')
        kind, side = i['kind'], i['side']
    else:
        i = ev['info']
        side = i['side']
        lines.append('Confirmed problem: the wheel program reported a motor fault: ' +
                     FAULT_EN[i['cls']].format(s=f'{side} ' if side else '', text=i.get('text') or '', code=i.get('code') or '') + '.')
        for w in i.get('warnings') or []:
            lines.append(f"Earlier motor warning: {(w['side'] + ' ') if w['side'] else ''}motor {w['kind']} warning"
                         + (f" ({w['text']})" if w['text'] else '') + (f", count {w['count']}" if w['count'] else '') + '.')
        kind = i['cls']
    d = ctx.get('drive')
    st = DRIVE_EN.get(d, d)
    b = f'Before the problem: the robot was {st}' if st else 'Before the problem: unknown'
    if ctx.get('location'):
        b += f" near {ctx['location']}"
    if ctx.get('since_start_s') is not None and d in ('moving', 'rotating'):
        b += f", {ctx['since_start_s']} s after the drive started"
    if ctx.get('wp_left'):
        b += f", {ctx['wp_left']} waypoints left"
    lines.append(b + '.')
    if ctx.get('prev_event'):
        k, det, ago = ctx['prev_event']
        lines.append(f'Previous event {ago} s ago: {EVENT_EN.get(k, k.replace("_", " "))}' + (f' ({det})' if det else '') + '.')
    if ctx.get('battery') is not None:
        lines.append(f"Battery: {ctx['battery']}%.")
    s = f'{side} ' if side else ''
    lines.append('Things the operator can check: ' + ', '.join(x.replace('{s} ', s) for x in CHECK_ITEMS[kind]) + '.')
    return '\n'.join(lines)


def llm_prompt(facts, fixed, guess=True):
    g = ('2) one possible cause drawn only from the facts, written as "It appears that ..." (never "probably", "likely" or "must"); '
         if guess else '2) do not guess any cause; ')
    sys_ = ('You write one short status message for the operator of a delivery robot. Use only the facts given. '
            'Keep the confirmed problem exactly as given (same wheel side, same fault, same code). '
            'Write 2 or 3 short plain sentences: 1) what happened, adding where the robot was and what it was doing just before when given; '
            + g + '3) what the operator should check, choosing only from "Things the operator can check". '
            'Do not add numbers, part names or events that are not in the facts. No labels, no lists, no quotes.')
    return sys_, facts + '\nFixed message: ' + fixed + '\nMessage:'


def clean(raw):
    if not raw:
        return ''
    t = raw.strip().strip('"').strip()
    t = re.sub(r'^(Message|Status|Operator message)\s*:\s*', '', t, flags=re.I)
    return re.sub(r'\s+', ' ', t).strip()


PARTS = ['wheel', 'motor', 'driver', 'encoder', 'cable', 'wire', 'wiring', 'connector', 'connection', 'power', 'battery', 'brake', 'fuse',
         'controller', 'gear', 'gearbox', 'bearing', 'belt', 'board', 'relay', 'sensor', 'emergency stop', 'program', 'firmware', 'harness',
         'axle', 'tire', 'tyre', 'caster', 'lidar', 'camera', 'manual', 'communication', 'floor', 'obstacle', 'load']
NOT_TURN = re.compile(r"(not|n't|never|fail\w* to|unable to)\s+(\w+\s+)?(turn|rotat|spin|mov)|stall|stopped (turning|rotating|spinning|moving)", re.I)
KIND_RE = {
    'no_turn': NOT_TURN, 'one_side': NOT_TURN,
    'spin': re.compile(r'(without|no)\s+(a\s+|any\s+)?(drive\s+)?command', re.I),
    'no_response': re.compile(r'respon|heartbeat|communicat', re.I), 'vendor_fault': re.compile(r'fault', re.I),
    'emcy': re.compile(r'EMCY|emergency', re.I), 'not_operational': re.compile(r'operational', re.I),
    'stop_verify': re.compile(r'confirm|verif', re.I), 'zero_verify': re.compile(r'confirm|verif', re.I),
    'serial_backlog': re.compile(r'serial|communication', re.I), 'external_cmd': re.compile(r'command', re.I),
    'enable_fault': re.compile(r'enabl', re.I), 'other': re.compile(r'fault|error', re.I), 'none': re.compile(r'fault|error', re.I),
}
LABELS = re.compile(r'(Confirmed problem|Fixed message|Before the problem|Previous event|Earlier motor warning|Battery|Things the operator can check)\s*:',
                    re.I)
HEDGE = re.compile(r'\b(because|due to|caused by|likely|probably|possibly|perhaps|maybe|might|could be|may be|may have|suggests?|indicates?|must be)\b',
                   re.I)
APPEAR = re.compile(r'\b(appears?|seems?)\b', re.I)


def check_llm(text, ev, facts, guess=True):
    """확정 사실(종류·쪽·코드)이 그대로 있고, 사실에 없는 숫자·부품 이름이 없고, 추정은 'It appears that' 꼴인지. (ok, 이유들)"""
    why = []
    if not text:
        return False, ['empty']
    t, fl = text.lower(), facts.lower()
    if ev['type'] == 'issue':
        kind, side, code = ev['issue']['kind'], ev['issue']['side'], None
    else:
        kind, side, code = ev['info']['cls'], ev['info']['side'], ev['info'].get('code')
    other = {'left': 'right', 'right': 'left'}.get(side)
    if side and not re.search(rf'\b{side}\b', t):
        why.append('side missing')
    if other and re.search(rf'\b{other}\b', t) and not re.search(rf'\b{other}\b', fl):
        why.append('other side added')
    if not side and re.search(r'\b(left|right)\b', t) and not re.search(r'\b(left|right)\b', fl):
        why.append('side added')
    if kind == 'error_code':
        if any(c not in t for c in re.findall(r'0x[0-9a-f]+', (code or '').lower())):
            why.append('code missing')
    else:
        plain = ' '.join(x for x in re.split(r'(?<=[.!?])\s+', text) if not APPEAR.search(x))  # 확정 사실은 추정 문장 밖에 있어야 함
        if not KIND_RE[kind].search(plain):
            why.append('problem missing' if not KIND_RE[kind].search(text) else 'fact as guess')
    if kind == 'spin' and 'emergency stop' not in t:
        why.append('emergency stop missing')  # 명령 없이 돎: 비상정지 누르기는 빠지면 안 됨
    if ev['type'] == 'issue' and not re.search(r'\bwheels?\b', t):
        why.append('problem missing')
    if set(re.findall(r'0x[0-9a-f]+', t)) - set(re.findall(r'0x[0-9a-f]+', fl)):
        why.append('code added')
    nums = set(re.findall(r'\d+(?:\.\d+)?', re.sub(r'0x[0-9a-f]+', ' ', t)))
    extra = nums - set(re.findall(r'\d+(?:\.\d+)?', re.sub(r'0x[0-9a-f]+', ' ', fl)))
    if extra:
        why.append('number ' + ','.join(sorted(extra)))
    for p in PARTS:
        if re.search(rf'\b{p}(s|es)?\b', t) and not re.search(rf'\b{p}', fl):
            why.append('part ' + p)
    for s in re.split(r'(?<=[.!?])\s+', text):
        if HEDGE.search(s) and not APPEAR.search(s):
            why.append('guess form')
            break
    if not guess and APPEAR.search(text):
        why.append('guess off')
    if LABELS.search(text):
        why.append('label')
    if len(re.split(r'(?<=[.!?])\s+', text.strip())) > 4 or len(text) > 420:
        why.append('too long')
    return not why, why
