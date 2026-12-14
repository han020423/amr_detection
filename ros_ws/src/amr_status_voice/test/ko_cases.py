"""한국어 틀 문장 시험·표용 상황 모음(12/14). 시험 사례 스냅샷(fixtures/v23_cases.json 'start')을 바탕으로 칸만 바꾼다.
cases() → [(구분, 이름, 영어, 한국어)]  구분: public(주변) / control(관제) / summary(요약)
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from amr_status_voice import core  # noqa: E402

T, SM = core.engine4.T, core.SM


def base():
    f = copy.deepcopy(json.load(open(os.path.join(HERE, 'fixtures', 'v23_cases.json'), encoding='utf-8'))['start']['f'])
    f.update(people=None, battery={'level': '정상', 'pct': 41, 'charging': False}, recent=[], anomalies=[], motor_fault=None,
             motor_warn=0, loc_lost=False, stop_repeat=None, replans_10min=0, vlm_text=None, request_message=None)
    return f


def ob(what=None, d='front', m=0.9):
    return {'dir': d, 'dist_m': m, 'src': 'lidar', 'what': what, 'what_src': None}


def cases():
    out = []

    def pub(name, kind, **kv):
        f = base()
        f.update(kv)
        out.append(('public', name, T.public(kind, f, 'en'), T.public(kind, f, 'ko')))

    pub('비상정지', 'estop', reason='estop', drive='stopped')
    pub('모터 오류', 'motor_fault', motor_fault='overcurrent', drive='stopped')
    pub('후진(복구)', 'backup', recovery={'kind': 'backup', 'dist_m': None})
    pub('사람 정지(앞)', 'obstacle_stop', drive='stopped', reason='obstacle_front', obstacle=ob('person'))
    pub('사람 정지(뒤)', 'obstacle_stop', drive='stopped', reason='obstacle_rear', obstacle=ob('person', 'rear'))
    pub('키오스크 정지', 'obstacle_stop', drive='stopped', reason='obstacle_front', obstacle=ob('kiosk', m=0.7))
    pub('검은 의자 정지', 'obstacle_stop', drive='stopped', reason='obstacle_front', obstacle=ob('black chair'))
    pub('표에 없는 이름 정지', 'obstacle_stop', drive='stopped', reason='obstacle_front', obstacle=ob('white box'))
    pub('종류 모름 정지(앞)', 'obstacle_stop', drive='stopped', reason='obstacle_front', obstacle=ob())
    pub('종류 모름 정지(뒤)', 'obstacle_stop', drive='stopped', reason='obstacle_rear', obstacle=ob(d='rear'))
    pub('안전 구역 정지', 'obstacle_stop', drive='stopped', reason='safety_stop', obstacle=None)
    pub('출발', 'start', drive='moving')
    pub('도착', 'arrive', drive='arrived')
    pub('리프트 올림', 'lift', lift='raising', drive='lift')
    pub('리프트 내림', 'lift', lift='lowering', drive='lift')
    pub('리프트 이상', 'lift', lift='unknown')

    def ctl(name, **kv):
        f = base()
        f.update(kv)
        out.append(('control', name, T.control(f, 'en'), T.control(f, 'ko')))

    route = base()['route']
    ctl('주행(남은 거리)', drive='moving')
    ctl('주행(경로 없음)', drive='moving', route=None)
    ctl('제자리 회전', drive='rotating')
    ctl('경로 계산', drive='planning')
    ctl('경로 다시 계산', drive='replanning', replans_10min=3)
    ctl('사람 정지 5초', drive='stopped', reason='obstacle_front', obstacle=ob('person'), stopped_s=5)
    ctl('키오스크 방금 정지', drive='stopped', reason='obstacle_front', obstacle=ob('kiosk', m=0.7), stopped_s=0)
    ctl('비상정지', drive='stopped', reason='estop', stopped_s=3)
    ctl('모터 오류 정지', drive='stopped', reason='motor_fault', motor_fault='overcurrent', stopped_s=2)
    ctl('위치 잃음 정지', drive='stopped', reason='loc_lost', loc='STALE_LOCALIZATION_TF', loc_lost=True, stopped_s=4)
    ctl('안전 구역 정지', drive='stopped', reason='safety_stop', safety_zone='front_stop', stopped_s=2)
    ctl('원인 모름 정지', drive='stopped', reason='unknown', stopped_s=7)
    ctl('복구 후진', drive='recovering', recovery={'kind': 'backup', 'dist_m': 0.3})
    ctl('복구 회전', drive='recovering', recovery={'kind': 'spin', 'deg': 90})
    ctl('복구 기다림', drive='recovering', recovery={'kind': 'wait', 'left_s': 5})
    ctl('대기', drive='idle', asleep=False)
    ctl('대기(센서 쉼)', drive='idle', asleep=True)
    ctl('도착', drive='arrived')
    ctl('주행 취소', drive='canceled')
    ctl('경로 실패', drive='failed', path_fail='no valid path')
    ctl('충전', drive='charging', battery={'level': '정상', 'pct': 55, 'charging': True})
    ctl('리프트 올림', drive='lift', lift='raising')
    ctl('상태 모름', drive='unknown')
    ctl('주행 + 배터리 부족·사람', drive='moving', battery={'level': '부족', 'pct': 38, 'charging': False},
        people={'count': 1, 'nearest_m': 2.2})
    ctl('주행 + 재계획·위치 잃음', drive='moving', replans_10min=3, loc_lost=True, loc='INVALID_LOCALIZATION_POSE')
    ctl('대기 + 신호 끊김', drive='idle', anomalies=[{'kind': 'sensor_lost', 'what': 'battery'}, {'kind': 'sensor_lost', 'what': 'lift'}])
    ctl('주행 + 모터 경고', drive='moving', motor_warn=4)
    for v in ('overload', 'encoder timeout', 'communication timeout', 'fault'):  # 12/14 알려진 값 표
        ctl(f'모터 오류 정지({v})', drive='stopped', reason='motor_fault', motor_fault=v, stopped_s=2)
    for v in ('no collision-free path to goal', 'path failed'):
        ctl(f'경로 실패({v})', drive='failed', path_fail=v)
    ctl('주행 요청 거절', drive='idle', recent=[{'kind': 'request_rejected', 't': 0}],
        request_message='station is not reachable from the current map')
    _ = route

    def summ(name, kind, stops, dist=60, t=134, bat0=41, pct=41):
        lg = SM.Legs()
        lg.leg = {'t0': 0.0, 'dist': dist, 'stops': [{'detail': d} for d in stops], 'bat0': bat0}
        f = base()
        f['battery'] = {'level': '정상', 'pct': pct, 'charging': False}
        out.append(('summary', name, lg.template(f, t, kind, 'en'), lg.template(f, t, kind, 'ko')))
    summ('구간 완료(정지 2: 사람·장애물)', 'leg_done', ['obstacle ahead (person)', 'obstacle ahead'])
    summ('구간 완료(키오스크·표에 없는 이름)', 'leg_done', ['obstacle ahead (kiosk)', 'obstacle ahead (white box)'], dist=90, t=190, pct=40)
    summ('구간 완료(비상정지·모터 오류·뒤 장애물)', 'leg_done', ['emergency stop', 'motor fault', 'obstacle behind'])
    summ('진행 중(정지 없음)', 'progress', [], dist=140, t=300, bat0=71, pct=70)
    return out
