"""12/18 주변 안내 한국어 끊어 말하기(사용자 "2로 ㄱㄱ") 시험. ROS 필요 없음.
- ft3 실제 출력(12/14·12/15 장비 테스트, 12/16·12/18 녹화)과 틀 문장이 바뀌는지
- "로봇이"로 시작하지 않는 문장·관제 문장은 그대로인지, 설정이 없으면 예전 그대로인지
"""
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ko_cases  # noqa: E402
from amr_status_voice import core, ko  # noqa: E402

T = core.engine4.T


@pytest.fixture
def split_on():
    old = ko.PUBLIC_SPLIT
    ko.PUBLIC_SPLIT = True
    yield
    ko.PUBLIC_SPLIT = old


FT3 = {  # ft3 실제 번역 → 끊어 말하기
    '로봇이 출발하니 길에서 비켜 주세요.': '출발합니다. 길에서 비켜 주세요.',
    '로봇이 목적지에 도착했습니다.': '목적지에 도착했습니다.',
    '로봇이 도착했습니다. 로봇 길에서 비켜 주세요.': '도착했습니다. 로봇 길에서 비켜 주세요.',  # 표에 없는 꼴: "로봇이"만 뺌
    '앞에 장애물이 있어 멈췄습니다. 비켜 주세요.': '앞에 장애물이 있어 멈췄습니다. 비켜 주세요.',
    '뒤에 장애물이 있어 멈췄습니다. 비켜 주세요.': '뒤에 장애물이 있어 멈췄습니다. 비켜 주세요.',
    '리프트가 내려가는 중이니 떨어져 주세요.': '리프트가 내려가는 중이니 떨어져 주세요.',
    '리프트에 이상이 있으니 가까이 오지 마세요.': '리프트에 이상이 있으니 가까이 오지 마세요.',
}
EXTRA = {
    '로봇이 멈췄으니 비켜 주세요.': '멈췄습니다. 비켜 주세요.',
    '로봇이 후진하니 비켜 주세요.': '후진합니다. 비켜 주세요.',
    '로봇이 앞으로 움직이니 조심하세요.': '앞으로 움직입니다. 조심하세요.',
    '로봇이 무거우니 조심하세요.': '무거우니 조심하세요.',  # 표에 없는 어미: "로봇이"만
}


def test_ft3_outputs():
    for a, b in {**FT3, **EXTRA}.items():
        assert ko.public_ko(a) == b, (a, ko.public_ko(a))
        assert ko.public_ko(b) == b  # 두 번 걸어도 같음


def test_templates_split(split_on):
    want = {'start': '출발합니다. 주의해 주세요.', 'backup': '뒤로 갑니다. 비켜 서 주세요.',
            'rotate': '제자리에서 돕니다. 떨어져 주세요.', 'arrive': '목적지에 도착했습니다.'}
    f = ko_cases.base()
    for kind, s in want.items():
        assert T.public(kind, f, 'ko') == s
    for kind in ('estop', 'motor_fault', 'lift', 'obstacle_stop'):
        assert not T.public(kind, dict(f, lift='raising', drive='stopped', reason='obstacle_front'), 'ko').startswith('로봇이')
    assert not [ko_ for k, n, en, ko_ in ko_cases.cases() if k == 'public' and ko_.startswith('로봇이')]  # 주변 틀 문장 모두
    assert T.public('start', f, 'en') == 'The robot is starting to move, please watch out.'  # 영어는 그대로


def test_control_unchanged(split_on):
    assert T.control(dict(ko_cases.base(), drive='idle'), 'ko').startswith('로봇이')  # 관제는 주어 있는 그대로
    ko.PUBLIC_SPLIT = False
    before = {n: ko_ for k, n, en, ko_ in ko_cases.cases() if k != 'public'}
    ko.PUBLIC_SPLIT = True
    after = {n: ko_ for k, n, en, ko_ in ko_cases.cases() if k != 'public'}
    assert before == after


def test_default_off_unchanged():
    old = ko.PUBLIC_SPLIT
    ko.PUBLIC_SPLIT = False
    try:
        assert T.public('start', ko_cases.base(), 'ko') == '로봇이 출발하니 주의해 주세요.'
    finally:
        ko.PUBLIC_SPLIT = old


def test_engine_setting():
    e = core.LiveEngine(core.load_config(None, {'voice.ko_split': True}), None, sync_llm=True, log=lambda *a: None)
    assert ko.PUBLIC_SPLIT is True
    core.LiveEngine(core.load_config(), None, sync_llm=True, log=lambda *a: None)
    assert ko.PUBLIC_SPLIT is False and e
