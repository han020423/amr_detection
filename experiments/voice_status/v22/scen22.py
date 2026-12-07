"""v22 최종 시험용 새 운행(R1~R12·TUNE·TUNE8/15/18·T21·F21과 다른 경로·시각·사건). 돌리기 전에 고정. VLM 줄은 쓰지 않음.
평소(단계 A): R19·R20·R21·R22. 토픽 빠짐(단계 A~F): R23·R24.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v4'))
from scen4 import A, B, C, D, CH, X1, X2, X3, Run  # noqa: E402


def build_normal22():
    S = []
    s = Run('R19', '[v22 평소] 2호기 44분: B→A→D→C, 사람 정지 6, 키오스크 33초 막힘, 배터리 43%→35%(low로)', 2640)
    s.at(0, x=B[0], y=B[1], pct=43.0, phase='idle', awake=False).ramp(0, 2640, pct=(43.0, 35.0))
    t = s.leg(55, [B, X1, A], stops=[(16, 7, 'person_near', 0.9), (44, 6, 'persons2', 0.6)])
    t = s.leg(t + 250, [A, D], stops=[(14, 33, 'reg_kiosk', 0.7)])
    t = s.leg(t + 230, [D, X2, C], stops=[(21, 5, 'person_near', 0.9), (49, 8, 'person_near', 0.9)])
    s.leg(t + 300, [C, X3, B], stops=[(27, 6, 'person_near', 0.9)])
    S.append(s)
    s = Run('R20', '[v22 평소] 1호기 41분: C→D(들고)→A(내려놓고)→B, 사람 정지 5, 모터 경고 0→2→4, 배터리 66%→58%', 2460, lift=True, robot='HA-AMR-001')
    s.at(0, x=C[0], y=C[1], pct=66.0, phase='idle', awake=False).ramp(0, 2460, pct=(66.0, 58.0))
    t = s.leg(38, [C, X2, D], stops=[(33, 7, 'person_near', 0.9)], raise_lift=True)
    t = s.leg(t + 220, [D, A], stops=[(11, 6, 'persons2', 0.6), (29, 5, 'person_near', 0.9)], lower_lift=True)
    t = s.leg(t + 280, [A, X1, B], stops=[(37, 9, 'person_near', 0.9), (52, 6, 'person_near', 0.9)])
    s.at(1300, ack_warn=1, enc_warn=1).at(1650, ack_warn=2, enc_warn=2)
    S.append(s)
    s = Run('R21', '[v22 평소] 2호기 38분: D→A→B→C, 사람 정지 5, 주행 중 위치 잃음 14초, 대기 중 노드 꺼짐 17초, 배터리 30%→24%', 2280)
    s.at(0, x=D[0], y=D[1], pct=30.0, phase='idle', awake=False).ramp(0, 2280, pct=(30.0, 24.0))
    t = s.leg(45, [D, A], stops=[(25, 6, 'person_near', 0.9)])
    tn = t + 70
    s.ev(tn, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'inactive'})
    s.ev(tn + 17, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'active'})
    t2 = t + 260
    t = s.leg(t2, [A, X1, B], stops=[(48, 7, 'persons2', 0.6)])
    s.at(t2 + 3 + 40, loc='STALE_LOCALIZATION_TF').at(t2 + 3 + 54, loc='TRACKING')
    s.leg(t + 260, [B, X3, C], stops=[(13, 5, 'person_near', 0.9), (31, 8, 'person_near', 0.9), (36, 6, 'person_near', 0.9)])
    S.append(s)
    s = Run('R22', '[v22 평소] 2호기 36분: 충전소 근처→A→B→X3, 사람 정지 5, 배터리 빠르게 21%→8%(critical로)', 2160)
    s.at(0, x=CH[0], y=CH[1], pct=21.0, phase='idle', awake=False).ramp(0, 2160, pct=(21.0, 8.0))
    t = s.leg(40, [CH, A], stops=[(9, 6, 'person_near', 0.9)])
    t = s.leg(t + 240, [A, X1, B], stops=[(20, 7, 'person_near', 0.9), (50, 5, 'persons2', 0.6)])
    s.leg(t + 300, [B, X3], stops=[(8, 9, 'person_near', 0.9), (15, 6, 'person_near', 0.9)])
    S.append(s)
    return S


def build_missing22():
    S = []
    s = Run('R23', '[v22 토픽 빠짐] 2호기 30분: C→B→A, 사람 정지 4, 키오스크 36초 막힘, 위치 잃음 12초, 배터리 26%→19%', 1800)
    s.at(0, x=C[0], y=C[1], pct=26.0, phase='idle', awake=False).ramp(0, 1800, pct=(26.0, 19.0))
    t1 = 35
    t = s.leg(t1, [C, X3, B], stops=[(12, 6, 'person_near', 0.9), (31, 36, 'reg_kiosk', 0.7)])
    s.at(t1 + 3 + 50, loc='STALE_LOCALIZATION_TF').at(t1 + 3 + 62, loc='TRACKING')
    s.leg(t + 200, [B, X1, A], stops=[(19, 7, 'persons2', 0.6), (42, 5, 'person_near', 0.9)])
    S.append(s)
    s = Run('R24', '[v22 토픽 빠짐] 1호기 30분: A→D(들고)→C(내려놓고), 사람 정지 3, 대기 중 노드 꺼짐 14초, 모터 경고', 1800, lift=True, robot='HA-AMR-001')
    s.at(0, x=A[0], y=A[1], pct=47.0, phase='idle', awake=False).ramp(0, 1800, pct=(47.0, 41.0))
    t = s.leg(30, [A, D], stops=[(22, 6, 'persons2', 0.6)], raise_lift=True)
    tn = t + 45
    s.ev(tn, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'inactive'})
    s.ev(tn + 14, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'active'})
    t3 = t + 200
    s.leg(t3, [D, X2, C], stops=[(18, 6, 'person_near', 0.9), (47, 7, 'person_near', 0.9)], lower_lift=True)
    s.at(t3 + 25, ack_warn=1).at(t3 + 75, ack_warn=2, enc_warn=1)
    S.append(s)
    return S
