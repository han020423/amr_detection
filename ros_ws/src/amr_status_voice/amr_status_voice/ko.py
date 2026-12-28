"""한국어 틀 문장(12/14, 사용자 결정 "1 새 토픽으로 2 틀도 만들고"). 엔진 복사본(engine_v6/v2/templates.py)의 한국어 틀을 쓰되,
노드 쪽에서 몇 군데만 고친다(엔진 복사본은 고치지 않음 — core.py가 불러올 때 이 함수로 바꿔 끼운다).

고친 곳
- 주변 안내 장애물 정지: "…있어 멈췄으니 치워 주세요"(키오스크 등은 치울 수 없음) → 영어 "please clear the path"와 같게 "길을 비워 주세요".
- 등록 이름·물체 이름이 한국어 표에 없으면 영어가 그대로 섞였다 → '물건'(TTS가 영어를 읽지 않게).
- 요약: 정지 원인 이름이 표에 없으면 영어가 남았다 → 원인 표(REASON_KO)·물건 표로 옮기고, 둘 다 없으면 '물건'.
- 관제: 제어에서 받은 값(모터 고장 이름·위치 상태·경로 실패 이유·안전 구역 이름·요청 거절 이유)이 영어로 남았다
  → 지금 알려진 값만 한국어 표로 옮긴다(12/14 총괄 지시). 표에 없는 값은 받은 그대로 둔다(정보를 잃지 않게).
영어 틀(lang='en')은 그대로 둔다.
"""
import re

WHAT_KO = {'person': '사람', 'kiosk': '키오스크', 'black chair': '검은 의자', 'AMR': 'AMR', 'forklift': '지게차',
           'cart': '카트', 'pallet jack': '핸드 파렛트', 'chair': '의자', 'box': '상자', 'pallet': '파렛트', 'desk': '책상',
           'table': '탁자', 'rack': '선반', 'door': '문', 'obstacle': '장애물'}


# 제어에서 받는 값 → 한국어(12/14, 엔진·시나리오·기록에 나온 값만). 번역기(ft3) 낱말 규칙 표에도 같이 쓴다.
FAULT_KO = {'overcurrent': '과전류', 'overload': '과부하', 'over rated load': '정격 초과', 'temperature high': '온도 높음',
            'encoder timeout': '엔코더 응답 없음', 'communication timeout': '통신 끊김', 'fault': '원인 모름'}
LOC_KO = {'TRACKING': '정상', 'WAITING_FOR_MAP_TO_BASE_TF': '지도 기준 위치 기다림', 'STALE_LOCALIZATION_TF': '위치 정보 늦음',
          'INVALID_LOCALIZATION_POSE': '위치 값 이상'}
PATH_FAIL_KO = {'no valid path': '쓸 수 있는 경로 없음', 'no path': '경로 없음', 'no collision-free path': '부딪히지 않는 경로 없음',
                'no collision-free path to goal': '목적지까지 부딪히지 않는 경로 없음', 'path failed': '원인 모름'}
ZONE_KO = {'front_stop': '앞 정지 구역'}
REQUEST_KO = {'station is not reachable from the current map': '현재 지도에서 갈 수 없는 스테이션',
              'DRIVE_BUSY': '다른 주행 중', 'no reason given': '사유 없음'}  # 12/16 map_ ACS errorType
# 요약 정지 원인(엔진 facts.REASON_EN 값) → 한국어
REASON_KO = {'emergency stop': '비상정지', 'motor fault': '모터 오류', 'localization lost': '위치 잃음', 'safety zone stop': '안전 구역 정지',
             'path brake': '경로 제동', 'obstacle ahead': '장애물', 'obstacle behind': '뒤 장애물', 'drive on hold': '주행 보류',
             'stale velocity command': '오래된 속도 명령', 'invalid drive command': '주행 명령 이상',
             'cause unknown': '원인 모름'}


def _v(table, x):
    return table.get(x, x) if isinstance(x, str) else x


def values_ko(f):
    """관제 한국어 틀용: 받은 영어 값을 한국어로 바꾼 사실 사본(원래 f는 그대로)."""
    return dict(f, motor_fault=_v(FAULT_KO, f.get('motor_fault')), loc=_v(LOC_KO, f.get('loc')),
                path_fail=_v(PATH_FAIL_KO, f.get('path_fail')), safety_zone=_v(ZONE_KO, f.get('safety_zone')),
                request_message=_v(REQUEST_KO, f.get('request_message')))


def stop_ko(k):
    """요약 정지 원인 이름(영어 원인 또는 물체 이름) → 한국어."""
    return REASON_KO.get(k) or WHAT_KO.get(k) or '물건'


LATIN_BATCHIM = set('LMNRlmnr')  # 영어 글자 읽기 끝에 받침: 엘·엠·엔·알 (AMR → 에이엠알 → "AMR이")
DIGIT_BATCHIM = set('013678')  # 영·일·삼·육·칠·팔


def josa(word, a, b):
    """a: 받침 있을 때(이·을·은), b: 없을 때(가·를·는). 끝이 영어 글자·숫자면 읽는 소리로 정한다(12/15)."""
    ch = word.rstrip()[-1]
    if '가' <= ch <= '힣':
        return word + (a if (ord(ch) - 0xAC00) % 28 else b)
    if ch in LATIN_BATCHIM or ch in DIGIT_BATCHIM:
        return word + a
    return word + b


# 12/18 주변 안내 문체 ②(사용자 "2로 ㄱㄱ"): "로봇이 ~하니 ~해 주세요." → "~합니다. ~해 주세요."(두 마디로 끊어 말하기).
# 주변(public) 한국어에만, "로봇이 "로 시작하는 문장만. 아래 표에 없는 어미는 "로봇이 "만 빼고 그대로(이상한 문장을 만들지 않게).
# 틀 문장(install의 public)과 node.py의 주변 안내 번역(ft3) 결과에 같이 건다. 켜고 끄기: 엔진 설정 voice.ko_split(LiveEngine이 PUBLIC_SPLIT을 바꿈).
PUBLIC_SPLIT = False
SPLIT_RULES = [
    (re.compile(r'^뒤로 움직이니\s+(.+)$'), r'뒤로 갑니다. \1'),
    (re.compile(r'^(\S+)하니\s+(.+)$'), r'\1합니다. \2'),  # 출발하니 → 출발합니다.
    (re.compile(r'^((?:.+\s)?)움직이니\s+(.+)$'), r'\1움직입니다. \2'),
    (re.compile(r'^((?:.+\s)?)도니\s+(.+)$'), r'\1돕니다. \2'),  # 제자리에서 도니 → 제자리에서 돕니다.
]
PAST_NI = re.compile(r'^(.*\S)으니\s+(.+)$')  # 과거 받침 ㅆ + 으니(멈췄으니·했으니·도착했으니) → ~습니다.


def _jong_ss(ch):
    return '가' <= ch <= '힣' and (ord(ch) - 0xAC00) % 28 == 20  # 받침 ㅆ


def public_ko(text):
    """주변 안내 한국어 끊어 말하기(PUBLIC_SPLIT일 때 부름). '로봇이 '로 시작하지 않으면 그대로."""
    if not text or not text.startswith('로봇이 '):
        return text
    rest = text[len('로봇이 '):]
    for pat, rep in SPLIT_RULES:
        if pat.match(rest):
            return pat.sub(rep, rest)
    m = PAST_NI.match(rest)
    if m and _jong_ss(m.group(1)[-1]):
        return f'{m.group(1)}습니다. {m.group(2)}'
    return rest


def fix_ko(s):
    """12/24 사용자 "AMR로 바꾸고": 한국어 마지막 단계에서 "다른 AMR" → "AMR"(번역 모델이 another AMR를 옮긴 것 등, 조사는 그대로 맞음).
    12/28: "(등록된 물체)" 표시도 뺌."""
    if not isinstance(s, str):
        return s
    s = re.sub(r'\s*\(\s*등록(?:된|한) 물체\s*\)', '', s.replace('다른 AMR', 'AMR'))  # 12/28 ①: "AMR(등록된 물체)이" → "AMR이"
    return re.sub(r'등록(?:된|한) 물체(?:인|로 확인된)\s+', '', s)


def what_ko(what):
    if not what:
        return '장애물'
    return WHAT_KO.get(what, '물건')


def install(engine4, summary_mod):
    """engine4.T.public(lang='ko')와 summary Legs.template(lang='ko')를 고친 판으로 바꾼다."""
    T = engine4.T
    if getattr(T.public, '_ko_patched', False):
        return
    orig_public = T.public

    def public(kind, f, lang='en'):
        if lang != 'ko' or kind != 'obstacle_stop':
            s = orig_public(kind, f, lang)
            return public_ko(s) if lang == 'ko' and PUBLIC_SPLIT else s
        ob = f.get('obstacle')
        rear = ob and ob.get('dir') == 'rear'
        side = '뒤' if rear else '앞'
        if ob and ob.get('what') == 'person':
            return f'{side}에 사람이 있어 멈췄습니다. 길을 비켜 주세요.'
        if ob and ob.get('what'):
            return f"{side}에 {josa(what_ko(ob['what']), '이', '가')} 있어 멈췄습니다. 길을 비워 주세요."
        if f.get('reason') == 'safety_stop':
            return '로봇 가까이에 사람이 있어 멈췄습니다. 떨어져 주세요.'
        return f'{side}에 장애물이 있어 멈췄습니다. 길을 비워 주세요.'
    public._ko_patched = True
    T.public = public

    orig_control = T.control

    def control(f, lang='en'):
        return orig_control(values_ko(f) if lang == 'ko' else f, lang)
    T.control = control

    orig_tmpl = summary_mod.Legs.template

    def template(self, f, now, kind, lang='en'):
        if lang != 'ko' or not self.leg['stops']:
            return orig_tmpl(self, f, now, kind, lang)
        s = orig_tmpl(self, f, now, kind, lang)  # 정지 칸만 다시 쓴다(엔진과 같은 묶음: 괄호 안 물체 이름, 없으면 원인)
        from collections import Counter
        c = Counter(re.sub(r'.*\((.*)\).*', r'\1', x['detail']) if '(' in x['detail'] else x['detail'] for x in self.leg['stops'])
        st = f"정지 {len(self.leg['stops'])}번(" + ', '.join(f'{stop_ko(k)} {v}번' for k, v in c.items()) + ')'
        return re.sub(r'정지 \d+번\(.*?\)(?=, 배터리|\.$)', lambda m: st, s, count=1)
    summary_mod.Legs.template = template
