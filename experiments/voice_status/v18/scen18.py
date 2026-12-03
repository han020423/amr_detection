"""v18 다듬기 전용 운행 TUNE18(시험 표본 R1~R4·v5 운행과 안 겹침): 드문 경우를 모음 — 위치 잃음→되찾음, 대기 중 노드 꺼짐→켜짐,
모터 경고 늘어남, 키오스크 30초 넘게 막힘, 리프트 1호기. 다듬기는 이 운행의 A·C·E 단계(토픽 빠짐 포함)로만 한다.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v4'))
from scen4 import A, B, C, D, X1, X2, X3, Run  # noqa: E402


def build_tune18():
    s = Run('TUNE18', '[다듬기용 v18] 드문 경우: 위치 잃음, 노드 꺼짐, 모터 경고, 키오스크 오래 막힘, 리프트', 1200, lift=True, robot='HA-AMR-001')
    s.at(0, x=B[0], y=B[1], pct=58.0, phase='idle', awake=False).ramp(0, 1200, pct=(58.0, 52.0))
    t1 = 30
    t = s.leg(t1, [B, X3, C], stops=[(22, 40, 'reg_kiosk', 0.7)], raise_lift=True)
    tl = t1 + 8 + 3 + 15
    s.at(tl - 5, matcher='REJECTED overlap=0.31 mean=0.22').at(tl, loc='STALE_LOCALIZATION_TF').at(tl + 9, loc='TRACKING', matcher='ACCEPTED overlap=0.86 mean=0.05')
    tn = t + 60
    s.ev(tn, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'inactive'})
    s.ev(tn + 12, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'active'})
    t = s.leg(t + 150, [C, X2, D], stops=[(30, 6, 'persons2', 0.6)], lower_lift=True)
    s.at(t - 60, ack_warn=1).at(t - 20, ack_warn=2, enc_warn=1)
    return [s]
