"""v21 판정 도구.
정확성: (보강 사실 글, 문장)마다 한 번 판정 → review21.json {id: [o|u|w|f, 근거]}. 단순 문장은 자동 맞음(v15 규칙, 보강 사실 글 기준).
    python judge21.py need <출력 txt> <파일>...         최종 A 단계 관제(첫 답 전부) + 요약 중 판정 없는 것
의미(짝 비교): 새 줄이 든 요청마다(같은 보강 사실 글은 한 번) 나간 L 문장 vs R1+ 문장, 요약은 L 요약 vs R1+ 요약.
    순서는 씨앗 21로 섞어 A/B로만 보여 준다(출처 가림). 판정은 pairs21.json {pid: 'A'|'B'|'='}.
    python judge21.py pairs <출력 txt> <L 파일>
"""
import hashlib
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v15'))
import aug21 as A  # noqa: E402
import rule21 as RU  # noqa: E402
import score15 as S15  # noqa: E402

RES = A.RES
RV = os.path.join(HERE, 'review21.json')
PV = os.path.join(HERE, 'pairs21.json')
ORDER = ['chain', 'vlm', 'repeat', 'stoptime', 'battrend', 'yolo']
CAT = {'chain': '사건 엮기', 'vlm': 'VLM·YOLO 합치기', 'yolo': 'VLM·YOLO 합치기', 'repeat': '시간 흐름 묶기', 'stoptime': '시간 흐름 묶기',
       'battrend': '시간 흐름 묶기', 'summary': '요약'}


def jid(facts, text):
    return hashlib.sha1((facts + '||' + (text or '')).encode('utf-8')).hexdigest()[:10]


def load(p):
    return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}


def judge(facts, text, R=None):
    R = load(RV) if R is None else R
    if not text:
        return None
    k = jid(facts, text)
    if k in R:
        return R[k][0]
    return 'o' if S15.auto(text, facts) == 'auto_ok' else None


def rows(name):
    return [json.loads(l) for l in open(os.path.join(RES, name + '.jsonl'), encoding='utf-8')]


def compact(facts):
    hide = ('Location: no place name', 'Localization: TRACKING', 'Faults: none', 'People nearby: 0', 'Announcement')
    return ' | '.join(l.replace('final goal (no place name), ', '').replace(' (follow_path feedback)', '') for l in facts.split('\n') if l.strip() and not l.startswith(hide))


def need(out, names):
    R = load(RV)
    seen, n = set(), 0
    with open(out, 'w', encoding='utf-8') as fo:
        for name in names:
            for r in rows(name):
                if r['kind'] == 'status':
                    fa, t = r['facts_aug'], r.get('control')
                    ok = r.get('okC')
                else:
                    fa, t = '\n'.join(r['facts_aug']), r.get('summary')
                    ok = r.get('check_ok')
                if not t or judge(fa, t, R) is not None or jid(fa, t) in seen:
                    continue
                seen.add(jid(fa, t))
                fo.write(f"[{r['run']} t={r['t_run']} {r['kind']} {r.get('new')}] {name}{'' if ok else ' 막힘'}\n  F: {compact(fa)}\n  {jid(fa, t)} {t}\n")
                n += 1
    print('읽을 것', n)


def pair_items(lname):
    out, seen = [], set()
    rng = random.Random(21)
    for r in rows(lname):
        if not r.get('new'):
            continue
        if r['kind'] == 'status':
            fa = r['facts_aug']
            if fa in seen:
                continue
            seen.add(fa)
            lt, rt = r['out'], RU.control(fa)
            cat = CAT[next(k for k in ORDER if k in r['new'])]
        else:
            fa = '\n'.join(r['facts_aug'])
            lt = r['summary'] if r.get('check_ok') else r.get('tmpl')
            rt = RU.summary(r['facts_aug'])
            cat = '요약'
        pid = hashlib.sha1((fa + r['kind']).encode('utf-8')).hexdigest()[:8]
        flip = rng.random() < 0.5
        out.append({'pid': pid, 'run': r['run'], 't': r['t_run'], 'kind': r['kind'], 'cat': cat, 'new': r['new'], 'facts': fa,
                    'A': rt if flip else lt, 'B': lt if flip else rt, 'L_is': 'B' if flip else 'A'})
    return out


def pairs(out, lname):
    items = pair_items(lname)
    with open(out, 'w', encoding='utf-8') as fo:
        for it in items:
            fo.write(f"[{it['pid']}] {it['run']} t={it['t']} ({it['cat']})\n  F: {compact(it['facts'])}\n  A: {it['A']}\n  B: {it['B']}\n")
    print('짝', len(items))


if __name__ == '__main__':
    if sys.argv[1] == 'need':
        need(sys.argv[2], sys.argv[3:])
    elif sys.argv[1] == 'pairs':
        pairs(sys.argv[2], sys.argv[3])
