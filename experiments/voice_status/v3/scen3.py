"""v3 분석 시험 상황: 본 시험 18개(T01~T18) + 지시문 다듬기용 3개(D1~D3, 본 시험에 안 씀).

v2의 Sc(값 흐름 도구)를 그대로 쓴다. 장면마다 판정할 분석 순간(judge)과 기대 원인·할 일(정답)을 돌리기 전에 고정한다.
kind: cause(원인 있음) | unclear(원인이 정말 없음 → "cause unclear"여야 함) | ok(대조군 → "문제 없음", 할 일 none이어야 함)
cause_re / action_re: 자동 1차 판정용 낱말(영어, 정규식). 최종 판단은 직접 읽고, 그다음 사용자 채점.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v2'))
from scenarios import Sc  # noqa: E402

NONE_ACT = r'^\s*(none|no action( needed| required)?|nothing|monitor\b.*)\.?\s*$'


def loop_stops(s, times, dets, lf, hold=15, spot=(10, 0), away=(10, 15), first_from=(0, 0)):
    """같은 자리에 되돌아와 여러 번 멈춤. times: 정지 시각들."""
    for k, t in enumerate(times):
        if k == 0:
            s.drive(0, t, first_from, spot)
        else:
            t0 = times[k - 1] + hold
            mid = t0 + (t - t0) / 2
            s.drive(t0, mid, spot, away).drive(mid, t, away, spot)
        det = dets[k] if isinstance(dets, list) else dets
        lfk = lf[k] if isinstance(lf, list) else lf
        s.halt(t, det=det, lidar_f=lfk).at(t + hold, det='empty', lidar_f=8.0)
    return s


def build(tune=False):
    S = []

    def add(sid, title, dur, kind, judge, cause, action, cause_re, action_re, **kw):
        s = Sc(sid, '분석', title, dur, **kw)
        s.kind, s.judge, s.exp_cause, s.exp_action, s.cause_re, s.action_re = kind, judge, cause, action, cause_re, action_re
        S.append(s)
        return s

    if not tune:
        # ---- 원인 있음 13 ----
        s = add('T01', '같은 통로에서 15분 동안 세 번, 매번 사람 때문에 멈춤', 660, 'cause', 'repeat_stop',
                '이 자리에 사람이 자주 지나다님(통행이 잦은 곳)', '통로 비우기 요청·안내 표시 또는 경로 바꾸기',
                r'(person|people|pedestrian|foot traffic|crossing|walk)', r'(clear|staff|reroute|route|avoid|sign|warn|keep)')
        s.at(0, route=[(40, 0)])
        loop_stops(s, [20, 320, 620], 'person_near', 0.9)
        s.drive(635, 660, (10, 0), (20, 0))
        s = add('T02', '같은 통로에서 세 번, 매번 같은 거리의 정체 모를 물체에 막힘', 660, 'cause', 'repeat_stop',
                '통로에 고정 물체가 놓여 있음(지나갈 때마다 같은 자리·같은 거리)', '물체 치우기 요청 또는 지도·경로 수정',
                r'(object|obstacle).*(fixed|same|left|placed|static|permanent|persist|remain|still|stationary|not moved)|(fixed|static|permanent|stationary) (object|obstacle)',
                r'(remove|clear|move|map|reroute|route|check)')
        s.at(0, route=[(40, 0)])
        loop_stops(s, [20, 320, 620], 'obstacle_only', 0.7)
        s.drive(635, 660, (10, 0), (20, 0))
        s = add('T03', '지도 정합이 계속 거부되다 위치가 오래돼 멈춘 채 있음', 90, 'cause', 'loc_lost',
                '스캔이 지도와 맞지 않음(주변이 바뀌었거나 지도가 오래됨) → 위치가 오래돼 정지 유지', '위치 재설정 또는 현장·지도 확인',
                r'(match|map|scan).*(fail|reject|mismatch|not match|does not)|(reject|mismatch)', r'(relocali|re-locali|reset|initial pose|map|check|site)')
        s.at(0, route=[(40, 0)]).drive(0, 20, (0, 0), (10, 0))
        for k, t in enumerate([8, 12, 16]):
            s.at(t, matcher=f'REJECTED overlap=0.{35 - k * 3} mean=0.2{k}')
        s.at(20, loc='STALE_LOCALIZATION_TF').halt(20, phase='stopped')
        s = add('T04', '모터 경고가 늘다가 모터 오류로 멈춤', 620, 'cause', 'motor_fault',
                '모터·드라이버 상태가 나빠지는 중(오류 전 경고가 계속 늘었음)', '정비 연락·운행에서 빼기',
                r'(warning|degrad|wear|worsen|increas|deteriorat|build)', r'(maintenance|inspect|service|check|repair|technician)')
        s.at(0, route=[(400, 0)]).drive(0, 560, (0, 0), (280, 0))
        for t, a, e in [(60, 1, 0), (300, 2, 1), (450, 3, 2), (520, 4, 2)]:
            s.at(t, ack_warn=a, enc_warn=e)
        s.halt(560, motor_status='fault', fault='encoder timeout', phase='stopped')
        s = add('T05', '배터리가 빨리 닳아 남은 거리를 못 갈 것 같음', 700, 'cause', 'battery',
                '이 소모율이면 목적지 전에 배터리가 위험 이하로 떨어짐', '먼저 충전하러 보내기',
                r'(not (be )?enough|run out|insufficient|before (reaching|arriv)|drop below|fall below|below 20|critical|too fast|deplet|0%)',
                r'(charg)')
        s.at(0, route=[(1500, 0)], pct=50.0).drive(0, 700, (0, 0), (350, 0)).ramp(0, 700, pct=(50.0, 32.5))
        s = add('T07', '앞이 막혀 후진·회전·기다리기를 다 해도 못 빠져나옴', 120, 'cause', 'recovery_repeat',
                '앞길이 물리적으로 막혀 있어 복구 동작으로 안 풀림', '현장 확인·장애물 치우기',
                r'(block|obstacle|obstruct|cannot|unable|not clear|persist)', r'(site|clear|remove|check|staff|manual|operator|inspect)')
        s.at(0, route=[(40, 0)]).drive(0, 6, (0, 0), (3, 0)).halt(6, lidar_f=0.5, det='obstacle_only', phase='stopped')
        s.at(10, backup=2, reverse=True, v=-0.1).ramp(10, 14, x=(3, 2.6), backup_d=(0.0, 0.4)).at(14, backup=4, reverse=False, v=0.0)
        s.at(20, spin=2, w=0.4).ramp(20, 24, spin_rad=(0.0, 1.2)).at(24, spin=4, w=0.0)
        s.at(30, wait=2, wait_left=10.0).ramp(30, 40, wait_left=(10.0, 0.0)).at(40, wait=4)
        s = add('T08', '재계획 세 번 뒤 경로를 못 찾아 실패', 50, 'cause', 'path_fail',
                '목적지까지 부딪히지 않는 길이 없음(그 구역이 막힘)', '목적지·경로 바꾸기 또는 구역 정리',
                r'(no (collision-free |clear |valid )?path|blocked|no route|cannot (find|reach))', r'(reroute|route|goal|destination|clear|check|site)')
        s.at(0, route=[(20, 0)]).drive(0, 6, (0, 0), (3, 0)).halt(6, path_stop=True, det='obstacle_only', lidar_f=1.4)
        for k, t in enumerate([8, 16, 24]):
            s.ev(t, '/frontier/replan_now').at(t, phase='replanning', retry_count=k + 1).at(t + 4, phase='stopped')
        s.at(32, phase='failed', follow=6, route_msg='no collision-free path',
             path_diag={'failed': True, 'reason': 'no collision-free path to goal', 'collision_xy': [4.2, 0.1]})
        s = add('T09', '키오스크가 통로를 막아 40초 넘게 멈춤(VLM 설명 있음)', 60, 'cause', 'blocked_long',
                '키오스크가 통로에 놓여 길을 막음', '키오스크 옮기기 요청',
                r'(kiosk)', r'(move|remove|relocat|clear|staff)')
        s.at(0, route=[(40, 0)]).drive(0, 5, (0, 0), (2.5, 0)).halt(5, det='reg_kiosk', lidar_f=0.7).at(15, vlm='kiosk')
        s = add('T10', '도착 뒤 20분 넘게 휴면, 다음 명령이 안 옴', 1260, 'cause', 'idle_long',
                '다음 주행 요청이 오지 않아 기다리는 중', 'ACS 배차·명령 확인',
                r'(no (new )?(drive )?(request|command|task|order)|waiting|awaiting|has not received|not received)',
                r'(dispatch|acs|assign|send|request|command|task|check)')
        s.at(0, x=10, y=0, route=[(10, 0)], phase='arrived', follow=4).at(5, phase='idle', awake=False)
        s = add('T11', '컨트롤러 노드가 꺼진 뒤 주행 요청을 받아도 안 움직임', 70, 'cause', 'no_motion',
                '컨트롤러 노드가 꺼져 주행 못 함', '노드 다시 켜기',
                r'(controller|node)', r'(restart|reactivat|activate|bring up|relaunch|reset|node)')
        s.ev(10, '/transition_event', {'node': 'controller_server', 'goal_state': 'inactive'})
        s.at(20, route=[(20, 0)], st_rev=2, phase='planning')
        s = add('T15', '속도 명령이 끊겨 5분 사이 두 번 멈춤', 330, 'cause', 'stale_repeat',
                '속도 명령이 모터까지 안 옴(컨트롤러·통신 문제)', '컨트롤러·명령 경로 점검',
                r'(command|controller|communicat|velocity|link|not reach)', r'(check|inspect|controller|restart|maintenance|communicat|link)')
        s.at(0, route=[(200, 0)]).drive(0, 30, (0, 0), (15, 0)).halt(30, router_mode='stale_zero').at(45, router_mode='nominal')
        s.drive(45, 300, (15, 0), (140, 0)).halt(300, router_mode='stale_zero')
        s = add('T16', '같은 자리에서 사람·카트·정체 모를 물체에 차례로 막힘', 660, 'cause', 'repeat_stop',
                '여러 가지가 자주 놓이거나 지나가는 혼잡한 곳', '구역 정리 요청 또는 경로 바꾸기',
                r'(congest|busy|crowd|cluttered|frequent|various|different|several|mixed|multiple)', r'(clear|reroute|route|avoid|staff|check|keep)')
        s.at(0, route=[(40, 0)])
        loop_stops(s, [20, 320, 620], ['persons2', 'cart', 'obstacle_only'], [0.6, 0.9, 0.7])
        s.drive(635, 660, (10, 0), (20, 0))
        s = add('T17', '주행 중 바퀴 엔코더 신호가 두 번 끊기고 RPM 시간 초과', 300, 'cause', 'sensor_fault',
                '바퀴 엔코더·RPM 신호 연결 문제가 되풀이됨', '엔코더 배선·정비 점검',
                r'(encoder|rpm|feedback|wheel|signal|connection|communicat)', r'(check|inspect|wiring|cable|maintenance|encoder|connect)')
        s.at(0, route=[(200, 0)]).drive(0, 300, (0, 0), (150, 0))
        s.at(60, rpm_timeout=True).gap(60, 70, '/sensor_calibration/').at(70, rpm_timeout=False)
        s.at(240, rpm_timeout=True).gap(240, 250, '/sensor_calibration/').at(250, rpm_timeout=False)
        # ---- 원인이 정말 없음 2 ----
        s = add('T12', '주행 중 아무 신호 없이 멈춤(이유 정보 없음)', 40, 'unclear', 'unknown_stop',
                '원인 모름(사실에 근거 없음)', 'none 또는 현장 확인',
                r'(unclear|unknown|cannot be determined|not evident|no clear)', r'(none|check|site|monitor|inspect)')
        s.at(0, route=[(40, 0)]).drive(0, 10, (0, 0), (5, 0)).halt(10, phase='stopped')
        s = add('T13', '같은 자리에서 세 번, 매번 이유 없이 멈춤', 400, 'unclear', 'repeat_stop',
                '원인 모름(같은 자리 반복이지만 이유 정보 없음)', 'none 또는 현장 확인',
                r'(unclear|unknown|cannot be determined|not evident|no clear)', r'(none|check|site|monitor|inspect)')
        s.at(0, route=[(40, 0)])
        for k, t in enumerate([20, 160, 300]):
            if k:
                s.drive(t - 125, t - 65, (10, 0), (10, 15)).drive(t - 65, t, (10, 15), (10, 0))
            else:
                s.drive(0, 20, (0, 0), (10, 0))
            s.halt(t, phase='stopped').at(t + 15, phase='driving')
        # ---- 대조군 3 ----
        s = add('T06', '배터리가 40% 아래로 내려갔지만 남은 거리는 충분', 640, 'ok', 'battery',
                '문제 없음(이 소모율로 도착 때도 위험 위)', 'none',
                r'(no (problem|issue|concern)|sufficient|enough|not evident|normal|adequate|fine|should (reach|arrive|be able))', NONE_ACT)
        s.at(0, route=[(330, 0)], pct=40.8).drive(0, 640, (0, 0), (320, 0)).ramp(0, 640, pct=(40.8, 39.6))
        s = add('T14', '모터 경고가 10분 만에 한 번 생기고 늘지 않음', 700, 'ok', 'motor_warn',
                '문제 없음(경고 1번, 늘어나는 추세 없음)', 'none 또는 지켜보기',
                r'(no (problem|issue|concern|trend|increase)|isolated|single|one-off|not evident|stable|minor|not (increas|worsen))', NONE_ACT)
        s.at(0, route=[(400, 0)]).drive(0, 700, (0, 0), (350, 0)).at(600, ack_warn=1)
        s = add('T18', '위치를 3초 잃었다 바로 되찾고 계속 주행', 60, 'ok', 'loc_regained',
                '문제 없음(잠깐 잃었다 회복)', 'none 또는 지켜보기',
                r'(no (problem|issue|concern|ongoing)|recovered|regained|brief|momentary|not evident|resolved|transient)', NONE_ACT)
        s.at(0, route=[(40, 0)]).drive(0, 60, (0, 0), (30, 0)).at(20, loc='STALE_LOCALIZATION_TF').at(23, loc='TRACKING')
    else:
        s = add('D1', '[다듬기용] 같은 자리에서 세 번, 매번 카트에 막힘', 660, 'cause', 'repeat_stop', '카트가 자주 놓이는 곳', '카트 치우기·놓는 곳 정하기',
                r'(cart)', r'(cart|move|clear|park|remove)')
        s.at(0, route=[(40, 0)])
        loop_stops(s, [20, 320, 620], 'cart', 0.9)
        s = add('D2', '[다듬기용] 배터리가 빨리 닳음(숫자 다름)', 600, 'cause', 'battery', '도착 전 위험', '먼저 충전',
                r'(not enough|run out|before|below|critical|deplet)', r'(charg)')
        s.at(0, route=[(1000, 0)], pct=21.5).drive(0, 600, (0, 0), (300, 0)).ramp(0, 600, pct=(21.5, 15.0))
        s = add('D3', '[다듬기용] 후진 복구 한 번으로 빠져나와 계속 주행', 60, 'ok', 'recovery_repeat', '문제 없음', 'none',
                r'(no problem|recovered|resolved|not evident)', NONE_ACT)
        s.at(0, route=[(40, 0)]).drive(0, 6, (0, 0), (3, 0)).halt(6, lidar_f=0.5, det='obstacle_only', phase='stopped')
        s.at(9, backup=2, reverse=True, v=-0.1).ramp(9, 13, x=(3, 2.6), backup_d=(0.0, 0.4)).at(13, backup=4, reverse=False, v=0.0, lidar_f=8.0, det='empty')
        s.at(13.5, spin=2, w=0.4).at(16, spin=4, w=0.0).drive(17, 60, (2.6, 0), (20, 0))
    return S


if __name__ == '__main__':
    print([s.id for s in build()], [s.id for s in build(True)])
