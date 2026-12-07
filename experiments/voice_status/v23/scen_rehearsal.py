"""12/07 실제 배치 리허설(5번)용 **가짜 AMR** 시나리오. 진짜 AMR 데이터가 아니다.

노트북이 11/25 컨베이어 녹화(155329·155630, 각 약 96초, 사람 막힘 4번씩)를 시계 0초 기준 CAM_STARTS 시각에 재생하고,
이 시나리오는 같은 시계로 AMR 제어 토픽(설계 기준 이름·형식, amr_status_voice가 구독하는 것)을 낸다.
사람 정지는 녹화의 막힘 시각(BLOCK_OFFSETS, v16 기준 VLM 막힘 설명 받은 시각 − 4B 추론 시간)에 맞췄다.
키오스크 45초 막힘은 카메라를 쉬는 구간(KIOSK_GAP)에 넣고, 그동안만 가짜 등록 물체 검출(registered:kiosk)을 낸다.

시나리오(리프트형 HA-AMR-001, 30분, v=0.5 m/s, 경로 계산 3초)
  1구간  30초 요청, 리프트 올림 → A→B 60m, 사람 정지 2번(67.8초 6초, 108.2초 7초), 도착 후 리프트 내림
  2구간 300초 요청 → B→C 40m, 사람 정지 2번(333.9초 5초, 365.4초 6초)
  3구간 880초 요청 → C→D 60m, 키오스크 막힘 930초부터 45초(30초 넘음)
  4구간 1180초 요청, 리프트 올림 → D→A 40m, 사람 정지 2번(1208.5초 6초, 1233.6초 5초), 도착 후 리프트 내림
  5구간 1450초 요청 → A→B 60m, 사람 정지 3번(1467.8초 7초, 1508.2초 5초, 1565.6초 6초)
  배터리 42% → 36%(약 600초에 40% 아래 = 부족 단계)
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v4'))
from scen4 import A, B, C, D, X1, X2, X3, Run  # noqa: E402

DUR = 1800
CAM_PERIOD, CAM_FIRST, CAM_N = 100, 20, 18
KIOSK_GAP = (920, 1020)   # 이 사이 카메라 재생 쉼(k=9)
CAM_STARTS = [(CAM_FIRST + CAM_PERIOD * k, ('20261125_155329', '20261125_155630')[k % 2]) for k in range(CAM_N)
              if not (KIOSK_GAP[0] <= CAM_FIRST + CAM_PERIOD * k < KIOSK_GAP[1])]
BLOCK_OFFSETS = {'20261125_155329': [13.1, 47.3, 66.6, 87.7], '20261125_155630': [13.6, 45.1, 67.5, 88.0]}
KIOSK_DET_WINDOW = (925, 980)  # 가짜 /amr/vision/detections(registered:kiosk)를 내는 구간
V = 0.5


def _stops(t_move, targets):
    """[(정지 시작 시각, 멈춤 s, det, lidar)] → leg의 stops(출발점부터 거리)."""
    out, held = [], 0.0
    for t, hold, det, lf in targets:
        out.append((round((t - t_move - held) * V, 2), hold, det, lf))
        held += hold
    return out


def build():
    s = Run('REH', '[가짜 AMR] 12/07 리허설 30분: 출발·주행·사람 정지 9·키오스크 막힘·도착 5·리프트·배터리 부족', DUR,
            lift=True, robot='HA-AMR-001')
    s.at(0, x=A[0], y=A[1], pct=42.0, phase='idle', awake=False).ramp(0, DUR, pct=(42.0, 36.0))
    s.leg(30, [A, X1, B], stops=_stops(41, [(67.8, 6, 'person_near', 0.9), (108.2, 7, 'person_near', 0.9)]),
          raise_lift=True, lower_lift=True)
    s.leg(300, [B, X3, C], stops=_stops(303, [(333.9, 5, 'person_near', 0.9), (365.4, 6, 'persons2', 0.6)]))
    s.leg(880, [C, X2, D], stops=_stops(883, [(930.0, 45, 'reg_kiosk', 0.7)]))
    s.leg(1180, [D, A], stops=_stops(1191, [(1208.5, 6, 'person_near', 0.9), (1233.6, 5, 'person_near', 0.9)]),
          raise_lift=True, lower_lift=True)
    s.leg(1450, [A, X1, B], stops=_stops(1453, [(1467.8, 7, 'person_near', 0.9), (1508.2, 5, 'person_near', 0.9),
                                                (1565.6, 6, 'persons2', 0.6)]))
    return [s]


def block_times():
    """녹화 막힘(가까운 사람) 시각 목록: (시각, 녹화, 몇 번째)."""
    return [(round(t0 + b, 1), r, i + 1) for t0, r in CAM_STARTS for i, b in enumerate(BLOCK_OFFSETS[r])]


if __name__ == '__main__':
    sc = build()[0]
    print(sc.id, sc.dur, 'legs', sc.legs, 'person stops', sc.person_stops, 'lifts', sc.lifts)
    print('카메라 재생', len(CAM_STARTS), CAM_STARTS[:3], '...')
    halts = sorted({round(t, 1) for t, kv in getattr(sc, 'timeline', []) if 'det' in kv}) if hasattr(sc, 'timeline') else None
    print('막힘 시각(앞 12):', block_times()[:12])
