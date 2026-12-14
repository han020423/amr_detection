"""12/14 ft3 번역 검사·한국어 고르기 시험.
- ko_check: 숫자 다름·낱말 규칙(lift→리프트, 엘리베이터 금지)·영어 남음·길이를 잡고, 맞는 번역은 통과시킨다.
- 노드 _ko: LLM 영어만 번역, 검사에 걸리면 한국어 틀 문장(why_ko), 틀 영어는 번역하지 않음, 번역 오류에도 틀 문장. (rclpy 있을 때)
- 모델이 있으면(AMR_FT3_MODEL 또는 저장소 models/) 실제 번역 몇 문장이 검사를 통과하는지.
"""
import glob
import os
import sys
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from amr_status_voice.ko_check import check  # noqa: E402


def test_check_pass():
    assert check('The robot has stopped because a person is 0.9 m ahead, please step aside.',
                 '앞 0.9m에 사람이 있어 멈췄습니다. 비켜 주세요.') == []
    assert check('The robot has stopped twice in the last 10 min.', '로봇이 최근 10분 동안 두 번 멈췄습니다.') == []
    assert check('Localization was lost 0 s ago.', '방금 위치를 잃었습니다.') == []  # 0초 전 = 방금
    assert check('Localization was lost 10 s ago.', '방금 위치를 잃었습니다.')  # 10초 전은 방금이 아님


def test_check_catches():
    en = 'The lift is going up, please keep away.'
    assert any(p.startswith('낱말') for p in check(en, '엘리베이터가 올라가니 가까이 오지 마세요.'))
    assert any(p.startswith('금지') for p in check(en, '리프트 엘리베이터가 올라가니 가까이 오지 마세요.'))
    assert any(p.startswith('숫자') for p in check('The robot is 30 m from the final goal.', '로봇이 최종 목적지에서 3m 떨어져 있습니다.'))
    assert any(p.startswith('영어') for p in check('The robot has stopped for a kiosk in front.', '앞에 kiosk가 있어 멈췄습니다 키오스크.'))
    assert any(p.startswith('길이') for p in check('The robot is driving to the final goal with about 30 m left.', '최종 목적지 30m'))
    assert check('x', '') == ['빈 번역']
    assert check('The robot has stopped for a kiosk, please clear the path.', '키오스크가 있어 멈췄습니다. 길이 비어 있습니다.')


def _node():
    pytest.importorskip('rclpy')
    from amr_status_voice import node
    logs = []
    dummy = types.SimpleNamespace(ko=True, tr=None, get_logger=lambda: types.SimpleNamespace(error=lambda *a, **k: logs.append(a)))
    return (lambda *a: node.StatusVoiceNode._ko(dummy, *a)), dummy, logs


def test_node_ko_choice():
    ko, d, logs = _node()
    assert ko('The robot is idle.', 'template', '로봇이 대기 중입니다.') == ('로봇이 대기 중입니다.', 'template', None)
    assert ko('The robot is idle now.', 'llm', '로봇이 대기 중입니다.') == ('로봇이 대기 중입니다.', 'template', None)  # 번역기 없음
    calls = []

    def tr(en):
        calls.append(en)
        return ('로봇이 지금 대기 중입니다.', [], 1.0) if 'idle' in en else (None, ['낱말 lift→리프트 없음'], 1.0)
    d.tr = tr
    assert ko('The robot is idle now.', 'llm', '로봇이 대기 중입니다.') == ('로봇이 지금 대기 중입니다.', 'translate', None)
    assert ko('The lift is up.', 'llm', '리프트 틀') == ('리프트 틀', 'template', '번역 검사: 낱말 lift→리프트 없음')
    assert ko('The robot is idle.', 'template', '로봇이 대기 중입니다.')[1] == 'template'
    assert calls == ['The robot is idle now.', 'The lift is up.']  # 틀 영어는 번역하지 않음

    def boom(en):
        raise RuntimeError('x')
    d.tr = boom
    assert ko('The robot is idle now.', 'llm', '틀') == ('틀', 'template', '번역 검사: 번역 오류')
    assert logs
    d.ko = False
    assert ko('The robot is idle.', 'template', '틀') is None


def _model():
    p = os.environ.get('AMR_FT3_MODEL') or next(iter(sorted(glob.glob(os.path.join(HERE, '..', '..', '..', '..', 'models',
                                                                                     'quickmt_en_ko_voice_ft3_*')))), '')
    if not p or not os.path.exists(os.path.join(p, 'model.bin')):
        pytest.skip('ft3 모델 없음')
    pytest.importorskip('ctranslate2')
    pytest.importorskip('sentencepiece')
    return p


def test_real_model_smoke():
    from amr_status_voice.translate import Translator
    tr = Translator(_model(), 2)
    ok = 0
    for en in ('The robot has stopped because a person is 0.9 m ahead, please step aside.',
               'The lift is going up, please keep away.',
               'The robot is driving to the final goal, about 30 m away, with 1 of 2 waypoints left.'):
        ko, p, ms = tr(en)
        ok += ko is not None
        assert ko is None or ('엘리베이터' not in ko)
    assert ok >= 2
    assert tr('The lift is going up, please keep away.')[2] == 0.0  # 같은 문장은 다시 번역하지 않음
