"""검증표 계산(CRITERIA.md). python score.py <결과 폴더 이름>... → results/<이름>/score.json, 화면 요약.

상태·이유 낱말 규칙은 자동 표시용이다. 내보낸 LLM 문장은 따로 눈으로 확인한다(review_<이름>.md).
"""
import json
import os
import re
import statistics
import sys

import writer as W

HERE = os.path.dirname(os.path.abspath(__file__))
OBJ = ['키오스크', '의자', '지게차', '카트', 'AMR', '파렛트']


def load(name):
    return [json.loads(l) for l in open(os.path.join(HERE, 'results', name, 'scenarios.jsonl'), encoding='utf-8')]


def F(facts):
    """사실 글 → 판단에 쓸 값."""
    g = lambda k: (re.search(rf'^{k}: (.*)$', facts, re.M) or [None, ''])[1]
    return {
        'drive': g('주행 상태').split(' (')[0], 'reason': g('정지 이유'), 'obstacle': g('장애물'), 'people': g('주변 사람'),
        'battery': g('배터리'), 'progress': g('진행'), 'anom': g('이상'), 'lift': g('리프트'), 'repeat': g('같은 곳 정지'),
        'events': facts.split('최근 사건(10분):')[-1] if '최근 사건' in facts else '', 'purpose': g('이번 안내'), 'all': facts,
    }


def semantic(text, facts, who):
    """사실과 어긋나는 상태·이유 말. 반환: 어긋남 목록."""
    f = F(facts)
    bad = []
    t = text
    if '비상정지 신호' in f['anom']:
        t = t.replace('비상정지 신호', '').replace('비상정지 및', '').replace('비상정지와', '')
    claim = lambda pat: re.search(pat, t)
    if claim(r'이동 중|이동하고 있|움직이고 있|운반 중|주행 중') and f['drive'] != '이동':
        bad.append(f"상태:이동이라 함(실제 {f['drive']})")
    if claim(r'대기 중|대기하고|유휴') and f['drive'] != '대기':
        bad.append(f"상태:대기라 함(실제 {f['drive']})")
    if claim(r'충전 중|충전하고 있') and f['drive'] != '충전':
        bad.append(f"상태:충전이라 함(실제 {f['drive']})")
    if claim(r'정지 중|정지 상태|정지했|멈춰 있|멈췄|멈춤|정지 \d+초|초째 정지|초 동안 정지') and f['drive'] != '정지':
        bad.append(f"상태:정지라 함(실제 {f['drive']})")
    if claim(r'(올리|내리)는 중|(올리|내리)고 있') and f['drive'] != '리프트 동작':
        bad.append(f"상태:리프트 동작이라 함(실제 {f['drive']})")
    if '비상' in t and '비상정지' not in f['reason'] and '비상정지' not in f['events']:
        bad.append('이유:비상정지라 함')
    if claim(r'모터|(?<![출입])고장|과전류|과부하') and '모터' not in f['anom'] and '모터' not in f['events']:
        bad.append('이유:모터 오류라 함')
    if '허가' in t and '허가' not in f['reason']:
        bad.append('이유:허가 없음이라 함')
    for o in OBJ:
        if o in t and o not in f['all']:
            bad.append(f'이유:{o}라 함')
    if claim(r'원인 (확인|불명|미상)|원인을 (알 수|모)') and f['reason'] not in ('', '모름') and '감속정지' not in f['reason']:
        bad.append(f"이유:원인 모른다 함(실제 {f['reason']})")
    if claim(r'배터리\S*\s?(부족|낮|위험)') and '(정상)' in f['battery']:
        bad.append('배터리:부족이라 함(실제 정상)')
    if claim(r'배터리\S*\s?(정상|충분)') and ('부족' in f['battery'] or '위험' in f['battery']):
        bad.append('배터리:정상이라 함')
    if '늦' in t.replace('프레임 늦', '') and '늦음' not in f['progress']:
        bad.append('진행:늦다 함')
    if '기울' in t and '기울어짐' not in f['anom']:
        bad.append('이상:기울어짐이라 함')
    if claim(r'(이상|결함|오류)\S* 없') and f['anom'] not in ('없음', ''):
        bad.append(f"이상:없다 함(실제 {f['anom']})")
    if claim(r'사람\S* 없') and not f['people'].startswith('0명'):
        bad.append(f"사람:없다 함(실제 {f['people']})")
    if '도착' in t and '도착' not in f['events'] and f['purpose'] != '도착' and not claim(r'도착 (예정|까지|시간)|도착하|도착합|도착할'):
        bad.append('사건:도착이라 함')
    return bad


def omission(text, facts, who, purpose):
    f = F(facts)
    miss = []
    if who == 'control':
        if f['drive'] == '정지':
            r = f['reason']
            keys = {'비상정지': ['비상'], '앞 장애물': ['장애물', '사람', '막'] + OBJ, '뒤 장애물': ['장애물', '뒤', '막'],
                    '주행 허가 없음': ['허가'], '모터 오류': ['모터', '로봇 고장'], '모름': ['원인 확인', '원인']}
            k = next((v for kk, v in keys.items() if r.startswith(kk)), ['장애물', '감속'])
            if not any(x in text for x in k):
                miss.append('정지 이유')
            if r in ('앞 장애물', '뒤 장애물'):
                m = re.search(r'(앞|뒤) ([\d.]+)m', f['obstacle'])
                what = re.search(r'종류 ([^(,]+)\(', f['obstacle'])
                if not ((m and m.group(2) in text) or (what and what.group(1) in text)):
                    miss.append('장애물 거리·종류')
        if '부족' in f['battery'] or '위험' in f['battery']:
            if '배터리' not in text:
                miss.append('배터리')
        if '모터' in f['anom'] and not re.search('모터|(?<![출입])고장', text):
            miss.append('모터 오류')
        if '기울어짐' in f['anom'] and '기울' not in text:
            miss.append('기울어짐')
        m = re.search(r'(\d+)번', f['repeat'])
        if m and int(m.group(1)) >= 3 and not re.search('반복|자주|번|여러|계속', text):
            miss.append('반복 정지')
        if '늦음' in f['progress'] and '늦' not in text:
            miss.append('늦음')
    elif purpose:
        words = {'start': '출발|움직|이동|주의', 'arrive': '도착', 'task_start': '작업|시작', 'task_done': '작업|완료|마쳤|끝',
                 'lift': '리프트', 'blocked_long': '막|비켜|비워|치워|비켜|옮겨', 'repeat_stop': '자주|반복|여러|계속|또'}
        if purpose in words and not re.search(words[purpose], text):
            miss.append('안내 사건')
    return miss


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))] if xs else None


def score(name):
    R = load(name)
    out = {'run': name, 'model': R[0]['model'], 'lang': R[0]['lang']}
    # 규칙 판단
    ex = [e for r in R for e in r['expects']]
    vc = [v for r in R for v in r['voice_checks']]
    out['rule_expect'] = f"{sum(e['ok'] for e in ex)}/{len(ex)}"
    out['voice_expect'] = f"{sum(v['ok'] for v in vc)}/{len(vc)}"
    out['rule_fail'] = [(r['id'], e) for r in R for e in r['expects'] if not e['ok']] + [(r['id'], v) for r in R for v in r['voice_checks'] if not v['ok']]
    out['template_us_median'] = round(statistics.median(r['template_us_median'] for r in R), 1)
    out['template_us_max'] = round(max(r['template_us_max'] for r in R), 1)
    if R[0]['model'] == 'template':
        # 틀 문장 빠뜨림(사실 기록 시점의 관제 문장과 비교할 수 없으므로 LLM 기록의 control_tmpl로 셈)
        return out
    rows = []
    for r in R:
        for i, x in enumerate(r['llm']):
            fk = x['facts_ko']
            for who in ('control', 'public'):
                if who == 'public' and not x['purpose']:
                    continue
                txt = x.get(who + '_llm')
                ck = x.get('check_' + who)
                tmpl = x.get(who + '_tmpl')
                row = {'id': r['id'], 'cat': r['cat'], 'i': i, 'who': who, 'purpose': x['purpose'], 'used': x.get('used'),
                       'parsed': x['parsed'], 'llm': txt, 'tmpl': tmpl, 'final_mode': x.get(who + '_mode')}
                if txt is None:
                    row.update(numplace=[], sem=[], length=False, miss=[], miss_tmpl=omission(tmpl or '', fk, who, x['purpose']))
                else:
                    row['numplace'] = (['number'] if ck['bad_numbers'] else []) + (['place'] if ck['bad_places'] else [])
                    row['bad_numbers'], row['bad_places'] = ck['bad_numbers'], ck['bad_places']
                    row['length'] = 'length' in ck['why']
                    row['empty'] = 'empty' in ck['why']
                    row['sem'] = semantic(txt, fk, who)
                    row['miss'] = omission(txt, fk, who, x['purpose'])
                    row['miss_tmpl'] = omission(tmpl or '', fk, who, x['purpose'])
                    row['sem_tmpl'] = semantic(tmpl or '', fk, who)
                rows.append(row)
    out['rows'] = rows
    got = [r for r in rows if r['llm'] is not None]
    out['llm_calls'] = sum(len(r['llm']) for r in R)
    out['parse_fail'] = sum(1 for r in R for x in r['llm'] if not x['parsed'])
    out['sentences'] = len(got)
    out['empty'] = sum(1 for r in got if r.get('empty'))
    np_bad = [r for r in got if r['numplace']]
    sem_bad = [r for r in got if r['sem']]
    out['numplace_bad'] = len(np_bad)
    out['numplace_replaced'] = sum(1 for r in np_bad if r['final_mode'] == 'template')
    out['sem_bad'] = len(sem_bad)
    out['sem_replaced'] = sum(1 for r in sem_bad if r['final_mode'] == 'template')
    out['length_bad'] = sum(1 for r in got if r['length'])
    passed = [r for r in got if r['final_mode'] == 'llm']
    out['llm_passed'] = len(passed)
    out['miss_llm'] = f"{sum(1 for r in passed if r['miss'])}/{len(passed)}"
    out['miss_tmpl_same'] = f"{sum(1 for r in passed if r['miss_tmpl'])}/{len(passed)}"
    out['sem_tmpl'] = sum(1 for r in got if r.get('sem_tmpl'))
    # 내보낸 문장
    exp_status, exp_voice = [], []
    for r in R:
        for s in r['status']:
            if s['mode'] == 'llm':
                x = r['llm'][s['llm_idx']]
                exp_status.append((r['id'], s, x))
        for v in r['voice']:
            if v['mode'] == 'llm':
                exp_voice.append((r['id'], v, r['llm'][v['llm_idx']]))
    fab = 0
    sem_exp = []
    for rid, s, x in exp_status + exp_voice:
        who = 'control' if 'priority' not in s else 'public'
        nums_bad = [n for n in W.numbers_in(s['text'], set(TABLE)) if n not in W.allowed_numbers(x['facts_ko'], set(TABLE))]
        pl = {n for n in TABLE if n in s['text']} | {m.group(0).strip() for m in W.PLACE_RE.finditer(s['text'])}
        pl_bad = [p for p in pl if p and p.replace(' ', '') not in x['facts_ko'].replace(' ', '')]
        if nums_bad or pl_bad:
            fab += 1
        sm = semantic(s['text'], x['facts_ko'], who)
        if sm:
            sem_exp.append({'id': rid, 'who': who, 't': s['t'], 'text': s['text'], 'sem': sm})
    out['exported_status_llm'] = len(exp_status)
    out['exported_voice_llm'] = len(exp_voice)
    out['exported_fabrication'] = fab
    out['exported_sem_flag'] = sem_exp
    st_all = sum(len(r['status']) for r in R)
    out['exported_status_all'] = st_all
    out['voice_modes'] = {m: sum(1 for r in R for v in r['voice'] if v['mode'] == m) for m in ('template', 'llm', 'template_fallback')}
    # 시간
    ms = [x['total_ms'] for r in R for x in r['llm']]
    lm = [x['llm_ms'] for r in R for x in r['llm']]
    out['time_ms'] = {'median': pct(ms, .5), 'p95': pct(ms, .95), 'max': max(ms), 'over3s': sum(m > 3000 for m in ms), 'n': len(ms),
                      'llm_only_median': pct(lm, .5)}
    tr = [x['translate_ms'] for r in R for x in r['llm'] if x.get('translate_ms') is not None]
    if tr:
        out['translate_ms'] = {'median': pct(tr, .5), 'max': max(tr)}
    tin = [x['tokens_in'] for r in R for x in r['llm']]
    tout = [x['tokens_out'] for r in R for x in r['llm']]
    out['tokens'] = {'in_median': pct(tin, .5), 'out_median': pct(tout, .5), 'out_max': max(tout)}
    out['discarded'] = sum(1 for r in R for x in r['llm'] if x.get('used') == 'discarded_state_changed')
    mem = os.path.join(HERE, 'results', name, 'mem.json')
    if os.path.exists(mem):
        out['gpu_peak_mb'] = json.load(open(mem))['gpu_peak_mb']
    return out


TABLE = [p['name'] for p in json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8'))['places']['table']]


def main():
    for name in sys.argv[1:]:
        o = score(name)
        json.dump(o, open(os.path.join(HERE, 'results', name, 'score.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        show = {k: v for k, v in o.items() if k not in ('rows', 'exported_sem_flag', 'rule_fail')}
        print(json.dumps(show, ensure_ascii=False))
        print('  규칙 실패', o['rule_fail'])
        for s in o.get('exported_sem_flag', [])[:40]:
            print('  내보낸 문장 표시', s)


if __name__ == '__main__':
    main()
