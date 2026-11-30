"""LLM 해석 문장: 사실을 글로 → LLM → 검사(숫자·장소가 사실과 다르면 틀 문장으로 대체·기록).

language='ko': 한국어로 바로. language='en': 영어로 만든 뒤 운영 번역기(quickmt_en_ko_ft2)로 한국어.
영어 방식에서 장소 이름은 [P1] 같은 자리표시로 넘기고 번역 뒤 되돌린다(번역기가 이름을 바꾸지 않게).
"""
import json
import re
import subprocess
import time

import templates
from facts import LIFT_KO, REASON_KO

# ---------------- 사실 → 글 ----------------
EN_NAMES = {'사람': 'person', '키오스크': 'kiosk', '검은 의자': 'black chair', '다른 AMR': 'another AMR', '지게차': 'forklift',
            '카트': 'cart', '핸드 파렛트': 'pallet jack', '물체': 'object'}
EN_REASON = {'emergency': 'emergency stop', 'obstacle_front': 'obstacle ahead', 'obstacle_rear': 'obstacle behind',
             'decel': 'obstacle slow-down stop (direction unknown)', 'not_authorized': 'no motion authorization',
             'motor_error': 'motor error', 'unknown': 'unknown'}
EN_DRIVE = {'이동': 'moving', '정지': 'stopped', '대기': 'idle (waiting)', '충전': 'charging', '리프트 동작': 'lift operating', '모름': 'unknown'}
EN_LEVEL = {'정상': 'normal', '부족': 'low', '위험': 'critical'}
EN_LIFT = {'down': 'down', 'up': 'up', 'raising': 'raising', 'lowering': 'lowering', 'error': 'error'}
EN_EVENT = {'stop': 'stopped', 'start': 'started moving', 'arrive': 'arrived', 'task_start': 'task started', 'task_done': 'task done',
            'battery': 'battery level changed', 'charge': 'charging changed', 'lift': 'lift', 'error': 'error'}
PURPOSE_KO = {None: '없음(관제 상태 갱신만)', 'estop': '비상정지', 'motor_error': '모터 오류', 'obstacle_stop': '장애물 때문에 정지',
              'blocked_long': '길이 오래 막혀 있음', 'battery': '배터리 단계 바뀜', 'start': '출발', 'arrive': '도착',
              'task_start': '작업 시작', 'task_done': '작업 완료', 'lift': '리프트 동작', 'repeat_stop': '같은 곳에서 반복 정지'}
PURPOSE_EN = {None: 'none (control status update only)', 'estop': 'emergency stop', 'motor_error': 'motor error',
              'obstacle_stop': 'stopped by obstacle', 'blocked_long': 'path blocked for a long time', 'battery': 'battery level changed',
              'start': 'departure', 'arrive': 'arrival', 'task_start': 'task started', 'task_done': 'task completed',
              'lift': 'lift operation', 'repeat_stop': 'repeated stops at the same place'}


class Places:
    """영어 방식 자리표시. 장소 이름 ↔ [P1]."""

    def __init__(self):
        self.map = {}

    def tag(self, name):
        if name not in self.map:
            self.map[name] = f'[P{len(self.map) + 1}]'
        return self.map[name]

    def back(self, text):
        for name, tag in self.map.items():
            text = text.replace(tag, name)
        return text


def render(f, purpose=None, lang='ko', vlm=True):
    """사실 글, 사실 속 장소 목록. 영어면 장소는 자리표시."""
    P = Places()
    place = (lambda n: n) if lang == 'ko' else P.tag
    L = []
    ob, pr, b, p = f['obstacle'], f['progress'] or {}, f['battery'], f['people']
    if lang == 'ko':
        L.append(f"시각: {f['clock']}")
        L.append(f"주행 상태: {f['drive']}" + (f" ({f['stopped_s']}초째)" if f['drive'] == '정지' and f['stopped_s'] else ''))
        if f['drive'] == '정지':
            L.append(f"정지 이유: {REASON_KO[f['stop_reason']]}")
        if ob:
            what = (f"종류 {ob['what']}({ob['what_src']} 판단)" if ob['what'] else
                    '종류 모름' + ('(뒤는 카메라 없음)' if ob['dir'] == 'rear' else f"({ob['what_src']})" if ob['what_src'] else ''))
            L.append(f"장애물: {'앞' if ob['dir'] == 'front' else '뒤'} {ob['dist_m']}m ({'라이다' if ob['src'] == 'lidar' else '깊이 카메라'}), {what}")
        if f['drive'] == '정지' and f['stop_reason'] in ('obstacle_front', 'obstacle_rear', 'decel') and f['stopped_s'] and f['stopped_s'] >= 30:
            L.append(f"막힘 지속: {f['stopped_s']}초 (30초 넘음)")
        L.append('주변 사람: 모름(AI 결과 없음)' if p is None else
                 f"주변 사람: {p['count']}명" + (f", 가장 가까운 사람 {p['nearest_m']}m" if p['count'] and p['nearest_m'] is not None else
                                              (', 거리 모름' if p['count'] else '')))
        L.append('배터리: 모름' if b is None else f"배터리: {b['pct']}% ({b['level']})" + (', 충전 중' if b['charging'] else ''))
        if pr:
            s = []
            if pr.get('task'):
                s.append(f"작업 {pr['task']}" + (' (완료)' if pr.get('status') == 'done' else ''))
            if pr.get('destination'):
                s.append(f"목적지 {place(pr['destination'])}")
            if pr.get('remaining_m') is not None:
                s.append(f"남은 거리 {pr['remaining_m']}m")
            if pr.get('late_min'):
                s.append(f"예정보다 {pr['late_min']}분 늦음")
            L.append('진행: ' + (', '.join(s) if s else '정보 없음'))
        else:
            L.append('진행: 모름')
        L.append(f"현재 위치: {place(f['location'])}" if f['location'] else '현재 위치: 모름')
        if f['lift_present']:
            L.append(f"리프트: {LIFT_KO.get(f['lift'], '모름') if f['lift'] else '모름'}")
        L.append('이상: ' + ('; '.join(a['what'] + (' 끊김' if a['kind'] == 'sensor_lost' else '') for a in f['anomalies']) or '없음'))
        rp = f['stop_repeat']
        if rp and rp['count'] >= 2:
            L.append(f"같은 곳 정지: 최근 10분 안에 {rp['count']}번 ({', '.join(rp['clocks'])})")
        if vlm and f['vlm_text']:
            L.append(f"VLM 사진 설명(참고): {f['vlm_text']}")
        ev = f['events'][-6:]
        if ev:
            L.append('최근 사건(10분):')
            for e in ev:
                L.append(f"- {e['clock']} {e['detail'] if e['kind'] != 'start' else '출발'}" + (f" @ {place(e['place'])}" if e['place'] else ''))
        L.append(f'이번 안내: {PURPOSE_KO[purpose]}')
    else:
        L.append(f"Time: {f['clock']}")
        L.append(f"Drive state: {EN_DRIVE[f['drive']]}" + (f" (for {f['stopped_s']} s)" if f['drive'] == '정지' and f['stopped_s'] else ''))
        if f['drive'] == '정지':
            L.append(f"Stop reason: {EN_REASON[f['stop_reason']]}")
        if ob:
            what = (f"type {EN_NAMES.get(ob['what'], ob['what'])} ({'YOLO' if ob['what_src'] == 'YOLO' else 'registered object'})" if ob['what']
                    else 'type unknown' + (' (no camera at the rear)' if ob['dir'] == 'rear' else ' (no AI result)' if ob['what_src'] else ''))
            L.append(f"Obstacle: {'ahead' if ob['dir'] == 'front' else 'behind'} {ob['dist_m']} m ({'lidar' if ob['src'] == 'lidar' else 'depth camera'}), {what}")
        if f['drive'] == '정지' and f['stop_reason'] in ('obstacle_front', 'obstacle_rear', 'decel') and f['stopped_s'] and f['stopped_s'] >= 30:
            L.append(f"Blocked for: {f['stopped_s']} s (over 30 s)")
        L.append('People nearby: unknown (no AI result)' if p is None else
                 f"People nearby: {p['count']}" + (f", nearest {p['nearest_m']} m" if p['count'] and p['nearest_m'] is not None else
                                                (', distance unknown' if p['count'] else '')))
        L.append('Battery: unknown' if b is None else f"Battery: {b['pct']}% ({EN_LEVEL[b['level']]})" + (', charging' if b['charging'] else ''))
        if pr:
            s = []
            if pr.get('task'):
                s.append(f"task {pr['task']}" + (' (done)' if pr.get('status') == 'done' else ''))
            if pr.get('destination'):
                s.append(f"destination {place(pr['destination'])}")
            if pr.get('remaining_m') is not None:
                s.append(f"remaining {pr['remaining_m']} m")
            if pr.get('late_min'):
                s.append(f"{pr['late_min']} min behind schedule")
            L.append('Progress: ' + (', '.join(s) if s else 'no info'))
        else:
            L.append('Progress: unknown')
        L.append(f"Current location: {place(f['location'])}" if f['location'] else 'Current location: unknown')
        if f['lift_present']:
            L.append(f"Lift: {EN_LIFT.get(f['lift'], 'unknown') if f['lift'] else 'unknown'}")
        L.append('Faults: ' + ('; '.join(_en_anomaly(a) for a in f['anomalies']) or 'none'))
        rp = f['stop_repeat']
        if rp and rp['count'] >= 2:
            L.append(f"Stops at this same place: {rp['count']} times in the last 10 min ({', '.join(rp['clocks'])})")
        if vlm and f['vlm_text']:
            L.append(f"VLM photo description (reference): {f.get('vlm_text_en') or f['vlm_text']}")
        ev = f['events'][-6:]
        if ev:
            L.append('Recent events (10 min):')
            for e in ev:
                L.append(f"- {e['clock']} {_en_event(e)}" + (f" @ {place(e['place'])}" if e['place'] else ''))
        L.append(f'This announcement: {PURPOSE_EN[purpose]}')
    names = {pr.get('destination'), f['location']} | {e['place'] for e in f['events']}
    return '\n'.join(L), {n for n in names if n}, P


def _en_anomaly(a):
    m = {'tilt': lambda: a['what'].replace('기울어짐', 'tilt'), 'rpm_timeout': lambda: 'RPM topic timeout',
         'depth_invalid': lambda: 'depth invalid', 'sensor_lost': lambda: f"{a['what']} signal lost",
         'motor_error': lambda: 'motor ' + a['what'].replace('모터', '').strip(), 'diag': lambda: 'diagnostics: ' + a['what']}
    return m.get(a['kind'], lambda: a['what'])()


def _en_event(e):
    d = e['detail']
    if e['kind'] == 'stop':
        for k, v in REASON_KO.items():
            if d.startswith(v):
                rest = d[len(v):].strip('()')
                return 'stopped: ' + EN_REASON[k] + (f' ({EN_NAMES.get(rest, rest)})' if rest else '')
    if e['kind'] == 'battery':
        m = re.match(r'배터리 (\S+) (\d+)%', d)
        if m:
            return f'battery {EN_LEVEL.get(m.group(1), m.group(1))} {m.group(2)}%'
    if e['kind'] == 'arrive':
        return 'arrived'
    if e['kind'] in ('task_start', 'task_done'):
        return EN_EVENT[e['kind']] + ': ' + d.split(':', 1)[-1].strip()
    if e['kind'] == 'lift':
        return 'lift ' + {'리프트 올리는 중': 'raising', '리프트 내리는 중': 'lowering'}.get(d, d)
    if e['kind'] == 'error':
        return 'error: ' + ({'비상정지': 'emergency stop'}.get(d, d.replace('기울어짐', 'tilt')))
    return EN_EVENT.get(e['kind'], e['kind'])


# ---------------- 지시문 ----------------
SYS_KO = """너는 물류 AMR(자율주행 로봇)의 상태 안내 문장을 쓴다. [사실]에 적힌 것만 쓴다.
규칙
1. [사실]에 없는 숫자, 장소, 원인, 앞으로의 계획을 쓰지 않는다. 숫자는 [사실]에 적힌 값 그대로 쓴다.
2. 정지 이유가 '모름'이면 원인을 짐작하지 말고 "원인 확인 중"이라고 쓴다. '모름'인 값은 지어내지 않는다.
3. public: 로봇 주변 사람에게 스피커로 하는 말. 1문장, 존댓말, 그 사람이 할 일 위주. 숫자는 되도록 쓰지 않는다. [이번 안내]에 맞춘다. [이번 안내]가 '없음'이면 빈 문자열 ""로 둔다.
4. control: 관제 화면용. 2문장 이내. 지금 상태, 원인, 중요한 숫자. 여러 사실이 겹치면 무엇이 문제인지 묶어서 말한다.
5. numbers: public과 control에 쓴 숫자를 모두 적는다.
6. JSON 한 줄만 출력한다: {"public": "...", "control": "...", "numbers": ["..."]}"""

SYS_EN = """You write status announcements for a logistics AMR (autonomous mobile robot). Use only what is in [Facts].
Rules
1. Never write a number, place, cause, or future plan that is not in [Facts]. Copy numbers exactly as written in [Facts].
2. If the stop reason is 'unknown', do not guess; write "cause under investigation". Do not invent values that are 'unknown'.
3. Keep place tags like [P1] exactly as they are.
4. public: what the speaker says to people near the robot. One sentence, polite, focused on what they should do. Avoid numbers. Match [This announcement]. If [This announcement] is 'none', leave public as an empty string "".
5. control: for the control-room screen. At most two sentences: current state, cause, key numbers. If several facts overlap, say together what the problem is.
6. numbers: list every number used in public and control.
7. Output one JSON line only: {"public": "...", "control": "...", "numbers": ["..."]}"""


def prompt(f, purpose, lang):
    facts, places, P = render(f, purpose, lang)
    if lang == 'ko':
        return SYS_KO, '[사실]\n' + facts, places, P, facts
    return SYS_EN, '[Facts]\n' + facts, places, P, facts


# ---------------- 검사 ----------------
NUM_RE = re.compile(r'\d+(?:\.\d+)?')
KO_NUM = {'한': 1, '하나': 1, '두': 2, '둘': 2, '세': 3, '셋': 3, '네': 4, '넷': 4, '다섯': 5, '여섯': 6, '일곱': 7, '여덟': 8, '아홉': 9, '열': 10}
KO_NUM_RE = re.compile(r'(?<![가-힣])(한|하나|두|둘|세|셋|네|넷|다섯|여섯|일곱|여덟|아홉|열)\s?(명|번|개|대|차례|곳|가지)')
PLACE_RE = re.compile(r'[A-Z가-힣]동\s?[가-힣]*(?:장|창고)|\d+번\s?(?:컨베이어|라인|도크|게이트|창고)|[가-힣]*(?:입고장|출고장|충전소|창고|도크|게이트)')


def numbers_in(text, places=()):
    t = text
    for n in sorted(places, key=len, reverse=True):
        t = t.replace(n, ' ')
    t = re.sub(PLACE_RE, ' ', t)
    out = [float(x) for x in NUM_RE.findall(t)]
    out += [float(KO_NUM[m.group(1)]) for m in KO_NUM_RE.finditer(t)]
    return out


def allowed_numbers(facts_text, places):
    nums = set(numbers_in(facts_text, places))
    extra = set()
    for x in nums:
        if x < 10 and x != int(x):
            extra.add(round(x * 100, 1))  # m → cm
    return nums | extra


def sentences(text):
    parts = [s for s in re.split(r'(?<=[.!?。])\s+', text.strip()) if s.strip()]
    return len(parts)


def check(text, facts_text, places_ok, table_names, who):
    """한 문장 묶음 검사. 반환 dict(ok, why, bad_numbers, bad_places, n_sent)."""
    why = []
    allowed = allowed_numbers(facts_text, places_ok | set(table_names))
    nums = numbers_in(text, places_ok | set(table_names))
    bad_n = sorted({x for x in nums if x not in allowed})
    found = {n for n in table_names if n in text} | {m.group(0).strip() for m in PLACE_RE.finditer(text)}
    bad_p = sorted(p for p in found if p and not any(p.replace(' ', '') in ok.replace(' ', '') for ok in places_ok))
    n = sentences(text)
    if bad_n:
        why.append('number')
    if bad_p:
        why.append('place')
    if not text.strip():
        why.append('empty')
    if (who == 'public' and n > 1) or (who == 'control' and n > 2):
        why.append('length')
    return {'ok': not why, 'why': why, 'bad_numbers': bad_n, 'bad_places': bad_p, 'n_sent': n}


def parse(raw):
    s, e = raw.find('{'), raw.rfind('}')
    if s < 0 or e < s:
        return None
    try:
        d = json.loads(raw[s:e + 1])
    except ValueError:
        return None
    if not isinstance(d.get('public'), str) or not isinstance(d.get('control'), str):
        return None
    return d


class Translator:
    """운영 번역기를 다른 파이썬 환경(.venv-translate)에서 돌리는 작은 하위 프로세스. 한 줄 JSON 목록 → 한국어 목록."""

    CODE = r'''
import sys, json, ctranslate2, sentencepiece as spm
sys.stdin.reconfigure(encoding="utf-8"); sys.stdout.reconfigure(encoding="utf-8")
m = sys.argv[1]
src = spm.SentencePieceProcessor(model_file=m + "/src.spm.model"); tgt = spm.SentencePieceProcessor(model_file=m + "/tgt.spm.model")
tr = ctranslate2.Translator(m, device="cpu", compute_type="int8", intra_threads=4)
for line in sys.stdin:
    texts = json.loads(line)
    r = tr.translate_batch(src.encode(texts, out_type=str), beam_size=2, max_decoding_length=128) if texts else []
    sys.stdout.write(json.dumps([tgt.decode(x.hypotheses[0]) for x in r], ensure_ascii=False) + "\n"); sys.stdout.flush()
'''

    def __init__(self, python, model):
        self.p = subprocess.Popen([python, '-I', '-c', self.CODE, model], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  text=True, encoding='utf-8', bufsize=1)
        self(['Warm up.'])

    def __call__(self, texts):
        self.p.stdin.write(json.dumps(texts, ensure_ascii=False) + '\n')
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())


def split_en(text):
    return [s for s in re.split(r'(?<=[.!?])\s+', text.strip()) if s]


class Writer:
    def __init__(self, llm, lang='ko', translator=None, table_names=(), max_tokens=160):
        self.llm, self.lang, self.tr, self.table = llm, lang, translator, list(table_names)
        self.max_tokens = max_tokens

    def write(self, f, purpose):
        """LLM 두 문장 + 검사. 반환 dict: public, control(검사 뒤 쓸 문장), mode별, 원문, 시간."""
        sys_, user, places, P, facts_text = prompt(f, purpose, self.lang)
        t0 = time.perf_counter()
        raw, info = self.llm.chat(sys_, user, self.max_tokens)
        llm_ms = (time.perf_counter() - t0) * 1e3
        d = parse(raw)
        rec = {'purpose': purpose, 'facts': facts_text, 'raw': raw, 'llm_ms': round(llm_ms), 'tokens_in': info.get('prompt'),
               'tokens_out': info.get('gen'), 'parsed': d is not None, 'lang': self.lang}
        tmpl_pub = templates.public(purpose, f) if purpose else None
        tmpl_ctl = templates.control(f)
        rec['public_tmpl'], rec['control_tmpl'] = tmpl_pub, tmpl_ctl
        rec['facts_ko'] = facts_text if self.lang == 'ko' else render(f, purpose, 'ko')[0]
        if d is None:
            rec.update(public=tmpl_pub, control=tmpl_ctl, public_mode='template', control_mode='template', why='parse')
            rec['total_ms'] = rec['llm_ms']
            return rec
        pub, ctl = d['public'].strip(), d['control'].strip()
        rec['numbers_listed'] = d.get('numbers')
        if self.lang == 'en':
            rec['public_en'], rec['control_en'] = pub, ctl
            t1 = time.perf_counter()
            ps, cs = split_en(pub), split_en(ctl)
            ko = self.tr(ps + cs) if (ps or cs) else []
            fix = lambda s: s if re.search(r'[.!?]$', s) else s + '.'
            pub = ' '.join(fix(P.back(x)) for x in ko[:len(ps)])
            ctl = ' '.join(fix(P.back(x)) for x in ko[len(ps):])
            rec['translate_ms'] = round((time.perf_counter() - t1) * 1e3)
            facts_ko, _, _ = render(f, purpose, 'ko')
        else:
            facts_ko = facts_text
        rec['public_llm'], rec['control_llm'] = pub, ctl
        cp = check(pub, facts_ko, places, self.table, 'public') if purpose else {'ok': False, 'why': ['not_needed'], 'bad_numbers': [], 'bad_places': [], 'n_sent': 0}
        cc = check(ctl, facts_ko, places, self.table, 'control')
        rec['check_public'], rec['check_control'] = cp, cc
        rec['public'], rec['public_mode'] = (pub, 'llm') if cp['ok'] else (tmpl_pub, 'template')
        rec['control'], rec['control_mode'] = (ctl, 'llm') if cc['ok'] else (tmpl_ctl, 'template')
        rec['total_ms'] = round((time.perf_counter() - t0) * 1e3)
        return rec
