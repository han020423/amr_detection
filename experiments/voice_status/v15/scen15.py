"""v15 다듬기 전용 운행 TUNE15(본 시험 R1~R4·TUNE8과 안 겹침). TUNE8에 없던 리프트(올림·내림·올린 채 주행·내린 채 대기),
배터리 부족(low) 단계, 주변 사람 0명 상황을 넣었다. 1호기(리프트), 15분: D→C(들고) → C→B(내려놓음), 배터리 38%→31%(low).
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v4'))
from scen4 import B, C, D, X2, X3, Run  # noqa: E402


def build_tune15():
    s = Run('TUNE15', '[다듬기용 v15] 리프트 들고 D→C, 내려놓고 C→B, 배터리 부족, 사람 정지 2번', 900, lift=True, robot='HA-AMR-001')
    s.at(0, x=D[0], y=D[1], pct=38.0, phase='idle', awake=False).ramp(0, 900, pct=(38.0, 31.0))
    t = s.leg(25, [D, X2, C], stops=[(35, 6, 'person_near', 0.9)], raise_lift=True, lower_lift=True)
    s.leg(t + 90, [C, X3, B], stops=[(28, 5, 'persons2', 0.6)], raise_lift=True)
    return [s]
