"""v21 표. python score21.py
정확성(최종 A 관제 160 + 요약 22): 나간 LLM 문장 중 틀림·지어냄, 지어냄, VLM 왜곡(카메라 출처 없이 단정 등), 애매, LLM 문장 나감, 검사 오탐.
포함률: 새 줄이 든 요청에서 나간 문장이 그 정보를 담았는지(자동 표시: 카메라/반복/누적/추세/사슬/YOLO 그 밖 물체).
시간: 관제 호출(주변 호출 뺌) 중앙·90%, 요청 전체, 요약.
"""
import collections
import json
import re
import statistics as st
import judge21 as J
import rule21 as RU
import ana21 as AN

COVER = {'vlm': r'camera', 'repeat': r'(this|same|one|a) spot|stop number|repeated stop', 'stoptime': r'over \d+ stops|stopped time|stop time|\d+ stops in the last',
         'battrend': r'per min|dropp|decreas|trend|\d+% \d+ min ago', 'chain': r'locali[sz]ation (was )?(lost|regained)|los(t|ing) locali|regain|motor warnings? \d* ?\d+ s ago|(stopped|stop) for .* \d+ s ago',
         'yolo_extra': r'pallet|cart|registered|kiosk'}


def pct(xs, q):
    xs = sorted(xs)
    return xs[int(len(xs) * q)] if xs else 0


def table(name):
    R = J.load(J.RV)
    rows = AN.recheck('final', name)
    c = collections.Counter()
    cov = collections.Counter()
    ctl_ms, tot_ms, sum_ms = [], [], []
    for r in rows:
        if r['kind'] == 'status':
            fa, first, ok = r['facts_aug'], r.get('control'), bool(r.get('okC'))
            out = first if ok else None
            if not r['dup']:
                ctl_ms += [k['ms'] for k in r['calls'] if k['call'] == 'control']
                tot_ms.append(r['ms_total'])
            kind = 'status'
        else:
            fa, first, ok = '\n'.join(r['facts_aug']), r.get('summary'), bool(r.get('check_ok'))
            out = first if ok else None
            sum_ms.append(r['ms_total'])
            kind = 'summary'
        c[kind + ':n'] += 1
        c[kind + ':llm_out'] += out is not None
        if out:
            v = R.get(J.jid(fa, out), [J.judge(fa, out, R), ''])
            j, note = v[0], v[1]
            c[kind + ':read'] += 1
            c[kind + ':bad'] += j in ('w', 'f')
            c[kind + ':fab'] += j == 'f'
            c[kind + ':unc'] += j == 'u'
            c[kind + ':vlm_distort'] += j in ('u', 'w') and ('VLM' in note or 'camera' in note)
            c[kind + ':pending'] += j is None
        elif first:
            jf = J.judge(fa, first, R)
            why = [w for w in (r.get('whyC') or []) if not w.startswith('length')]
            c[kind + ':blocked'] += 1
            c[kind + ':false_block'] += jf == 'o' and bool(why)
        # 포함률
        new = list(r.get('new') or [])
        if kind == 'status' and 'yolo' in new and re.search(r'pallet|cart|registered', fa.split('Seen now (YOLO): ')[-1].split('\n')[0]):
            new.append('yolo_extra')
        text = out if out else (r.get('control_tmpl') if kind == 'status' else r.get('tmpl'))
        for k in new:
            if k in COVER:
                cov[(kind, k, 'n')] += 1
                cov[(kind, k, 'hit')] += bool(re.search(COVER[k], text or '', re.I))
    times = {'control_call': [round(st.median(ctl_ms)), pct(ctl_ms, .9)], 'request_total': [round(st.median(tot_ms)), pct(tot_ms, .9)],
             'summary': [round(st.median(sum_ms)), pct(sum_ms, .9)]}
    return c, cov, times


def rule_cover():
    import aug21 as A
    st_, su = A.build('final')
    cov = collections.Counter()
    words, broken = [], 0
    for k, x in st_:
        if not k.endswith(':A') or not x['new']:
            continue
        t = RU.control(x['facts_aug'])
        words.append(len(t.split()))
        new = list(x['new'])
        if 'yolo' in new and re.search(r'pallet|cart|registered', x['facts_aug']):
            new.append('yolo_extra')
        for n in new:
            if n in COVER:
                cov[('status', n, 'n')] += 1
                cov[('status', n, 'hit')] += bool(re.search(COVER[n], t, re.I))
    for k, m in su:
        t = RU.summary(m['facts_aug'])
        broken += 'None' in t
        for n in m['new']:
            cov[('summary', n, 'n')] += 1
            cov[('summary', n, 'hit')] += bool(re.search(COVER[n], t, re.I))
    return cov, broken, len(su), round(st.mean(words), 1)


if __name__ == '__main__':
    for n in ('f21_17b', 'f21_4b'):
        c, cov, t = table(n)
        print(n, dict(sorted(c.items())))
        print('  포함률', {f'{a}:{b}': f"{cov[(a, b, 'hit')]}/{cov[(a, b, 'n')]}" for a, b, z in sorted(cov) if z == 'n'})
        print('  시간', t)
    cov, broken, nsu, w = rule_cover()
    print('R1+ 포함률', {f'{a}:{b}': f"{cov[(a, b, 'hit')]}/{cov[(a, b, 'n')]}" for a, b, z in sorted(cov) if z == 'n'}, '요약 깨짐', broken, '/', nsu, '평균 낱말(새 줄 든 관제)', w)
    for n in ('f21_17b', 'f21_4b'):
        rows = [json.loads(l) for l in open(J.RES + '/' + n + '.jsonl', encoding='utf-8')]
        ws = [len((r.get('out') or '').split()) for r in rows if r['kind'] == 'status' and r['new']]
        print(n, '평균 낱말(새 줄 든 관제, 나간 문장)', round(st.mean(ws), 1))
