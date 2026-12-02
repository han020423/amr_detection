"""v8 다듬기 전용 짧은 운행(TUNE8, 본 시험 R1~R4에 안 씀). v4 TUNE에는 배터리 부족·경유지 여러 곳이 없어 따로 만들었다.
10분: 배터리 23% → 17%(위험 20% 아래로), 경유지 3곳 구간 + 사람 1번 정지, 다음 구간.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v4'))
from scen4 import A, B, C, D, X1, X2, X3, Run  # noqa: E402


def build_tune8():
    s = Run('TUNE8', '[다듬기용 v8] 배터리 부족→위험, 경유지 3곳, 사람 1번 정지', 600)
    s.at(0, x=A[0], y=A[1], pct=23.0, phase='idle', awake=False).ramp(0, 600, pct=(23.0, 17.0))
    t = s.leg(20, [A, X1, B, X3, C], stops=[(70, 8, 'person_near', 0.9)])
    s.leg(t + 60, [C, X2, D])
    return [s]
