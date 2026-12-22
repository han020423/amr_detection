"""12/22 장애물 정지 안내 붙잡기 시험(ROS 필요 없음, 사용자: "안내멘트는 원인이 사라질때까지 반복 출력",
"정지 이후 다른 요인이 추가되어도 원인이 제거되기 전까지는 같은 문장을 출력", 반복 간격 "계속", 처음 원인이 사라지면 새 원인 문장).
(가) 60초 정지 → 같은 글로 계속 반복, 풀리면 멈춤 (나) AMR로 선 뒤 사람이 더 가까이 → 글 안 바뀜
(다) AMR이 없어지고 사람만 남음 → 약 3초 뒤 새 문장 한 번, 그 뒤 그 문장 반복 (라) 풀렸다가 다시 정지 → 새 문장
(마) 반복 중 비상정지 → 비상정지 안내가 먼저, 풀리면 같은 글 반복 재개
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_amr02_1216 as J  # noqa: E402

AMR = {'cls': 'AMR', 'name': None, 'dist_m': 0.8, 'x_m': 0.0, 'score': 0.9, 'id': 'o3'}
PERSON = {'cls': 'person', 'name': None, 'dist_m': 0.6, 'x_m': 0.1, 'score': 0.9, 'id': 't7'}


def scen(dets=lambda t: [AMR], lf=0.8, stop_at=3.0, go=(), estop=None):
    """전진 → stop_at에 앞 0.8m 장애물로 섬(라이다) → go 구간 [(시작, 끝)]엔 다시 달림. estop=(시작, 끝) 비상정지."""
    def s(t):
        moving = 1 <= t < stop_at or any(a <= t < b for a, b in go)
        clear = moving or t < 1  # 처음 1초는 앞이 비어 있는 대기
        d = J.base(t, *((300, 300) if moving else (0, 0)), lf=2.5 if clear else lf, cmd='forward' if t >= 1 else 'idle')
        d['/amr/safety/emergency_stopped'] = bool(estop and estop[0] <= t < estop[1])
        d['/amr/safety/deceleration_stopped'] = False
        d['/amr/vision/detections'] = [] if clear else dets(t)
        return d
    return s


def obs(e):
    return [v for v in e.voice_log if v['kind'] == 'obstacle_stop']


def test_a_60s_stop_same_text_until_released():
    e = J.run(scen(go=[(64, 70)]), 70, ov=[])
    v = obs(e)
    assert len(v) >= 8 and len({x['text'] for x in v}) == 1 and len({x['hold'] for x in v}) == 1, [(x['t'], x['text']) for x in v]
    assert v[0].get('repeat') is None and all(x['repeat_of'] == e.voice_log.index(v[0]) for x in v[1:])
    gaps = [round(b['t'] - a['t'], 1) for a, b in zip(v, v[1:])]
    est = round(len(v[0]['text']) * e.vcfg['speech_char_s'] + 2.0, 1)  # 글 길이 어림 + 쉬는 2초
    assert all(abs(g - est) <= 0.2 for g in gaps), (gaps, est)
    assert v[-1]['t'] < 64 and e._hold is None  # 풀리면 멈춤·붙잡은 문장 지움
    assert not [d for d in e.dropped if d['kind'] == 'obstacle_stop']


def test_b_person_added_text_kept():
    e = J.run(scen(dets=lambda t: [AMR] + ([PERSON] if t >= 10 else [])), 30, ov=[])
    v = obs(e)
    assert e.f['obstacle']['what'] == 'person'  # 사실은 사람으로 바뀌어도
    assert 'AMR' in v[0]['text'] and len({x['text'] for x in v}) == 1 and len(v) >= 3, [(x['t'], x['text']) for x in v]


def test_c_first_cause_gone_new_sentence_once():
    e = J.run(scen(dets=lambda t: [AMR] if t < 10 else [dict(PERSON, dist_m=0.8)]), 40, ov=[])
    v = obs(e)
    texts = [x['text'] for x in v]
    first_p = next(i for i, x in enumerate(texts) if 'person' in x)
    assert all('AMR' in x for x in texts[:first_p]) and all(x == texts[first_p] for x in texts[first_p:]), texts
    new = v[first_p]
    say = len(v[0]['text']) * e.vcfg['speech_char_s']
    assert new.get('repeat') is None and 12.9 <= new['t'] <= 13.0 + say + 0.2, new  # 사라진 지 3초 뒤(그때 말하던 반복이 끝난 뒤 바로)
    assert len({x['hold'] for x in v}) == 1 and len(texts) - first_p >= 3


def test_d_released_then_stopped_again_new_sentence():
    e = J.run(scen(go=[(20, 24)]), 40, ov=[])
    v = obs(e)
    hs = [x['hold'] for x in v]
    assert sorted(set(hs)) == [1, 2], hs
    second = [x for x in v if x['hold'] == 2]
    assert second[0].get('repeat') is None and second[0]['t'] >= 25 and all(x['t'] < 20 for x in v if x['hold'] == 1)


def test_e_estop_first_then_resume_same_text():
    e = J.run(scen(estop=(15, 18)), 35, ov=[])
    k = [(round(x['t'], 1), x['kind']) for x in e.voice_log]
    es = [t for t, kd in k if kd == 'estop']
    assert es and 15 <= es[0] <= 15.3, k
    v = obs(e)
    assert not [x for x in v if 15 <= x['t'] < 18] and [x for x in v if x['t'] >= 18], k
    assert len({x['text'] for x in v}) == 1 and len({x['hold'] for x in v}) == 1


def test_tts_speaking_signal_paces_repeat():
    """TTS 말하는 중 신호가 있으면 어림 대신 그 신호가 꺼진 뒤 2초 쉬고 반복."""
    e = J.engine([])
    s = scen()
    talk = []
    for i in range(300):
        t = i / 10
        for tp, x in s(t).items():
            e.feed(tp, x, t)
        e.tick(t)
        if obs(e) and (not talk or talk[-1][0] != obs(e)[-1]['t']):
            talk.append((obs(e)[-1]['t'], t + 0.2, t + 1.2))  # 0.2초 뒤 말 시작, 1초 말함
        on = any(a <= t + 0.1 < b for _, a, b in talk)
        e.tts_speaking(on, t + 0.1)
    v = obs(e)
    gaps = [round(b['t'] - a['t'], 1) for a, b in zip(v, v[1:])]
    assert gaps and all(abs(g - 3.2) <= 0.2 for g in gaps), gaps  # 0.2 + 1.0 + 쉬는 2.0


def test_f_short_nudge_same_stop():
    """2초(voice.obstacle_release_s, 바퀴 0 확인 1초 포함) 안 짧게 움직였다가 다시 막힘(조그로 밀어 봄) → 같은 정지, 같은 글 반복(새 첫 문장 없음)."""
    e = J.run(scen(go=[(15, 15.3)]), 35, ov=[])
    v = obs(e)
    assert len({x['hold'] for x in v}) == 1 and [x.get('repeat') for x in v].count(None) == 1 and len(v) >= 4, [(x['t'], x.get('repeat')) for x in v]


# ---- 12/22 후속(사용자 "2초는 좀 길지 않나 / 움직이면 끊기는게 맞는거같음"): 풀림 1초, 움직이면 바로 끊기 ----
def test_g_moving_cuts_obstacle_sentence_at_once():
    e = J.run(scen(go=[(6, 12)]), 20, ov=[])
    v = obs(e)
    assert v[0]['t'] == 4.0 and v[0]['cut_at'] == 6.0, v[0]  # 말하던 첫 문장(4.0~8.9 어림)을 움직인 순간 끊음
    c = e.voice_cancels
    assert c[0]['t'] == 6.0 and c[0]['kinds'] == ['obstacle_stop'] and c[0]['talking'] and len(c) == 1, c
    assert not [x for x in v if 6 <= x['t'] < 12]  # 움직이는 동안 새로 시작 안 함
    assert len({x['hold'] for x in v}) == 2 and [x for x in v if x['hold'] == 2][0].get('repeat') is None  # 1초 넘게 움직임 → 다음 정지는 새 문장


def test_h_short_move_resays_same_sentence_from_start():
    e = J.run(scen(go=[(6, 6.5)]), 25, ov=[])  # 0.5초 움직였다 다시 섬
    v = obs(e)
    assert len({x['hold'] for x in v}) == 1 and len({x['text'] for x in v}) == 1, [(x['t'], x['hold']) for x in v]
    again = [x for x in v if x.get('after_cut')]
    assert len(again) == 1 and 6.5 < again[0]['t'] <= 8.0 and again[0]['repeat'] == 1, [(x['t'], x.get('repeat'), x.get('after_cut')) for x in v]
    nxt = [x for x in v if x['t'] > again[0]['t']]
    assert nxt and abs(nxt[0]['t'] - again[0]['t'] - (len(v[0]['text']) * e.vcfg['speech_char_s'] + 2.0)) <= 0.2  # 그 뒤 반복은 원래 간격


def test_i_move_over_1s_releases():
    e = J.run(scen(go=[(15, 16.2)]), 30, ov=[])  # 1.2초 움직임
    hs = [x['hold'] for x in obs(e)]
    assert sorted(set(hs)) == [1, 2], hs


def test_j_estop_cut_rule_unchanged():
    """비상정지는 전처럼 우선 1로 말하던 장애물 문장을 끊음(끊기 요청 토픽은 움직일 때만)."""
    e = J.run(scen(estop=(5, 8)), 12, ov=[])
    v = obs(e)
    assert v[0]['cut_at'] == 5.0 and e.voice_cancels == [], (v[0], e.voice_cancels)
