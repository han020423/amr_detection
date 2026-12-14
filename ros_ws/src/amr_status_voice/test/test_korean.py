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

ALLOWED = {'AMR', 'VLM', 'RPM', 'm', 'overcurrent', 'LOST', 'zone', 'A', 'no', 'valid', 'path'}  # 값으로 끼워 넣는 영어(원래 값)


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
    for kind in ('estop', 'motor_fault', 'backup', 'obstacle_stop', 'start', 'arrive', 'lift'):
        for o in (None, ko_cases.ob('person'), ko_cases.ob('kiosk'), ko_cases.ob('white box', 'rear')):
            g = dict(f, obstacle=o, drive='stopped', reason='obstacle_front')
            assert core.engine4.T.public(kind, g, 'en') == orig.public(kind, g, 'en')


def test_obstacle_wording():
    d = {n: ko for k, n, en, ko in ko_cases.cases() if k == 'public'}
    assert d['키오스크 정지'] == '앞에 키오스크가 있어 멈췄습니다. 길을 비워 주세요.'
    assert d['표에 없는 이름 정지'] == '앞에 물건이 있어 멈췄습니다. 길을 비워 주세요.'
    assert '치워' not in ''.join(d.values())
