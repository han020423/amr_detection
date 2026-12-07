"""v23 노드용 검사·요약(시험 bench22/bench23과 같은 검사를 한곳에). 노드 패키지(engine_v6/v23)로 그대로 복사해 쓴다.

검사
  check_public(text, f, facts, purpose)          = v15 검사(writer4.check + prompts15.extra15)        → bench의 check_public_ok
  check_control(text, f, facts, purpose, ago)    = v15 검사 + v19 보강(prompts20.extra19)           → bench의 okC
                                                   + ago=True면 "N s ago"를 정지 길이로 쓴 것(ago_dur) 탈락(12/07 노드 반영 때 더함, 시험 v23에는 없던 검사)
요약
  summary_write(llm, lines, kind, n_stops, no_battery_example)
    v21 SYS21(배터리 줄 없으면 배터리 말하지 않기) + 예시(EX_U·EX_A), no_battery_example=True면 배터리 줄 없는 예시 하나 더(v23 B′).
    돌려주는 모양은 summary4.write와 같음.
"""
import json
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v4'))
import prompts23 as P  # noqa: E402
import summary4 as SM  # noqa: E402
import writer4 as W  # noqa: E402

P15, P20 = P.P15, P.P20

# ---------- 관제·주변 검사 ----------
RS = re.compile(r'^Event (\d+) s ago: stopped: obstacle ahead.*cleared after (\d+) s', re.M)


def ago_dur(facts, text):
    """정지 시각(N s ago)을 정지 길이로 쓴 것: 'a N s stop' / 'stopping for N s' / 'stopped for N s' (N은 사건 시각, 길이와 다름). v23/ana23과 같음."""
    f = P15.facts15(facts)
    for ago, dur in RS.findall(f):
        if ago != dur and re.search(rf'\b(a {ago} s stop|stopping for {ago} s|stopped for {ago} s|{ago}-second stop|{ago} s pause)', text or ''):
            return 1
    return 0


def _check15(text, f, facts, who, purpose):
    r = W.check(text, f, facts, who, purpose, [])
    bad = P15.extra15(text, f)
    if bad:
        r = dict(r, ok=False, why=list(r['why']) + ['v15:' + b for b in bad])
    return r


def check_public(text, f, facts, purpose):
    r = _check15(text, f, facts, 'public', purpose)
    return r['ok'], list(r['why'])


def check_control(text, f, facts, purpose, ago=True, extra19=True):
    r = _check15(text, f, facts, 'control', purpose)
    why = list(r['why']) + (P20.extra19(text, facts) if extra19 else [])
    if ago and ago_dur(facts, text):
        why.append('v23:ago_as_duration')
    return not why, why


# ---------- 요약 ----------
SUM_RULES = ('5. If there is no Battery line, do not mention the battery at all.\n'
             '6. Output one JSON line only: {"summary": "..."}')
SYS21 = SM.SYS.replace('5. Output one JSON line only: {"summary": "..."}', SUM_RULES)
assert SYS21 != SM.SYS
SUM_EX2_U = ('[Facts]\nSummary type: leg completed (the robot has arrived)\nTime since this leg started: 3 min 10 s\nDistance driven in this leg: 90 m\n'
             'Stops in this leg: 0\nReplans in this leg: 1\nFaults now: none')
SUM_EX2_A = '{"summary": "The robot has driven 90 m in 3 min 10 s and has completed the leg with no stops and one replan."}'


def summary_shots(no_battery_example=True):
    return [(SM.EX_U, SM.EX_A)] + ([(SUM_EX2_U, SUM_EX2_A)] if no_battery_example else [])


def summary_write(llm, lines, kind, n_stops, no_battery_example=True, sys_prompt=SYS21):
    facts = '\n'.join(lines)
    t0 = time.perf_counter()
    raw, info = llm.chat(sys_prompt, '[Facts]\n' + facts, 120, shots=summary_shots(no_battery_example))
    ms = round((time.perf_counter() - t0) * 1e3)
    text = None
    try:
        s, e = raw.find('{'), raw.rfind('}')
        text = json.loads(raw[s:e + 1]).get('summary')
        text = text if isinstance(text, str) else None  # bench와 같게 앞뒤 공백을 그대로 둔다
    except (ValueError, AttributeError, TypeError):
        text = None
    ck = SM.check(text or '', facts, kind, n_stops) if text is not None else {'ok': False, 'why': ['parse'], 'bad_numbers': [], 'fragments': []}
    return {'raw': raw, 'text': text, 'ms': ms, 'check': ck, 'tokens_in': (info or {}).get('prompt'), 'tokens_out': (info or {}).get('gen')}
