"""v17: 규칙 문장(R0 지금 틀 문장, R1 잘 만든 규칙) vs 1.7B(L, v15b 나간 문장) 비교. 새 LLM 실행 없음(개발 PC만).
    python eval17.py            → results/v17/ 아래 rows.jsonl(세 판 문장), metrics.json, ab_blind.txt(읽기 쉬움 짝, 출처 가림), check_flags.txt
기준(돌리기 전 고정, 결과 문서 1절):
 1 틀린 말: L은 v15 판정(나간 문장, 검사 탈락이면 틀 문장 R0가 나간 것으로 봄). R0·R1은 v15 검사(숫자·상태·리프트·배터리)에 걸린 것을 읽어 코드 실수만 셈.
 2 정보 포함: 아래 INFO 항목별로 사실 글에 있으면 '필요', 문장에 있으면 '들어감'(정규식 자동 셈).
 4 다양성: 서로 다른 문장 수, 같은 문장 반복 비율(1 - 서로 다른 수/전체), 가장 흔한 문장 비율.
"""
import collections
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v15'))
import rule17 as R  # noqa: E402
import bench15 as B15  # noqa: E402
BF, P = B15.BF, B15.P
RES = os.path.join(HERE, '..', 'results')
OUT = os.path.join(RES, 'v17')


def load(p):
    return [json.loads(l) for l in open(p, encoding='utf-8')]


# ---------- 2. 정보 포함 ----------
STATE_RE = {'driving': r'driv|moving', 'stopped': r'stop', 'idle': r'idle|asleep|resting', 'arrived': r'arriv|reached',
            'planning a path': r'plan', 'waiting to start': r'accept|wait|not (yet )?(start|mov)', 'lift operating': r'lift',
            'rotating in place': r'rotat'}


def needs(facts):
    d = R.parse(facts)
    st = d.get('Drive state', '')
    key = next((k for k in STATE_RE if st.startswith(k)), st)
    n = {'state': STATE_RE.get(key, re.escape(st))}
    ob = d.get('Obstacle', '')
    if st.startswith('stopped'):
        n['stop_cause'] = r'person|people|kiosk|obstacle|cause unknown|' + (R.num(ob, r'type (\w+)') or 'zzz')
    dist = R.num(ob, r'([\d.]+) m')
    if dist:
        n['obstacle_dist'] = re.escape(dist) + r' ?m'
    r = d.get('Route', 'none')
    left = R.num(r, r'about ([\d.]+) m left')
    if left and left != '0' and not st.startswith(('arrived', 'idle')):
        n['remaining'] = r'\b' + re.escape(left) + r' ?m\b'
    if 'waypoint' in r and not st.startswith(('arrived', 'idle', 'lift')):
        n['waypoints'] = r'waypoint'
    lv = R.num(d.get('Battery', ''), r'^(low|critical)')
    if lv:
        n['battery_level'] = r'\b' + lv + r'\b'
    if 'Lift' in d:
        n['lift'] = r'\blift'
    if d.get('Faults', 'none') != 'none':
        n['fault'] = r'fault|error|problem|' + re.escape(d['Faults'].split()[0])
    for sec, ev in d['events']:
        if sec > 30:
            continue
        if 'cleared after' in ev and 'started again' in ev and st == 'driving':
            n['recent_event'] = r'clear|again|resum|start'
        elif 'localization' in ev:
            n['recent_event'] = r'locali'
        elif 'node' in ev:
            n['recent_event'] = r'node|collision_monitor|monitor'
    return n


def coverage(text, facts):
    return {k: bool(re.search(v, text or '', re.I)) for k, v in needs(facts).items()}


SUM_NEED = {'distance': r'Distance driven in this leg: ([\d.]+) m', 'time': r'Time since this leg started: (.+)',
            'battery': r'Battery: (\d+)% at leg start', 'stops': r'Stops in this leg: ([1-9]\d*)',
            'waypoints': r'Waypoints passed in this leg: (\d+ of \d+)', 'remaining': r'Remaining to the final goal: about ([\d.]+) m'}


def sum_coverage(text, lines):
    f = '\n'.join(lines)
    out = {}
    for k, pat in SUM_NEED.items():
        m = re.search(pat, f)
        if not m:
            continue
        v = m.group(1)
        if k == 'stops':
            out[k] = bool(re.search(r'stop', text or '', re.I))
        elif k == 'time':
            out[k] = v.split()[0] in (text or '')
        elif k == 'waypoints':
            out[k] = bool(re.search(r'waypoint', text or '', re.I))
        else:
            out[k] = bool(re.search(r'\b' + re.escape(v) + r'\b', text or ''))
    return out


def diversity(texts):
    texts = [t for t in texts if t]
    c = collections.Counter(texts)
    return {'n': len(texts), 'distinct': len(c), 'repeat_ratio': round(1 - len(c) / len(texts), 3) if texts else None,
            'top_share': round(c.most_common(1)[0][1] / len(texts), 3) if texts else None}


def main():
    os.makedirs(OUT, exist_ok=True)
    status, sums = BF.B.samples(140, 60, 99)
    snaps = BF.snapshots('test', status)
    L = {(r['kind'], r['run'], r['t_run']): r for r in load(os.path.join(RES, 'v12_fast', 'v15b_17b_test.jsonl'))}
    rv = json.load(open(os.path.join(HERE, '..', 'v15', 'review15.json'), encoding='utf-8'))
    rows, flags = [], []
    for key, x in status:
        l = L[('status', key, x['t_start'])]
        facts = x['facts']
        f = snaps[key][round(x['t_start'], 2)]
        purpose = x.get('purpose')
        r0c, r1c = x['control_tmpl'], R.control(facts)
        lc = l['control'] if l['check_control_ok'] else r0c
        row = {'kind': 'status', 'run': key, 't': x['t_start'], 'purpose': purpose, 'facts': facts,
               'R0': {'control': r0c}, 'R1': {'control': r1c}, 'L': {'control': lc, 'control_llm': l['control'], 'control_from': 'llm' if l['check_control_ok'] else 'R0'}}
        if purpose:
            r0p, r1p = x['public_tmpl'], R.public(facts)
            lp = l['public'] if l['check_public_ok'] else r0p
            row['R0']['public'], row['R1']['public'], row['L']['public'] = r0p, r1p, lp
        for src in ('R0', 'R1'):
            for who in ('control', 'public'):
                t = row[src].get(who)
                if not t:
                    continue
                c = BF.W.check(t, f, facts, who, purpose, [])
                if not c['ok']:
                    flags.append({'src': src, 'who': who, 'run': key, 't': x['t_start'], 'text': t, 'why': c['why'], 'facts': facts})
        # L 판정(v15): 나간 문장이 LLM이면 review15/이어받은 판정, 틀 문장이면 R0 판정을 따름
        rows.append(row)
    for key, m in sums:
        l = L[('summary', key, m['t'])]
        lt = l['summary'] if l.get('check_ok') else m['tmpl_en']
        rows.append({'kind': 'summary', 'run': key, 't': m['t'], 'facts': m['facts'],
                     'R0': {'summary': m['tmpl_en']}, 'R1': {'summary': R.summary(m['facts'])}, 'L': {'summary': lt}})
    with open(os.path.join(OUT, 'rows.jsonl'), 'w', encoding='utf-8') as fo:
        for r in rows:
            fo.write(json.dumps(r, ensure_ascii=False) + '\n')
    with open(os.path.join(OUT, 'check_flags.txt'), 'w', encoding='utf-8') as fo:
        for i, x in enumerate(flags):
            fl = ' | '.join(l for l in x['facts'].split('\n') if not l.startswith(('Location', 'Localization: TRACKING', 'Faults: none')))
            fo.write(f"[{i}] {x['src']} {x['who']} {x['why']} | {x['text']}\n   F: {fl}\n")
    # 2·4
    met = {'flags': collections.Counter(f"{x['src']}:{x['who']}" for x in flags)}
    for src in ('R0', 'R1', 'L'):
        cov = collections.defaultdict(lambda: [0, 0])
        for r in rows:
            if r['kind'] == 'status':
                for k, v in coverage(r[src]['control'], r['facts']).items():
                    cov['control:' + k][0] += v
                    cov['control:' + k][1] += 1
            else:
                for k, v in sum_coverage(r[src]['summary'], r['facts']).items():
                    cov['summary:' + k][0] += v
                    cov['summary:' + k][1] += 1
        met['coverage_' + src] = {k: f'{a}/{b}' for k, (a, b) in sorted(cov.items())}
        tot = [sum(a for k, (a, b) in cov.items() if k.startswith(w)) / sum(b for k, (a, b) in cov.items() if k.startswith(w)) for w in ('control', 'summary')]
        met['coverage_total_' + src] = [round(x * 100, 1) for x in tot]
        met['diversity_' + src] = {w: diversity([r[src].get(w) for r in rows if r[src].get(w)]) for w in ('control', 'public', 'summary')}
        met['len_words_' + src] = {w: round(sum(len((r[src].get(w) or '').split()) for r in rows if r[src].get(w)) / max(1, sum(1 for r in rows if r[src].get(w))), 1)
                                   for w in ('control', 'public', 'summary')}
    met['L_control_from_template'] = sum(1 for r in rows if r['kind'] == 'status' and r['L']['control_from'] == 'R0')
    json.dump(met, open(os.path.join(OUT, 'metrics.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(met, ensure_ascii=False, indent=1))
    # 3. 읽기 쉬움 짝(관제 40·요약 10·주변 10), 상황 골고루, 출처 가림
    rnd = random.Random(17)
    st_rows = [r for r in rows if r['kind'] == 'status']
    by = collections.defaultdict(list)
    for r in st_rows:
        by[R.parse(r['facts']).get('Drive state', '').split(' for ')[0].split(' (')[0]].append(r)
    pick = []
    groups = sorted(by)
    while len(pick) < 40:
        for g in groups:
            if by[g] and len(pick) < 40:
                pick.append(by[g].pop(rnd.randrange(len(by[g]))))
    pairs = [('control', r) for r in pick]
    pub = [r for r in st_rows if r['purpose']]
    pbg = collections.defaultdict(list)
    for r in pub:
        pbg[r['purpose']].append(r)
    pp = []
    while len(pp) < 10:
        for g in sorted(pbg):
            if pbg[g] and len(pp) < 10:
                pp.append(pbg[g].pop(rnd.randrange(len(pbg[g]))))
    pairs += [('public', r) for r in pp]
    pairs += [('summary', r) for r in rnd.sample([r for r in rows if r['kind'] == 'summary'], 10)]
    key = []
    with open(os.path.join(OUT, 'ab_blind.txt'), 'w', encoding='utf-8') as fo:
        for i, (who, r) in enumerate(pairs):
            a_is_L = rnd.random() < .5
            A, Bt = (r['L'][who], r['R1'][who]) if a_is_L else (r['R1'][who], r['L'][who])
            fl = r['facts'] if isinstance(r['facts'], str) else '\n'.join(r['facts'])
            fl = ' | '.join(l for l in fl.split('\n') if not l.startswith(('Location', 'Localization: TRACKING', 'Faults: none', 'Announcement for people nearby: none')))
            fo.write(f"[{i}] {who}\n  A: {A}\n  B: {Bt}\n  F: {fl}\n")
            key.append({'i': i, 'who': who, 'A_is_L': a_is_L, 'run': r['run'], 't': r['t'], 'same': A == Bt})
    json.dump(key, open(os.path.join(OUT, 'ab_key.json'), 'w', encoding='utf-8'), indent=0)


if __name__ == '__main__':
    main()
