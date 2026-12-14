"""ft3 번역기 학습용 영어 안내 문장 모으기(12/14).
실험 기록(experiments/voice_status 아래 json·jsonl·pkl 빼고)에서 노드가 낸 영어 문장(주변·관제·요약)을 모은다.
12/09 0.27.0 테스트(results/v27_action, results/ops_deploy_20261209)는 평가용으로 따로 둔다(학습에 안 씀).
출력: translate_ft3/data/en_pool.jsonl {text, kind(public|control|summary|unknown), n(나온 횟수), src(처음 나온 파일), held(bool)}
"""
import json
import os
import re
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
HELD = ('results/v27_action', 'results/ops_deploy_20261209')
KEYS = {'text', 'out', 'llm', 'final', 'sentence', 'public', 'control', 'summary', 'voice', 'status', 'answer', 'output', 'tmpl',
        'template', 'llm_text', 'out_text', 'pub', 'ctl', 'summ', 'example', 'gold', 'ref', 'en'}
START = re.compile(r"^(The |Robot |Leg |Please |Also|Stopped|Driving|Moving|An? |It |In |During |Since |This |Heading |Watch |Caution|Attention|Battery|Arrived|Lift|Emergency)")


def looks(s):
    if not isinstance(s, str) or len(s) < 15 or len(s) > 400 or '\n' in s:
        return False
    if re.search(r'[가-힣{}<>\[\]=_]|https?:|\\', s) or not s.rstrip().endswith(('.', '!')):
        return False
    return bool(START.match(s)) and len(s.split()) >= 4 and re.search(r'\b(robot|leg|lift|path|stop|drive|driving|battery)\b', s, re.I)


def kind_of(d, s):
    k = (d or {}).get('kind') if isinstance(d, dict) else None
    if k in ('status',):
        return 'control'
    if k in ('leg_done', 'progress', 'leg_end', 'summary'):
        return 'summary'
    if k in ('estop', 'motor_fault', 'backup', 'obstacle_stop', 'start', 'arrive', 'lift', 'public'):
        return 'public'
    if k == 'control':
        return 'control'
    if re.match(r'^(Leg |The leg |This leg |In this leg|During this leg|Progress)', s) or ' leg ' in s:
        return 'summary'
    if re.search(r'please|keep away|watch out|step aside|stand clear|clear the path|step back', s, re.I):
        return 'public'
    return 'unknown'


def walk(o, parent, out, key=None):
    if isinstance(o, dict):
        if isinstance(o.get('data'), str) and o['data'].startswith('{'):
            try:
                walk(json.loads(o['data']), o, out)
            except ValueError:
                pass
        for k, v in o.items():
            walk(v, o, out, k)
    elif isinstance(o, list):
        for v in o:
            walk(v, parent, out, key)
    elif isinstance(o, str) and (key in KEYS or key is None) and looks(o):
        out.append((o.strip(), kind_of(parent, o)))


def main():
    pool = Counter()
    kinds = defaultdict(Counter)
    src = {}
    held = set()
    for dp, _, fs in os.walk(ROOT):
        if 'translate_ft3' in dp or '__pycache__' in dp:
            continue
        rel = os.path.relpath(dp, ROOT).replace('\\', '/')
        for f in fs:
            if not f.endswith(('.json', '.jsonl')):
                continue
            p = os.path.join(dp, f)
            if os.path.getsize(p) > 200e6:
                continue
            items = []
            try:
                if f.endswith('.jsonl'):
                    for line in open(p, encoding='utf-8', errors='replace'):
                        line = line.strip()
                        if line.startswith('{'):
                            try:
                                walk(json.loads(line), None, items)
                            except ValueError:
                                pass
                else:
                    walk(json.load(open(p, encoding='utf-8', errors='replace')), None, items)
            except (ValueError, UnicodeDecodeError, MemoryError):
                continue
            for s, k in items:
                pool[s] += 1
                kinds[s][k] += 1
                src.setdefault(s, rel + '/' + f)
                if rel.startswith(HELD):
                    held.add(s)
    os.makedirs(os.path.join(HERE, 'data'), exist_ok=True)
    rows = []
    for s, n in pool.most_common():
        kc = kinds[s]
        k = next((x for x, _ in kc.most_common() if x != 'unknown'), 'unknown')
        rows.append(dict(text=s, kind=k, n=n, src=src[s], held=s in held))
    with open(os.path.join(HERE, 'data', 'en_pool.jsonl'), 'w', encoding='utf-8', newline='\n') as fo:
        for r in rows:
            fo.write(json.dumps(r, ensure_ascii=False) + '\n')
    c = Counter((r['kind'], r['held']) for r in rows)
    print(len(rows), dict(c))


if __name__ == '__main__':
    main()
