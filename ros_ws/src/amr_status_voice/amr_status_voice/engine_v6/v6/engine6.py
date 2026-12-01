"""v6 엔진: v4 엔진 + v6 사실 정리(facts6)·입력 층(inputs6)·구간 요약 고침(Legs6). 지시문(SYS)은 v4 그대로.

구간 요약 고침
- 위치가 한 번도 없으면 달린 거리 = 모름(전에는 0 m로 계산해 "한 거리도 안 갔다"는 요약이 나감).
- 경로가 없어 도착을 확인할 수 없으면, 대기가 30초 이어질 때 구간을 끝낸다(종류 'leg_end', "도착 확인 안 됨"). 대기 시작 시각까지를 구간으로 센다.
- 바퀴·주행 단계가 둘 다 없어 정지 신호로만 '주행'을 추정한 출발은 구간으로 세지 않는다(구간 길이를 알 수 없음).
"""
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v4'))
import engine4  # noqa: E402
import summary4 as SM  # noqa: E402
import writer4 as W  # noqa: E402

sys.path.insert(0, HERE)
import facts6  # noqa: E402
import inputs6  # noqa: E402

LEG_END_IDLE_S = 30.0
dur, dur_ko = SM.dur, SM.dur_ko


class Legs6(SM.Legs):
    def __init__(self):
        super().__init__()
        self.idle_since = None
        self.end_pending = False
        self.t_end = None

    def update(self, f, events_now, now):
        out = None
        for e in events_now:
            if e['kind'] == 'start' and self.leg is None:
                if f.get('drive_src') == 'stop_signal':
                    continue
                b = f['battery']
                self.leg = {'t0': now, 'bat0': b['pct'] if b else None, 'dist': 0.0 if f['pose'] else None, 'last_pose': f['pose'],
                            'stops': [], 'wp': 0, 'n_wp': (f['route'] or {}).get('n_wp', 0), 'replans': 0}
                self.last_summary_t = now
                self.idle_since = None
            elif self.leg is not None:
                if e['kind'] == 'stop':
                    self.leg['stops'].append({'t': now, 'detail': e['detail'], 'cleared_s': None})
                elif e['kind'] == 'start' and self.leg['stops'] and self.leg['stops'][-1]['cleared_s'] is None:
                    self.leg['stops'][-1]['cleared_s'] = int(round(now - self.leg['stops'][-1]['t']))
                elif e['kind'] == 'waypoint':
                    self.leg['wp'] += 1
                elif e['kind'] == 'replan':
                    self.leg['replans'] += 1
                elif e['kind'] == 'arrive':
                    out = 'leg_done'
        if self.leg is not None and f['pose']:
            q = self.leg['last_pose']
            if self.leg['dist'] is None:
                self.leg['dist'] = 0.0  # 구간 중간에 위치가 들어오기 시작함(그 뒤부터 셈)
            elif q:
                self.leg['dist'] += math.hypot(f['pose']['x'] - q['x'], f['pose']['y'] - q['y'])
            self.leg['last_pose'] = f['pose']
        # 경로가 없어 도착을 확인할 수 없을 때: 대기 30초 → 구간 끝(도착 확인 안 됨)
        if self.leg is not None and out is None:
            if f['drive'] == 'idle' and f['route'] is None:
                self.idle_since = now if self.idle_since is None else self.idle_since
                if now - self.idle_since >= LEG_END_IDLE_S:
                    out, self.t_end = 'leg_end', self.idle_since
            else:
                self.idle_since = None
        if out == 'leg_done':
            self.t_end = now
        if out is None and self.leg is not None and f['drive'] == 'moving' and now - self.last_summary_t >= 300:
            out = 'progress'
        self.end_pending = out == 'leg_end'  # leg_done은 v4 엔진이 끝냄
        return out

    def facts(self, f, now, kind):
        t = self.t_end if kind == 'leg_end' else now
        keep = self.leg
        if keep['dist'] is None:
            self.leg = dict(keep, dist=0.0)  # 아래에서 '모름'으로 바꿈
        L = super().facts(f, t, 'leg_done' if kind == 'leg_end' else kind)
        self.leg = keep
        if kind == 'leg_end':
            L[0] = 'Summary type: leg ended (the robot has been idle for 30 s; arrival is not confirmed because route data is missing)'
        if self.leg['dist'] is None:
            L[2] = 'Distance driven in this leg: unknown (no position data)'
        return L

    def template(self, f, now, kind, lang='en'):
        t = self.t_end if kind == 'leg_end' else now
        s = super().template(f, t, 'leg_done' if kind == 'leg_end' else kind, lang) if self.leg['dist'] is not None else None
        if s is None:
            # 거리 모름: v4 틀에서 거리만 '모름'으로
            g = dict(self.leg, dist=0.0)
            keep, self.leg = self.leg, g
            s = super().template(f, t, 'leg_done' if kind == 'leg_end' else kind, lang)
            self.leg = keep
            s = s.replace(' 동안 0m 주행', ' 동안 주행(거리 모름)') if lang == 'ko' else s.replace(' and 0 m driven', ' (distance unknown)')
        if kind == 'leg_end':
            s = s.replace('구간 완료', '구간 끝(도착 확인 안 됨)') if lang == 'ko' else s.replace('The leg was completed', 'The leg ended (arrival not confirmed)')
        return s

    def mark(self, now):
        super().mark(now)
        if self.end_pending:
            self.end_pending = False
            self.end_leg(now)


# 요약 검사: 'leg_end'는 도착이라 말하면 탈락, 거리 모름인데 "거리 0·안 갔다"면 탈락
_check4 = SM.check


def check6(text, facts, kind, n_stops):
    ck = _check4(text, facts, 'leg_done' if kind == 'leg_end' else kind, n_stops)
    t = (text or '').lower()
    if kind == 'leg_end' and re.search(r'\b(arrived|reached)\b', t):
        ck['why'].append('state:says arrived')
    if 'Distance driven in this leg: unknown' in facts and re.search(r'not (driven|moved|travel+ed) any|no distance|\b0 m\b|zero (m|meters|distance)', t):
        ck['why'].append('state:says no distance')
    ck['ok'] = not ck['why']
    return ck


SM.check = check6

# 사실 글: 정지 신호로만 추정한 '주행'은 추정이라고 적는다(지시문은 그대로, 사실 글 한 줄만)
_render4 = W.render


def render6(f, purpose=None, notice=None, all_events=None):
    s = _render4(f, purpose, notice, all_events)
    if f.get('drive_src') == 'stop_signal' and f['drive'] == 'moving':
        s = s.replace('Drive state: driving', 'Drive state: driving (assumed: the stop signal cleared; no wheel speed or route status data)', 1)
    return s


W.render = render6


class Engine(engine4.Engine):
    def __init__(self, cfg, model=None, lift_present=False):
        super().__init__(cfg, model, lift_present)
        self.inp = inputs6.Inputs(cfg['stale_s'], lift_present)
        self.fb = facts6.FactBuilder(cfg, lift_present, cfg['places']['table'])
        self.legs = Legs6()
