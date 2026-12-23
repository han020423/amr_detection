"""12/14 한국어 틀 문장 시험. ROS 필요 없음.
- 모든 주변·관제·요약 틀이 한국어로 나오고, 영어 낱말이 섞이지 않는다(허용: AMR, VLM, RPM, 단위 m·%·°, 모터 오류·구역 이름처럼 원래 영어 값).
- 주변 안내는 존댓말로 끝난다(…요.).
- 영어 틀은 바뀌지 않는다(고친 것은 lang='ko'뿐).
- 숫자는 영어와 한국어가 같다.
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ko_cases  # noqa: E402

ALLOWED = {'AMR', 'VLM', 'RPM', 'm'}  # 12/14: 고장 이름·경로 실패 이유 등 알려진 값은 한국어 표로 옮겨 허용 목록에서 뺐다


def _english_words(s):
    return [w for w in re.findall(r'[A-Za-z]+', s) if w not in ALLOWED]


def test_all_korean():
    bad = [(k, n, ko) for k, n, en, ko in ko_cases.cases() if _english_words(ko)]
    assert not bad, bad


def test_public_polite():
    for k, n, en, ko in ko_cases.cases():
        if k == 'public':
            assert ko.endswith('요.') or ko.endswith('다.'), (n, ko)


def test_numbers_match():
    for k, n, en, ko in ko_cases.cases():
        ne = sorted(re.findall(r'\d+(?:\.\d+)?', en))
        nk = sorted(re.findall(r'\d+(?:\.\d+)?', ko))
        assert ne == nk, (n, en, ko)


def test_english_unchanged():
    """고친 판의 영어 틀 = 엔진 복사본 원래 영어 틀."""
    sys.path.insert(0, os.path.join(HERE, '..', 'amr_status_voice', 'engine_v6', 'v2'))
    import importlib
    orig = importlib.import_module('templates')
    from amr_status_voice import core
    f = ko_cases.base()
    for kind in ('estop', 'backup', 'obstacle_stop', 'start', 'arrive', 'lift'):  # 12/23 motor_fault는 관제 원인 문장(test_motor_fault_cause_and_josa)
        for o in (None, ko_cases.ob('person'), ko_cases.ob('kiosk'), ko_cases.ob('white box', 'rear')):
            g = dict(f, obstacle=o, drive='stopped', reason='obstacle_front')
            assert core.engine4.T.public(kind, g, 'en') == orig.public(kind, g, 'en')


def test_obstacle_wording():
    d = {n: ko for k, n, en, ko in ko_cases.cases() if k == 'public'}
    assert d['키오스크 정지'] == '앞에 키오스크가 있어 멈췄습니다. 길을 비워 주세요.'
    assert d['표에 없는 이름 정지'] == '앞에 물건이 있어 멈췄습니다. 길을 비워 주세요.'
    assert '치워' not in ''.join(d.values())


def test_glossary_wording():
    """12/14 사용자 확인: 틀 문장도 낱말 규칙(재계획·구간·모터 오류·경고 N건)을 따른다."""
    rows = {(k, n): ko for k, n, en, ko in ko_cases.cases()}
    assert rows[('public', '모터 오류')] == '모터 오류(과전류)로 멈췄습니다. 모터 구동기를 확인하세요.'  # 12/23: 관제 확정 원인 문장 그대로
    assert rows[('control', '경로 다시 계산')].startswith('로봇이 경로를 재계획하고 있습니다')
    assert rows[('summary', '진행 중(정지 없음)')].startswith('구간 진행 중:')
    assert '모터 경고 4건 누적' in rows[('control', '주행 + 모터 경고')]


def test_motor_fault_cause_and_josa():
    """12/23: 모터 오류 주변 안내는 관제 확정 원인 문장과 같음(12/15 "멈췄다고 말하지 않음"은 사용자 "② 원인만"으로 바뀜),
    영어 끝 낱말 조사는 읽는 소리대로."""
    rows = {(k, n): (en, ko) for k, n, en, ko in ko_cases.cases()}
    en, ko_ = rows[('public', '모터 오류')]
    assert en == 'The robot stopped because of a motor fault (overcurrent). Check the motor driver.' and '떨어져' not in ko_
    from amr_status_voice.ko import josa
    assert josa('다른 AMR', '이', '가') == '다른 AMR이' and josa('CCTV', '이', '가') == 'CCTV가'
    assert josa('키오스크', '이', '가') == '키오스크가' and josa('상자', '이', '가') == '상자가' and josa('선반', '이', '가') == '선반이'


def test_unknown_value_kept():
    """표에 없는 값은 받은 그대로(정보를 잃지 않게). 영어 틀은 영어 값 그대로."""
    from amr_status_voice import core
    f = dict(ko_cases.base(), drive='stopped', reason='motor_fault', motor_fault='brake stuck', stopped_s=2)
    assert '(brake stuck)' in core.engine4.T.control(f, 'ko')
    f = dict(f, motor_fault='overcurrent')
    assert '과전류' in core.engine4.T.control(f, 'ko') and 'overcurrent' in core.engine4.T.control(f, 'en')
