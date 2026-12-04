"""v20 최종 시험용 새 운행(R1~R6·TUNE·TUNE8/15/18과 다른 경로·시각·사건). 돌리기 전에 고정.
평소 운행 표본(단계 A만): R7·R8·R9·R12 — v11~v19 평소 시험 표본(R1~R4)과 같은 방식으로 관제 200(주변 안내 있는 것 60)을 등간격으로 고른다.
토픽 빠짐 표본(단계 A~F): R10·R11 — v19 R5·R6과 같은 방식.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v4'))
from scen4 import A, B, C, D, CH, X1, X2, X3, Run  # noqa: E402


def build_normal20():
    S = []
    # R7: 2호기 45분, C→D→A→충전소 근처→B. 사람 정지 6번, 키오스크 35초 막힘 1번, 배터리 41%→33%(low로 내려감)
    s = Run('R7', '[v20 평소] 2호기 45분: C→D→A→충전소 근처→B, 사람 정지 6, 키오스크 막힘, 배터리 low로', 2700)
    s.at(0, x=C[0], y=C[1], pct=41.0, phase='idle', awake=False).ramp(0, 2700, pct=(41.0, 33.0))
    t = s.leg(50, [C, X2, D], stops=[(12, 6, 'person_near', 0.9), (47, 8, 'persons2', 0.6)])
    t = s.leg(t + 260, [D, A], stops=[(25, 35, 'reg_kiosk', 0.7)])
    t = s.leg(t + 220, [A, CH], stops=[(8, 5, 'person_near', 0.9)])
    t = s.leg(t + 280, [CH, A, X1, B], stops=[(30, 7, 'person_near', 0.9), (52, 6, 'person_near', 0.9)])
    S.append(s)
    # R8: 1호기(리프트) 42분, D→C(들고)→B(내려놓고)→A. 사람 정지 5번, 모터 경고 0→1→3, 대기 중 노드 꺼짐 20초, 배터리 71%→63%
    s = Run('R8', '[v20 평소] 1호기 42분: D→C(들고)→B(내려놓고)→A, 사람 정지 5, 모터 경고 늘어남, 대기 중 노드 꺼짐', 2520, lift=True, robot='HA-AMR-001')
    s.at(0, x=D[0], y=D[1], pct=71.0, phase='idle', awake=False).ramp(0, 2520, pct=(71.0, 63.0))
    t = s.leg(45, [D, X2, C], stops=[(20, 7, 'person_near', 0.9)], raise_lift=True)
    t = s.leg(t + 230, [C, X3, B], stops=[(9, 6, 'persons2', 0.6), (33, 5, 'person_near', 0.9)], lower_lift=True)
    tn = t + 90
    s.ev(tn, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'inactive'})
    s.ev(tn + 20, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'active'})
    t = s.leg(t + 300, [B, X1, A], stops=[(14, 8, 'person_near', 0.9), (41, 6, 'person_near', 0.9)])
    s.at(1500, ack_warn=1).at(1820, ack_warn=2, enc_warn=1)
    S.append(s)
    # R9: 2호기 40분, B→C→D→A. 사람 정지 5번, 주행 중 위치 잃음 1번(13초), 배터리 빨리 닳아 25%→9%(critical로)
    s = Run('R9', '[v20 평소] 2호기 40분: B→C→D→A, 사람 정지 5, 위치 잃음, 배터리 critical로', 2400)
    s.at(0, x=B[0], y=B[1], pct=25.0, phase='idle', awake=False).ramp(0, 2400, pct=(25.0, 9.0))
    t = s.leg(35, [B, X3, C], stops=[(16, 6, 'person_near', 0.9)])
    t2 = t + 250
    t = s.leg(t2, [C, X2, D], stops=[(22, 7, 'person_near', 0.9), (50, 5, 'persons2', 0.6)])
    tl = t2 + 3 + 33
    s.at(tl - 6, matcher='REJECTED overlap=0.32 mean=0.23').at(tl, loc='STALE_LOCALIZATION_TF').at(tl + 13, loc='TRACKING', matcher='ACCEPTED overlap=0.85 mean=0.06')
    t = s.leg(t + 280, [D, A], stops=[(19, 9, 'person_near', 0.9), (30, 6, 'person_near', 0.9)])
    S.append(s)
    # R12: 1호기(리프트) 40분, A→C(들고, 긴 구간)→D(내려놓고)→충전소 근처. 사람 정지 6번, 모터 경고 1번(늘지 않음), 배터리 48%→39%(low로)
    s = Run('R12', '[v20 평소] 1호기 40분: A→C(들고)→D(내려놓고)→충전소 근처, 사람 정지 6, 모터 경고 1번, 배터리 low로', 2400, lift=True, robot='HA-AMR-001')
    s.at(0, x=A[0], y=A[1], pct=48.0, phase='idle', awake=False).ramp(0, 2400, pct=(48.0, 39.0))
    t = s.leg(40, [A, X1, B, X3, C], stops=[(15, 6, 'person_near', 0.9), (48, 7, 'persons2', 0.6), (85, 5, 'person_near', 0.9)], raise_lift=True)
    t = s.leg(t + 240, [C, X2, D], stops=[(27, 8, 'person_near', 0.9)], lower_lift=True)
    t = s.leg(t + 260, [D, CH], stops=[(6, 6, 'person_near', 0.9), (14, 5, 'person_near', 0.9)])
    s.at(900, ack_warn=1)
    S.append(s)
    return S


def build_missing20():
    S = []
    # R10: 2호기 30분, B→A→D. 사람 정지 4번, 키오스크 38초 막힘, 주행 중 위치 잃음(10초), 배터리 29%→22%(low)
    s = Run('R10', '[v20 토픽 빠짐] 2호기 30분: B→A→D, 사람 정지 4, 키오스크 막힘, 위치 잃음, 배터리 low', 1800)
    s.at(0, x=B[0], y=B[1], pct=29.0, phase='idle', awake=False).ramp(0, 1800, pct=(29.0, 22.0))
    t1 = 40
    t = s.leg(t1, [B, X1, A], stops=[(21, 7, 'person_near', 0.9), (40, 38, 'reg_kiosk', 0.7)])
    tl = t1 + 3 + 30
    s.at(tl - 4, matcher='REJECTED overlap=0.35 mean=0.19').at(tl, loc='STALE_LOCALIZATION_TF').at(tl + 10, loc='TRACKING', matcher='ACCEPTED overlap=0.89 mean=0.04')
    s.leg(t + 180, [A, D], stops=[(11, 6, 'persons2', 0.6), (29, 5, 'person_near', 0.9)])
    S.append(s)
    # R11: 1호기(리프트) 30분, C→B(들고)→A(내려놓고). 두 사람 정지, 대기 중 노드 꺼짐 16초, 모터 경고 늘어남, 배터리 55%→49%
    s = Run('R11', '[v20 토픽 빠짐] 1호기 30분: C→B(들고)→A(내려놓고), 사람 정지 3, 노드 꺼짐, 모터 경고', 1800, lift=True, robot='HA-AMR-001')
    s.at(0, x=C[0], y=C[1], pct=55.0, phase='idle', awake=False).ramp(0, 1800, pct=(55.0, 49.0))
    t = s.leg(30, [C, X3, B], stops=[(13, 6, 'persons2', 0.6)], raise_lift=True)
    tn = t + 40
    s.ev(tn, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'inactive'})
    s.ev(tn + 16, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'active'})
    t3 = t + 190
    s.leg(t3, [B, X1, A], stops=[(24, 7, 'person_near', 0.9), (44, 5, 'person_near', 0.9)], lower_lift=True)
    s.at(t3 + 15, ack_warn=1).at(t3 + 60, ack_warn=2, enc_warn=1)
    S.append(s)
    return S
