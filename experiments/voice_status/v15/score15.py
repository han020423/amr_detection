"""v15 채점. 같은 요청에서 앞 판(참조 판들)과 글이 같으면 그 판정을 이어 쓰고, 다르면 review15.json(V15:{who}:{run}:{t}:{text})
→ 단순한 관제 문장 자동 맞음 → 읽을 목록(need_<이름>.json).
    python score15.py <이름>=<참조1>,<참조2>...
참조 판정은 score14와 같은 방식(v13_test: v11 기준선·review12/13, v14_17b_test: review14).
'나간 문장'은 v15 검사(v9 + 리프트·배터리 단계)를 모든 판에 똑같이 다시 적용해 센다(앞 판도 v15 검사로 다시 셈: *_shown15).
"""
import json
import os
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v14'))
import score14 as S14  # noqa: E402
import prompts15 as P  # noqa: E402
S12, S11, W2, M = S14.S12, S14.S11, S14.W2, S14.M
BAD = S14.BAD
RES = S14.RES
_TABLES = {}
_SNAPS = None


def snaps():
    global _SNAPS
    if _SNAPS is None:
        import bench15 as B15
        stt, _ = B15.BF.B.samples(140, 60, 99)
        _SNAPS = B15.BF.snapshots('test', stt)
    return _SNAPS


def rv15():
    p = os.path.join(HERE, 'review15.json')
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}


def table(name):
    """(who, run, t) → (글, 판정)"""
    if name in _TABLES:
        return _TABLES[name]
    if name == 'v13_test':
        t, _ = S14.j13_table()
        _TABLES[name] = t
        return t
    out = {}
    if name == 'v14_17b_test':
        t13, v8 = S14.j13_table()
        rv = json.load(open(os.path.join(HERE, '..', 'v14', 'review14.json'), encoding='utf-8'))
        for r in S14.load(name):
            for who, text, facts in items(r, v8):
                rt, rj = t13[(who, r['run'], r['t_run'])]
                j = rj if text == rt else (rv.get(f"V14:{who}:{r['run']}:{r['t_run']}:{text}") or [None])[0]
                if j is None and who == 'control':
                    j = auto(text, facts)
                out[(who, r['run'], r['t_run'])] = (text, j)
    else:  # v18에서 추가: v15 판(review15 판정) → 같은 글이면 v14·v13 판정 → 자동 맞음
        _, v8 = S14.j13_table()
        rv = rv15()
        refs = [table('v14_17b_test'), table('v13_test')]
        for r in S14.load(name):
            for who, text, facts in items(r, v8):
                key = (who, r['run'], r['t_run'])
                j = (rv.get(f"V15:{who}:{r['run']}:{r['t_run']}:{text}") or [None])[0]
                if j is None:
                    j = next((tb[key][1] for tb in refs if key in tb and tb[key][0] == text), None)
                if j is None and who == 'control':
                    j = auto(text, facts)
                out[key] = (text, j)
    _TABLES[name] = out
    return out


def auto(text, facts):
    if not S11.COMPLEX.search(text) and all(x in W2.allowed_numbers(facts) for x in W2.numbers_in(text)):
        return 'auto_ok'
    return None


def items(r, v8):
    if r['kind'] == 'summary':
        if r.get('summary'):
            yield 'summary', r['summary'], v8[(r['run'], 'sum', r['t_run'])]
        return
    if not r['parsed']:
        return
    facts = v8[(r['run'], r['t_run'])]
    yield 'control', r['control'], facts
    if r.get('purpose') and r['public']:
        yield 'public', r['public'], facts


def main():
    _, v8 = S12.baseline()
    rv = rv15()
    sn = snaps()
    for arg in sys.argv[1:]:
        name, refs = (arg.split('=') + [''])[:2]
        refs = [x for x in refs.split(',') if x]
        tabs = [table(x) for x in refs]
        rows = S14.load(name)
        sts = [r for r in rows if r['kind'] == 'status']
        sus = [r for r in rows if r['kind'] == 'summary']
        pct = S12.pct
        c = {}
        tot = [r['ms_total'] for r in sts]
        ctl = [k for r in sts for k in r['calls'] if k['call'] in ('both', 'control')]
        pub = [k for r in sts for k in r['calls'] if k['call'] == 'public']
        c['status_ms'] = [round(st.median(tot)), pct(tot, .9), max(tot)]
        c['over3s'] = sum(x > 3000 for x in tot)
        c['control_call_ms'] = [round(st.median([k['ms'] for k in ctl])), pct([k['ms'] for k in ctl], .9)]
        c['public_call_ms'] = [round(st.median([k['ms'] for k in pub])), pct([k['ms'] for k in pub], .9)] if pub else None
        c['tin_control'] = round(st.median([k['tin'] or 0 for k in ctl]))
        c['tout_control'] = round(st.median([k['tout'] or 0 for k in ctl]))
        c['tin_public'] = round(st.median([k['tin'] or 0 for k in pub])) if pub else None
        c['tout_public'] = round(st.median([k['tout'] or 0 for k in pub])) if pub else None
        if sus:
            sm = [r['ms_total'] for r in sus]
            c['summary_ms'] = [round(st.median(sm)), pct(sm, .9)]
        c['json_fail'] = sum(1 for r in sts if not r['parsed'])
        c['public_empty'] = sum(1 for r in sts if r.get('purpose') and r['parsed'] and not r.get('public'))
        c['pub_num'] = c['wp_flip'] = c['bat_miss'] = c['bat_n'] = c['lift_nolift'] = 0
        c['check15_fail_control'] = c['check_fail_public'] = c['check_fail_summary'] = 0
        need = {'control': [], 'public': [], 'summary': []}
        J = {'control': [], 'public': [], 'summary': []}
        same = {'control': 0, 'public': 0, 'summary': 0}
        for r in rows:
            if r['kind'] == 'status':
                if not r['parsed']:
                    continue
                facts = v8[(r['run'], r['t_run'])]
                f = sn[r['run']][round(r['t_run'], 2)]
                ex = P.extra15(r['control'], f)
                ok_c = bool(r['check_control_ok']) and not ex
                c['check15_fail_control'] += not ok_c
                if r.get('purpose'):
                    c['pub_num'] += bool(re.search(r'\d', r['public']))
                    c['check_fail_public'] += not r['check_public_ok']
                c['wp_flip'] += M.wp_flip(r['control'], facts)
                if M.bat_level(facts):
                    c['bat_n'] += 1
                    c['bat_miss'] += not M.LOWWORD.search(r['control'])
                c['lift_nolift'] += (not f.get('lift_present')) and bool(re.search(r'\blift', r['control'], re.I))
                shown = {'control': ok_c, 'public': bool(r.get('check_public_ok'))}
            else:
                c['check_fail_summary'] += not r.get('check_ok')
                shown = {'summary': bool(r.get('check_ok'))}
            for who, text, facts in items(r, v8):
                key = (who, r['run'], r['t_run'])
                j = None
                for tb in tabs:
                    if key in tb and tb[key][0] == text:
                        j = tb[key][1]
                        same[who] += 1
                        break
                else:
                    k = f"V15:{who}:{r['run']}:{r['t_run']}:{text}"
                    j = (rv.get(k) or [None])[0]
                    if j is None and who == 'control':
                        j = auto(text, facts)
                    if j is None:
                        refs_txt = [(tb.get(key) or (None, None)) for tb in tabs]
                        need[who].append({'key': k, 'text': text, 'facts': facts, 'refs': refs_txt})
                J[who].append((j, shown[who]))
        for who, lst in J.items():
            sh = [x for x in lst if x[1]]
            c[f'{who}_n'] = len(lst)
            c[f'{who}_same_as_ref'] = same[who]
            c[f'{who}_wrong_llm'] = sum(1 for j, _ in lst if j in BAD)
            c[f'{who}_fabricated'] = sum(1 for j, _ in lst if j == 'fabricated')
            c[f'{who}_fabricated_shown'] = sum(1 for j, _ in sh if j == 'fabricated')
            c[f'{who}_shown'] = len(sh)
            c[f'{who}_wrong_shown'] = sum(1 for j, _ in sh if j in BAD)
            c[f'{who}_unclear'] = sum(1 for j, _ in lst if j == 'unclear')
            c[f'{who}_unclear_shown'] = sum(1 for j, _ in sh if j == 'unclear')
            c[f'{who}_pending'] = sum(1 for j, _ in lst if j is None)
        json.dump(need, open(os.path.join(RES, 'v12_fast', f'need15_{name}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        json.dump(c, open(os.path.join(RES, 'v12_fast', f'score15_{name}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(name, json.dumps(c, ensure_ascii=False))


if __name__ == '__main__':
    main()
