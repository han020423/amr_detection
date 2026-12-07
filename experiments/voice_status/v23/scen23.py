"""v23 최종 시험용 새 운행(R1~R24·TUNE·TUNE8/15/18·T21·F21과 다른 경로·시각·사건 수). 돌리기 전에 고정. VLM 줄은 쓰지 않음.
평소(단계 A): R25·R26·R27·R28. 토픽 빠짐(단계 A~F): R29·R30.
import 하면 run8.build_tune8에 v23 운행을 붙인다(bench가 스냅샷을 만들 때 씀).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v4'))
sys.path.insert(0, os.path.join(HERE, '..', 'v22'))
from scen4 import A, B, C, D, CH, X1, X2, X3, Run  # noqa: E402


def build_normal23():
    S = []
    s = Run('R25', '[v23 평소] 2호기 40분: A→C→B→D, 사람 정지 6, 키오스크 41초 막힘, 배터리 52%→44%', 2400)
    s.at(0, x=A[0], y=A[1], pct=52.0, phase='idle', awake=False).ramp(0, 2400, pct=(52.0, 44.0))
    t = s.leg(48, [A, X1, B, X3, C], stops=[(23, 6, 'person_near', 0.9), (61, 9, 'persons2', 0.6)])
    t = s.leg(t + 210, [C, X3, B], stops=[(18, 41, 'reg_kiosk', 0.7)])
    t = s.leg(t + 260, [B, X1, A, D], stops=[(12, 5, 'person_near', 0.9), (37, 7, 'person_near', 0.9), (58, 6, 'persons2', 0.6)])
    S.append(s)
    s = Run('R26', '[v23 평소] 1호기 42분: B→C(들고)→D(내려놓고)→A, 사람 정지 6, 모터 경고 0→1→3, 배터리 74%→66%', 2520, lift=True, robot='HA-AMR-001')
    s.at(0, x=B[0], y=B[1], pct=74.0, phase='idle', awake=False).ramp(0, 2520, pct=(74.0, 66.0))
    t = s.leg(42, [B, X3, C], stops=[(26, 8, 'person_near', 0.9)], raise_lift=True)
    t = s.leg(t + 230, [C, X2, D], stops=[(15, 5, 'persons2', 0.6), (39, 7, 'person_near', 0.9)], lower_lift=True)
    t = s.leg(t + 260, [D, A], stops=[(21, 6, 'person_near', 0.9), (33, 9, 'person_near', 0.9), (47, 5, 'person_near', 0.9)])
    s.at(900, ack_warn=1).at(1500, ack_warn=2, enc_warn=1)
    S.append(s)
    s = Run('R27', '[v23 평소] 2호기 37분: C→D→A→B, 사람 정지 5, 주행 중 위치 잃음 11초, 대기 중 노드 꺼짐 21초, 배터리 34%→27%', 2220)
    s.at(0, x=C[0], y=C[1], pct=34.0, phase='idle', awake=False).ramp(0, 2220, pct=(34.0, 27.0))
    t = s.leg(52, [C, X2, D], stops=[(31, 7, 'person_near', 0.9)])
    tn = t + 90
    s.ev(tn, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'inactive'})
    s.ev(tn + 21, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'active'})
    t2 = t + 250
    t = s.leg(t2, [D, A], stops=[(17, 6, 'persons2', 0.6)])
    s.at(t2 + 3 + 30, loc='STALE_LOCALIZATION_TF').at(t2 + 3 + 41, loc='TRACKING')
    s.leg(t + 240, [A, X1, B], stops=[(9, 8, 'person_near', 0.9), (28, 5, 'person_near', 0.9), (46, 7, 'person_near', 0.9)])
    S.append(s)
    s = Run('R28', '[v23 평소] 2호기 35분: D→A→X1→B, 사람 정지 5, 배터리 24%→11%(critical로)', 2100)
    s.at(0, x=D[0], y=D[1], pct=24.0, phase='idle', awake=False).ramp(0, 2100, pct=(24.0, 11.0))
    t = s.leg(36, [D, A], stops=[(14, 7, 'person_near', 0.9)])
    t = s.leg(t + 260, [A, X1, B], stops=[(11, 5, 'persons2', 0.6), (36, 8, 'person_near', 0.9)])
    s.leg(t + 280, [B, X3, C], stops=[(19, 6, 'person_near', 0.9), (24, 9, 'person_near', 0.9)])
    S.append(s)
    return S


def build_missing23():
    S = []
    s = Run('R29', '[v23 토픽 빠짐] 2호기 30분: D→C→B, 사람 정지 4, 키오스크 38초 막힘, 위치 잃음 10초, 배터리 29%→23%', 1800)
    s.at(0, x=D[0], y=D[1], pct=29.0, phase='idle', awake=False).ramp(0, 1800, pct=(29.0, 23.0))
    t1 = 40
    t = s.leg(t1, [D, X2, C], stops=[(15, 7, 'person_near', 0.9), (34, 38, 'reg_kiosk', 0.7)])
    s.at(t1 + 3 + 44, loc='STALE_LOCALIZATION_TF').at(t1 + 3 + 54, loc='TRACKING')
    s.leg(t + 220, [C, X3, B], stops=[(16, 6, 'persons2', 0.6), (39, 8, 'person_near', 0.9)])
    S.append(s)
    s = Run('R30', '[v23 토픽 빠짐] 1호기 30분: B→A(들고)→D(내려놓고), 사람 정지 3, 대기 중 노드 꺼짐 19초, 모터 경고', 1800, lift=True, robot='HA-AMR-001')
    s.at(0, x=B[0], y=B[1], pct=58.0, phase='idle', awake=False).ramp(0, 1800, pct=(58.0, 52.0))
    t = s.leg(33, [B, X1, A], stops=[(19, 7, 'persons2', 0.6)], raise_lift=True)
    tn = t + 50
    s.ev(tn, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'inactive'})
    s.ev(tn + 19, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'active'})
    t3 = t + 210
    s.leg(t3, [A, D], stops=[(13, 5, 'person_near', 0.9), (38, 8, 'person_near', 0.9)], lower_lift=True)
    s.at(t3 + 20, ack_warn=1).at(t3 + 70, ack_warn=3, enc_warn=1)
    S.append(s)
    return S


try:
    import bench22 as _B22
    _r8 = _B22.BF.R.run8
    if not getattr(_r8, '_with_v23', False):
        _b = _r8.build_tune8
        _r8.build_tune8 = lambda: list(_b()) + build_normal23() + build_missing23()
        _r8._with_v23 = True
except ImportError:
    pass
