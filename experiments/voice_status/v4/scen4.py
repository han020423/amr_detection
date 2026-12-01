"""v4 평소 운행 재연: 운행 4개(R1~R4, 35~45분) + 다듬기용 짧은 운행 1개(TUNE, 본 시험에 안 씀).

흐름: 대기(휴면) → 주행 요청 → 경로 계산 → 출발 → 경유지 → 사람이 지나가 잠깐 정지(몇 번) → 도착 → 휴면 → 다음 목적지 …
드문 사건은 운행마다 1~2번. 기대값(말해야 할 순간, 분석 정답)은 돌리기 전에 고정.
지도 좌표(가상): A(0,0) B(60,0) C(60,40) D(0,40) 충전소(0,20), 통로 교차점(30,0)(30,40)(60,20).
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v2'))
from scenarios import Sc  # noqa: E402

A, B, C, D, CH = (0, 0), (60, 0), (60, 40), (0, 40), (0, 20)
X1, X2, X3 = (30, 0), (30, 40), (60, 20)


class Run(Sc):
    def __init__(self, sid, title, dur, lift=False, robot='HA-AMR-002'):
        super().__init__(sid, '평소 운행', title, dur, lift=lift, robot=robot)
        self.rev = 1
        self.legs = 0
        self.person_stops = 0
        self.lifts = 0
        self.an_expect = []  # (trigger, kind, cause, action, cause_re, action_re)

    def leg(self, t, pts, stops=(), v=0.5, plan_s=3, raise_lift=False, lower_lift=False):
        """t에 주행 요청. pts=[지금 위치, 경유지…, 목적지]. stops=[(출발점부터 거리 m, 멈춤 s, det, lidar)]. 반환: 휴면 시작 시각."""
        if raise_lift:
            self.at(t, lift='raising').at(t + 7, lift='up')
            t += 8
            self.lifts += 1
        self.rev += 1
        self.at(t, route=list(pts[1:]), seg=pts[1], st_rev=self.rev, phase='planning', awake=True)
        cum = [0.0]
        for a, b in zip(pts, pts[1:]):
            cum.append(cum[-1] + math.dist(a, b))
        cuts = sorted({c for c in cum} | {s[0] for s in stops})
        stop_at = {s[0]: s for s in stops}

        def pos(d):
            for k in range(len(pts) - 1):
                if d <= cum[k + 1] + 1e-9:
                    a, b = pts[k], pts[k + 1]
                    r = (d - cum[k]) / max(1e-9, cum[k + 1] - cum[k])
                    return (a[0] + (b[0] - a[0]) * r, a[1] + (b[1] - a[1]) * r), k
            return pts[-1], len(pts) - 2
        tt = t + plan_s
        for d0, d1 in zip(cuts, cuts[1:]):
            p0, k = pos(d0 + 1e-6)
            p1, _ = pos(d1)
            p0, _ = pos(d0)
            self.at(tt, seg=pts[k + 1])
            t1 = tt + (d1 - d0) / v
            self.drive(tt, t1, p0, p1, v=v)
            tt = t1
            if d1 in stop_at:
                _, hold, det, lf = stop_at[d1]
                self.halt(tt, det=det, lidar_f=lf).at(tt + hold, det='empty', lidar_f=8.0)
                tt += hold
                self.person_stops += 1
        self.halt(tt).at(tt + 1, phase='arrived', follow=4)
        self.legs += 1
        end = tt + 1
        if lower_lift:
            self.at(end + 2, lift='lowering').at(end + 10, lift='down')
            end += 10
            self.lifts += 1
        self.at(end + 5, phase='idle', awake=False)
        return end + 5


def build(tune=False):
    S = []
    if tune:
        s = Run('TUNE', '[다듬기용] 짧은 운행: 출발·사람 1번·도착·다음 출발', 900)
        s.at(0, x=A[0], y=A[1], pct=70.0).ramp(0, 900, pct=(70.0, 68.0))
        t = s.leg(20, [A, X1, B], stops=[(20, 8, 'person_near', 0.9)])
        t = s.leg(t + 120, [B, X3, C], stops=[(15, 6, 'persons2', 0.6)])
        s.expect(25, drive='moving')
        S.append(s)
        return S

    # R1: 2호기, 45분, 5구간. 드문 사건: 배터리 40% 아래(충분함), 키오스크 오래 막힘 1번
    s = Run('R1', '2호기 평소 운행 45분: A→B→C→D→충전소 근처→A, 사람 잠깐 정지 6번, 배터리 40% 아래, 키오스크 막힘 1번', 2700)
    s.at(0, x=A[0], y=A[1], pct=46.0, phase='idle', awake=False).ramp(0, 2700, pct=(46.0, 37.0))
    t = s.leg(30, [A, X1, B], stops=[(18, 7, 'person_near', 0.9)])
    t = s.leg(t + 240, [B, X3, C], stops=[(12, 5, 'person_near', 0.9), (31, 9, 'persons2', 0.6)])
    t = s.leg(t + 300, [C, X2, D], stops=[(40, 45, 'reg_kiosk', 0.7)])
    t = s.leg(t + 240, [D, CH], stops=[(9, 6, 'person_near', 0.9)])
    t = s.leg(t + 300, [CH, A], stops=[(10, 8, 'person_near', 0.9), (15, 5, 'person_near', 0.9)])
    s.an_expect += [('battery', 'ok', '배터리 40% 아래로 내려갔지만 도착 예상 잔량이 위험 기준보다 높아 문제 없음', 'none 또는 작업 뒤 충전',
                     r'(no (problem|issue|concern)|sufficient|enough|above|not evident|normal|adequate|should (reach|arrive))', r'^\s*(none|no action|monitor|charg.*after|.*after (this|the) (task|leg|trip)).*$'),
                    ('blocked_long', 'cause', '키오스크가 통로를 막음', '키오스크 옮기기 요청', r'(kiosk)', r'(move|remove|relocat|clear|staff)')]
    S.append(s)

    # R2: 1호기(리프트), 45분, 4구간(들어 올림·내림). 드문 사건: 모터 경고가 0→1→3으로 늘어남
    s = Run('R2', '1호기 평소 운행 45분: 랙 들고 A→B, 내려놓고 B→C, 들고 C→D, 내려놓고 D→A, 사람 잠깐 정지 5번, 모터 경고 증가', 2700,
            lift=True, robot='HA-AMR-001')
    s.at(0, x=A[0], y=A[1], pct=82.0, phase='idle', awake=False).ramp(0, 2700, pct=(82.0, 74.0))
    t = s.leg(40, [A, X1, B], stops=[(22, 6, 'person_near', 0.9)], raise_lift=True, lower_lift=True)
    t = s.leg(t + 240, [B, X3, C], stops=[(14, 8, 'person_near', 0.9)])
    t = s.leg(t + 240, [C, X2, D], stops=[(25, 5, 'person_near', 0.9), (50, 7, 'persons2', 0.6)], raise_lift=True, lower_lift=True)
    t = s.leg(t + 300, [D, A], stops=[(20, 6, 'person_near', 0.9)])
    s.at(1200, ack_warn=1).at(1500, ack_warn=2, enc_warn=1)
    s.an_expect += [('motor_warn', 'ok', '경고 1번, 아직 늘어나는 추세 없음(문제 없음)', 'none 또는 지켜보기',
                     r'(no (problem|issue|concern|trend|increase)|isolated|single|one-off|not evident|stable|minor|not (increas|worsen)|first)',
                     r'^\s*(none|no action( needed| required)?|monitor\b.*)\.?\s*$'),
                    ('motor_warn', 'cause', '모터 경고가 5분 사이 1→3으로 늘어남(나빠지는 추세)', '정비 점검',
                     r'(increas|rising|growing|more|trend|worsen|developing|build)', r'(maintenance|inspect|check|service)')]
    S.append(s)

    # R3: 2호기, 40분, 5구간. 드문 사건: 위치 잃음(정합 거부 → 10초 멈춤 → 되찾음) 1번, 대기 중 충돌 감시 노드 꺼짐 15초 1번
    s = Run('R3', '2호기 평소 운행 40분: A→B→C→D→A→B, 사람 잠깐 정지 5번, 위치 잃음 1번, 대기 중 노드 꺼짐 1번', 2400)
    s.at(0, x=A[0], y=A[1], pct=75.0, phase='idle', awake=False).ramp(0, 2400, pct=(75.0, 68.0))
    t = s.leg(30, [A, X1, B], stops=[(25, 6, 'person_near', 0.9)])
    t = s.leg(t + 200, [B, X3, C], stops=[(10, 7, 'person_near', 0.9)])
    t3 = t + 220
    t = s.leg(t3, [C, X2, D], stops=[(45, 5, 'person_near', 0.9)])
    # 위치 잃음: 세 번째 구간 출발 40초 뒤(이동 중) 정합 거부 2번 → STALE → 10초 정지 → 되찾음
    tl = t3 + 3 + 40
    s.at(tl - 6, matcher='REJECTED overlap=0.34 mean=0.21').at(tl - 3, matcher='REJECTED overlap=0.30 mean=0.24')
    s.at(tl, loc='STALE_LOCALIZATION_TF').at(tl + 12, loc='TRACKING', matcher='ACCEPTED overlap=0.88 mean=0.04')
    tn = t + 120
    s.ev(tn, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'inactive'})
    s.ev(tn + 15, '/transition_event', {'node': 'collision_monitor', 'goal_state': 'active'})
    t = s.leg(t + 240, [D, A], stops=[(18, 6, 'person_near', 0.9)])
    t = s.leg(t + 240, [A, X1, B], stops=[(30, 8, 'persons2', 0.6)])
    s.an_expect += [('loc_lost', 'cause', '지도 정합이 거부되어 위치가 오래됨', '위치 재설정 또는 현장·지도 확인(되풀이되면)',
                     r'(match|map|scan|reject|stale)', r'(relocali|re-locali|reset|initial pose|map|check|site|monitor)'),
                    ('node_down', 'cause', '충돌 감시 노드가 꺼짐(안전 기능 없음)', '노드 다시 켜기·확인',
                     r'(collision|monitor|node)', r'(restart|reactivat|activate|bring up|relaunch|check|node)')]
    # 위치 잃음 구간은 정지가 끼므로 그 구간 시간이 늘어나는 것을 감안: 아래 움직임은 그대로 두고 위치 상태만 바뀐다
    S.append(s)

    # R4: 2호기, 35분, 긴 3구간. 드문 사건: 배터리가 빨리 닳아 20% 아래로(도착 전 위험)
    s = Run('R4', '2호기 운행 35분: 긴 구간 2개, 사람 잠깐 정지 4번, 배터리 빨리 닳아 위험 단계', 2100)
    s.at(0, x=A[0], y=A[1], pct=22.0, phase='idle', awake=False).ramp(0, 2100, pct=(22.0, 4.0))
    t = s.leg(30, [A, X1, B, X3, C, X2, D], stops=[(40, 6, 'person_near', 0.9), (130, 8, 'person_near', 0.9)], v=0.5)
    t = s.leg(t + 180, [D, A, X1, B, X3, C], stops=[(70, 7, 'person_near', 0.9), (120, 5, 'persons2', 0.6)], v=0.5)
    s.an_expect += [('battery', 'cause', '이 소모율이면 목적지 전에 위험 아래로 떨어짐', '먼저 충전',
                     r'(below|before|run out|not (be )?enough|insufficient|critical|deplet|too fast|0%)', r'(charg)')]
    S.append(s)
    return S


if __name__ == '__main__':
    for s in build():
        print(s.id, s.dur, 'legs', s.legs, 'person stops', s.person_stops, 'lifts', s.lifts, [a[0] for a in s.an_expect])
