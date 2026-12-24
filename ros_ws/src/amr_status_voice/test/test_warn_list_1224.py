"""12/24 경고·오류 목록과 "다른 AMR" → "AMR" 시험(ROS 필요 없음, 사용자 "ㅇㅇ AMR로 바꾸고 경고 목록 진행해").
- 표(config/warn_list_amr02.yaml): 금지어(오염·창 닦기·먼지) 없음, 주변 문장은 오류만, 한국어는 표 그대로.
- 진단 원문은 LLM 입력·관제·주변 문장에 절대 안 들어감(기록 warn_log에만).
- 경고: 3초 넘게 이어지면 관제 켜짐 문장 한 번, 주변 없음, "참고:"에 안 붙임, 5초 넘게 없으면 풀림 문장. 오류: 1초, 주변 문장 한 번(우선 2: 비상정지·모터 고장이 끊을 수 있음).
- 같은 쪽 장애물 정지면 관제 정지 문장 뒤에 붙이는 말. 비상정지·모터 고장·장애물 정지는 그대로.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ko_cases  # noqa: E402
import test_amr02_1216 as J  # noqa: E402
from amr_status_voice import core, ko as KO, warn_list as WL  # noqa: E402

DIAG = '/diagnostics'
RAW = 'Contamination warning ZQ7'  # 진단 원문 표시(어디에도 나오면 안 됨)
WL_OV = ['anomaly.warn_on_s=3.0', 'anomaly.warn_off_s=5.0', 'warn_list.file="warn_list_amr02.yaml"', 'warn_list.error_on_s=1.0',
         'warn_list.remind_s=600', 'warn_list.notice_hold_s=5.0']
PREWARM = os.path.join(HERE, '..', '..', 'amr_voice_tts', 'config', 'prewarm_ko.txt')


def setup_function(_):
    core.engine4.T.control = core._control_map  # 앞 시험이 옛 판으로 바꿔 놓을 수 있음(test_fault_voice_cause_1223과 같음)


def table():
    return WL.WarnList.load(WL.find_file('warn_list_amr02.yaml'))


def diag(level, name='sick_lidar_rear: State', msg=RAW):
    return [{'name': name, 'level': level, 'message': msg if level else 'OK'}]


class Rec:
    """LLM 입력을 모두 모으는 가짜 LLM."""

    def __init__(self):
        self.seen = []

    def chat(self, system, user, max_tokens=160, shots=()):
        self.seen.append(system + '\n' + user + '\n' + json.dumps(shots, ensure_ascii=False))
        return ('{"control": "The robot is driving.", "public": "The robot is starting to move, please watch out."}', {})


def run(steps, dur, ov=None, model=None):
    cfg = core.load_config(None, {k: json.loads(v) for k, v in (x.split('=', 1) for x in J.OV + WL_OV + (ov or []))})
    e = core.LiveEngine(cfg, model, sync_llm=True, log=lambda *a: None, people_debounce=True, min_interval_s=5.0,
                        ai_rosout_separate=True, restart_after_stop=True, stop_signal_immediate=True)
    for i in range(int(dur * 10)):
        t = round(i / 10, 1)
        for tp, v in steps(t).items():
            e.feed(tp, v, t)
        e.tick(t)
    return e


def flicker(level, until=20, **kw):
    return lambda t: dict(J.base(t), **{DIAG: diag(level if (t < until and int(t) % 2 == 0) else 0, **kw)})


def notes(e, ev):
    return [s for s in e.status_log if s.get('why') == 'warn_' + ev]


def all_texts(e):
    out = []
    for s in e.status_log:
        out += [s['text'], s['tmpl_ko']]
    for v in e.voice_log:
        out += [v['text'], v['text_ko_tmpl']]
    return out


# ---- 표 ----
def test_table_rules():
    w = table()
    ids = {r['id'] for r in w.rows}
    assert {'lidar_front_warn', 'lidar_rear_warn', 'lidar_front_error', 'lidar_rear_error', 'lidar_front_scan', 'lidar_rear_scan',
            'lidar_front_scan_rate', 'lidar_rear_scan_rate', 'camera_lost', 'lidar_front_other_warn', 'lidar_rear_other_error',
            'jetson_thermal_warn', 'jetson_thermal_error', 'jetson_llm_warn', 'jetson_llm_error', 'jetson_objects_warn', 'jetson_objects_error',
            'device_warn', 'device_error'} <= ids
    for r in w.rows:
        for s in WL.WarnList.texts(r):
            assert not [b for b in ('오염', '창 닦', '먼지', 'contamina', 'dirt', 'dust', 'clean') if b in s.lower()], s
        assert bool(r.get('public')) == (r['stage'] == 'error' and r.get('side') is not None), r['id']  # 주변은 라이다·카메라 오류만
        for p in list(r['control'].values()) + list((r.get('public') or {}).values()):
            assert re.search('[가-힣]', p['ko']) and not re.search('[가-힣]', p['en']), p
        if r.get('public'):  # 주변 문장: 한 문장, "가까이 오지 마세요" 없음
            for p in r['public'].values():
                assert p['ko'].count('.') == 1 and '가까이' not in p['ko'], p
    rear = [r for r in w.rows if r['id'] == 'lidar_rear_warn'][0]['control']  # 사용자 확정 문장
    assert rear['appear']['ko'] == '뒤 라이다에 경고가 떴습니다. 확인해 주세요.' and rear['clear']['ko'] == '뒤 라이다 경고가 풀렸습니다.'
    assert rear['at_stop']['ko'] == '뒤 라이다 경고가 켜져 있습니다.'
    err = [r for r in w.rows if r['id'] == 'lidar_rear_error'][0]
    assert err['control']['appear']['ko'] == '뒤 라이다에 오류가 생겼습니다.'
    assert err['public']['stopped']['ko'] == '뒤 라이다 오류로 멈췄습니다.' and err['public']['moving']['ko'] == '뒤 라이다에 오류가 생겼습니다.'
    cam = [r for r in w.rows if r['id'] == 'camera_lost'][0]
    assert cam['public']['stopped']['ko'] == '카메라가 끊겨 멈췄습니다.'


def test_match_real_names():
    """IPC 녹화(bag_1216_0948·1216_1529·1218_1405)에 나온 진단 이름. 표에 없는 장치는 장치 이름만."""
    w = table()
    m = lambda name, level: w.item({'kind': 'diag', 'what': 'x', 'src': {'name': name, 'level': level, 'message': RAW}})  # noqa: E731
    assert m('sick_lidar_rear: State', 1)['id'] == 'lidar_rear_warn' and m('sick_lidar_front: State', 2)['id'] == 'lidar_front_error'
    assert m('sick_lidar_front: /scan_front topic status', 1)['id'] == 'lidar_front_scan_rate'  # 경고 = 주기 늦음·빠름
    assert m('sick_lidar_rear: /scan_rear topic status', 2)['id'] == 'lidar_rear_scan'  # 오류 = 끊김
    assert m('sick_lidar_rear: Temperature', 1)['id'] == 'lidar_rear_other_warn'
    j = m('jetson_situation', 1)
    assert j['id'] == 'device_warn:jetson_situation' and j['what'] == 'jetson_situation reports a warning' and not j['row'].get('public')
    assert w.item({'kind': 'sensor_lost', 'what': 'depth_valid'})['id'] == 'camera_lost'
    assert w.item({'kind': 'sensor_lost', 'what': 'pose'}) is None  # 표에 없는 신호 끊김은 예전 그대로


# ---- 원문은 LLM에 절대 안 들어감 ----
def test_raw_never_in_llm_input_or_sentences():
    llm = Rec()

    def steps(t):
        d = J.forward_then_stop(t - 6, lf=0.45) if 6 <= t < 16 else J.base(t)
        d[DIAG] = diag(1 if int(t) % 2 == 0 else 0) + diag(1, name='sick_lidar_front: State', msg='Laser fault ZQ7') \
            + diag(1, name='jetson_thermal', msg='tj 96C ZQ7')
        return d
    e = run(steps, 40, model=llm)
    assert llm.seen and e.llm_log
    for s in llm.seen + all_texts(e):
        assert 'ZQ7' not in s and 'Contamination' not in s and 'sick_lidar' not in s and 'Laser fault' not in s, s
    prompts = '\n'.join(llm.seen)
    assert 'The front lidar reports a warning.' in prompts and 'Fault: the front lidar' not in prompts  # 앞 정지 때만, 표의 말 문장꼴
    assert 'rear lidar' not in prompts and 'Jetson' not in prompts  # 알림 뒤에는 LLM 입력에서 뺌(같은 쪽 정지가 아님)
    stop = [x for x in e.llm_log if 'Stop reason: obstacle ahead' in (x.get('facts') or '')]
    other = [x for x in e.llm_log if 'Stop reason: obstacle ahead' not in (x.get('facts') or '')]
    assert stop and all('front lidar reports' in x['facts'] for x in stop) and other and not [x for x in other if 'lidar reports' in x['facts']]
    assert any('ZQ7' in (w['raw'] or '') for w in e.warn_log)  # 원문은 기록에만


# ---- 경고 ----
def test_warning_once_control_only_and_cleared():
    e = run(flicker(1, until=20), 30)
    on, off = notes(e, 'on'), notes(e, 'off')
    assert len(on) == 1 and 3.9 <= on[0]['t'] <= 4.1  # 깜빡여도 3초 넘게 이어진 때 한 번
    assert on[0]['text'] == 'The rear lidar reports a warning. Please check it.' and on[0]['tmpl_ko'] == '뒤 라이다에 경고가 떴습니다. 확인해 주세요.'
    assert on[0]['ko_fixed']
    assert len(off) == 1 and 23.9 <= off[0]['t'] <= 24.1 and off[0]['tmpl_ko'] == '뒤 라이다 경고가 풀렸습니다.'
    assert not [v for v in e.voice_log if v['kind'] == 'device_error']  # 경고는 주변에 안 나감
    others = [s for s in e.status_log if not (s.get('why') or '').startswith('warn_')]
    assert not [s for s in others if '라이다' in s['tmpl_ko'] or 'lidar' in s['text']]  # "참고:"에 안 붙임
    shown = [s for s in e.status_log if s['t'] >= on[0]['t']][:2]
    assert shown[1]['t'] - shown[0]['t'] >= 4.9  # 알림 문장은 5초 그대로(틀 문장으로 바로 덮지 않음)


def test_short_warning_not_shown():
    e = run(lambda t: dict(J.base(t), **{DIAG: diag(1 if 2 <= t < 4.5 else 0)}), 15)
    assert not notes(e, 'on') and not e.warn_log


def test_remind_every_remind_s():
    e = run(lambda t: dict(J.base(t), **{DIAG: diag(1)}), 50, ov=['warn_list.remind_s=20'])
    on, rm = notes(e, 'on'), notes(e, 'remind')
    assert len(on) == 1 and [round(s['t']) for s in rm] == [round(on[0]['t'] + 20), round(on[0]['t'] + 40)]
    assert rm[0]['text'] == on[0]['text']


# ---- 오류 ----
def test_error_public_once_stopped_text():
    e = run(flicker(2, until=12), 25)
    v = [v for v in e.voice_log if v['kind'] == 'device_error']
    assert len(v) == 1 and v[0]['priority'] == 2 and 1.9 <= v[0]['t'] <= 2.1  # 1초 넘게 이어지면 켜짐(처음 0.9초는 짧음), 깜빡여도 한 번
    assert v[0]['text_ko_tmpl'] == '뒤 라이다 오류로 멈췄습니다.' and v[0]['text'] == 'The robot stopped because of a rear lidar error.'
    on = notes(e, 'on')
    assert len(on) == 1 and on[0]['tmpl_ko'] == '뒤 라이다에 오류가 생겼습니다.'
    assert len(notes(e, 'off')) == 1


def test_error_public_moving_text():
    def steps(t):
        mv = 2 <= t < 12
        return dict(J.base(t, l=30 if mv else 0, r=30 if mv else 0, cmd='forward' if mv else 'idle'), **{DIAG: diag(2 if t >= 5 else 0)})
    e = run(steps, 12)
    v = [v for v in e.voice_log if v['kind'] == 'device_error']
    assert len(v) == 1 and v[0]['text_ko_tmpl'] == '뒤 라이다에 오류가 생겼습니다.'


def test_error_shorter_than_1s_not_shown():
    e = run(lambda t: dict(J.base(t), **{DIAG: diag(2 if 2 <= t < 2.8 else 0)}), 12)
    assert not e.warn_log and not [v for v in e.voice_log if v['kind'] == 'device_error']


def test_camera_lost_error():
    def steps(t):
        d = J.base(t)
        if t >= 3:
            d.pop('/amr/depth_valid')  # 카메라 토픽을 받다가 끊김
        return d
    e = run(steps, 15)
    assert [w['id'] for w in e.warn_log if w['event'] == 'on'] == ['camera_lost']
    assert [v['text_ko_tmpl'] for v in e.voice_log if v['kind'] == 'device_error'] == ['카메라가 끊겨 멈췄습니다.']


# ---- 같은 쪽 정지 때 붙이는 말 ----
def _f_stop(side, items):
    w = table()
    f = ko_cases.base()
    f.update(drive='stopped', stopped_s=3, reason='obstacle_' + side, obstacle=ko_cases.ob(None, side))
    f['anomalies'] = [w.item({'kind': 'diag', 'what': 'x', 'src': {'name': n, 'level': lv, 'message': RAW}}) for n, lv in items]
    return f


def test_same_side_stop_tail():
    f = _f_stop('rear', [('sick_lidar_rear: State', 1)])
    assert core.engine4.T.control(f, 'en').endswith('The rear lidar warning is on.')
    assert core.engine4.T.control(f, 'ko').endswith('뒤 라이다 경고가 켜져 있습니다.')
    assert '참고' not in core.engine4.T.control(f, 'ko')
    f = _f_stop('front', [('sick_lidar_rear: State', 1)])  # 다른 쪽이면 안 붙임
    assert '라이다' not in core.engine4.T.control(f, 'ko')
    f = _f_stop('front', [('sick_lidar_front: State', 2), ('sick_lidar_front: /scan_front topic status', 2)])
    assert core.engine4.T.control(f, 'ko').endswith('앞 라이다 오류가 켜져 있습니다. 앞 라이다 스캔이 끊겨 있습니다.')
    f = _f_stop('front', [('sick_lidar_front: /scan_front topic status', 1)])
    assert core.engine4.T.control(f, 'ko').endswith('앞 라이다 스캔이 불안정합니다.')


# ---- 급한 안내는 그대로 ----
def test_urgent_not_delayed_with_table():
    e = run(lambda t: dict(J.forward_then_stop(t, lf=0.45), **{DIAG: diag(1 if int(t) % 2 == 0 else 0)}), 7)
    v = [x for x in e.voice_log if x['kind'] == 'obstacle_stop']
    assert v and v[0]['t'] <= 4.1
    m = {'status': 'DISARMED', 'fault': True, 'timeout_latched': False, 'applied': [0, 0], 'actual': [0, 0]}
    e = run(lambda t: dict(J.base(t), **{DIAG: diag(2), '/amr_motor_state': m if t >= 2 else dict(m, fault=False)}), 5)
    mf = [x for x in e.voice_log if x['kind'] == 'motor_fault']
    assert mf and mf[0]['t'] <= 2.1


def test_no_table_keeps_old_diag():
    """AMR-01 설정(표 없음)은 예전 그대로: 진단은 diag 이상, 관제 "참고:"."""
    cfg = core.load_config(None, {k: json.loads(v) for k, v in (x.split('=', 1) for x in J.OV)})
    e = core.LiveEngine(cfg, None, sync_llm=True, log=lambda *a: None)
    for i in range(60):
        t = i / 10
        for tp, v in dict(J.base(t), **{DIAG: diag(1)}).items():
            e.feed(tp, v, t)
        e.tick(t)
    assert any(a['kind'] == 'diag' for a in e.f['anomalies']) and not e.warn_log


# ---- "다른 AMR" → "AMR" ----
def test_no_other_amr_anywhere():
    T = core.engine4.T
    out = []
    for d in ('front', 'rear'):
        for kind in ('obstacle_stop',):
            f = ko_cases.base()
            f.update(drive='stopped', reason='obstacle_' + d, obstacle=ko_cases.ob('AMR', d), stopped_s=2)
            out += [T.public(kind, f, 'ko'), T.control(f, 'ko'), T.public(kind, f, 'en'), T.control(f, 'en')]
    assert '뒤에 AMR이 있어 멈췄습니다. 길을 비워 주세요.' in out and '로봇이 뒤 0.9m의 AMR 때문에 2초째 멈춰 있습니다.' in out
    assert 'The robot has stopped for an AMR in front, please clear the path.' in out
    assert 'The robot has been stopped for 2 s because of an AMR 0.9 m ahead.' in out
    assert not [s for s in out if '다른 AMR' in s or 'another AMR' in s]
    import facts6
    assert facts6.NAMES['our_amr'] == 'AMR' and 'another AMR' not in facts6.NAMES.values()
    assert KO.fix_ko('앞에 다른 AMR이 있어 멈췄습니다.') == '앞에 AMR이 있어 멈췄습니다.'
    assert '다른 AMR' not in open(PREWARM, encoding='utf-8').read()
    assert '다른 AMR' not in json.dumps(json.load(open(os.path.join(HERE, '..', 'amr_status_voice', 'ko_glossary.json'), encoding='utf-8')), ensure_ascii=False)
    assert KO.stop_ko('AMR') == 'AMR'


def test_prewarm_has_error_public():
    lines = set(open(PREWARM, encoding='utf-8').read().splitlines())
    assert not [s for s in table().public_texts('ko') if s not in lines]
    assert not [x for x in lines if '오염' in x or '먼지' in x or '닦' in x]


def test_diag_messages_merged_by_name():
    """앞·뒤 라이다 진단이 따로 오면(녹화 그대로) 뒤 경고가 계속 켜져 있어도 깜빡이지 않음(12/24 이름별로 합침)."""
    def steps(t):
        d = J.base(t)
        d[DIAG] = diag(0, name='sick_lidar_front: State') if round(t * 10) % 10 < 5 else diag(1)  # 0.5초마다 앞·뒤 번갈아
        return d
    e = run(steps, 30, ov=['anomaly.warn_on_s=0.4', 'anomaly.warn_off_s=0.4'])  # 거르기를 짧게 해도
    assert len(notes(e, 'on')) == 1 and not notes(e, 'off')
    e = run(steps, 30, ov=['anomaly.warn_on_s=0.4', 'anomaly.warn_off_s=0.4', 'anomaly.diag_keep_s=0'])  # 합치지 않으면(예전) 깜빡임
    assert len(notes(e, 'off')) >= 10


def test_think_text_rejected():
    """12/24: Qwen3-1.7B 생각 모드 글("<think>")은 관제·주변 문장으로 안 나감(검사 탈락 → 틀 문장)."""
    f = ko_cases.base()
    ok, why = core.C23.check_control('<think>\nOkay, the robot', f, 'Drive state: driving', None)
    assert not ok and 'think' in why
    ok, why = core.C23.check_public('</think> The robot is starting to move, please watch out.', f, 'Drive state: driving', 'start')
    assert not ok and 'think' in why


# ---- 12/24 검토 뒤 고침(사용자 "ㅇㅇ 추천대로 진행해") ----
def test_scan_rate_warning_control_only():
    """스캔 진단 warning = 주기가 늦거나 빠름(끊김 아님): 경고 단계, 관제 "불안정" 문장만, 주변 없음."""
    e = run(lambda t: dict(J.base(t), **{DIAG: diag(1 if t < 12 else 0, name='sick_lidar_rear: /scan_rear topic status', msg='rate low')}), 20)
    on, off = notes(e, 'on'), notes(e, 'off')
    assert [s['tmpl_ko'] for s in on] == ['뒤 라이다 스캔이 불안정합니다. 확인해 주세요.']
    assert on[0]['text'] == 'The rear lidar scan rate is unstable. Please check it.' and 2.9 <= on[0]['t'] <= 3.1  # 경고라 3초
    assert [s['tmpl_ko'] for s in off] == ['뒤 라이다 스캔이 안정됐습니다.'] and off[0]['text'] == 'The rear lidar scan rate is back to normal.'
    assert not [v for v in e.voice_log if v['kind'] == 'device_error']
    e = run(lambda t: dict(J.base(t), **{DIAG: diag(2, name='sick_lidar_rear: /scan_rear topic status', msg='no data')}), 8)
    assert [v['text_ko_tmpl'] for v in e.voice_log if v['kind'] == 'device_error'] == ['뒤 라이다 스캔이 끊겨 멈췄습니다.']  # 오류 = 끊김


def test_hidden_from_llm_after_notice_shown_at_same_side_stop():
    def steps(t, side):
        d = J.forward_then_stop(t - 6, lf=0.45) if 6 <= t < 16 else J.base(t)
        d[DIAG] = diag(1, name=f'sick_lidar_{side}: State')
        return d
    for side, want in (('front', True), ('rear', False)):
        llm = Rec()
        e = run(lambda t: steps(t, side), 25, model=llm)
        assert len(notes(e, 'on')) == 1
        warn_facts = [x for x in e.llm_log if 'lidar reports' in (x.get('facts') or '')]
        assert all('Stop reason: obstacle ahead' in x['facts'] for x in warn_facts)  # 넣는 것은 같은 쪽(앞) 장애물 정지 때만
        assert bool(warn_facts) == want, side
    f = _f_stop('rear', [('sick_lidar_rear: State', 1)])
    f['anomalies'][0]['llm_hide'] = True
    assert core.engine4.state_key(f) == core.engine4.state_key(dict(f, anomalies=[]))  # 뺀 항목은 상태가 바뀐 것으로 안 봄


def test_remind_keeps_fixed_sentence_not_llm():
    e = run(lambda t: dict(J.base(t), **{DIAG: diag(1)}), 50, ov=['warn_list.remind_s=20'], model=Rec())
    rm = notes(e, 'remind')
    assert len(rm) == 2 and all(s['mode'] == 'template' and s['ko_fixed'] for s in rm)
    assert not [x for x in e.llm_log if 'lidar reports' in (x.get('facts') or '')]


def test_jetson_rows_korean_names():
    w = table()
    m = lambda name, level: w.item({'kind': 'diag', 'what': 'x', 'src': {'name': name, 'level': level, 'message': 'tj 96.0C'}})  # noqa: E731
    want = {('jetson_thermal', 1): ('젯슨 온도 경고가 떴습니다. 확인해 주세요.', '젯슨 온도 경고가 풀렸습니다.'),
            ('jetson_thermal', 2): ('젯슨 온도 오류가 생겼습니다.', '젯슨 온도 오류가 풀렸습니다.'),
            ('jetson_llm', 1): ('젯슨 LLM 경고가 떴습니다. 확인해 주세요.', '젯슨 LLM 경고가 풀렸습니다.'),
            ('jetson_llm', 2): ('젯슨 LLM 오류가 생겼습니다.', '젯슨 LLM 오류가 풀렸습니다.'),
            ('jetson_objects', 1): ('젯슨 물체 인식 경고가 떴습니다. 확인해 주세요.', '젯슨 물체 인식 경고가 풀렸습니다.')}
    for (n, lv), (on, off) in want.items():
        a = m(n, lv)
        assert (a['row']['control']['appear']['ko'], a['row']['control']['clear']['ko']) == (on, off), n
        assert not a['row'].get('public') and a.get('side') is None and 'jetson_' not in a['what']
    assert m('jetson_thermal', 1)['row']['control']['appear']['en'] == 'The Jetson temperature reports a warning. Please check it.'
    e = run(lambda t: dict(J.base(t), **{DIAG: diag(2, name='jetson_llm', msg='RuntimeError ZQ7')}), 6)
    assert [s['tmpl_ko'] for s in notes(e, 'on')] == ['젯슨 LLM 오류가 생겼습니다.'] and not [v for v in e.voice_log if v['kind'] == 'device_error']
