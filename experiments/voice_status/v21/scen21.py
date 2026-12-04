"""v21 운행(돌리기 전 고정). 같은 통로를 오가며 같은 곳에서 다시 서는 정지, 30초 넘는 막힘(원인은 카메라로만 알 수 있는 의자·화분·장비 등),
위치 잃음→되찾음→사람 정지→재출발 사슬, 모터 경고, 배터리 빠르게 닳기.
정지마다 시각 꼬리표(vis)를 붙여 실제 VLM·YOLO 기록과 짝짓는다(aug21.py). 꼬리표는 정지가 일어나는 시간 순서대로 적는다.
다듬기: T21A·T21B. 최종: F21A·F21B·F21C(다듬기 때 보지 않음).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v4'))
from scen4 import A, B, C, D, X1, X2, X3, Run  # noqa: E402

PERSON1, PERSON2 = 'person_near', 'persons2'


def build_tune21():
    S = []
    s = Run('T21A', '[v21 다듬기] 2호기 30분: A↔B 통로 오가며 같은 곳 반복 정지, 의자 막힘, 위치 잃음 사슬, 장비 막힘', 1800)
    s.at(0, x=A[0], y=A[1], pct=34.0, phase='idle', awake=False).ramp(0, 1800, pct=(34.0, 27.0))
    s.vis = []
    t = s.leg(30, [A, X1, B], stops=[(22, 40, 'empty', 0.6), (45, 6, PERSON1, 0.9)]); s.vis += ['chair', 'person']
    t = s.leg(t + 30, [B, X1, A], stops=[(38, 7, PERSON2, 0.6)]); s.vis += ['person']
    t3 = t + 30
    t = s.leg(t3, [A, X1, B], stops=[(22, 9, PERSON1, 0.9), (50, 6, PERSON1, 0.9)]); s.vis += ['person', 'person']
    s.at(t3 + 3 + 70, loc='STALE_LOCALIZATION_TF').at(t3 + 3 + 82, loc='TRACKING')
    t = s.leg(t + 40, [B, X3, C], stops=[(12, 38, 'empty', 0.6)]); s.vis += ['equipment']
    s.at(t - 30, ack_warn=1)
    s.leg(t + 60, [C, X3, B], stops=[(28, 8, PERSON1, 0.9)]); s.vis += ['person_forklift']
    S.append(s)

    s = Run('T21B', '[v21 다듬기] 1호기 26분: C↔D 통로, 키오스크 같은 곳 두 번 막힘, 사람 정지, 배터리 critical로', 1560, lift=True, robot='HA-AMR-001')
    s.at(0, x=C[0], y=C[1], pct=22.0, phase='idle', awake=False).ramp(0, 1560, pct=(22.0, 15.0))
    s.vis = []
    t = s.leg(30, [C, X2, D], stops=[(30, 40, 'reg_kiosk', 0.7)], raise_lift=True); s.vis += ['kiosk']
    t = s.leg(t + 40, [D, X2, C], stops=[(14, 7, PERSON1, 0.9), (30, 34, 'reg_kiosk', 0.7)], lower_lift=True); s.vis += ['person', 'kiosk']
    s.at(t + 20, ack_warn=1).at(t + 80, ack_warn=2, enc_warn=1)
    s.leg(t + 120, [C, X3, B], stops=[(16, 37, 'empty', 0.6), (35, 6, PERSON2, 0.6)]); s.vis += ['chair', 'person']
    S.append(s)
    return S


def build_final21():
    S = []
    s = Run('F21A', '[v21 최종] 2호기 35분: D↔C 통로 오가며 같은 곳 세 번 정지, 키오스크 두 번 막힘, 위치 잃음 사슬', 2100)
    s.at(0, x=D[0], y=D[1], pct=31.0, phase='idle', awake=False).ramp(0, 2100, pct=(31.0, 24.0))
    s.vis = []
    t = s.leg(40, [D, X2, C], stops=[(18, 7, PERSON1, 0.9), (40, 42, 'reg_kiosk', 0.7)]); s.vis += ['person', 'kiosk']
    t = s.leg(t + 30, [C, X2, D], stops=[(42, 6, PERSON2, 0.6)]); s.vis += ['person']
    t3 = t + 30
    t = s.leg(t3, [D, X2, C], stops=[(18, 8, PERSON1, 0.9), (40, 36, 'reg_kiosk', 0.7)]); s.vis += ['person', 'kiosk']
    s.at(t3 + 3 + 10, loc='STALE_LOCALIZATION_TF').at(t3 + 3 + 21, loc='TRACKING')
    s.leg(t + 300, [C, X3, B], stops=[(10, 6, PERSON1, 0.9)]); s.vis += ['person_objects']
    S.append(s)

    s = Run('F21B', '[v21 최종] 1호기 40분: 의자·화분·장비 막힘, 사람과 팔레트잭 정지, 모터 경고 늘어남', 2400, lift=True, robot='HA-AMR-001')
    s.at(0, x=A[0], y=A[1], pct=58.0, phase='idle', awake=False).ramp(0, 2400, pct=(58.0, 51.0))
    s.vis = []
    t = s.leg(35, [A, X1, B], stops=[(25, 45, 'empty', 0.6)], raise_lift=True); s.vis += ['chair']
    t = s.leg(t + 120, [B, X3, C], stops=[(10, 8, PERSON1, 0.9)], lower_lift=True); s.vis += ['person_forklift']
    s.at(t - 40, ack_warn=1).at(t + 200, ack_warn=2, enc_warn=1)
    t = s.leg(t + 180, [C, X2, D], stops=[(35, 40, 'empty', 0.6), (52, 6, PERSON2, 0.6)]); s.vis += ['plants', 'person']
    s.leg(t + 150, [D, A], stops=[(20, 38, 'empty', 0.6)]); s.vis += ['equipment']
    S.append(s)

    s = Run('F21C', '[v21 최종] 2호기 30분: B↔A 통로 같은 곳 의자 두 번 막힘, 작은 물체 막힘, 위치 잃음 사슬, 배터리 critical로', 1800)
    s.at(0, x=B[0], y=B[1], pct=23.0, phase='idle', awake=False).ramp(0, 1800, pct=(23.0, 13.0))
    s.vis = []
    t = s.leg(30, [B, X1, A], stops=[(30, 40, 'empty', 0.6)]); s.vis += ['chair']
    t2 = t + 30
    t = s.leg(t2, [A, X1, B], stops=[(30, 37, 'empty', 0.6), (48, 7, PERSON1, 0.9)]); s.vis += ['chair', 'person']
    s.at(t2 + 3 + 105, loc='STALE_LOCALIZATION_TF').at(t2 + 3 + 116, loc='TRACKING')
    t = s.leg(t + 60, [B, X3, C], stops=[(15, 9, PERSON2, 0.6), (35, 38, 'empty', 0.6)]); s.vis += ['person_objects', 'small_object']
    s.at(t - 60, ack_warn=1).at(t - 20, ack_warn=2, enc_warn=1)
    S.append(s)
    return S
