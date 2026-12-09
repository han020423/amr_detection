"""12/07 리허설 뒤 고침 3가지(사람 디바운스·최소 간격 / AI 노드 rosout 따로 / 주변 안내 미리 만들기) 단위 시험. ROS 필요 없음."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from amr_status_voice import core  # noqa: E402

PUB = {'start': 'The robot is starting to move, please stay clear of its path.',
       'arrive': 'The robot has arrived at its destination.',
       'lift': 'The lift is going up, please stay clear.',
       'obstacle_stop': 'The robot has stopped because a person is in front, please step aside.'}


class FakeLLM:
    name = 'fake'

    def __init__(self):
        self.n = {'control': 0, 'public': 0}

    def chat(self, system, user, max_tokens=160, shots=()):
        who = 'control' if 'control room' in system else 'public'
        self.n[who] += 1
        if who == 'control':
            return 'The robot is driving.', {}
        kind = 'lift' if 'lift operation' in user else 'start' if 'starts moving' in user else 'arrive' if 'arrived' in user else 'obstacle_stop'
        return PUB[kind], {}


def _eng(**kw):
    return core.LiveEngine(core.load_config(), FakeLLM(), lift_present=True, sync_llm=True, log=lambda *a: None, **kw)


def test_defaults_off():
    e = _eng()
    assert not e.people_debounce and e.min_interval_s == 0 and not e.ai_rosout_separate and not e.voice_prebuilt
    assert e.prebuilt == {} and e.model.n['public'] == 0
    assert e._gate(10.0, ('x',) * 16)


def test_people_debounce():
    e = _eng(people_debounce=True)
    P = lambda c, m: {'count': c, 'nearest_m': m}  # noqa: E731
    assert e._debounce_people(P(1, 2.0), 0.0) == P(1, 2.0)
    assert e._debounce_people(P(2, 2.0), 0.1)['count'] == 1  # 바로는 안 바뀜
    assert e._debounce_people(P(1, 2.0), 0.2)['count'] == 1  # 깜빡임 → 후보 버림
    assert e._debounce_people(P(2, 2.0), 0.3)['count'] == 1
    assert e._debounce_people(P(2, 2.0), 2.4)['count'] == 2  # 2초 유지 → 바뀜
    assert e._debounce_people(P(2, 1.5), 2.5)['nearest_m'] == 2.0  # 1m 경계 안 넘으면 거리 그대로
    assert e._debounce_people(P(2, 0.8), 2.6)['nearest_m'] == 0.8  # 1m 안으로 → 바뀜
    assert e._debounce_people(None, 2.7)['count'] == 2  # 사람 없어짐도 2초 뒤
    assert e._debounce_people(None, 4.8) is None


def test_min_interval_gate():
    e = _eng(min_interval_s=5.0)
    k1 = ('moving', None, None, ('normal', False), (), 'raised', ('a', 1), None, 1, False, False, False, False, (), None, False)
    e._last_req = (100.0, k1)
    k_people = k1[:8] + (2,) + k1[9:]
    assert not e._gate(102.0, k_people)  # 사람 수만 바뀜, 5초 안 → 막음
    assert e._gate(105.5, k_people)  # 5초 지남 → 보냄
    k_stop = ('stopped',) + k1[1:]
    assert e._gate(101.0, k_stop)  # 큰 상태(정지) → 바로
    e.queue.append({'wait_llm': True, 'kind': 'start'})
    assert e._gate(101.0, k_people)  # 주변 안내 기다림 → 바로


def test_ai_rosout_separate():
    e = _eng(ai_rosout_separate=True)
    e.feed('/rosout', {'name': 'amr_vision', 'msg': 'ValueError: frame too old'}, 10.0)
    assert e.ai_errors_n == 1 and e.ai_state(20.0)['state'] == 'AI processing delay'
    assert e.ai_state(41.0)['state'] == 'ok'
    e.feed('/rosout', {'name': 'motor_driver', 'msg': 'overcurrent'}, 10.0)  # 로봇 노드는 그대로 엔진으로
    assert e.ai_errors_n == 1


def test_worker_priority():
    import threading
    import time
    w = core.LLMWorker(None)
    gate, order = threading.Event(), []
    w.submit(lambda: gate.wait(2))  # 돌고 있는 호출(끊지 않음)
    time.sleep(0.05)
    w.submit(lambda: order.append('control'))
    w.submit(lambda: order.append('summary'))
    w.submit(lambda: order.append('voice'), prio=0)
    gate.set()
    time.sleep(0.2)
    w.stop()
    assert order == ['voice', 'control', 'summary']


def test_voice_first_job():
    import time
    e = core.LiveEngine(core.load_config(), FakeLLM(), lift_present=True, sync_llm=False, log=lambda *a: None, voice_first=True)
    assert e.voice_first
    import json
    case = json.load(open(os.path.join(HERE, 'fixtures', 'v23_cases.json'), encoding='utf-8'))['start']
    q = {'prio': 4, 'kind': 'start', 't': 1.0, 'wait_llm': True, 'text': None, 'text_tmpl': 'tmpl', 'mode': 'template'}
    e.queue.append(q)
    e._voice_job(q, case['f'], 1.0)
    assert q['asked']  # 관제 요청에 묶이지 않음
    for _ in range(50):
        if e.done_voices:
            break
        time.sleep(0.02)
    e._apply_voices(1.5)
    rec = e.llm_log[-1]
    assert rec['kind'] == 'voice' and 'wait_running_ms' in rec and rec['used'] == 'yes'
    assert q['wait_llm'] is False and q['text'] == PUB['start'] and q['mode'] == 'llm', rec
    e.close()


def test_restart_after_stop():
    """정지 안내가 LLM을 기다리는 중 온 출발 안내: 끄면 버림(예전), 켜면 뒤에 세우고 아직 주행 중일 때만 냄."""
    case = __import__('json').load(open(os.path.join(HERE, 'fixtures', 'v23_cases.json'), encoding='utf-8'))['start']
    f = dict(case['f'])
    stop = {'prio': 3, 'kind': 'obstacle_stop', 't': 1.0, 'wait_llm': True, 'text': None, 'text_tmpl': 'stop', 'mode': 'template'}
    old = _eng()
    old.queue.append(dict(stop))
    old._request('start', f, 2.0)
    assert [q['kind'] for q in old.queue] == ['obstacle_stop'] and old.dropped[-1]['why'].startswith('lower_than_pending')
    new = _eng(restart_after_stop=True)
    new.queue.append(dict(stop))
    new._request('start', f, 2.0)
    assert [q['kind'] for q in new.queue] == ['obstacle_stop', 'start'] and new.deferred_starts == 1
    q = new.queue[-1]
    assert new._valid(q, dict(f, drive='moving')) and new._valid(q, dict(f, drive='rotating'))
    assert not new._valid(q, dict(f, drive='stopped'))  # 다시 멈췄으면 말하지 않음
    new.queue.clear()  # 정지 안내가 없으면 예전 그대로
    new._request('start', f, 4.0)
    assert new.queue[-1].get('after_stop') is None


def test_cancel_stale_control():
    """12/09 구조 변경 A: 관제만 만드는 요청이 도는 중 상태가 바뀌면 모델의 cancel_control을 한 번 부른다(주변 묶인 요청은 안 함)."""
    class M(FakeLLM):
        def __init__(self):
            super().__init__()
            self.cancels = 0

        def cancel_control(self):
            self.cancels += 1
            return 1
    e = core.LiveEngine(core.load_config(), M(), lift_present=True, sync_llm=True, log=lambda *a: None)
    import json
    case = json.load(open(os.path.join(HERE, 'fixtures', 'v23_cases.json'), encoding='utf-8'))['start']
    e.f = dict(case['f'])
    key = core.engine4.state_key(e.f)
    e.job = {'purpose': None, 'key': key, 'rec': {}}
    e._cancel_stale_control()
    assert e.model.cancels == 0  # 상태 그대로
    e.job['key'] = ('changed',)
    e._cancel_stale_control()
    e._cancel_stale_control()
    assert e.model.cancels == 1 and e.job['rec']['cancel_sent'] == 1 and e.canceled_control == 1
    e.job = {'purpose': 'start', 'key': ('changed',), 'rec': {}}
    e._cancel_stale_control()
    assert e.model.cancels == 1  # 주변 안내가 묶인 요청은 취소 안 함


def test_ros_action_kind_of():
    from amr_status_voice.llm_backends import RosActionLLM
    assert RosActionLLM.kind_of(core.C23.SYS21) == ('summary', 2)
    w = __import__('amr_status_voice.writer23', fromlist=['x']).Writer23(FakeLLM(), 'v23_bprime', True)
    case = __import__('json').load(open(os.path.join(HERE, 'fixtures', 'v23_cases.json'), encoding='utf-8'))['start']
    calls = {c[0]: c[1] for c in w.calls(case['facts'], 'start')}
    assert RosActionLLM.kind_of(calls['control']) == ('control', 1)
    assert RosActionLLM.kind_of(calls['public']) == ('public', 0)


def test_stop_signal_immediate():
    """12/09: 감속정지 신호가 True면 바퀴 0 1초 확인 없이 그 tick에 정지. 리허설 시나리오 앞 120초(사람 정지 67.8초)를 켬·끔으로."""
    exp = os.path.join(HERE, '..', '..', '..', '..', 'experiments', 'voice_status')
    if not os.path.exists(os.path.join(exp, 'v23', 'scen_rehearsal.py')):
        import pytest
        pytest.skip('experiments 폴더 없음')
    for p in (os.path.join(exp, 'v5'), os.path.join(exp, 'v4'), os.path.join(exp, 'v23')):
        sys.path.insert(0, p)
    from run5 import keep, rename
    import scen_rehearsal
    sc = [s for s in scen_rehearsal.build() if s.id == 'REH'][0]
    out = {}
    for on in (False, True):
        cfg = core.load_config()
        e = core.LiveEngine(cfg, None, lift_present=True, sync_llm=True, log=lambda *a: None, stop_signal_immediate=on)
        first, false = None, 0
        for i in range(1200):
            t = i / 10
            for topic, msg in sc.messages(t, i):
                for tp, m in rename(topic, msg, 'A'):
                    if keep(tp, 'A'):
                        e.feed(tp, m, t)
            e.tick(t)
            sig = bool(e.inp.get('estop_stopped', t)) or bool(e.inp.get('decel_stopped', t))
            if e.f['drive'] == 'stopped' and t > 60 and first is None:
                first = t
            false += on and e.f['drive'] == 'stopped' and not sig and out.get(('drive', t)) not in (None, 'stopped')
            out[('drive', t)] = e.f['drive'] if not on else out.get(('drive', t))
        out[on] = (first, [v['t'] for v in e.voice_log if v['kind'] == 'obstacle_stop'], false)
    assert round(out[False][0] - out[True][0], 1) == 1.0, out
    assert [round(a - b, 1) for a, b in zip(out[False][1], out[True][1])] == [1.0] * len(out[False][1])
    assert out[True][2] == 0


def test_voice_prebuilt():
    e = _eng(voice_prebuilt=True)
    assert set(e.prebuilt) == {'start', 'arrive', 'lift:raising', 'lift:lowering', 'obstacle_stop:front:person',
                               'obstacle_stop:front:kiosk', 'obstacle_stop:front:obstacle'}, e.prebuilt_log
    assert e.voice_key('obstacle_stop', {'obstacle': {'dir': 'front', 'what': None}}) == 'obstacle_stop:front:obstacle'
    assert e.voice_key('lift', {'lift': 'lowering'}) == 'lift:lowering'
