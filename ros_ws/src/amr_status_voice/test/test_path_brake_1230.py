"""12/30 경로 안전 제동 정지 안내 시험(ROS 필요 없음, 사용자 "ㅇㅇ 고치고 녹화로 확인해봐"). 녹화 재생 비교는 커밋 설명.
15:47 테스트 15:53:10.8: 사람 0.35m 앞 → STOPPING 'SLAM 경로 안전 제동' 0.17초 → REPLANNING·PLANNING 번갈아 10초 → RUNNING.
예전에는 '주행 단계 stopped 1초'만 봐서 안내가 없었음.
(가) 제동 뒤 재계획 대기라도 바퀴가 실제로 1초 넘게 멈추면 장애물 정지 안내, 원인 이름은 앞쪽 AI 감지(사람), 같은 글 반복, 다시 달리면 끊고 멈춤
(나) voice.path_stop_as_front: 경로 정지 신호 /frontier/path_stop_active가 참이면 앞 정지처럼 바로
(다) 임무 취소·끝난 뒤 참으로 남은 경로 정지 신호로는 안내 없음(새 주행 시작 전에 켜진 신호도 안 씀)
(라) 설정을 끄면 경로 정지 신호만으로는 안내 없음(제동 규칙은 그대로)
(마) 주행 명령이 없으면 안내 없음(12/28 규칙 그대로)
(바) 위치 추정 복구 중(route_status localization_recovering) 켜진 경로 정지 신호는 장애물 아님
"""
import os
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_map_fix_1221 as M  # noqa: E402

P = yaml.safe_load(open(os.path.join(HERE, '..', 'config', 'status_voice_amr02.yaml'), encoding='utf-8'))['amr_status_voice']['ros__parameters']
AMR02 = list(P['engine_overrides'])
NO_PS = [x for x in AMR02 if not x.startswith('voice.path_stop_as_front')]
PERSON = {'cls': 'person', 'name': None, 'dist_m': 0.35, 'x_m': 0.05, 'score': 0.9, 'id': 't3'}
BRAKE, GO = 5.0, 15.0


def scen(path_stop=True, person=True, go=GO):
    """RUNNING 300rpm → BRAKE에 제동(STOPPING 0.17초, 바퀴 1.2초에 걸쳐 0) → REPLANNING·PLANNING 1초씩 번갈아 → go에 RUNNING."""
    def s(t):
        if t < BRAKE or t >= go:
            d = M.st('RUNNING', True, '다음 정지 지점까지 1.10 m', 300)
        else:
            x = t - BRAKE
            rpm = max(0.0, 300 * (1 - x / 1.2))
            if x < 0.17:
                d = M.st('STOPPING', True, 'SLAM 경로 안전 제동 · 정지 확인 중', rpm)
            elif int(x - 0.17) % 2 == 0:
                d = M.st('REPLANNING', True, '자동 재계획 대기 · 사용 가능한 경로망 경로 없음 · 정지 후 재확인', rpm)
            else:
                d = M.st('PLANNING', True, '최종 목적지 경로 계산 중', rpm)
        d['/frontier/path_stop_active'] = bool(path_stop) and BRAKE - 0.05 <= t < BRAKE + 0.75
        d['/amr/vision/detections'] = [PERSON] if person and BRAKE - 1 <= t < go - 1 else []
        return d
    return s


def obs(e):
    return [v for v in e.voice_log if v['kind'] == 'obstacle_stop']


def test_a_replan_after_brake_wheels_still_1s_person_repeat_cut():
    e = M.run(scen(path_stop=False), 20, ov=NO_PS)
    v = obs(e)
    assert v, [(x['t'], x['kind']) for x in e.voice_log]
    assert BRAKE + 1.2 + 1.0 - 0.15 <= v[0]['t'] <= BRAKE + 1.2 + 1.0 + 0.3, v[0]['t']  # 바퀴가 0이 된 뒤 1초
    assert v[0]['text_ko_tmpl'] == '앞에 사람이 있어 멈췄습니다. 길을 비켜 주세요.' and 'person' in v[0]['text']
    assert len(v) >= 2 and len({x['text'] for x in v}) == 1 and len({x['hold'] for x in v}) == 1
    gap = round(len(v[0]['text']) * e.vcfg['speech_char_s'] + 2.0, 1)
    assert all(abs(round(b['t'] - a['t'], 1) - gap) <= 0.2 for a, b in zip(v, v[1:])), [x['t'] for x in v]
    assert all(x['t'] < GO for x in v)  # 다시 달린 뒤 반복 없음
    assert [c for c in e.voice_cancels if GO <= c['t'] <= GO + 0.2]  # 움직이면 끊기 요청
    assert e._hold is None and not e._pb
    assert [x for x in e.voice_log if x['kind'] == 'start' and x['t'] >= GO]  # 다시 출발 안내는 그대로


def test_b_path_stop_signal_immediate():
    e = M.run(scen(), 20, ov=AMR02)
    v = obs(e)
    assert v and BRAKE <= v[0]['t'] <= BRAKE + 0.2, [(x['t'], x['kind']) for x in e.voice_log]
    assert v[0]['text_ko_tmpl'] == '앞에 사람이 있어 멈췄습니다. 길을 비켜 주세요.'
    assert len({x['hold'] for x in v}) == 1 and all(x['t'] < GO for x in v) and len(v) >= 2


def cancel_scen(t):
    """제동(경로 정지 신호 켜짐) → 재계획 3초 → 8초에 취소(CANCELING·CANCELED·EDITING), 신호는 30초까지 참으로 남음 → 20초에 새 주행(WAKING·PLANNING, 바퀴 0)."""
    if t < BRAKE:
        d = M.st('RUNNING', True, '다음 정지 지점까지 1.10 m', 300)
    elif t < BRAKE + 0.2:
        d = M.st('STOPPING', True, 'SLAM 경로 안전 제동 · 정지 확인 중', 0)
    elif t < 8:
        d = M.st('REPLANNING', True, '자동 재계획 대기 · SLAM 경로 안전 제동', 0)
    elif t < 8.2:
        d = M.st('CANCELING', True, '주행 취소 처리 중 · 정지를 확인하세요', 0)
    elif t < 12:
        d = M.st('CANCELED', False, '주행 취소 완료', 0, power='asleep')
    elif t < 20:
        d = M.st('EDITING', False, '출발 대기 · 경유지 0개 · 시작 버튼을 눌러야 출발합니다', 0, power='asleep')
    elif t < 21:
        d = M.st('WAKING', True, '출발 준비 중 · 센서·위치·코스트맵 갱신', 0)
    else:
        d = M.st('PLANNING', True, '최종 목적지 경로 계산 중', 0)
    d['/frontier/path_stop_active'] = t >= BRAKE
    d['/amr/vision/detections'] = [PERSON]
    return d


def test_c_path_stop_left_true_after_cancel_no_repeat():
    e = M.run(cancel_scen, 30, ov=AMR02)
    k = [(round(x['t'], 1), x['kind']) for x in e.voice_log]
    assert [x for x in obs(e) if x['t'] < 8], k  # 취소 전 정지는 안내
    assert not [x for x in obs(e) if x['t'] >= 8.0], k  # 취소 뒤·새 주행 시작 전부터 참인 신호로는 안 냄
    assert 'cancel' in [kd for _, kd in k]
    assert not e._pb


def test_d_flag_off_path_stop_alone_no_voice():
    def s(t):
        if t < 3:
            d = M.st('RUNNING', True, '다음 정지 지점까지 1.10 m', 300)
        else:
            d = M.st('VALIDATING', True, '다음 주행 구간 코스트맵 확인 중', 0)  # 제동 글 없이 경로 정지 신호만
        d['/frontier/path_stop_active'] = t >= 3
        d['/amr/vision/detections'] = [PERSON]
        return d
    assert not obs(M.run(s, 10, ov=NO_PS))
    v = obs(M.run(s, 10, ov=AMR02))
    assert v and 3.0 <= v[0]['t'] <= 3.3 and '사람' in v[0]['text_ko_tmpl']


def test_e_no_drive_command_no_voice():
    def s(t):  # 한 번도 움직이지 않은 주행(경로 계산 중), 경로 정지 신호가 이번 주행에 켜짐
        d = M.st('PLANNING', True, '최종 목적지 경로 계산 중', 0)
        d['/frontier/path_stop_active'] = t >= 3
        d['/amr/vision/detections'] = [PERSON]
        return d
    assert not obs(M.run(s, 25, ov=AMR02))


def test_f_localization_recovery_path_stop_not_obstacle():
    """14:44 테스트 14:46:42: '국소 위치추정 3회 연속 실패'로 STOPPING → REPLANNING, 경로 정지 신호가 0.1초 켜짐 → 장애물 정지 안내 아님."""
    def s(t):
        if t < 3:
            d = M.st('RUNNING', True, '다음 정지 지점으로 주행 중', 300)
        else:
            d = M.st('STOPPING' if t < 3.1 else 'REPLANNING', True, '국소 위치추정 3회 연속 실패 · 정지 확인 후 전역 위치추정', 0)
            d[M.RS]['localization_recovering'] = t < 8
        d['/frontier/path_stop_active'] = 3.0 <= t < 3.1
        d['/amr/vision/detections'] = []
        return d
    e = M.run(s, 12, ov=AMR02)
    assert not obs(e), [(x['t'], x['kind']) for x in e.voice_log]


def test_g_front_stop_without_lidar_distance_no_crash_person_name():
    """앞 정지 신호가 켜졌는데 라이다 거리 토픽이 없고(거리 None) AI 감지가 있으면 엔진 이름 맞추기가 TypeError로 tick을 건너뛰던 것."""
    def s(t):
        d = M.st('RUNNING' if t < 3 else 'REPLANNING', True, '다음 정지 지점까지 1.10 m', 300 if t < 3 else 0)
        d['/frontier/front_stop_active'] = t >= 3
        d['/amr/vision/detections'] = [PERSON]
        return d
    e = M.run(s, 6, ov=AMR02)
    v = obs(e)
    assert e.f['front_stop'] and e.f['obstacle']['dist_m'] is None
    assert v and 3.0 <= v[0]['t'] <= 3.2 and v[0]['text_ko_tmpl'] == '앞에 사람이 있어 멈췄습니다. 길을 비켜 주세요.'
