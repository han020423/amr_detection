"""v11 작은 모델 비교 채점(젯슨 INT4: 4B·1.7B·0.8B, 같은 표본 관제 200(주변 60) + 요약 17).
    python score11.py            → 자동 수치 + 사람이 읽을 문장 목록(results/v11_small/need_review.json)
    python score11.py --final    → review11.json 판정까지 합쳐 표(results/v11_small/score.json)

판정 기준(v8과 같음, 돌리기 전 고정): 관제 틀린 말 3% 이하, 주변 틀린 말 0, 지어냄 0. 문장 종류별(관제 실시간·주변·요약) 따로.
틀린 말·지어냄은 LLM이 낸 문장(검사 전) 기준으로 센다. '나간 문장'은 v9 검사를 통과해 실제로 나갔을 문장.
판정 재사용: 같은 글이 v4·v5·v6·v8 판정 기록에 있으면 그 판정, 복잡하지 않은 관제 문장은 v4처럼 자동 맞음(COMPLEX 정규식).
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v9'))
import check9  # noqa: E402,F401
sys.path.insert(0, os.path.join(HERE, '..', 'v8'))
import metrics8 as M  # noqa: E402
sys.path.insert(0, os.path.join(HERE, '..', 'v4'))
from score4 import COMPLEX  # noqa: E402

W2 = check9.W2
RES = os.path.join(HERE, '..', 'results', 'v11_small')
MODELS = (('m4b', 'Qwen3-4B-2507'), ('m17', 'Qwen3-1.7B'), ('m08', 'Qwen3.5-0.8B'))


def reviews():
    rv = {}
    for p in ('v4/review4.json', 'v5/review5.json', 'v6/review6.json', 'v8/review8.json', 'v11/review11.json'):
        q = os.path.join(HERE, '..', p)
        if os.path.exists(q):
            rv.update(json.load(open(q, encoding='utf-8')))
    return rv


def parse_sum(t):
    s, e = (t or '').find('{'), (t or '').rfind('}')
    try:
        d = json.loads(t[s:e + 1])
        return d.get('summary') if isinstance(d.get('summary'), str) else None
    except (ValueError, TypeError):
        return None


def judge(rv, key, text, who, ref=None, facts=''):
    """v11 판정(V11:키) 먼저. 이전 판 판정은 같은 요청(같은 사실 글)의 개발 PC 문장과 글자가 같을 때만 다시 쓴다
    (작은 모델은 같은 글을 다른 사실에서도 내서, 글만 보고 재사용하면 안 됨). 자동 맞음은 단순한 관제 문장 + 사실에 없는 숫자 없음일 때만."""
    if key in rv:
        return rv[key][0]
    if ref is not None and text == ref and text in rv:
        return rv[text][0]
    if who == 'control' and not COMPLEX.search(text) and all(x in W2.allowed_numbers(facts) for x in W2.numbers_in(text)):
        return 'auto_ok'
    return None


def main():
    final = '--final' in sys.argv
    rv = reviews()
    out, need = {}, {}
    for tag, name in MODELS:
        rows = [json.loads(l) for l in open(os.path.join(RES, f'v11_{tag}.jsonl'), encoding='utf-8')]
        st = [r for r in rows if r['kind'] == 'status']
        su = [r for r in rows if r['kind'] == 'summary']
        c = {'n_status': len(st), 'n_public': sum(1 for r in st if r.get('purpose')), 'n_summary': len(su)}
        ms = sorted(r['ms'] for r in st if r.get('ms'))
        c['ms_status'] = [ms[len(ms) // 2], ms[int(len(ms) * .9)], ms[-1]]
        ms2 = sorted(r['ms'] for r in su if r.get('ms'))
        c['ms_summary'] = [ms2[len(ms2) // 2], ms2[int(len(ms2) * .9)], ms2[-1]]
        c['tokens_out_median'] = sorted(r['tokens_out'] for r in st)[len(st) // 2]
        c['json_fail_status'] = sum(1 for r in st if not r.get('parsed'))
        c['json_fail_summary'] = sum(1 for r in su if parse_sum(r.get('text')) is None)
        c['check_fail_control'] = sum(1 for r in st if not r.get('check_control_ok'))  # 파싱 실패 포함
        c['check_fail_public'] = sum(1 for r in st if r.get('purpose') and not r.get('check_public_ok'))
        c['check_fail_summary'] = sum(1 for r in su if not r.get('check_ok'))
        for k in ('pub_num', 'bat_miss', 'bat_n', 'wp_flip', 'wait_wrong', 'bad_number_ctl', 'bad_number_pub', 'fragment', 'long_ctl', 'long_pub',
                  'same_as_devpc'):
            c[k] = 0
        items = []
        for r in st:
            d = W2.parse(r.get('text') or '')
            facts = None
            # 사실 글은 v8 원본에서(같은 운행·시각)
            facts = r.get('_facts')
            if d is None:
                continue
            ref = W2.parse(r.get('ref') or '') or {}
            pub, ctl = d['public'].strip(), d['control'].strip()
            c['same_as_devpc'] += ctl == (ref.get('control') or '').strip()
            items.append((r, pub, ctl))
        # 사실 글 붙이기
        v8 = {}
        for l in open(os.path.join(HERE, '..', 'results', 'v8_q4b', 'runs.jsonl'), encoding='utf-8'):
            rr = json.loads(l)
            for x in rr['llm']:
                v8[(rr['id'], x['t_start'])] = x['facts']
            for m in rr['summaries']:
                v8[(rr['id'], 'sum', m['t'])] = '\n'.join(m['facts'])
        rev = {'control': [], 'public': [], 'summary': []}
        for r, pub, ctl in items:
            facts = v8[(r['run'], r['t_run'])]
            allowed = W2.allowed_numbers(facts)
            if r.get('purpose'):
                c['pub_num'] += bool(re.search(r'\d', pub))
                c['bad_number_pub'] += any(x not in allowed for x in W2.numbers_in(pub))
                c['long_pub'] += len(W2.sentences(pub)) > 1
                c['fragment'] += any(W2.fragment(s) for s in W2.sentences(pub))
            c['wp_flip'] += M.wp_flip(ctl, facts)
            if M.bat_level(facts):
                c['bat_n'] += 1
                c['bat_miss'] += not M.LOWWORD.search(ctl)
            c['wait_wrong'] += bool(M.waiting_after_request(facts) and M.WAITREQ.search(ctl))
            c['bad_number_ctl'] += any(x not in allowed for x in W2.numbers_in(ctl))
            c['long_ctl'] += len(W2.sentences(ctl)) > 2
            c['fragment'] += any(W2.fragment(s) for s in W2.sentences(ctl))
            for who, text in (('control', ctl), ('public', pub if r.get('purpose') else None)):
                if text is None:
                    continue
                ref = W2.parse(r.get('ref') or '') or {}
                mk = f"V11M:{who}:{r['run']}:{r['t_run']}:{text}"  # 문장별 판정(같은 글이라도 사실이 다른 경우)
                j = rv[mk][0] if mk in rv else judge(rv, f'V11:{who}:{text}', text, who, (ref.get(who) or '').strip(), facts)
                shown = r.get('check_control_ok') if who == 'control' else r.get('check_public_ok')
                rev[who].append({'j': j, 'shown': bool(shown), 'text': text, 'facts': facts, 'run': r['run'], 't': r['t_run'], 'purpose': r.get('purpose')})
        for r in su:
            text = parse_sum(r.get('text'))
            if text is None:
                continue
            facts = v8[(r['run'], 'sum', r['t_run'])]
            j = judge(rv, f'V11:summary:{text}', text, 'summary', (parse_sum(r.get('ref')) or '').strip(), facts)
            rev['summary'].append({'j': j, 'shown': bool(r.get('check_ok')), 'text': text, 'facts': facts, 'run': r['run'], 't': r['t_run']})
        for who, lst in rev.items():
            pend = [x for x in lst if x['j'] is None]
            need.setdefault(tag, {})[who] = [{k: x[k] for k in ('text', 'facts', 'run', 't')} for x in pend]
            if final:
                bad = [x for x in lst if x['j'] in ('wrong', 'wrong_rule', 'fabricated')]
                c[f'{who}_judged'] = len(lst)
                c[f'{who}_wrong'] = len(bad)
                c[f'{who}_fabricated'] = sum(1 for x in lst if x['j'] == 'fabricated')
                c[f'{who}_unclear'] = sum(1 for x in lst if x['j'] == 'unclear')
                c[f'{who}_wrong_shown'] = sum(1 for x in bad if x['shown'])
                c[f'{who}_pending'] = len(pend)
        out[tag] = c
        print(tag, name, json.dumps(c, ensure_ascii=False))
    json.dump(need, open(os.path.join(RES, 'need_review.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('읽을 문장', {t: {w: len(v) for w, v in d.items()} for t, d in need.items()})
    if final:
        json.dump(out, open(os.path.join(RES, 'score.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
