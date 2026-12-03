"""v12 속도 방법 채점(시험 표본 test, 관제 200·주변 60·요약 17).
    python score12.py <이름>...          → 수치 + 읽을 문장(results/v12_fast/need_<이름>.json)
판정: 기준선(v11 4B, 같은 요청)과 글이 같으면 기준선 판정을 이어 쓴다. 다르면 review12.json(문장별 키) → 없으면 단순한 관제 문장 자동 맞음(v11과 같은 규칙) → 그래도 없으면 읽을 목록.
틀린 말 비율은 v8·v11처럼 '나간 문장'(검사 통과) 기준, LLM이 낸 문장 기준도 같이.
"""
import json
import os
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v11'))
import score11 as S11  # noqa: E402
M, W2 = S11.M, S11.W2
RES = os.path.join(HERE, '..', 'results')
BAD = ('wrong', 'wrong_rule', 'fabricated')


def load_v8_facts():
    v8 = {}
    for l in open(os.path.join(RES, 'v8_q4b', 'runs.jsonl'), encoding='utf-8'):
        rr = json.loads(l)
        for x in rr['llm']:
            v8[(rr['id'], x['t_start'])] = x['facts']
        for m in rr['summaries']:
            v8[(rr['id'], 'sum', m['t'])] = '\n'.join(m['facts'])
    return v8


def baseline():
    """v11 4B: (run, t) → {'public','control','j_public','j_control'}, 요약 (run,'sum',t) → (글, 판정)"""
    rv = S11.reviews()
    v8 = load_v8_facts()
    out = {}
    for l in open(os.path.join(RES, 'v11_small', 'v11_m4b.jsonl'), encoding='utf-8'):
        r = json.loads(l)
        if r['round'] != 0:
            continue
        if r['kind'] == 'summary':
            t = S11.parse_sum(r.get('text'))
            out[(r['run'], 'sum', r['t_run'])] = (t, S11.judge(rv, f'V11:summary:{t}', t, 'summary', (S11.parse_sum(r.get('ref')) or '').strip(),
                                                                v8[(r['run'], 'sum', r['t_run'])]) if t else None)
            continue
        d = W2.parse(r.get('text') or '') or {}
        ref = W2.parse(r.get('ref') or '') or {}
        facts = v8[(r['run'], r['t_run'])]
        e = {}
        for who in ('public', 'control'):
            text = (d.get(who) or '').strip()
            mk = f"V11M:{who}:{r['run']}:{r['t_run']}:{text}"
            e[who] = text
            e['j_' + who] = rv[mk][0] if mk in rv else S11.judge(rv, f'V11:{who}:{text}', text, who, (ref.get(who) or '').strip(), facts)
        out[(r['run'], r['t_run'])] = e
    return out, v8


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * q))] if xs else None


def main():
    base, v8 = baseline()
    rv12p = os.path.join(HERE, 'review12.json')
    rv12 = json.load(open(rv12p, encoding='utf-8')) if os.path.exists(rv12p) else {}
    rv13p = os.path.join(HERE, '..', 'v13', 'review13.json')  # v13 주변 다듬기 판정(같은 키 형식)
    if os.path.exists(rv13p):
        rv12.update(json.load(open(rv13p, encoding='utf-8')))
    for name in sys.argv[1:]:
        rows = [json.loads(l) for l in open(os.path.join(RES, 'v12_fast', f'{name}.jsonl'), encoding='utf-8')]
        sts = [r for r in rows if r['kind'] == 'status']
        sus = [r for r in rows if r['kind'] == 'summary']
        c = {}
        tot = [r['ms_total'] for r in sts]
        ctl_ms = [k['ms'] for r in sts for k in r['calls'] if k['call'] in ('both', 'control')]
        pub_ms = [k['ms'] for r in sts for k in r['calls'] if k['call'] == 'public']
        c['status_ms'] = [round(st.median(tot)), pct(tot, .9), max(tot)]
        c['over3s'] = sum(x > 3000 for x in tot)
        c['control_call_ms'] = [round(st.median(ctl_ms)), pct(ctl_ms, .9)]
        c['public_call_ms'] = [round(st.median(pub_ms)), pct(pub_ms, .9)] if pub_ms else None
        # 주변 안내까지 걸리는 시간: 한 번 부르기면 그 호출, 나눠 부르기면 주변 호출(먼저 부름)
        ann = [r['ms_total'] if len(r['calls']) == 1 else r['calls'][0]['ms'] for r in sts if r.get('purpose')]
        c['announce_ms'] = [round(st.median(ann)), pct(ann, .9)]
        c['tin'] = round(st.median([sum(k['tin'] or 0 for k in r['calls']) for r in sts]))
        c['tout'] = round(st.median([sum(k['tout'] or 0 for k in r['calls']) for r in sts]))
        if sus:
            sm = [r['ms_total'] for r in sus]
            c['summary_ms'] = [round(st.median(sm)), pct(sm, .9)]
        c['json_fail'] = sum(1 for r in sts if not r['parsed'])
        c['check_fail_control'] = sum(1 for r in sts if not r.get('check_control_ok'))
        c['check_fail_public'] = sum(1 for r in sts if r.get('purpose') and not r.get('check_public_ok'))
        c['public_empty'] = sum(1 for r in sts if r.get('purpose') and r['parsed'] and not r.get('public'))
        c['check_fail_summary'] = sum(1 for r in sus if not r.get('check_ok'))
        for k in ('pub_num', 'bat_miss', 'wp_flip', 'same_as_base_control', 'same_as_base_public'):
            c[k] = 0
        need = {'control': [], 'public': [], 'summary': []}
        J = {'control': [], 'public': [], 'summary': []}
        for r in sts:
            if not r['parsed']:
                continue
            facts = v8[(r['run'], r['t_run'])]
            b = base[(r['run'], r['t_run'])]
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
                    continue  # 빈칸은 따로 셈(틀 문장으로 나감)
                if text == b[who]:
                    j = b['j_' + who]
                    c['same_as_base_' + who] += 1
                else:
                    k = f"V12:{who}:{r['run']}:{r['t_run']}:{text}"
                    j = rv12[k][0] if k in rv12 else None
                    if j is None and who == 'control' and not S11.COMPLEX.search(text) and all(x in W2.allowed_numbers(facts) for x in W2.numbers_in(text)):
                        j = 'auto_ok'
                    if j is None:
                        need[who].append({'key': k, 'text': text, 'facts': facts, 'base': b[who]})
                shown = r.get('check_control_ok') if who == 'control' else r.get('check_public_ok')
                J[who].append((j, bool(shown)))
        for r in sus:
            if not r.get('summary'):
                continue
            facts = v8[(r['run'], 'sum', r['t_run'])]
            bt, bj = base[(r['run'], 'sum', r['t_run'])]
            if r['summary'] == bt:
                j = bj
            else:
                k = f"V12:summary:{r['run']}:{r['t_run']}:{r['summary']}"
                j = rv12[k][0] if k in rv12 else None
                if j is None:
                    need['summary'].append({'key': k, 'text': r['summary'], 'facts': facts, 'base': bt})
            J['summary'].append((j, bool(r.get('check_ok'))))
        for who, lst in J.items():
            shown = [x for x in lst if x[1]]
            c[f'{who}_n'] = len(lst)
            c[f'{who}_wrong_llm'] = sum(1 for j, _ in lst if j in BAD)
            c[f'{who}_fabricated'] = sum(1 for j, _ in lst if j == 'fabricated')
            c[f'{who}_shown'] = len(shown)
            c[f'{who}_wrong_shown'] = sum(1 for j, _ in shown if j in BAD)
            c[f'{who}_unclear'] = sum(1 for j, _ in lst if j == 'unclear')
            c[f'{who}_pending'] = sum(1 for j, _ in lst if j is None)
        json.dump(need, open(os.path.join(RES, 'v12_fast', f'need_{name}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        json.dump(c, open(os.path.join(RES, 'v12_fast', f'score_{name}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(name, json.dumps(c, ensure_ascii=False))


if __name__ == '__main__':
    main()
