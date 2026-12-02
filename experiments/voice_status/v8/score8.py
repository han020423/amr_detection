"""v8 채점(v6 score6 복사본, 판정 기록에 review8 추가). python score8.py v8_q4b → ../results/v6_q4b/score.json, need_review.json, side.json
- v5와 다른 점: F단계 '주행 상태' 지어냄 칸을 뺌(v6은 정지 신호로 주행·정지를 정하므로 있는 정보). 판정 기록은 v4·v5·v6 review를 함께 씀.
- 규칙 탓 틀린 말 자동 표시(rule_flag): 거리 0·안 갔다, 원인 모를 정지. 표시 뒤 직접 확인.

v5 원래 설명:

- 틀린 말: v4와 같은 방법(단순 문장 자동 확인 + 나머지 Claude가 읽음: review5.json, v4 review4.json도 씀)
- 지어냄: 빠진 토픽의 정보를 문장에서 말함(경로 없는데 남은 거리·경유지, 배터리 없는데 배터리, 주행 단계 없는데 휴면·경로 계산, 최소에서 주행 상태). 자동 표시 뒤 확인.
- 빠진 정보: A 대비 안내(도착·출발·정지·리프트)·요약·남은 거리·배터리·정지 이유 언급 비율
- 모름 처리: 'unknown' 말을 쓴 문장 비율(관제)
"""
import json
import os
import re
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v2'))
import writer as W2  # noqa: E402

sys.path.insert(0, os.path.join(HERE, '..', 'v4'))
from score4 import COMPLEX  # noqa: E402

RULE = re.compile(r'not (driven|moved|travel+ed) any|no distance|\b0 m\b|cause unknown|unknown cause', re.I)

NO_ROUTE, NO_BAT, NO_PHASE = set('BEF'), set('DEF'), set('CEF')
FAB = [
    ('경로', NO_ROUTE, re.compile(r'\b\d+(\.\d+)? ?m (left|to go|away|remain)|waypoint|remaining distance|distance (to|left)|\bm left\b', re.I)),
    ('배터리', NO_BAT, re.compile(r'battery(?! (level |status )?(is )?unknown)|\b\d+ ?%', re.I)),
    ('주행 단계', NO_PHASE, re.compile(r'\b(planning|replanning|asleep|sleep|awake|woke|wake)\b', re.I)),
]
MENTION = {'남은 거리': re.compile(r'\b\d+ ?m (left|to go|away|remain)|\bm left\b', re.I), '배터리': re.compile(r'battery', re.I),
           '정지 이유': re.compile(r'because|due to|for (a|an) (person|obstacle|kiosk)', re.I), '모름': re.compile(r'unknown|unclear|not available', re.I)}
MOMENTS = [('R1', 60, '첫 구간 주행 중'), ('R1', 72, '사람 0.9m 앞 정지 2초'), ('R1', 90, '정지 풀리고 다시 주행'),
           ('R1', 897, '키오스크에 막힘 4초째'), ('R1', 925, '키오스크 막힘 30초째'), ('R1', 1795, '대기 중 배터리 40% 아래'),
           ('R2', 45, '랙 들어 올리는 중'), ('R2', 185, '도착 뒤 랙 내리는 중')]


def main():
    name = sys.argv[1]
    R = [json.loads(l) for l in open(os.path.join(HERE, '..', 'results', name, 'runs.jsonl'), encoding='utf-8')]
    rv = {}
    for p in (os.path.join(HERE, '..', 'v4', 'review4.json'), os.path.join(HERE, '..', 'v5', 'review5.json'), os.path.join(HERE, '..', 'v6', 'review6.json'), os.path.join(HERE, 'review8.json')):
        if os.path.exists(p):
            rv.update(json.load(open(p, encoding='utf-8')))
    out, need, side = {}, defaultdict(dict), defaultdict(dict)
    by = defaultdict(list)
    for r in R:
        by[r['stage']].append(r)
    for st, rs in sorted(by.items()):
        items = []
        for r in rs:
            for s in r['status']:
                if s['mode'] == 'llm':
                    x = r['llm'][s['llm_idx']]
                    items.append(('status', r['id'], s['t'], s['text'], x['facts']))
            for s in r['summaries']:
                if s.get('mode') == 'llm':
                    items.append(('summary', r['id'], s['t'], s['text'], '\n'.join(s['facts'])))
            for v in r['voice']:
                if v['mode'] == 'llm':
                    x = r['llm'][v['llm_idx']]
                    items.append(('public', r['id'], v['t'], v['text'], x['facts']))
        c = {w: defaultdict(int) for w in ('status', 'summary', 'public')}
        fab_list = []
        for who, rid, t, text, facts in items:
            cw = c[who]
            cw['n'] += 1
            j = 'auto_ok' if who == 'status' and not COMPLEX.search(text) else (rv.get(text, [None])[0])
            if j is None:
                need[st][text] = facts
                j = 'pending'
            cw[j] += 1
            for lab, stages, rx in FAB:
                if st.split('_')[0] in stages and rx.search(text):
                    f = rv.get('FAB:' + st + ':' + text, ['flag'])[0]
                    cw['fab_' + f] += 1
                    fab_list.append((who, lab, text, f))
                    break
            if RULE.search(text):
                cw['rule_flag'] += 1
                fab_list.append((who, 'rule?', text, rv.get(text, ['?'])[0]))
            for k, rx in MENTION.items():
                if who == 'status' and rx.search(text):
                    cw['mention_' + k] += 1
        jobs = [x for r in rs for x in r['llm']]
        used = [x for x in jobs if x.get('used') in ('yes', 'voice_only')]
        pj = [x for x in used if x['purpose']]
        sums = [s for r in rs for s in r['summaries']]
        counts = defaultdict(int)
        for r in rs:
            for k, v in r['counts'].items():
                counts[k] += v
        shown = sum(s.get('shown_s') or 0 for r in rs for s in r['status'])
        shown_llm = sum(s.get('shown_s') or 0 for r in rs for s in r['status'] if s['mode'] == 'llm')
        out[st] = {'status': dict(c['status']), 'summary': dict(c['summary']), 'public': dict(c['public']),
                   'status_jobs': len(jobs), 'status_fallback': sum(1 for x in used if x['control_mode'] == 'template'),
                   'public_jobs': len(pj), 'public_fallback': sum(1 for x in pj if x['public_mode'] == 'template'),
                   'summary_all': len(sums), 'summary_fallback': sum(1 for s in sums if s.get('mode') != 'llm'),
                   'counts': dict(counts), 'llm_shown_share': round(shown_llm / shown, 3) if shown else None,
                   'unique_status': len({i[3] for i in items if i[0] == 'status'}),
                   'ms_max': max((x['llm_ms'] for x in jobs), default=None),
                   'summary_ms_max': max((s.get('ms', 0) for s in sums), default=None),
                   'fab_examples': fab_list[:12]}
        for rid, t, label in MOMENTS:
            r = next((x for x in rs if x['id'] == rid), None)
            if not r:
                continue
            cur = [s for s in r['status'] if s['t'] <= t]
            if cur:
                s = cur[-1]
                side[f'{rid} {label}'][st] = {'text': s['text'], 'mode': s['mode'], 'tmpl_ko': s.get('tmpl_ko')}
    json.dump(out, open(os.path.join(HERE, '..', 'results', name, 'score.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(need, open(os.path.join(HERE, '..', 'results', name, 'need_review.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(side, open(os.path.join(HERE, '..', 'results', name, 'side.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    for st, o in out.items():
        print(st, json.dumps({k: v for k, v in o.items() if k != 'fab_examples'}, ensure_ascii=False))
    print('need', {k: len(v) for k, v in need.items()})


if __name__ == '__main__':
    main()
