"""v23 B′ 문장 만들기(writer23) 단위 시험: 검사에 걸리면 틀 문장, 판 바꾸기, 주변 재사용. ROS 필요 없음.
LLM 대신 정해진 답을 돌려주는 가짜를 쓰고, 사실 글·스냅샷은 실제 엔진으로 가상 운행(R1)을 돌려 얻는다.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from amr_status_voice import core, writer23  # noqa: E402

GOOD = 'The robot is driving with the only waypoint passed and about 30 m to the final goal, after a 6 s stop for a person 11 s ago. The battery is low at 33%.'


class FakeLLM:
    name = 'fake'

    def __init__(self, control, public='The robot is starting to move, please stay clear of its path.'):
        self.control, self.public, self.n = control, public, {'control': 0, 'public': 0}

    def chat(self, system, user, max_tokens=160, shots=()):
        who = 'control' if 'control room' in system else 'public'
        self.n[who] += 1
        return (self.control if who == 'control' else self.public), {'prompt': 1, 'gen': 1}


# 실제 v23 시험 사례(nn_P R27:A t=129.1, R25 출발): 엔진 스냅샷 f와 사실 글(experiments/voice_status/v23/dump_cases23.py로 꺼냄)
import json  # noqa: E402
CASES = json.load(open(os.path.join(HERE, 'fixtures', 'v23_cases.json'), encoding='utf-8'))
F, FACTS = CASES['restart']['f'], CASES['restart']['facts']  # 11초 전 6초 정지 후 재출발, 배터리 낮음 33%
FS, FACTS_S = CASES['start']['f'], CASES['start']['facts']


def _w(control, version='v23_bprime', ago=True, cache=None):
    return writer23.Writer23(FakeLLM(control), version, ago, cache or writer23.PublicCache(0))


def _write(w, purpose=None):
    if purpose:
        return w.write_facts(FS, FACTS_S, purpose)
    return w.write_facts(F, FACTS, purpose)


def test_ago_as_duration_goes_template():
    r = _write(_w('The robot is driving again after a 11 s stop for a person ahead. The battery is low at 33%.'))
    assert r['control_mode'] == 'template'
    assert 'v23:ago_as_duration' in r['check_control']['why']


def test_good_text_goes_out():
    r = _write(_w(GOOD))
    assert r['control_mode'] == 'llm' and r['control'] == GOOD, r['check_control']


def test_ago_check_off_keeps_llm_text():
    r = _write(_w('The robot is driving again after a 11 s stop for a person ahead. The battery is low at 33%.', ago=False))
    assert 'v23:ago_as_duration' not in r['check_control']['why']


def test_made_up_battery_goes_template():
    r = _write(_w('The robot is driving again after a 6 s stop for a person ahead. The battery is low at 21%.'))
    assert r['control_mode'] == 'template'


def test_unreadable_answer_goes_template():
    r = _write(_w('{"control": ""}'))
    assert r['control_mode'] == 'template' and r['parsed'] is False


def test_versions_build_calls():
    for v in ('v23_bprime', 'v22_a', 'v15b'):
        calls = _w(GOOD, v).calls(FACTS, 'start')
        assert [c[0] for c in calls] == ['public', 'control'], v
    u = dict((c[0], c[2]) for c in _w(GOOD, 'v23_bprime').calls(FACTS, None))['control']
    assert 'that stop began 11 s ago' in u  # 정지 문장 w1
    u = dict((c[0], c[2]) for c in _w(GOOD, 'v22_a').calls(FACTS, None))['control']
    assert 'It stopped 11 s ago' in u  # v22 문장
    assert writer23.make_writer(FakeLLM(GOOD), 'v8').__class__.__name__ == 'Writer8'


def test_public_reuse():
    cache = writer23.PublicCache(8)
    w = _w(GOOD, cache=cache)
    for _ in range(3):
        _write(w, 'start')
    assert w.llm.n['public'] == 1 and w.llm.n['control'] == 3


def test_summary_no_battery_example():
    shots = core.C23.summary_shots(True)
    assert len(shots) == 2 and 'Battery' not in shots[1][0] and 'battery' not in shots[1][1]
    assert 'If there is no Battery line, do not mention the battery' in core.C23.SYS21
