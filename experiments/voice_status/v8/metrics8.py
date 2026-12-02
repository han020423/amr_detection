"""v8 문장 품질 2~5 세기(같은 기준으로 v4·v6·v8 결과를 센다).
    python metrics8.py <결과 이름>[:단계] ...     예) metrics8.py v4_q4b v8_q4b:A v6_final:C v8_q4b_c:C

LLM 어김 = LLM이 낸 문장(검사 전) 기준, 나간 문장 = 실제로 화면·스피커에 나간 LLM 문장 기준.
2 주변 숫자: 주변 안내에 숫자(아라비아 숫자)
3 경유지 뒤집힘: "X of N waypoints <left|remaining|to go>"인데 X ≠ 남은 수, "X of N waypoints <passed|completed|done|reached|cleared>"인데 X ≠ 지난 수
4 배터리 단계: 사실 글 배터리가 low/critical인데 관제 문장에 low/critical(또는 부족한 뜻) 단어가 없음
5 출발 대기 오표현: 요청을 받은 뒤 출발 전인데 "waiting for a (drive) request/command" 류
"""
import json
import os
import re
import statistics as st
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
WP = re.compile(r'\b(\d+|no|zero|all) (?:of (?:the )?(\d+) )?waypoints?\b(?: (?:are |is |have been |has been )?(left|remaining|to go|passed|completed|done|reached|cleared|visited))?', re.I)
WP_REV = re.compile(r'\b(passed|completed|cleared|reached|visited) (\d+|all) of (?:the )?(\d+) waypoints?', re.I)
LOWWORD = re.compile(r'\b(low|critical|critically|running low)\b', re.I)
WAITREQ = re.compile(r'waiting for (a |the |another |new |its )*(drive |driving |travel |next )?(request|command|order|task|instruction|goal|destination)', re.I)
NUMW = {'no': 0, 'zero': 0}


def route_counts(facts):
    m = re.search(r'all (\d+) waypoints passed', facts)
    if m:
        n = int(m.group(1))
        return 0, n
    m = re.search(r'(\d+) of (\d+) waypoints left', facts)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None


def wp_flip(text, facts):
    rc = route_counts(facts)
    if rc is None or not text:
        return False
    left, n = rc
    passed = n - left
    for m in WP.finditer(text):
        x, nn, kind = m.group(1).lower(), m.group(2), (m.group(3) or '').lower()
        if not kind:
            continue
        x = n if x == 'all' else NUMW.get(x, None) if not x.isdigit() else int(x)
        if x is None:
            continue
        if kind in ('left', 'remaining', 'to go') and x != left:
            return True
        if kind in ('passed', 'completed', 'done', 'reached', 'cleared', 'visited') and x != passed:
            return True
    for m in WP_REV.finditer(text):
        x = n if m.group(2).lower() == 'all' else int(m.group(2))
        if x != passed:
            return True
    return False


def bat_level(facts):
    m = re.search(r'Battery: (low|critical), \d+%', facts) or re.search(r'Battery: \d+% \((low|critical)\)', facts)
    return m.group(1) if m else None


def waiting_after_request(facts):
    return 'waiting to start' in facts or ('Drive state: idle' in facts and 'drive request accepted' in facts)


def load(spec):
    name, _, stage = spec.partition(':')
    rs = [json.loads(l) for l in open(os.path.join(HERE, '..', 'results', name, 'runs.jsonl'), encoding='utf-8')]
    return [r for r in rs if not stage or r.get('stage', '-') == stage]


def count(rs):
    c = defaultdict(int)
    ex = defaultdict(list)
    ms = []
    for r in rs:
        jobs = r['llm']
        for x in jobs:
            if x.get('llm_ms'):
                ms.append(x['llm_ms'])
            facts = x.get('facts') or ''
            pub, ctl = x.get('public_llm'), x.get('control_llm')
            if x.get('purpose') and pub is not None:
                c['public_llm'] += 1
                if re.search(r'\d', pub):
                    c['public_llm_num'] += 1
                    ex['2'].append(pub)
            if ctl is not None:
                c['control_llm'] += 1
                if wp_flip(ctl, facts):
                    c['wp_flip_llm'] += 1
                    ex['3'].append(ctl)
                if bat_level(facts):
                    c['bat_lowcrit_llm'] += 1
                    if not LOWWORD.search(ctl):
                        c['bat_miss_llm'] += 1
                        ex['4'].append(ctl)
                if waiting_after_request(facts):
                    c['wait_jobs'] += 1
                    if WAITREQ.search(ctl):
                        c['wait_wrong_llm'] += 1
                        ex['5'].append(ctl)
        used = [x for x in jobs if x.get('used') in ('yes', 'voice_only')]
        c['status_used'] += len(used)
        c['status_fallback'] += sum(1 for x in used if x.get('control_mode') == 'template')
        pj = [x for x in used if x.get('purpose')]
        c['public_used'] += len(pj)
        c['public_fallback'] += sum(1 for x in pj if x.get('public_mode') == 'template')
        # 나간 문장
        for v in r['voice']:
            if v['mode'] == 'llm':
                c['voice_llm'] += 1
                if re.search(r'\d', v['text']):
                    c['voice_llm_num'] += 1
        for s in r['status']:
            if s['mode'] != 'llm':
                continue
            x = jobs[s['llm_idx']]
            c['status_llm_shown'] += 1
            facts = x.get('facts') or ''
            if wp_flip(s['text'], facts):
                c['wp_flip_shown'] += 1
            if bat_level(facts):
                c['bat_lowcrit_shown'] += 1
                if not LOWWORD.search(s['text']):
                    c['bat_miss_shown'] += 1
            if waiting_after_request(facts) and WAITREQ.search(s['text']):
                c['wait_wrong_shown'] += 1
    c['ms_median'] = round(st.median(ms)) if ms else None
    c['ms_p90'] = round(sorted(ms)[int(len(ms) * 0.9)]) if ms else None
    return dict(c), ex


def main():
    out = {}
    for spec in sys.argv[1:]:
        c, ex = count(load(spec))
        out[spec] = {'counts': c, 'examples': {k: v[:5] for k, v in ex.items()}}
        print(f'== {spec}')
        print(json.dumps(c, ensure_ascii=False))
        for k, v in ex.items():
            print(f'  ex{k}:', v[:2])
    return out


if __name__ == '__main__':
    main()
