"""한국어 틀 문장(12/14, 사용자 결정 "1 새 토픽으로 2 틀도 만들고"). 엔진 복사본(engine_v6/v2/templates.py)의 한국어 틀을 쓰되,
노드 쪽에서 몇 군데만 고친다(엔진 복사본은 고치지 않음 — core.py가 불러올 때 이 함수로 바꿔 끼운다).

고친 곳
- 주변 안내 장애물 정지: "…있어 멈췄으니 치워 주세요"(키오스크 등은 치울 수 없음) → 영어 "please clear the path"와 같게 "길을 비워 주세요".
- 등록 이름·물체 이름이 한국어 표에 없으면 영어가 그대로 섞였다 → '물건'(TTS가 영어를 읽지 않게).
- 요약: 정지 원인 이름이 표에 없으면 영어가 남았다 → '물건'.
영어 틀(lang='en')은 그대로 둔다.
"""
import re

WHAT_KO = {'person': '사람', 'kiosk': '키오스크', 'black chair': '검은 의자', 'another AMR': '다른 AMR', 'forklift': '지게차',
           'cart': '카트', 'pallet jack': '핸드 파렛트', 'chair': '의자', 'box': '상자', 'pallet': '파렛트', 'desk': '책상',
           'table': '탁자', 'rack': '선반', 'door': '문', 'obstacle': '장애물'}


def josa(word, a, b):
    ch = word[-1]
    if '가' <= ch <= '힣':
        return word + (a if (ord(ch) - 0xAC00) % 28 else b)
    return word + b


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
            return orig_public(kind, f, lang)
        ob = f.get('obstacle')
        rear = ob and ob.get('dir') == 'rear'
        side = '뒤' if rear else '앞'
        if ob and ob.get('what') == 'person':
            return f'{side}에 사람이 있어 멈췄습니다. 길을 비켜 주세요.'
        if ob and ob.get('what'):
            return f"{side}에 {josa(what_ko(ob['what']), '이', '가')} 있어 멈췄습니다. 길을 비워 주세요."
        if f.get('reason') == 'safety_stop':
            return '로봇 가까이에 누가 있어 멈췄습니다. 떨어져 주세요.'
        return f'{side}에 장애물이 있어 멈췄습니다. 길을 비워 주세요.'
    public._ko_patched = True
    T.public = public

    orig_tmpl = summary_mod.Legs.template

    def template(self, f, now, kind, lang='en'):
        s = orig_tmpl(self, f, now, kind, lang)
        if lang == 'ko':  # 표에 없는 정지 원인(영어 낱말) → 물건
            s = re.sub(r"(?<=[(, ])[A-Za-z][A-Za-z' ]*[A-Za-z](?= \d+번)", lambda m: 'AMR' if m.group(0) == 'AMR' else '물건', s)
        return s
    summary_mod.Legs.template = template
