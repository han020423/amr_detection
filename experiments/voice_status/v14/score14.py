"""v14 채점: 1.7B(v13 구성)를 v13 4B와 비교.
    python score14.py <이름>        → results/v12_fast/score_<이름>.json, need_<이름>.json
판정 순서: v13 4B와 같은 요청에서 글이 같으면 v13 4B 판정(= v12 채점 방식: v11 기준선 → review12/13 → 자동 맞음)
→ review14.json(키 V14:{who}:{run}:{t}:{text}) → 단순한 관제 문장 자동 맞음 → 읽을 목록.
수치는 v12 score12와 같은 칸을 쓴다(시간·탈락·빈칸·나간 문장 기준 틀린 말).
"""
import json
import os
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v12'))
import score12 as S12  # noqa: E402
S11, W2, M = S12.S11, S12.W2, S12.M
RES = S12.RES
BAD = S12.BAD


def load(name):
    return [json.loads(l) for l in open(os.path.join(RES, 'v12_fast', f'{name}.jsonl'), encoding='utf-8')]


def j13_table():
    """v13 4B 문장과 판정: (who, run, t) → (글, 판정)"""
    base, v8 = S12.baseline()
    rv = {}
    for p in (os.path.join(HERE, '..', 'v12', 'review12.json'), os.path.join(HERE, '..', 'v13', 'review13.json')):
        rv.update(json.load(open(p, encoding='utf-8')))
    out = {}
    for r in load('v13_test'):
        if r['kind'] == 'summary':
            bt, bj = base[(r['run'], 'sum', r['t_run'])]
            k = f"V12:summary:{r['run']}:{r['t_run']}:{r['summary']}"
            out[('summary', r['run'], r['t_run'])] = (r['summary'], bj if r['summary'] == bt else (rv.get(k) or [None])[0])
            continue
        b = base[(r['run'], r['t_run'])]
        facts = v8[(r['run'], r['t_run'])]
        for who in ('control', 'public'):
            if who == 'public' and not r.get('purpose'):
                continue
            text = r[who]
            if text == b[who]:
                j = b['j_' + who]
            else:
                j = (rv.get(f"V12:{who}:{r['run']}:{r['t_run']}:{text}") or [None])[0]
                if j is None and who == 'control' and not S11.COMPLEX.search(text) and all(x in W2.allowed_numbers(facts) for x in W2.numbers_in(text)):
                    j = 'auto_ok'
            out[(who, r['run'], r['t_run'])] = (text, j)
    return out, v8


def main():
    t13, v8 = j13_table()
    rvp = os.path.join(HERE, 'review14.json')
    rv = json.load(open(rvp, encoding='utf-8')) if os.path.exists(rvp) else {}
    for name in sys.argv[1:]:
        rows = load(name)
        sts = [r for r in rows if r['kind'] == 'status']
        sus = [r for r in rows if r['kind'] == 'summary']
        pct = S12.pct
        c = {}
        tot = [r['ms_total'] for r in sts]
        ctl = [k['ms'] for r in sts for k in r['calls'] if k['call'] in ('both', 'control')]
        pub = [k['ms'] for r in sts for k in r['calls'] if k['call'] == 'public']
        c['status_ms'] = [round(st.median(tot)), pct(tot, .9), max(tot)]
        c['over3s'] = sum(x > 3000 for x in tot)
        c['control_call_ms'] = [round(st.median(ctl)), pct(ctl, .9)]
        c['public_call_ms'] = [round(st.median(pub)), pct(pub, .9)] if pub else None
        c['tin'] = round(st.median([sum(k['tin'] or 0 for k in r['calls']) for r in sts]))
        c['tout'] = round(st.median([sum(k['tout'] or 0 for k in r['calls']) for r in sts]))
        sm = [r['ms_total'] for r in sus]
        c['summary_ms'] = [round(st.median(sm)), pct(sm, .9)] if sm else None
        c['json_fail'] = sum(1 for r in sts if not r['parsed'])
        c['json_fail_summary'] = sum(1 for r in sus if not r.get('summary'))
        c['check_fail_control'] = sum(1 for r in sts if not r.get('check_control_ok'))
        c['check_fail_public'] = sum(1 for r in sts if r.get('purpose') and not r.get('check_public_ok'))
        c['public_empty'] = sum(1 for r in sts if r.get('purpose') and r['parsed'] and not r.get('public'))
        c['check_fail_summary'] = sum(1 for r in sus if not r.get('check_ok'))
        c['pub_num'] = c['wp_flip'] = c['bat_miss'] = 0
        need = {'control': [], 'public': [], 'summary': []}
        J = {'control': [], 'public': [], 'summary': []}
        same = {'control': 0, 'public': 0, 'summary': 0}
        for r in sts:
            if not r['parsed']:
                continue
            facts = v8[(r['run'], r['t_run'])]
            if r.get('purpose'):
                c['pub_num'] += bool(re.search(r'\d', r['public']))
            c['wp_flip'] += M.wp_flip(r['control'], facts)
            if M.bat_level(facts):
                c['bat_miss'] += not M.LOWWORD.search(r['control'])
            for who in ('control', 'public'):
                if who == 'public' and not r.get('purpose'):
                    continue
                text = r[who]
                if who == 'public' and not text:
                    continue
                rt, rj = t13[(who, r['run'], r['t_run'])]
                if text == rt:
                    j = rj
                    same[who] += 1
                else:
                    k = f"V14:{who}:{r['run']}:{r['t_run']}:{text}"
                    j = (rv.get(k) or [None])[0]
                    if j is None and who == 'control' and not S11.COMPLEX.search(text) and all(x in W2.allowed_numbers(facts) for x in W2.numbers_in(text)):
                        j = 'auto_ok'
                    if j is None:
                        need[who].append({'key': k, 'text': text, 'facts': facts, 'ref4b': rt, 'ref4b_j': rj})
                shown = r.get('check_control_ok') if who == 'control' else r.get('check_public_ok')
                J[who].append((j, bool(shown)))
        for r in sus:
            if not r.get('summary'):
                continue
            facts = v8[(r['run'], 'sum', r['t_run'])]
            rt, rj = t13[('summary', r['run'], r['t_run'])]
            if r['summary'] == rt:
                j = rj
                same['summary'] += 1
            else:
                k = f"V14:summary:{r['run']}:{r['t_run']}:{r['summary']}"
                j = (rv.get(k) or [None])[0]
                if j is None:
                    need['summary'].append({'key': k, 'text': r['summary'], 'facts': facts, 'ref4b': rt, 'ref4b_j': rj})
            J['summary'].append((j, bool(r.get('check_ok'))))
        for who, lst in J.items():
            shown = [x for x in lst if x[1]]
            c[f'{who}_n'] = len(lst)
            c[f'{who}_same_as_4b'] = same[who]
            c[f'{who}_wrong_llm'] = sum(1 for j, _ in lst if j in BAD)
            c[f'{who}_fabricated'] = sum(1 for j, _ in lst if j == 'fabricated')
            c[f'{who}_fabricated_shown'] = sum(1 for j, _ in shown if j == 'fabricated')
            c[f'{who}_shown'] = len(shown)
            c[f'{who}_wrong_shown'] = sum(1 for j, _ in shown if j in BAD)
            c[f'{who}_unclear'] = sum(1 for j, _ in lst if j == 'unclear')
            c[f'{who}_unclear_shown'] = sum(1 for j, _ in shown if j == 'unclear')
            c[f'{who}_pending'] = sum(1 for j, _ in lst if j is None)
        json.dump(need, open(os.path.join(RES, 'v12_fast', f'need_{name}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        json.dump(c, open(os.path.join(RES, 'v12_fast', f'score_{name}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(name, json.dumps(c, ensure_ascii=False))


if __name__ == '__main__':
    main()
