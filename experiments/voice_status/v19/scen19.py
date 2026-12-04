"""v19 최종 시험용 새 운행 R5·R6(R1~R4·TUNE·TUNE8/15/18과 다른 경로·시각·사건). 토픽 빠짐 단계 A~F로 돌려 '처음 보는 상황' 표본을 만든다.
R5: 2호기 30분, D→C→B→A. 사람 정지 4번, 키오스크 40초 막힘 1번, 주행 중 위치 잃음 1번, 배터리 33%→26%(low).
R6: 1호기(리프트) 28분, A→B(들고)→C(내려놓고)→D. 두 사람 정지, 대기 중 노드 꺼짐, 모터 경고 늘어남, 배터리 64%→58%.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v4'))
from scen4 import A, B, C, D, CH, X1, X2, X3, Run  # noqa: E402


def build_v19():
    S = []
    s = Run('R5', '[v19 시험] 2호기 30분: D→C→B→A, 사람 정지 4, 키오스크 막힘, 위치 잃음, 배터리 부족', 1800)
    s.at(0, x=D[0], y=D[1], pct=33.0, phase='idle', awake=False).ramp(0, 1800, pct=(33.0, 26.0))
    t = s.leg(45, [D, X2, C], stops=[(14, 6, 'person_near', 0.9), (44, 42, 'reg_kiosk', 0.7)])
    t2 = t + 170
    t = s.leg(t2, [C, X3, B], stops=[(26, 5, 'persons2', 0.6)])
    tl = t2 + 3 + 24
    s.at(tl - 5, matcher='REJECTED overlap=0.33 mean=0.20').at(tl, loc='STALE_LOCALIZATION_TF').at(tl + 11, loc='TRACKING', matcher='ACCEPTED overlap=0.87 mean=0.05')
    s.leg(t + 160, [B, X1, A], stops=[(17, 8, 'person_near', 0.9)])
    S.append(s)
    s = Run('R6', '[v19 시험] 1호기 28분: A→B(들고)→C(내려놓고)→D, 두 사람 정지, 노드 꺼짐, 모터 경고', 1680, lift=True, robot='HA-AMR-001')
    s.at(0, x=A[0], y=A[1], pct=64.0, phase='idle', awake=False).ramp(0, 1680, pct=(64.0, 58.0))
    t = s.leg(35, [A, X1, B], stops=[(36, 7, 'persons2', 0.6)], raise_lift=True)
    t = s.leg(t + 140, [B, X3, C], stops=[(9, 5, 'person_near', 0.9)], lower_lift=True)
    tn = t + 50
    s.ev(tn, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'inactive'})
    s.ev(tn + 18, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'active'})
    t3 = t + 200
    s.leg(t3, [C, X2, D], stops=[(28, 6, 'person_near', 0.9)])
    s.at(t3 + 20, ack_warn=1).at(t3 + 70, ack_warn=2, enc_warn=1)
    S.append(s)
    return S
