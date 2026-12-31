"""v6 엔진(+ v8 문장 품질 고침 + v23 B′ 지시문·검사)을 노드에서 쓰는 부분(ROS 없이도 돈다).

12/07 v23 B′ 반영: 관제·주변 문장은 writer23.Writer23(판 prompt_version, 기본 v23_bprime), 요약은 check23.summary_write
(배터리 줄 없으면 배터리 말하지 않기 + 배터리 없는 예시). prompt_version=v8이면 예전 Writer8·summary4 그대로.

- engine_v6/: experiments/voice_status의 v6 엔진 파일 복사본(tools/sync_engine.py). 고치지 않는다.
- 여기서 하는 일
  1) v5/run5.py가 하던 엔진 패치 3가지를 똑같이 건다(입력 층·원인 분석 끔·경로 없을 때 틀 문장). run5.py는 가상 운행까지 불러오므로 줄만 옮겼다.
  2) LiveEngine: LLM 호출만 일꾼 스레드로 넘긴다. 사실 글은 지금 시각에 만들고(v6과 같은 시각·같은 글), 답이 오면 다음 tick에 반영한다.
     오프라인 v6은 LLM 시간을 재서 '그만큼 뒤에 끝난 것으로' 처리하고, 여기서는 실제로 끝난 뒤 처리한다. 그 밖의 흐름은 같다.
  3) sync_llm=True(시험용): 오프라인과 똑같이 LLM을 기다리고 '걸린 시간 뒤에 끝난 것으로' 처리한다(재생 비교 시험).
"""
import collections
import copy
import math
import os
import queue
import re
import sys
import threading
import time

ENGINE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'engine_v6')
sys.path.insert(0, os.path.join(ENGINE_DIR, 'v8'))
import engine8  # noqa: E402  (v6 엔진 + v8 문장 품질 고침: 사실 글 표현·지시문)
sys.path.insert(0, os.path.join(ENGINE_DIR, 'v9'))
import check9  # noqa: E402,F401  (v9 검사 오판 2가지 고침: 지난 사람 정지, lift + 동작 말)
import engine6  # noqa: E402
import engine4  # noqa: E402  (engine6이 v4 경로를 넣음)
import inputs5  # noqa: E402
import inputs6  # noqa: E402
import summary4 as SM  # noqa: E402
import writer4 as W  # noqa: E402
sys.path.insert(0, os.path.join(ENGINE_DIR, 'v23'))
import prompts23 as P23  # noqa: E402  (v23 B′: 사실 글 문장형·예시 고르기·나눠 부르기, prompts12~22 위)
import check23 as C23  # noqa: E402  (관제·주변 검사 + 전→동안 검사 + 요약 v23)

SM_WRITE_V8 = SM.write  # prompt_version=v8일 때 요약

T = engine4.T

# ---- v5/run5.py와 같은 패치(줄 그대로) ----
engine4.Inputs = inputs5.Inputs  # 고친 입력 층(engine6은 다시 inputs6으로 바꿈)
engine4.Engine._an_triggers = lambda self, f, new, now: []  # 원인 분석 끔(v4 결론)
_control = engine4.T.control


def _control_v5(f, lang='en'):
    if f['drive'] == 'moving' and not f['route']:
        s1 = '로봇이 주행 중입니다.' if lang == 'ko' else 'The robot is driving.'
        s2 = engine4.T._second(f, lang)
        return s1 + (' ' + s2 if s2 else '')
    return _control(f, lang)


engine4.T.control = _control_v5
import facts6 as _F6  # noqa: E402
_identify0 = _F6.FactBuilder._identify


def _identify_safe(self, ob, dets):
    """12/30: 앞 정지(/frontier/front_stop_active) 물체는 라이다 거리 토픽이 없으면(AMR-02 자율주행) 거리 None → 엔진 _identify가
    거리 빼기에서 TypeError(판단 tick 전체가 건너뛰어져 안내·관제가 멈춤). 거리가 없으면 이름 맞추기를 건너뜀(주변 안내 이름은 LiveEngine._voice_f)."""
    if ob is not None and ob.get('dist_m') is None:
        return
    return _identify0(self, ob, dets)


_F6.FactBuilder._identify = _identify_safe
# 12/14 한국어 틀 고침(주변 장애물 정지 "치워 주세요" → "길을 비워 주세요", 표에 없는 이름 → 물건). 영어 틀은 그대로.
from . import ko as _ko  # noqa: E402
from . import motor_watch as MW  # noqa: E402
from . import warn_list as WL  # noqa: E402
_ko.install(engine4, SM)
# 12/16 map_ 프로필(엔진 설정 map_profile): 관제 틀 문장 뒤에 표 토픽으로 안 사실을 한두 문장 덧붙임(설정이 없으면 그대로)
engine4.PRIO.setdefault('rotate', 4)  # 제자리 회전 안내(/mapex/rotation_path_guard)
_control_ko = engine4.T.control
ACS_KO = {'destination request accepted': 'ACS 목적지 요청을 받았습니다.', 'drive start request accepted': 'ACS 출발 요청을 받았습니다.',
          'drive cancel request accepted': 'ACS 주행 취소 요청을 받았습니다.', 'ACS request accepted': 'ACS 요청을 받았습니다.'}


# 12/21 고장 상황 bag: 주행 중 고장 정지 관제 문장(원인별, 사용자 확정), 주행 실패(Nav2 drive 종료·주행 프로그램 다시 실행)
FAULT_CTRL = {'rpm': ('The robot stopped because the wheel speed commands were lost (RPM input timeout). Restart the drive program.',
                      '바퀴 속도 명령이 끊겨 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요.'),
              'velocity': ('The robot stopped because its velocity commands stopped arriving (stale command).',
                           '속도 명령이 끊겨 로봇이 멈췄습니다.'),
              'exit': ('The drive program shut down and the robot stopped. Restart the drive program.',
                       '주행 프로그램이 꺼져 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요.'),
              None: ('The robot stopped because of a problem.', '로봇이 문제가 생겨 멈췄습니다.')}
ABORT_CTRL = ('The drive was aborted and the robot stopped. Restart the drive program.', '주행이 중단되어 로봇이 멈췄습니다. 주행 프로그램을 다시 실행하세요.')


def _warn_tail(s, f, lang):
    """12/24 경고·오류 목록: 경고·오류가 켜진 채 같은 쪽 장애물로 서 있으면 관제 정지 문장 뒤에 표의 붙이는 말(영어·한국어 그대로)."""
    if f['drive'] != 'stopped' or f['reason'] not in ('obstacle_front', 'obstacle_rear'):
        return s
    side = 'front' if f['reason'] == 'obstacle_front' else 'rear'
    tails = []
    for a in f['anomalies']:
        st = a['row']['control'].get('at_stop') if a['kind'] == 'warn' and a.get('side') == side else None
        if st and st[lang] not in tails:
            tails.append(st[lang])
    return ' '.join([s] + tails)


def _key_side(f):
    """12/28 ⑥: 누른 조작 키의 쪽(전진 계열 front, 후진 계열 rear, 그 밖 None)."""
    import facts6 as F6
    d = F6.CMD_DIR.get(f.get('drive_cmd'))
    return 'front' if d == 'forward' else 'rear' if d == 'reverse' else None


def _ctl_view(f):
    """12/28 ③: 관제(틀 문장·LLM 사실 글·상태 열쇠)에 쓰는 사실. 같은 정지 안에서 붙잡은 원인·짧은 움직임 떨림 거르기(LiveEngine._ctl_hold)가
    f['ctl']에 덮을 칸을 남기면 그것으로. 주변 안내·정지 판단은 원래 사실 그대로(급한 안내를 늦추지 않음)."""
    o = f.get('ctl')
    return dict(f, **o) if o else f


def _control_map(f, lang='en'):
    f = _ctl_view(f)
    if f.get('motor_fault_info'):  # 12/22 바퀴 프로그램이 고장을 알림 → 종류·어느 쪽(확정 문장)
        return MW.fault_sentence(f['motor_fault_info'], lang, _ko.FAULT_KO)
    if f.get('motor_issue'):  # 12/22 명령과 다르게 도는 바퀴(이상이 풀릴 때까지)
        return MW.issue_sentence(f['motor_issue'], lang)
    if f.get('map_profile') and f.get('fault'):
        return FAULT_CTRL[f['fault']['cause']][lang == 'ko']
    if f.get('map_profile') and f.get('drive_aborted') and f['drive'] == 'failed':
        return ABORT_CTRL[lang == 'ko']
    s = _warn_tail(_control_ko(f, lang), f, lang)
    if not f.get('map_profile'):
        return s
    ko, extra = lang == 'ko', []
    if f.get('stop_target_m') is not None:
        d = f['stop_target_m']
        extra.append(f'장애물 앞 정지 지점까지 {d}m 남았습니다.' if ko else f'The stop point before the obstacle is {d} m away.')
    acs = [e for e in f.get('events') or [] if e['kind'] == 'acs_ok' and f['t'] - e['t'] <= 15]
    if acs:
        dt = acs[-1]['detail']
        extra.append(ACS_KO.get(dt, 'ACS 요청을 받았습니다.') if ko else f'ACS {dt}.')
    if f.get('lift_present') and f.get('lift_ready') is False:
        extra.append('리프트가 주행 준비되지 않았습니다.' if ko else 'The lift is not ready for driving.')
    rn = f.get('route_nodes')
    if rn and f['drive'] in ('moving', 'rotating', 'stopped', 'replanning'):
        extra.append(f"선택 경로 노드 {rn['n']}개 중 {rn['passed']}개를 지났습니다." if ko else
                     f"It has passed {rn['passed']} of {rn['n']} selected route nodes.")
    return ' '.join([s] + extra[:2])


engine4.T.control = _control_map
# 12/21 ⑤⑦ map_ 사실 글: 모르는 항목 줄은 빼고(LLM이 "경로 없이·배터리 모름"을 말하지 않게), 경로 줄은 route_status 경유지 수·다음 정지 지점 거리로,
# "Drive state: drive canceled"는 자연스러운 꼴로. 설정이 없으면 그대로(render8 그대로).
engine4.PRIO.setdefault('cancel', 3)  # 12/21 ⑧ 자율주행 취소로 멈춤
engine4.PRIO.setdefault('fault_stop', 1)  # 12/21 주행 중 고장 정지(급한 안내)
engine4.PRIO.setdefault('motor_abnormal', 1)  # 12/22 모터 이상 동작(틀 문장, LLM 안 씀)
engine4.PRIO.setdefault('device_error', 2)  # 12/24 경고·오류 목록의 오류가 켜짐(주변 문장 한 번, 표 문장 그대로). 비상정지·모터 고장(1)이 끊을 수 있게 2
# 12/23 고장 주변 안내는 관제 확정 원인 문장 그대로(사용자 "② 원인만"): 끊어 말하기를 다시 걸지 않음
NO_SPLIT_KINDS = ('motor_abnormal', 'motor_fault', 'fault_stop', 'device_error')
_public_prev = engine4.T.public


def _motor_fault_of(f):
    """모터 고장 원인(motor_watch 고장 글). motor_fault_info가 없으면(감시 시간 초과 'communication timeout' 등) 엔진 고장 이름으로."""
    if f.get('motor_fault_info'):
        return f['motor_fault_info']
    mf = f.get('motor_fault')
    has = isinstance(mf, str) and mf.strip() and mf.strip().lower() not in ('true', 'fault')
    return {'cls': 'other' if has else 'none', 'side': None, 'code': None, 'text': mf.strip() if has else None, 'warnings': []}


def _public_motor(kind, f, lang='en'):
    """12/23 사용자 "② 원인만": 고장일 때 주변 안내 = 관제 확정 원인 문장(영어·한국어 그대로, 경고 문장 없음)."""
    ko = lang == 'ko'
    if kind == 'motor_abnormal':
        return MW.issue_sentence(f['motor_issue'], lang) if f.get('motor_issue') else MW.PUBLIC_ABNORMAL[ko]
    if kind == 'motor_fault':
        return MW.fault_sentence(_motor_fault_of(f), lang, _ko.FAULT_KO)
    if kind == 'fault_stop':
        return FAULT_CTRL[(f.get('fault') or {}).get('cause')][ko]
    if kind == 'device_error':  # 12/24: 멈춰 있으면 stopped, 움직이는 중이면 moving 문장(표에 적은 그대로)
        p = ((f.get('device_error') or {}).get('row') or {}).get('public')
        if not p:
            return '장치에 오류가 생겼습니다.' if ko else 'A device has an error.'
        return p['moving' if f['drive'] in ('moving', 'rotating', 'recovering') else 'stopped'][lang]
    return _public_prev(kind, f, lang)


engine4.T.public = _public_motor
_state_key = engine4.state_key


def _state_key_motor(f):
    """12/22: 모터 고장 종류·이상 동작이 바뀌면 상태가 바뀐 것(앞 LLM 관제 문장이 그대로 남지 않게). 맨 뒤에 붙임(MAJOR_IDX 그대로)."""
    fi, mi = f.get('motor_fault_info'), f.get('motor_issue')
    return _state_key(f) + ((('fault', fi['cls'], fi['side'], fi['code']) if fi else ('issue', mi['kind'], mi['side']) if mi else None),)


engine4.state_key = _state_key_motor


def _llm_view(f):
    """12/24(사용자 "ㅇㅇ 추천대로 진행해"): 켜짐 알림을 낸 경고·오류 항목(llm_hide)은 LLM 입력(사실 글·요약)과 상태 열쇠에서 뺌.
    같은 쪽 장애물 정지 때만 넣음(_warn_update가 매 판단 정함). 틀 문장 "참고:" 규칙과 같게 — 알림은 정해진 문장으로만."""
    an = f.get('anomalies') or []
    if not any(a.get('llm_hide') for a in an):
        return f
    return dict(f, anomalies=[a for a in an if not a.get('llm_hide')])


def _state_key_warn(f):
    return _state_key_motor(_llm_view(_ctl_view(f)))


engine4.state_key = _state_key_warn
_legs_facts = SM.Legs.facts
SM.Legs.facts = lambda self, f, now, kind: _legs_facts(self, _llm_view(f), now, kind)  # 요약 LLM 입력도 같이
# 12/21 고장 bag 6: LLM 문장에 사실 글 이름표 꼴("Route: …", "Faults: …")이 있으면 검사 탈락(틀 문장으로)
FACT_LABEL = re.compile(r'(?:^|[.!?]\s+)(Route|Drive state|Stop reason|Battery|Faults?|Location|Localization|Lift|People nearby|Obstacle|'
                        r'Recovery|Sensors|Path failure|Replans in last 10 min|Time|Event \d+ s ago)\s*:', re.I)
_check_control, _check_public = C23.check_control, C23.check_public


THINK = re.compile(r'</?think>', re.I)  # 12/24: 생각 모드 글(Qwen3-1.7B "<think>")이 문장으로 나가지 않게
REG_MARK = re.compile(r' \(registered object\)')
OB_TALK = re.compile(r'\b(obstacle|object|objects|something|thing|item|ahead|behind|in front|blocking|blocked)\b', re.I)


def _name_missing(text, f):
    """12/28 ②: 사실에 물체 이름(사람 빼고)이 있는데 LLM 문장이 앞·뒤 물체를 말하면서 그 이름을 안 씀("a black" → "검은 것")."""
    ob = _ctl_view(f).get('obstacle') or {}
    w = ob.get('what')
    if not text or not w or w == 'person':
        return False
    return w.lower() not in text.lower() and bool(OB_TALK.search(text))


def _obj22(ob):
    """12/28 ②: prompts22 사실 글 문장꼴의 물체 이름(예전에는 첫 낱말만: "type black chair" → "a black")."""
    m = re.search(r'type ([^(,]+?)\s*(?:\(|,|$)', ob or '')
    t = m.group(1).strip() if m else 'unknown'
    if t == 'person':
        return 'a person'
    if t == 'unknown':
        return 'an obstacle'
    return ('an ' if t == 'AMR' or t[0].lower() in 'aeiou' else 'a ') + t


P23.P22._obj = _obj22


def _extra_why(text, f):
    why = []
    if text and FACT_LABEL.search(text):
        why.append('label')
    if text and THINK.search(text):
        why.append('think')
    if text and re.search(r'registered', text, re.I):
        why.append('registered')
    if _name_missing(text, f):
        why.append('object_name')
    return why


def _label_check_control(text, f, facts, purpose, ago=True, extra19=True):
    ok, why = _check_control(text, f, facts, purpose, ago, extra19)
    why = list(why) + _extra_why(text, f)
    return not why, why


def _label_check_public(text, f, facts, purpose):
    ok, why = _check_public(text, f, facts, purpose)
    why = list(why) + _extra_why(text, f)
    return not why, why


C23.check_control, C23.check_public = _label_check_control, _label_check_public
# 12/24 경고·오류 목록: 사실 글 문장형(prompts22)이 "Fault: X."로 쓰던 것을 표의 LLM 말이면 문장으로("The rear lidar reports a warning.")
# — 이름표 꼴을 보고 LLM이 "Fault: …"를 베껴 이름표 검사에 걸리던 것(12/23 결과). 표가 없으면(WARN_RE None) 그대로.
WARN_RE = None
_sent22 = P23.P22.sentences


def _sentences_warn(lines):
    out = []
    for s, star in _sent22(lines):
        if WARN_RE is not None and s.startswith('Fault: '):
            parts = s[len('Fault: '):].rstrip('.').split('; ')
            known = [x for x in parts if WARN_RE.fullmatch(x)]
            if known:
                rest = [x for x in parts if not WARN_RE.fullmatch(x)]
                s = ' '.join((x[0].upper() + x[1:] if x.startswith('the ') else x) + '.' for x in known) \
                    + (' Fault: ' + '; '.join(rest) + '.' if rest else '')
        out.append((s, star))
    return out


P23.P22.sentences = _sentences_warn
_render8 = engine8.render8
MAP_DROP = {'People nearby: unknown (no AI result)', 'Battery: unknown', 'Location: no place name', 'Localization: unknown', 'Lift: unknown'}


def _render_map(f, purpose=None, notice=None, all_events=None):
    f = _llm_view(_ctl_view(f))  # 12/24 알림 뒤 경고·오류 항목은 LLM 사실 글에서 뺌(같은 쪽 장애물 정지 때만), 12/28 관제 원인 붙잡기
    if f.get('map_session') is not None and all_events:  # ⑥ 새 주행이면 앞 주행 사건을 LLM 사실 글에서도 뺌
        all_events = [e for e in all_events if e['t'] >= f['map_session']]
    s = REG_MARK.sub('', _render8(f, purpose, notice, all_events))  # 12/28 ①: "type AMR (registered object)" → "type AMR"(LLM이 "(등록된 물체)"를 붙임)
    if not f.get('map_profile'):
        return s
    out = []
    for line in s.split('\n'):
        if line in MAP_DROP:
            continue
        if line == 'Route: none':
            mr = f.get('map_route')
            if not mr:
                continue
            parts = ['following the planned route']
            if mr.get('waypoints'):
                parts.append(f"{mr['waypoints']} waypoints")
            if mr.get('next_stop_m'):  # 1m 아래(0 m)는 말하지 않음
                parts.append(f"next stop point about {mr['next_stop_m']} m ahead")
            line = 'Route: ' + ', '.join(parts)
        line = line.replace('Drive state: drive canceled', 'Drive state: stopped because the drive was canceled')
        out.append(line)
    return '\n'.join(out)


engine8.render8 = _render_map
W.render = _render_map  # _fresh(숫자 확인)도 같은 사실 글
# ---- 패치 끝 ----

TOPICS = inputs6.TOPICS  # 토픽 → (칸 이름, 종류, 설명)


def load_config(path=None, overrides=None):
    import json
    cfg = json.load(open(path or os.path.join(ENGINE_DIR, 'v2', 'config.json'), encoding='utf-8'))
    for k, v in (overrides or {}).items():
        d = cfg
        ks = k.split('.')
        for x in ks[:-1]:
            d = d.setdefault(x, {})
        d[ks[-1]] = v
    return cfg


def set_change_only(mode='latched', max_age_s=60.0, keys=None):
    """바뀔 때만 오는 토픽 설정(v6 inputs6). keys가 있으면 그 칸들로 바꾼다."""
    inputs6.MODE = mode
    inputs6.MAX_AGE_S = float(max_age_s)
    if keys is not None:
        inputs6.CHANGE_ONLY = tuple(keys)


class LLMWorker:
    """LLM 호출을 한 줄로 세워 차례로 돌리는 스레드(GPU 하나에 하나씩, 실시간·요약이 겹치지 않게)."""

    def __init__(self, model, log=print):
        self.model, self.log = model, log
        self.q = queue.PriorityQueue()  # (우선, 순번, 일): 주변 안내 0이 관제·요약 1보다 먼저(12/07 고침3). 같은 우선이면 들어온 순서
        self.seq = 0
        self.th = threading.Thread(target=self._run, daemon=True)
        self.th.start()

    def submit(self, fn, prio=1):
        self.seq += 1
        self.q.put((prio, self.seq, fn))

    def _run(self):
        while True:
            fn = self.q.get()[2]
            if fn is None:
                return
            try:
                fn()
            except Exception as e:  # 일꾼은 죽지 않는다(노드는 틀 문장으로 계속)
                self.log(f'LLM 일꾼 오류: {e!r}')

    def stop(self):
        self.submit(None, 9)


def set_summary(version='v23_bprime', no_battery_example=True):
    """요약 함수 고르기(엔진 4·노드 일꾼이 SM.write를 부른다). v8이면 예전 summary4.write."""
    if version == 'v8':
        SM.write = SM_WRITE_V8
    else:
        SM.write = lambda llm, lines, kind, n_stops: C23.summary_write(llm, lines, kind, n_stops, no_battery_example)


# ---- 12/07 리허설 뒤 고침 3가지(각각 설정으로 켬, 기본 끔) ----
# 1 people_debounce·min_interval_s: 관제 LLM 요청 줄이기. 사람 수는 2초 넘게 유지돼야 바뀐 것으로, 거리는 1m 경계를 넘을 때만 바꿈.
#   같은 '큰 상태'(주행·정지 이유·장애물·배터리 단계·고장·리프트·경로 실패·복구)면 관제 LLM 요청 사이 최소 간격.
# 2 ai_rosout_separate: AI 노드(/rosout 이름이 AI_NODES로 시작)의 ERROR는 로봇 사건에서 빼고 'AI 처리 지연' 상태로만 셈(상태 JSON ai_delay).
# 3 voice_first: 주변 안내를 LLM 요청 줄 맨 앞에. 안내가 생기면 다음 관제 요청에 묶지 않고 주변 호출만 따로 우선 0으로 일꾼에 넣는다
#   (대기 중인 관제·요약보다 먼저, 이미 돌고 있는 호출은 끊지 않음 — 그 기다린 시간을 llm_log 'wait_running_ms'로 남김).
# 12/08 restart_after_stop: 정지 안내가 기다리는 중에 온 출발 안내를 버리지 않고 그 뒤에 세워, 말할 차례에 아직 주행 중이면 낸다
#   (리허설 기록 오프라인: 빠진 "다시 출발" 14건 모두 살아남, 정지 안내 뒤 4.9~6.8초, 30분당 안내 +1.5~7).
# (나중 후보, 이번 시험에서 안 씀) voice_prebuilt: 시작 때 주변 안내 종류별 문장을 LLM으로 미리 만들어 두고 바로 냄.
AI_NODES = ('amr_vision', 'ipc_vlm', 'event_translator', 'jetson_vlm', 'jetson_objects', 'jetson_situation', 'vlm_', 'camera')
MAJOR_IDX = (0, 1, 2, 3, 4, 5, 12, 14)  # engine4.state_key: drive, reason, obstacle, battery, anomalies, lift, path_fail, recovery
PEOPLE_DEBOUNCE_S, PEOPLE_NEAR_M = 2.0, 1.0
# 12/16 AMR-02 ACS 조그 녹화 뒤 고침(엔진 설정으로 켬, 없으면 예전 그대로):
# voice.reverse_backup: /amr/acs_drive_command가 reverse 계열이면 출발 안내 대신 후진 안내(backup), 주행 중 후진으로 바뀌어도 후진 안내.
# status.same_state_hold_s: 같은 상태(state_key)에서 틀 문장이 숫자만 바뀌면 이 초가 지나기 전에는 새 문장으로 내지 않음.
TEMPLATE_MODES = ('template', 'template_fallback')
# 12/16 map_ 프로필: 표(acs_map_slam_interfaces.xlsx)의 발행 조건으로 칸 종류 바꾸기(근거는 MAP_PROFILE.md)
MAP_KIND = {'route_status': 'stream', 'velocity_status': 'stream', 'geometry_hold': 'stream', 'collision': 'stream', 'loc_status': 'latched',
            'reverse_active': 'stream'}
MOVE_VOICES = ('start', 'backup', 'rotate')
VOICE_DIR = {'start': 'forward', 'backup': 'reverse', 'rotate': 'pivot'}  # 12/18 3): 안내 → 움직임 방향(정지 신호 방향과 비교)  # 12/18 C: 말할 차례에 아직 움직이고(조작 키가 있으면 눌린 채) 있을 때만 내는 안내


def _pivot(cmd):
    return cmd in ('left', 'right')  # 12/18 B: 조그 제자리 회전 키(대각선 forward_left 등은 출발)
_NUM = re.compile(r'\d+(?:\.\d+)?')


def _reverse(cmd):
    return isinstance(cmd, str) and cmd.startswith('reverse')
SEEDS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'voice_seeds.json')


class LiveEngine(engine8.Engine):
    def __init__(self, cfg, model=None, lift_present=False, sync_llm=False, log=print,
                 prompt_version='v23_bprime', ago_check=True, summary_no_battery_example=True, public_reuse=64,
                 people_debounce=False, min_interval_s=0.0, ai_rosout_separate=False, voice_prebuilt=False, voice_seeds='',
                 voice_first=False, restart_after_stop=False, stop_signal_immediate=False):
        super().__init__(cfg, model, lift_present)
        # 12/09(사용자 "ㅇㅇ 같이 넣어"): 제어 비상정지·감속정지 신호(속도 0으로 완전히 멈췄을 때만 True, 11/27 제어 답)가 True면
        # 바퀴 0의 1초 확인(rpm_zero_hold_s)을 기다리지 않고 그 tick에 정지로 본다. 엔진 복사본(facts6)은 고치지 않고,
        # 판단 직전에 '바퀴 0 시작 시각'(fb.zero_since)을 1초 전으로 당겨 엔진의 원래 규칙이 정지·이유를 그대로 정하게 한다.
        # 바퀴가 실제로 돌고 있으면(rpm > rpm_moving) 엔진이 그 시각을 지워 주행으로 남는다. 신호가 False로 바뀐 뒤는 원래 규칙 그대로.
        self.stop_signal_immediate, self.stop_signal_used = bool(stop_signal_immediate), 0
        if self.stop_signal_immediate:
            _b0 = self.fb.build
            hold = float(cfg['drive']['rpm_zero_hold_s'])

            def build0(inp, now):
                if inp.get('estop_stopped', now) or inp.get('decel_stopped', now):
                    zs = self.fb.zero_since
                    if zs is None or now - zs < hold:
                        self.fb.zero_since = now - hold
                        self.stop_signal_used += 1
                return _b0(inp, now)
            self.fb.build = build0
        self.restart_after_stop, self.deferred_starts = bool(restart_after_stop), 0
        self.map_profile, self._rot_session, self._last_start_t = bool(cfg.get('map_profile')), None, None
        _ko.PUBLIC_SPLIT = bool(cfg.get('voice', {}).get('ko_split'))  # 12/18 주변 안내 끊어 말하기(로봇이 빼기)
        self.inp.motor_fallback = bool(cfg.get('drive', {}).get('motor_actual_fallback'))  # 12/21 ④
        # 12/22 모터 고장·이상 동작(motor_watch): 사실에 motor_fault_info(고장 종류·쪽)·motor_issue(두 바퀴·한쪽 안 돎, 명령 없이 돎)
        self.mw, self._mw_said, self._mllm, self.motor_llm_log = MW.MotorWatch(cfg), set(), None, []
        self._fhist = collections.deque()  # LLM 2단계 앞뒤 기록(최근 30초 사실)
        _bm = self.fb.build

        def build_m(inp, now):
            f = _bm(inp, now)
            f['motor_fault_info'] = MW.fault_info(inp.get('motor', now))
            f['motor_issue'] = self.mw.update(f, inp.val.get('motor'), inp.at.get('motor'), now)
            self._fhist.append((now, f))
            while self._fhist and now - self._fhist[0][0] > 30:
                self._fhist.popleft()
            return f
        self.fb.build = build_m
        # 12/24 경고·오류 목록(warn_list.file): 진단·카메라 끊김 → 표 항목, 켜짐·풀림·10분마다 관제 알림, 오류는 주변 문장 한 번(우선 2)
        wl = cfg.get('warn_list') or {}
        self.wl = WL.WarnList.load(WL.find_file(wl['file']), wl.get('error_on_s', 1.0)) if wl.get('file') else None
        self._won, self._wnote, self._werr, self.warn_log = {}, None, [], []
        self.warn_remind_s, self.warn_hold_s = float(wl.get('remind_s', 600)), float(wl.get('notice_hold_s', 5.0))
        global WARN_RE
        if self.wl is not None:
            self.fb.warn_map = self.wl.map
            WARN_RE = re.compile('|'.join(re.escape(r['llm']).replace(re.escape('{device}'), r'\S+') for r in self.wl.rows))
            _bw = self.fb.build

            def build_w(inp, now):
                f = _bw(inp, now)
                self._warn_update(f, now)
                return f
            self.fb.build = build_w
        else:
            WARN_RE = None
        self._diag, self.diag_keep_s = {}, float((cfg.get('anomaly') or {}).get('diag_keep_s', 3.0))  # 12/24 진단 이름별로 합치기(feed)
        # 12/28 ③ 관제 원인 붙잡기(status.cause_hold_s·move_hold_s, 0이면 끔): 같은 정지 안에서 원인(정지 이유·앞뒤·물체 이름)이 바뀌면
        # 새 원인이 cause_hold_s 넘게 이어질 때만 바꿈, 정지 중 짧게 움직임으로 보인 것(move_hold_s 안)은 정지로 둠. 관제에만(주변·정지 판단은 그대로)
        sc = cfg.get('status') or {}
        self.cause_hold_s, self.move_hold_s, self._ctl = float(sc.get('cause_hold_s', 0) or 0), float(sc.get('move_hold_s', 0) or 0), None
        # 12/28 ⑤(사용자 "ㅇㅇ 고치고 후진 방향도 수정해봐"): 장애물 정지 안내(주변 처음·반복, 관제 정지 원인)는 최근 voice.need_cmd_s 안에
        # 주행 명령(조작 키 idle 아님·출발 사건·ACS 수락·경로 진행·바퀴 실제 움직임)이 있었을 때만. 0이면 끔. 비상정지·모터·장치 오류는 그대로
        self.need_cmd_s, self._cmd_t = float(self.vcfg.get('need_cmd_s', 0) or 0), -1e9
        if self.cause_hold_s > 0 or self.move_hold_s > 0 or self.need_cmd_s > 0:
            _bc = self.fb.build

            def build_c(inp, now):
                f = _bc(inp, now)
                self._ctl_hold(f, now)
                return f
            self.fb.build = build_c
        # 12/30 경로 안전 제동 정지(사용자 "ㅇㅇ 고치고 녹화로 확인해봐"): 15:47 테스트 15:53:10.8 사람 0.35m 앞 제동 뒤 0.17초 만에
        # REPLANNING(재계획 대기)·PLANNING이 번갈아 10초 서 있었는데 장애물 정지 안내가 없던 것. 제동으로 선 뒤 주행 단계가 정지·재계획·경로 계산인
        # 동안은 같은 정지(_pb)로 보고, 1초 조건은 바퀴가 실제로 멈춰 있는 시간(fb.zero_since)으로 셈
        self._pb, self._ps_prev, self._ps_on_t = False, False, -1e9
        self.pb_still_s = float(self.vcfg.get('path_brake_still_s', 1.0))
        # voice.path_stop_as_front: 주행 프로그램 경로 정지 신호 /frontier/path_stop_active도 앞 정지(/frontier/front_stop_active)처럼
        # 장애물 정지 근거로. 주행 중(route_status busy)이고 이번 주행 시작 뒤 참이 된 때만(임무 취소·끝난 뒤 참으로 남은 것은 안 씀)
        self.path_stop_as_front = bool(self.vcfg.get('path_stop_as_front'))
        _bp = self.fb.build

        def build_p(inp, now):
            f = _bp(inp, now)
            self._pb_update(f)
            return f
        self.fb.build = build_p
        self._hold, self._hold_n = None, 0  # 12/22 장애물 정지 안내 붙잡기(_hold_tick): 이번 정지에 처음 말한 문장·원인
        self.voice_cancels = []  # 12/22 움직이면 말하던 장애물 정지 문장 끊기 요청(노드가 /amr/voice/cancel로 냄 → TTS가 끊음)
        self._tts = {'seen': False, 'on': False, 'on_t': -1e9, 'off_t': -1e9}  # 12/22 TTS 말하는 중(/amr/voice/speaking, 노드가 넣음)
        self._attempt_t = None  # 12/18 ②: 마지막 새 시도(조작 키를 새로 누름, ACS 출발 수락) 시각
        if self.map_profile:
            self.inp.kind_over = dict(MAP_KIND)
        self.voice_first, self.done_voices = bool(voice_first) and model is not None and not (sync_llm or model is None), []
        self.people_debounce, self.min_interval_s = people_debounce, float(min_interval_s or 0)
        self.ai_rosout_separate, self.ai_errors, self.ai_errors_n = ai_rosout_separate, [], 0
        self._pp = {'shown': None, 'cand': None, 'cand_t': 0.0, 'init': False}
        self._last_req, self.gated_n = (-1e9, None), 0
        self.prebuilt, self.prebuilt_log, self.prebuilt_used = {}, [], 0
        self.voice_prebuilt = bool(voice_prebuilt) and model is not None
        if people_debounce:
            _build = self.fb.build

            def build(inp, now):
                f = _build(inp, now)
                f['people_raw'] = f['people']
                f['people'] = self._debounce_people(f['people'], now)
                return f
            self.fb.build = build
        from . import writer23  # 순환 import 피하려고 여기서
        self.prompt_version, self.ago_check = prompt_version, ago_check
        self.pub_cache = writer23.PublicCache(public_reuse)
        self._make_writer = lambda: writer23.make_writer(model, prompt_version, ago_check, self.pub_cache)
        self.writer = self._make_writer()
        set_summary(prompt_version, summary_no_battery_example)
        self.sync_llm = sync_llm or model is None
        self.worker = None if self.sync_llm else LLMWorker(model, log)
        self.lock = threading.Lock()
        self.done_summaries = []
        self.log = log
        if voice_prebuilt and self.writer is not None and hasattr(self.writer, 'calls'):
            self._build_prebuilt(voice_seeds or SEEDS)

    # ---- 1: 사람 디바운스·최소 간격 ----
    def _debounce_people(self, raw, now):
        st = self._pp
        if not st['init']:
            st.update(shown=raw, init=True)
            return raw
        shown = st['shown']

        def cnt(p):
            return -1 if p is None else p['count']
        if cnt(raw) != cnt(shown):  # 후보는 사람 수로 기억(사람 없음 None은 -1)
            if st['cand'] == cnt(raw):
                if now - st['cand_t'] >= PEOPLE_DEBOUNCE_S:
                    st.update(shown=raw, cand=None)
            else:
                st.update(cand=cnt(raw), cand_t=now)
            return st['shown']
        st['cand'] = None
        if raw and shown and raw.get('nearest_m') is not None and shown.get('nearest_m') is not None:
            if (raw['nearest_m'] < PEOPLE_NEAR_M) != (shown['nearest_m'] < PEOPLE_NEAR_M):
                st['shown'] = raw
        elif raw != shown:
            st['shown'] = raw
        return st['shown']

    def _major(self, key):
        last = self._last_req[1]
        return last is None or any(key[i] != last[i] for i in MAJOR_IDX)

    def _gate(self, now, key):
        """관제만 바뀌었을 때 최소 간격 안이면 False(want_llm은 그대로 두어 간격이 지나면 보냄). 주변 안내 기다림이 있으면 늘 보냄."""
        if any(q['wait_llm'] and not q.get('asked') for q in self.queue):
            return True
        if self.map_profile and self.f is not None and (self.f.get('fault') or self.f.get('drive_aborted')):
            return False  # 12/21: 고장 정지·주행 실패 관제는 확정 문장(LLM으로 바꿔 쓰지 않음)
        if self.f is not None and (self.f.get('motor_fault_info') or self.f.get('motor_issue')):
            return False  # 12/22: 모터 고장·이상은 확정 문장, LLM은 _motor_llm으로 따로(사실 지킴 검사)
        if self.min_interval_s > 0 and not self._major(key) and now - self._last_req[0] < self.min_interval_s:
            if not getattr(self, '_gated_once', False):
                self.gated_n += 1  # 막힌 요청 수(같은 기다림을 한 번만 셈)
                self._gated_once = True
            return False
        self._gated_once = False
        return True

    # ---- 2: AI 노드 rosout ----
    def feed(self, topic, msg, now):
        if topic == '/diagnostics' and isinstance(msg, list) and self.diag_keep_s > 0:
            # 12/24: 장치마다 따로 오는 /diagnostics(앞 라이다·뒤 라이다·젯슨이 각자 낸 배열)를 이름별로 합침. 마지막 메시지만 보면
            # 다른 장치 메시지가 오는 순간 그 장치 경고가 사라져 1초마다 켜졌다 꺼짐(12/22 IPC 깜빡임의 유력한 원인, 녹화에서 앞·뒤가 따로 옴)
            for d in msg:
                self._diag[d.get('name')] = (d, now)
            self._diag = {k: v for k, v in self._diag.items() if now - v[1] <= self.diag_keep_s}
            msg = [v[0] for v in self._diag.values()]
        if self.ai_rosout_separate and topic == '/rosout' and isinstance(msg, dict) and str(msg.get('name', '')).startswith(AI_NODES):
            self.ai_errors.append((now, msg.get('name'), str(msg.get('msg', ''))[:120]))
            self.ai_errors_n += 1
            self.ai_errors = [e for e in self.ai_errors if now - e[0] <= 60]
            return
        return super().feed(topic, msg, now)

    def ai_state(self, now):
        """AI 처리 지연 상태(최근 30초 AI 노드 ERROR 수·마지막 것). 로봇 사건과 따로 낸다."""
        rec = [e for e in self.ai_errors if now - e[0] <= 30]
        return {'errors_30s': len(rec), 'last': f'{rec[-1][1]}: {rec[-1][2]}' if rec else None,
                'state': 'AI processing delay' if rec else 'ok'}

    # ---- 3: 주변 안내 미리 만들기 ----
    @staticmethod
    def voice_key(kind, f):
        if kind == 'lift':
            return f"lift:{f.get('lift')}"
        if kind == 'obstacle_stop':
            ob = f.get('obstacle') or {}
            return f"obstacle_stop:{ob.get('dir') or 'front'}:{ob.get('what') or 'obstacle'}"
        return kind

    def _build_prebuilt(self, path):
        import json
        try:
            seeds = json.load(open(path, encoding='utf-8'))
        except (OSError, ValueError) as e:
            self.log(f'주변 안내 씨앗 못 읽음({path}): {e!r}')
            return
        for sd in seeds:
            try:
                call = [c for c in self.writer.calls(sd['facts'], sd['purpose']) if c[0] == 'public'][0]
                raw, _ = self.model.chat(call[1], call[2], call[4], shots=call[3])
                pc = self.writer.parse({'public': raw, 'control': 'x'})
                txt = pc[0].strip() if pc else ''
                ok = bool(txt) and not any(ch.isdigit() for ch in txt) and txt.count('.') <= 1
            except Exception as e:
                txt, ok = repr(e), False
            self.prebuilt_log.append({'key': sd['key'], 'text': txt, 'ok': ok})
            if ok:
                self.prebuilt[sd['key']] = txt
        self.log(f"주변 안내 미리 만들기: {len(self.prebuilt)}/{len(seeds)}개 " + '; '.join(f'{k}={v}' for k, v in self.prebuilt.items()))

    def _request(self, kind, f, now):
        if kind == 'obstacle_stop':
            f = self._voice_f(f)  # 12/30 경로 제동 정지에 물체 이름이 없으면 앞쪽 AI 감지로(틀 문장·LLM 사실 둘 다)
        if kind == 'rotate':  # 12/18 E: 회전이 출발과 겹치면 회전 안내가 출발 안내를 대신함(회전이 끝난 뒤 늦게 말하지 않게)
            for q in [q for q in self.queue if q['kind'] == 'start']:
                self.queue.remove(q)
                self.dropped.append({'t': round(now, 2), 'kind': 'start', 'why': 'replaced_by:rotate'})
            if self.speaking and self.speaking['kind'] == 'start' and now < self.speaking_until:
                self.speaking['cut_at'], self.speaking_until = round(now, 2), now
        n0 = len(self.queue)
        defer = ('start',) + (MOVE_VOICES if self.cfg.get('voice', {}).get('speak_only_if_moving') else ())
        if self.restart_after_stop and kind in defer and any(q['prio'] < engine4.PRIO[kind] for q in self.queue):
            # 12/08 ③: 정지 안내가 기다리는 중이면 버리지 않고 그 뒤에 세움. 12/18 1): C 규칙이 켜져 있으면 회전·후진 안내도
            # (말할 차례에 아직 그 움직임이면 냄 — 14:08:12 회전 안내가 앞 정지 안내에 밀려 버려지던 것)
            self._defer_start(f, now, kind)
        else:
            super()._request(kind, f, now)
        if not (self.voice_prebuilt or self.voice_first) or kind not in engine4.LLM_VOICE or len(self.queue) <= n0:
            return
        q = self.queue[-1]
        if q['kind'] != kind or q['t'] != now or not q['wait_llm']:
            return
        if self.voice_first:
            return self._voice_job(q, f, now)
        txt = self.prebuilt.get(self.voice_key(kind, f))
        if not txt:
            q['prebuilt_key'] = self.voice_key(kind, f)  # 없는 조합: LLM 답이 오면 저장(_finish)
            return
        facts = engine8.render8(f, kind, None, self.fb.events)
        ok, _ = C23.check_public(txt, f, facts, kind)
        if ok:
            q.update(text=txt, mode='llm', wait_llm=False, prebuilt=True)
            self.prebuilt_used += 1

    def _defer_start(self, f, now, kind='start'):
        """③ restart_after_stop: 더 급한 안내(정지 등) 뒤에 출발(12/18: 회전·후진도) 안내를 세운다. 말할 차례에 아직 그 움직임일 때만 낸다(_valid)."""
        llm = self.writer is not None and kind in engine4.LLM_VOICE
        self.last_kind_t[kind] = now
        self.queue.append({'prio': engine4.PRIO[kind], 'kind': kind, 't': now, 'clock': f['clock'], 'wait_llm': llm,
                           'text': None if llm else T.public(kind, f, 'en'), 'text_tmpl': T.public(kind, f, 'en'),
                           'text_ko_tmpl': T.public(kind, f, 'ko'), 'mode': 'template', 'after_stop': True})
        self.deferred_starts += 1

    def _valid(self, q, f):
        vc = self.cfg.get('voice', {})
        if q['kind'] == 'cancel':
            return f['drive'] in ('canceled', 'idle', 'stopped')
        if q['kind'] in ('fault_stop', 'motor_abnormal', 'device_error'):
            return True
        if q['kind'] == 'obstacle_stop' and self.map_profile and f['reason'] in ('path_brake', None) \
                and f['drive'] in ('stopped', 'replanning', 'planning'):
            return True  # 12/21 ⑩ 경로 안전 제동 뒤 재계획 중(근접 보호 침범)
        if vc.get('speak_only_if_moving') and q['kind'] in MOVE_VOICES:  # 12/18 C: 바로 멈췄거나 키를 뗐으면 버림(지연 없음)
            dc = f.get('drive_cmd')
            ok = f['drive'] in ('moving', 'rotating', 'recovering') and (dc is None or dc != 'idle')
            if q['kind'] == 'rotate':  # 회전 안내는 회전이 아직 이어질 때만
                ok = ok and (bool(f.get('rot_guard')) or f['drive'] == 'rotating' or _pivot(dc))
            if ok and vc.get('skip_if_stop_signal') and f.get('stop_cause') and f.get('sig_dir') == VOICE_DIR[q['kind']]:
                ok = False  # 12/18 3): 그 방향 정지 신호가 이미 켜짐(곧 장애물 정지 안내가 나감)
            return ok
        if q.get('after_stop'):
            return f['drive'] in ('moving', 'rotating')
        if q['kind'] == 'rotate':
            return bool(f.get('rot_guard')) or f['drive'] == 'rotating' or (_pivot(f.get('drive_cmd')) and f['drive'] == 'moving')
        if q['kind'] == 'backup' and not f['recovery'] and vc.get('reverse_backup'):
            return _reverse(f.get('drive_cmd')) or f['drive'] in ('moving', 'rotating')  # 12/16 조작 후진
        return super()._valid(q, f)

    def _triggers(self, f, p, now):
        """12/16 voice.reverse_backup: 조작 명령이 후진이면 출발 안내를 후진 안내로(주행 중 후진으로 바뀌어도 후진 안내)."""
        out = super()._triggers(f, p, now)
        if p is not None and p.get('drive_cmd') in (None, 'idle') and f.get('drive_cmd') not in (None, 'idle'):
            self._attempt_t = now  # 12/18 ②: 조작 키를 새로 누름
        if any(e['kind'] == 'acs_ok' and e['t'] == now and e['detail'].startswith('drive start') for e in f['events']):
            self._attempt_t = now  # ACS 출발 수락도 새 시도
        if any(e['kind'] == 'start' and e['t'] == now for e in f['events']):
            self._last_start_t = now
        rot = lambda x: bool(x.get('rot_guard')) or (self.map_profile and x['drive'] == 'rotating')  # noqa: E731  12/21 ⑨ 주행 단계 ROTATING도
        mi = f.get('motor_issue')
        if p is not None and mi and mi['announce'] and mi['id'] not in self._mw_said:
            self._mw_said.add(mi['id'])
            out.append('motor_abnormal')  # 12/22 이상 동작 잡힌 순간 한 번(우선 1, 같은 종류는 reannounce_s 안에 다시 안 함)
        cause = lambda x: (x.get('fault') or {}).get('cause')  # noqa: E731
        if self.map_profile and p is not None and cause(f) and not cause(p):
            # 12/21 주행 중 고장 정지 한 번(우선 1). 12/23: 원인이 정해진 순간(고장 0.5초 뒤)에 원인 문장으로 — 임시 문장은 주변에 내지 않음
            out.append('fault_stop')
        if self.map_profile and p is not None and f['drive'] == 'canceled' and p['drive'] != 'canceled':
            out.append('cancel')  # 12/21 ⑧ 취소로 멈춤(CANCELING·CANCELED에서 한 번)
        if self._werr:  # 12/24 경고·오류 목록의 오류가 켜짐 → 주변 문장 한 번(우선 2, 같은 순간 출발 안내는 그 뒤에 세움)
            out.insert(0, 'device_error')
            self._werr = []
        out = [k for k in out if k != 'obstacle_stop']  # 12/22 장애물 정지 안내는 붙잡기 규칙으로만(종류 바뀜·30초 다시 안내 없앰)
        if p is not None and self._hold_tick(f, now):
            out.append('obstacle_stop')
        if self.map_profile and p is not None and rot(f) and not rot(p):
            # 12/18 E: 자율주행 제자리 회전 안내는 한 번 주행에 첫 회전 때만(ACS 출발 세션 → 최종 목적지 → 마지막 출발 시각)
            sess = f.get('acs_session') or (('map', f.get('map_session')) if f.get('map_session') is not None else None)                 or ((f['route'] or {}).get('sig')) or ('start', self._last_start_t)  # 12/21: map_은 route_status 주행(busy) 단위
            if sess != self._rot_session:
                self._rot_session = sess
                out.append('rotate')
        vc = self.cfg.get('voice', {})
        if p is not None and vc.get('start_after_turn') and f.get('move_dir') == 'forward' and p.get('move_dir') in ('pivot', 'reverse')                 and f['drive'] in ('moving', 'rotating') and not {'start', 'backup', 'rotate'} & set(out):
            out.append('start')  # 12/18 2): 회전·후진 뒤 멈춘 틈이 짧아도(바퀴 0 1초 전) 새로 앞으로 가면 출발 안내
        if p is not None and vc.get('pivot_rotate') and _pivot(f.get('drive_cmd')) and 'rotate' not in out:
            # 12/18 B: 조그 제자리 회전 키 → 출발 대신 회전 안내(주행 중 회전 키로 바뀌어도)
            if 'start' in out:
                out[out.index('start')] = 'rotate'
            elif not _pivot(p.get('drive_cmd')) and f['drive'] in ('moving', 'rotating'):
                out.append('rotate')
        elif _pivot(f.get('drive_cmd')) and 'rotate' in out and 'start' in out:
            out.remove('start')
        if p is None or not self.cfg.get('voice', {}).get('reverse_backup') or not _reverse(f.get('drive_cmd')) or 'backup' in out:
            return out
        if 'start' in out:
            out[out.index('start')] = 'backup'
        elif not _reverse(p.get('drive_cmd')) and f['drive'] in ('moving', 'rotating'):
            out.append('backup')
        return out

    def _speak(self, now, f):
        """12/22: 장애물 정지 안내는 붙잡은 글을 정지가 풀릴 때까지 계속 반복(_hold_tick·_repeat_ready). 첫 문장은 같은 문장 간격 검사 없이 냄.
        (12/18 ② voice.retry_repeat_s·12/21 ⑪ voice.obstacle_repeat_max는 이 반복이 대신해 쓰지 않음)"""
        n0 = len(self.voice_log)
        if self.map_profile and self.queue and self.queue[0]['kind'] == 'start' and not self.queue[0]['wait_llm']                 and f.get('map_session') is not None and self.last_text_t.get(self.queue[0]['text'], -1e9) < f['map_session']:
            self.last_text_t[self.queue[0]['text']] = -1e9  # 12/21: 새 주행의 출발 안내는 앞 주행 출발 10초 안이어도 냄(취소 뒤 바로 다시 출발)
        if self._hold and self.queue and self.queue[0]['kind'] == 'obstacle_stop' and not self.queue[0]['wait_llm']:
            self.last_text_t[self.queue[0]['text']] = -1e9  # 12/22 이번 정지(또는 원인 교체)의 첫 문장은 같은 문장 간격 검사 없이
        out = super()._speak(now, f)
        h = self._hold
        if h and len(self.voice_log) > n0 and self.voice_log[-1]['kind'] == 'obstacle_stop':
            v = self.voice_log[-1]  # 붙잡음: 이 글을 정지가 풀릴 때까지 그대로 반복
            v['hold'] = h['id']
            h.update(idx=len(self.voice_log) - 1, last_t=now, n=1)
            if h.get('renew') is not None:
                h['cause'], h['renew'], h['gone_t'] = h['renew'], None, None
        elif h and h['idx'] is not None and not self.queue and h.get('renew') is None and self._ob_now(f) and self._repeat_ready(now):
            src = self.voice_log[h['idx']]
            rec = dict(src, t=round(now, 2), clock=f['clock'], wait_s=0.0, repeat=h['n'], repeat_of=h['idx'])
            if h.get('cut'):
                rec['after_cut'], h['cut'] = True, False  # 잠깐 움직여 끊긴 뒤 다시 섬 → 같은 글을 처음부터 다시
            rec.pop('cut_at', None)
            self.voice_log.append(rec)  # LLM·번역·새 소리 없이 같은 글(노드는 repeat_of의 한국어를 그대로 씀)
            self.speaking, self.speaking_until = rec, now + len(rec['text']) * self.vcfg['speech_char_s']
            self.last_text_t[rec['text']] = now
            h['last_t'], h['n'] = now, h['n'] + 1
        return out

    # ---- 12/22 장애물 정지 안내 붙잡기(사용자: 원인이 사라질 때까지 같은 문장 계속 반복) ----
    HOLD_DRIVES = ('stopped', 'replanning', 'planning', 'failed', 'unknown')  # 이 상태 밖으로 나가면 정지가 풀린 것

    PB_DRIVES = ('stopped', 'replanning', 'planning')  # 경로 제동·앞 정지 뒤 같은 정지로 보는 주행 단계

    def _ob_now(self, f):
        """장애물 이유로 서 있음: 엔진 정지 이유(앞·뒤 장애물·안전 정지) 또는 map_ 경로 안전 제동·근접 보호 침범.
        12/30: 경로 안전 제동으로 선 뒤 주행 단계가 정지·재계획·경로 계산이면 바퀴가 실제로 voice.path_brake_still_s(1초) 넘게 멈춰 있을 때,
        앞 정지(/frontier/front_stop_active)나 voice.path_stop_as_front일 때 경로 정지 신호(/frontier/path_stop_active)가 참이면 바로.
        12/28 ⑤: 최근 주행 명령이 없으면(세워 둔 로봇 옆 물건) 아님."""
        if not self._cmd_ok(f['t']):
            return False
        if f['drive'] == 'stopped' and f['reason'] in engine4.OB_REASONS:
            return True
        if not self.map_profile or f['drive'] not in self.PB_DRIVES:
            return False
        if f.get('front_stop'):
            return True
        if self._loc_recovering(f):
            return False  # 위치 복구 중 경로 정지(14:44 테스트 14:46:42 '국소 위치추정 3회 연속 실패')는 장애물 정지 아님
        return self._path_stop_on(f) or (self._pb and self._still_s(f) >= self.pb_still_s)

    def _loc_recovering(self, f):
        """route_status localization_recovering(위치 추정 복구 중) — 이때 켜진 경로 정지 신호는 장애물이 아니라 위치 문제."""
        rs = self.inp.get('route_status', f['t'])
        return isinstance(rs, dict) and bool(rs.get('localization_recovering'))

    def _path_stop_fresh(self, f):
        """경로 정지 신호가 참이고 이번 주행(route_status busy) 시작 뒤 참이 됨. route_status를 못 받으면 주행 구분 없이 참."""
        if not self.inp.get('path_stop', f['t']):
            return False
        if self.fb.map_busy is None:
            return True
        return self.fb.map_busy is True and self._ps_on_t >= self.fb.session_t

    def _path_stop_on(self, f):
        return self.path_stop_as_front and self._path_stop_fresh(f)

    def _pb_update(self, f):
        """경로 안전 제동 정지(_pb): 제동으로 섬(route_status '안전 제동' 또는 이번 주행에 켜진 경로 정지 신호)에 켜고,
        주행 단계가 정지·재계획·경로 계산 밖으로 나가거나 급한 정지 이유(비상정지·모터 고장·위치 잃음·고장)로 바뀌면 끔."""
        if not self.map_profile:
            return
        ps = bool(self.inp.get('path_stop', f['t']))
        if ps and not self._ps_prev:
            self._ps_on_t = f['t']  # 경로 정지 신호가 참이 된 시각(같은 값이 다시 와도 그대로)
        self._ps_prev = ps
        d = f['drive']
        if d not in self.PB_DRIVES or (d == 'stopped' and f['reason'] in self.URGENT_REASONS):
            self._pb = False
        elif d == 'stopped' and f['reason'] == 'path_brake' and not self._loc_recovering(f) \
                and ('안전 제동' in str(f.get('route_message') or '') or self._path_stop_fresh(f)):
            self._pb = True

    def _still_s(self, f):
        """바퀴가 실제로 멈춰 있는 시간(엔진 fb.zero_since: 바퀴 rpm이 drive.rpm_moving 아래로 내려간 시각). 바퀴 값이 없으면 엔진 정지 시간."""
        now = f['t']
        if self.inp.get('encoder', now) is None:
            return f['stopped_s'] or 0
        zs = self.fb.zero_since
        return 0.0 if zs is None else now - zs

    def _voice_f(self, f):
        """12/30: 경로 제동·앞 정지·경로 정지 신호로 선 정지에 물체 이름이 없으면(AMR-02 자율주행은 라이다 거리 토픽이 없어 엔진 물체가 비어 있음)
        앞쪽 AI 감지(voice.obstacle_cause_range_m 안, 사람 > 등록 물체 > 이름 있는 물체, 가까운 것)로 원인 이름을 채운 사실(주변 안내만, 관제는 그대로)."""
        ob = f.get('obstacle')
        if not self.map_profile or (ob and (ob.get('what') or ob.get('dir') == 'rear')) or f['drive'] not in self.PB_DRIVES:
            return f
        if not (self._pb or f.get('front_stop') or (self._path_stop_on(f) and not self._loc_recovering(f))) \
                or (not ob and self.fb.move_dir == 'reverse'):
            return f
        dets = self.inp.get('detections', f['t'])
        if not dets:
            return f
        import facts6 as F6
        rng, lat = float(self.vcfg.get('obstacle_cause_range_m', 2.0)), self.cfg['obstacle']['ai_lateral_m']
        front = [d for d in dets if d.get('dist_m') is not None and d['dist_m'] <= rng and abs(d.get('x_m') or 0) <= lat]
        for test, src in ((lambda d: d['cls'] == 'person', 'YOLO'), (lambda d: d['cls'] == 'registered', 'registered object'),
                          (lambda d: d['cls'] in F6.NAMES, 'YOLO')):
            m = [d for d in front if test(d)]
            if m:
                d = min(m, key=lambda d: d['dist_m'])
                base = ob or {'dir': 'front', 'dist_m': round(d['dist_m'], 1), 'src': 'ai', 'signal': 'path stop'}
                nm = d.get('name') or d['cls']
                return dict(f, obstacle=dict(base, what=F6.NAMES.get(nm, nm), what_src=src,
                                             what_id=d.get('id')))
        return f

    def _cause_of(self, f):
        ob = self._voice_f(f).get('obstacle') or {}
        return {'what': ob.get('what'), 'id': ob.get('what_id'), 'dir': ob.get('dir')}

    def _cause_present(self, c, now):
        """처음 원인이 아직 앞쪽 감지 목록에 있는지. 추적 번호가 있으면 번호로, 없으면 같은 이름으로. 감지 결과가 없으면 있다고 봄."""
        dets = self.inp.get('detections', now)
        if dets is None:
            return True
        import facts6 as F6
        rng = float(self.vcfg.get('obstacle_cause_range_m', 2.0))
        front = [d for d in dets if d.get('dist_m') is not None and d['dist_m'] <= rng and abs(d.get('x_m') or 0) <= self.cfg['obstacle']['ai_lateral_m']]
        if c['id']:
            return any(d.get('id') == c['id'] for d in front)
        return any(F6.NAMES.get(d['name'] or d['cls'], d['name'] or d['cls']) == c['what'] for d in front)

    def _hold_tick(self, f, now):
        """True면 장애물 정지 안내를 새로 만든다(이번 정지 첫 문장, 또는 처음 원인이 사라져 새 원인 문장).
        - 정지가 풀리면(바퀴가 실제로 voice.obstacle_release_s 넘게 돎, 또는 대기 등이 그만큼) 붙잡은 문장을 지움. 정지 중 원인(what)이 바뀌어도 새 문장 없음.
        - 처음 원인이 이름 있는 물체면 앞쪽 감지 목록에서 voice.obstacle_cause_gone_s(기본 3초) 연속 없어지고 그래도 장애물로 서 있으면
          그때 원인으로 새 문장 한 번(같은 이름이면 추적 번호만 바꾸고 문장 유지). 이름 없는 장애물이면 구분할 수 없어 풀릴 때까지 유지."""
        h = self._hold
        moving = f['drive'] in ('moving', 'rotating', 'recovering')
        if h and moving and not h.get('cancel_sent'):
            self._cut_hold(h, f, now)  # 움직임을 본 순간 말하던(또는 TTS 줄에 있는) 장애물 정지 문장을 끊음
        if h and f['drive'] not in self.HOLD_DRIVES:
            # voice.obstacle_release_s(기본 1초): 바퀴가 실제로 도는 동안(바퀴 0 확인 1초는 빼고) 또는 대기·도착 등이 이 초 넘게 이어져야 풀림.
            # 그보다 짧게 움직였다 다시 서면 같은 정지(같은 글을 처음부터 다시 말하고 반복을 이어 감)
            active = not moving or self.fb.zero_since is None
            if active:
                h['out_t'] = now if h.get('out_t') is None else h['out_t']
                if now - h['out_t'] >= float(self.vcfg.get('obstacle_release_s', 1.0)):
                    self._hold = h = None
            else:
                h['out_t'] = None
        elif h:
            h['out_t'] = None
        if not self._ob_now(f):
            return False
        if h is not None:
            h['cancel_sent'] = False
        if h is None:
            self._hold_n += 1
            self._hold = {'id': self._hold_n, 'idx': None, 'cause': self._cause_of(f), 'gone_t': None, 'renew': None, 'n': 0, 'last_t': None}
            return True
        busy = any(q['kind'] == 'obstacle_stop' or q['prio'] < engine4.PRIO['obstacle_stop'] for q in self.queue)
        if h['idx'] is None or h['renew'] is not None:  # 첫 문장(또는 새 원인 문장)이 아직 안 나감(급한 안내에 밀림·버림) → 다시 요청
            return not busy and now >= self.speaking_until
        c = h['cause']
        new = self._cause_of(f)
        if new['dir'] and c['dir'] and new['dir'] != c['dir']:
            # 12/28 ④: 같은 정지 안에서 앞↔뒤가 바뀜(정지 신호가 켜진 채 반대쪽 키) → obstacle_cause_gone_s 넘게 이어지면 그쪽 문장으로
            if new['dir'] == _key_side(f):  # 12/28 ⑥: 누른 키 쪽으로 바뀜 → 바로(말하던 반대쪽 문장은 끊음)
                if self.speaking is not None and self.speaking.get('hold') == h['id']:
                    self._cut_hold(h, f, now)
                    h['cut'] = h['cancel_sent'] = False
                h['renew'], h['dir_t'] = new, None
                return not busy
            h['dir_t'] = now if h.get('dir_t') is None else h['dir_t']
            if now - h['dir_t'] >= float(self.vcfg.get('obstacle_cause_gone_s', 3.0)):
                h['renew'], h['dir_t'] = new, None
                return not busy
            return False
        h['dir_t'] = None
        if c['what'] is None:
            return False
        if self._cause_present(c, now):
            h['gone_t'] = None
            return False
        h['gone_t'] = now if h['gone_t'] is None else h['gone_t']
        if now - h['gone_t'] < float(self.vcfg.get('obstacle_cause_gone_s', 3.0)):
            return False
        new = self._cause_of(f)
        if new['what'] == c['what']:
            h['cause'], h['gone_t'] = new, None  # 같은 종류(추적 번호만 바뀜) → 문장 유지
            return False
        h['renew'] = new
        return not busy

    def _cut_hold(self, h, f, now):
        """12/22 움직이기 시작: 엔진의 말하는 중을 끝내고, 노드가 낼 끊기 요청을 남김(TTS는 이 시각 전에 받은 장애물 정지 문장만 끊음)."""
        h['cancel_sent'] = True
        sp = self.speaking
        talking = sp is not None and sp.get('hold') == h['id'] and (now < self.speaking_until or self._tts['on'])
        if talking:
            sp['cut_at'] = round(now, 2)
            if now < self.speaking_until:
                self.speaking_until = now
        h['cut'] = h.get('cut') or talking
        self.voice_cancels.append({'t': round(now, 2), 'clock': f['clock'], 'kinds': ['obstacle_stop'], 'hold': h['id'], 'talking': talking})

    def _repeat_ready(self, now):
        """말이 끝난 뒤 voice.obstacle_repeat_gap_s(기본 2초) 쉬었는지. TTS 말하는 중 신호가 있으면 그것으로, 없으면 글 길이 어림으로.
        잠깐 움직여 말하던 것이 끊겼으면 다시 섰을 때 바로(쉬지 않고) 처음부터."""
        h, t = self._hold, self._tts
        gap = float(self.vcfg.get('obstacle_repeat_gap_s', 2.0))
        if h.get('cut'):
            return not t['on'] and now >= self.speaking_until
        if t['seen']:
            if t['on']:
                return False
            if t['on_t'] >= h['last_t'] - 0.05:  # 지난 안내를 TTS가 말했고 끝남
                return now - t['off_t'] >= gap
            return now >= self.speaking_until + gap + 3.0  # TTS가 안 켜짐(버림 등): 어림 + 3초
        return now >= self.speaking_until + gap

    def tts_speaking(self, on, now):
        """노드: TTS 노드의 말하는 중(Bool) 받음."""
        t = self._tts
        t['seen'] = True
        if on and not t['on']:
            t['on_t'] = now
        if not on and t['on']:
            t['off_t'] = now
        t['on'] = bool(on)

    # ---- 12/28 ③ 관제 원인 붙잡기 ----
    URGENT_REASONS = ('estop', 'motor_fault', 'loc_lost', 'fault_rpm', 'fault_velocity', 'fault_exit', 'fault_pending')
    MOVING = ('moving', 'rotating', 'recovering')

    def _cmd_ok(self, now):
        return self.need_cmd_s <= 0 or now - self._cmd_t <= self.need_cmd_s

    def _cmd_seen(self, f, now):
        """12/28 ⑤ 주행 명령을 본 시각: 조작 키(idle 아님), 출발 사건·ACS 수락, 경로 진행 중, 바퀴 실제 움직임."""
        if (f.get('drive_cmd') not in (None, 'idle') or f['drive'] in self.MOVING or f.get('route')
                or any(e['t'] == now and e['kind'] in ('start', 'acs_ok') for e in f['events'])):
            self._cmd_t = now

    def _ctl_hold(self, f, now):
        self._cmd_seen(f, now)
        if f['drive'] == 'stopped' and f['reason'] in engine4.OB_REASONS + ('path_brake',) and not self._cmd_ok(now):
            self._ctl = None
            f['ctl'] = {'drive': 'idle', 'reason': None, 'obstacle': None, 'stopped_s': None}  # 명령 없이 서 있음 → 관제 "대기 중"
            return
        if self.cause_hold_s <= 0 and self.move_hold_s <= 0:
            return
        ob = f['obstacle'] or {}
        cause = (f['reason'], ob.get('dir'), ob.get('what'))
        S = self._ctl
        if f['drive'] == 'stopped':
            if S is None or f['reason'] in self.URGENT_REASONS:  # 처음 정지·급한 이유는 바로
                self._ctl = {'cause': cause, 'reason': f['reason'], 'obstacle': f['obstacle'], 'stop_t': now - (f['stopped_s'] or 0),
                             'cand': None, 'cand_t': None, 'mv_t': None}
                return
            S['mv_t'] = None
            if cause == S['cause']:
                S['obstacle'], S['cand'] = f['obstacle'], None  # 같은 원인: 거리만 새 값
            elif S['cand'] != cause:
                S['cand'], S['cand_t'] = cause, now
            key_flip = S['cand'] is not None and ob.get('dir') and ob.get('dir') != (S['obstacle'] or {}).get('dir') and ob.get('dir') == _key_side(f)
            if S['cand'] is not None and (key_flip or now - S['cand_t'] >= self.cause_hold_s):  # 12/28 ⑥ 누른 키 쪽으로 앞뒤가 바뀌면 바로
                S.update(cause=cause, reason=f['reason'], obstacle=f['obstacle'], cand=None)  # 새 원인이 이어짐 → 바꿈
            f['ctl'] = {'reason': S['reason'], 'obstacle': S['obstacle'], 'stopped_s': int(now - S['stop_t'])}
            return
        if S is None:
            return
        if f['drive'] in self.MOVING and self.move_hold_s > 0:
            S['mv_t'] = now if S['mv_t'] is None else S['mv_t']
            if now - S['mv_t'] < self.move_hold_s:  # 짧은 움직임 떨림: 관제는 아직 정지
                f['ctl'] = {'drive': 'stopped', 'reason': S['reason'], 'obstacle': S['obstacle'], 'stopped_s': int(now - S['stop_t'])}
                return
        self._ctl = None

    # ---- 12/24 경고·오류 목록 ----
    def _warn_update(self, f, now):
        """켜짐(새 항목)·풀림(없어진 항목)·다시 알림(warn_list.remind_s)을 찾아 관제 알림 문장을 세우고, 오류면 주변 문장 차례를 남김.
        진단 원문은 warn_log에만(기록 파일)."""
        cur = {a['id']: a for a in f['anomalies'] if a['kind'] == 'warn'}
        for a in cur.values():  # 알림을 내므로 LLM 입력에서 뺌, 같은 쪽 장애물로 서 있을 때만 넣음(_llm_view)
            a['llm_hide'] = not (a.get('side') and f['drive'] == 'stopped' and f['reason'] == 'obstacle_' + a['side'])
        notes = []
        for i, a in cur.items():
            st = self._won.get(i)
            if st is None:
                self._won[i] = {'a': a, 'last': now}
                notes.append(('on', a))
                if a['stage'] == 'error' and a['row'].get('public'):
                    self._werr.append(a)
                    self._won[i]['err'] = True
            else:
                st['a'] = a
                if now - st['last'] >= self.warn_remind_s:
                    st['last'] = now
                    notes.append(('remind', a))
        for i in [i for i in self._won if i not in cur]:
            notes.append(('off', self._won.pop(i)['a']))
        errs = [st['a'] for st in self._won.values() if st.get('err')]
        f['device_error'] = errs[-1] if errs else None
        if not notes:
            return
        for ev, a in notes:
            self.warn_log.append({'t': round(now, 2), 'clock': f['clock'], 'event': ev, 'id': a['id'], 'item': a['row']['item'],
                                  'stage': a['stage'], 'raw': a.get('raw')})
        part = lambda ev, a, lang: a['row']['control']['clear' if ev == 'off' else 'appear'][lang]  # noqa: E731
        st = self.status
        self._wnote = {'en': ' '.join(part(ev, a, 'en') for ev, a in notes), 'ko': ' '.join(part(ev, a, 'ko') for ev, a in notes),
                       'until': now + self.warn_hold_s, 'key': None, 'why': 'warn_' + '_'.join(sorted({ev for ev, _ in notes})),
                       'ids': [a['id'] for _, a in notes],
                       'prev': st if st is not None and st['mode'] == 'llm' else None}  # 항목은 상태 열쇠에 없어 알림 뒤 앞 LLM 문장으로 돌림

    def _show_note(self, now, key):
        n = self._wnote
        n['key'] = key
        self._set_status_raw(now, n['en'], 'template', key, why=n['why'])
        if self.status_log and self.status_log[-1]['text'] == n['en']:
            self.status_log[-1].update(tmpl_ko=n['ko'], ko_fixed=True, warn=n['ids'])

    def _set_status(self, now, text, mode, key, why=None, rec=None, snap=None):
        """12/24 경고·오류 알림 문장은 warn_list.notice_hold_s 동안 틀 문장으로 덮지 않음(상태가 바뀌거나 LLM 문장이 오면 바로 바뀜).
        알림이 LLM 문장을 잠깐 덮었으면 끝난 뒤 그 LLM 문장으로 돌림(상태가 같을 때, 항목은 상태 열쇠에 없음)."""
        n = self._wnote
        if n is not None:
            if n['key'] is None:
                return self._show_note(now, key)
            if mode in TEMPLATE_MODES and key == n['key'] and now < n['until']:
                return
            self._wnote = None
            p = n.get('prev')
            if p is not None and mode in TEMPLATE_MODES and key == n['key'] == p['key']:
                self._set_status_raw(now, p['text'], 'llm', key, why='after_notice', snap=p['snap'])
                self.status['ago_nums'] = p.get('ago_nums', [])
                return
        return self._set_status_raw(now, text, mode, key, why, rec, snap)

    def _set_status_raw(self, now, text, mode, key, why=None, rec=None, snap=None):
        """12/16 status.same_state_hold_s: 같은 상태에서 틀 문장 숫자만 바뀐 것(거리 흔들림·정지 초)은 간격 안이면 넘김."""
        hold = float(self.cfg.get('status', {}).get('same_state_hold_s', 0) or 0)
        st = self.status
        if hold > 0 and st is not None and st['key'] == key and mode in TEMPLATE_MODES and st['mode'] in TEMPLATE_MODES \
                and _NUM.sub('#', text) == _NUM.sub('#', st['text']) and now - st['t'] < hold:
            return
        return super()._set_status(now, text, mode, key, why, rec, snap)

    def _voice_job(self, q, f, now):
        """3 voice_first: 주변 호출만 우선 0으로 일꾼에 넣음(관제 요청에 묶지 않음). 답은 다음 tick에 검사해 반영."""
        q['asked'] = True
        w = self._make_writer()
        facts = engine8.render8(f, q['kind'], None, self.fb.events)
        fs = copy.deepcopy(f)
        rec = {'kind': 'voice', 'purpose': q['kind'], 't_start': round(now, 2), 'clock': f['clock'], 'facts': facts, 'pending': True}
        self.llm_log.append(rec)
        rec['idx'] = len(self.llm_log) - 1
        sub = time.monotonic()

        def run():
            t_run = time.monotonic()
            rec['wait_running_ms'] = round((t_run - sub) * 1e3)  # 이미 돌던 호출(관제·요약)이 끝나기를 기다린 시간
            try:
                _, sys_, user, shots, mt = [c for c in w.calls(facts, q['kind']) if c[0] == 'public'][0]
                key = (sys_, user, __import__('json').dumps(shots, ensure_ascii=False))
                raw = self.pub_cache.get(key)
                rec['reused'] = raw is not None
                if raw is None:
                    raw, _ = self.model.chat(sys_, user, mt, shots=shots)
                    self.pub_cache.put(key, raw)
                pc = w.parse({'public': raw, 'control': 'x'})
                txt = pc[0].strip() if pc else ''
                ok, why = C23.check_public(txt, fs, facts, q['kind']) if txt else (False, ['parse'])
                rec.update(raw=raw, public_llm=txt, check_public={'ok': ok, 'why': why})
            except Exception as e:
                txt, ok = '', False
                rec['error'] = repr(e)
                self.log(f'주변 LLM 실패, 틀 문장으로: {e!r}')
            rec['llm_ms'] = round((time.monotonic() - t_run) * 1e3)
            with self.lock:
                self.done_voices.append((q, rec, txt if ok else None))
        self.worker.submit(run, prio=0)

    def _apply_voices(self, now):
        with self.lock:
            done, self.done_voices = self.done_voices, []
        for q, rec, txt in done:
            rec['t_done'] = round(now, 2)
            rec.pop('pending', None)
            if not any(x is q for x in self.queue) or not q['wait_llm']:
                rec['used'] = 'late_or_dropped'  # 이미 틀 문장(시간 초과)으로 나갔거나 더 급한 안내에 밀림
                continue
            rec['used'] = 'yes'
            q.update(text=txt or q['text_tmpl'], mode='llm' if txt else 'template_fallback', wait_llm=False,
                     llm_idx=rec['idx'])

    def _finish(self, now, key):
        job = self.job
        q = next((q for q in self.queue if q['wait_llm'] and q['kind'] == job['purpose'] and q.get('asked')), None) if job else None
        super()._finish(now, key)
        # 3: 없는 조합이었으면 검사를 통과한 LLM 주변 답을 저장(다음부터 바로 씀). 숫자 든 문장은 저장 안 함.
        if q and q.get('prebuilt_key') and q.get('mode') == 'llm' and q.get('text') and not any(c.isdigit() for c in q['text']):
            self.prebuilt.setdefault(q['prebuilt_key'], q['text'])
            self.prebuilt_log.append({'key': q['prebuilt_key'], 'text': q['text'], 'ok': True, 'learned_t': round(now, 2)})

    # 실시간 상태·주변 안내 LLM
    def _start(self, now, f, key):
        if not self._gate(now, key):
            return
        self._last_req = (now, key)
        f = _ctl_view(f)  # 12/28 ③ 관제 LLM·검사는 관제 보기 사실로
        if self.sync_llm:
            return super()._start(now, f, key)
        wait = next((q for q in self.queue if q['wait_llm'] and not q.get('asked')), None)
        purpose = None
        if wait:
            purpose = wait['kind']
            wait['asked'] = True
        rec = {'kind': 'status', 'purpose': purpose, 'pending': True}
        rec['t_start'], rec['clock'] = round(now, 2), f['clock']
        self.llm_log.append(rec)
        job = {'done_at': math.inf, 'rec': rec, 'key': key, 'snap': f, 'idx': len(self.llm_log) - 1, 'purpose': purpose}
        self.job = job
        self.want_llm = False
        # 사실 글은 지금 만든다(v6과 같은 시각의 사건 목록). 일꾼은 그 사본으로 LLM만 돌린다.
        w = self._make_writer()
        w.all_events = copy.deepcopy(self.fb.events)
        fs = copy.deepcopy(f)

        def run():
            try:
                r = w.write(fs, purpose, None)
            except Exception as e:
                tp = T.public(purpose, fs, 'en') if purpose else None
                r = {'kind': 'status', 'purpose': purpose, 'raw': None, 'error': repr(e), 'llm_ms': None, 'parsed': False,
                     'public': tp, 'control': T.control(fs, 'en'), 'public_mode': 'template' if purpose else None,
                     'control_mode': 'template', 'public_llm': None, 'control_llm': None}
                self.log(f'LLM 실패, 틀 문장으로: {e!r}')
            with self.lock:
                rec.update(r)
                rec.pop('pending', None)
                job['done_at'] = -math.inf  # 다음 tick에 반영
        self.worker.submit(run)

    # 구간·주기 요약 LLM
    def _background(self, f, now):
        if self.sync_llm:
            return super()._background(f, now)
        new = [e for e in self.fb.events if e['t'] == now]
        kind = self.legs.update(f, new, now)
        if kind:
            lines = self.legs.facts(f, now, kind)
            rec = {'t': round(now, 2), 'clock': f['clock'], 'kind': kind, 'facts': lines,
                   'tmpl_en': self.legs.template(f, now, kind, 'en'), 'tmpl_ko': self.legs.template(f, now, kind, 'ko'),
                   'n_stops': len(self.legs.leg['stops'])}

            def run():
                try:
                    rec.update(SM.write(self.model, lines, kind, rec['n_stops']))
                    rec['mode'] = 'llm' if rec['check']['ok'] else 'template_fallback'
                except Exception as e:
                    rec.update(mode='template_fallback', error=repr(e))
                rec['out'] = rec['text'] if rec.get('mode') == 'llm' else rec['tmpl_en']
                with self.lock:
                    self.done_summaries.append(rec)
            self.worker.submit(run)
            self.legs.mark(now)
            if kind == 'leg_done':
                self.legs.end_leg(now)

    def tick(self, now):
        with self.lock:
            if self.done_summaries:
                self.summaries.extend(self.done_summaries)
                self.done_summaries = []
        if self.voice_first:
            self._apply_voices(now)
        out = super().tick(now)
        if self._wnote is not None and self._wnote['key'] is None:  # 상태가 그대로인 다시 알림 등(틀 문장 다시 쓰기가 없던 tick)
            self._show_note(now, engine4.state_key(self.f))
        self._cancel_stale_control()
        self._motor_llm(now)
        return out

    # ---- 12/22 모터 고장·이상: 관제 문장 2단계(0초 확정 문장 → 몇 초 뒤 LLM이 앞뒤 기록과 묶어 다시 씀, 사실 지킴 검사) ----
    def _motor_event(self, f):
        if f.get('motor_fault_info'):
            i = f['motor_fault_info']
            return ('fault', i['cls'], i['side'], i['code'], i['text']), {'type': 'fault', 'info': i}
        if f.get('motor_issue'):
            i = f['motor_issue']
            return ('issue', i['id']), {'type': 'issue', 'issue': i}
        return None, None

    def _motor_llm(self, now):
        f = self.f
        key, ev = self._motor_event(f) if f is not None else (None, None)
        st = self._mllm
        if key is None:
            self._mllm = None
            return
        if st is None or st['key'] != key:
            st = self._mllm = {'key': key, 't': now, 'asked': False, 'res': None, 'done': False, 'ok_text': None,
                               'ctx': MW.context(self._fhist, f, self.fb.events, now)}
        c = self.mw.c
        if st['ok_text'] and self.status is not None and self.status['text'] != st['ok_text'] and self.status['mode'] in TEMPLATE_MODES:
            self._set_motor_status(now, st['ok_text'], f, key)  # 상태 열쇠가 바뀌어 틀로 돌아가도 같은 모터 사건이면 다시
        if not c['llm_rewrite'] or self.model is None:
            return
        if not st['asked'] and now - st['t'] >= c['llm_delay_s']:
            st['asked'], st['ask_t'] = True, now
            fixed = T.control(f, 'en')
            facts = MW.llm_facts(f, ev, st['ctx'], c['llm_guess'])
            sys_, user = MW.llm_prompt(facts, fixed, c['llm_guess'])
            st.update(fixed=fixed, facts=facts, ev=ev)

            def run():
                t0 = time.perf_counter()
                try:
                    raw, _ = self.model.chat(sys_, user, 160)
                except Exception as e:  # 틀(확정) 문장 그대로
                    raw = None
                    st['err'] = repr(e)
                st['res'] = (raw, round((time.perf_counter() - t0) * 1e3))
            if self.sync_llm:
                run()
                st['ready_t'] = now + st['res'][1] / 1000.0  # 재생: 걸린 시간만큼 뒤에 반영
            else:
                self.worker.submit(run)
        if st['res'] is not None and not st['done'] and now >= st.get('ready_t', now):
            st['done'] = True
            raw, ms = st['res']
            text = MW.clean(raw)
            ok, why = MW.check_llm(text, st['ev'], st['facts'], c['llm_guess'])
            if now - st['t'] > c['llm_timeout_s']:
                ok, why = False, why + ['late']
            rec = {'kind': 'motor', 't_start': round(st['ask_t'], 2), 't_done': round(now, 2), 'clock': f['clock'], 'llm_ms': ms,
                   'facts': st['facts'], 'fixed': st['fixed'], 'raw': raw, 'control': text if ok else st['fixed'], 'ok': ok, 'why': why,
                   'since_event_s': round(now - st['t'], 2), 'guess': c['llm_guess']}
            self.motor_llm_log.append(rec)
            if ok:
                st['ok_text'] = text
                self._set_motor_status(now, text, f, key)

    def _set_motor_status(self, now, text, f, key):
        """모터 사건 LLM 관제 문장. motor_check.llm_ko_translate가 거짓(기본)이면 한국어는 번역하지 않고 확정 한국어 문장(tmpl_ko)을 냄
        (12/22 시험: ft3 번역이 모터 문장 17개 중 약 4개에서 뜻을 틀림, 반대 뜻 1)."""
        n = len(self.status_log)
        self._set_status(now, text, 'llm', engine4.state_key(f), why='motor_llm')
        self.status['motor_key'] = key
        if len(self.status_log) > n:
            self.status_log[-1]['ko_fixed'] = not self.mw.c['llm_ko_translate']

    def _fresh(self, st, f):
        if st.get('motor_key') is not None and self._mllm is not None and st['motor_key'] == self._mllm['key']:
            return True  # 모터 사건 LLM 문장(검사 통과, 그 사건 사실 글 기준) — 사건이 이어지는 동안 유지
        return super()._fresh(st, f)

    def _cancel_stale_control(self):
        """12/09(구조 변경 A, backend ros_action): 관제만 만드는 요청이 도는 중에 상태가 바뀌면 그 요청을 취소한다
        (답이 와도 어차피 버림: engine4._finish 'discarded_state_changed'). 주변 안내가 묶인 요청은 취소하지 않는다."""
        job, m = self.job, self.model
        if not job or job.get('purpose') or job.get('cancel_sent') or not hasattr(m, 'cancel_control') or self.f is None:
            return
        if job['key'] != engine4.state_key(self.f):
            job['cancel_sent'] = True
            n = m.cancel_control()
            job['rec']['cancel_sent'] = n
            self.canceled_control = getattr(self, 'canceled_control', 0) + n

    def close(self):
        if self.worker:
            self.worker.stop()


def wall_ms():
    return int(time.time() * 1000)
