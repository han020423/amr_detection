"""판정용 표본: 나간 관제 LLM 문장 N개(고정 씨앗)와 그때 사실 글. python sample_ctl.py <node_runs.jsonl> [N] [--until 노드t]"""
import json
import random
import sys

a = sys.argv[1:]
n = int(a[1]) if len(a) > 1 and not a[1].startswith('--') else 40
until = float(a[a.index('--until') + 1]) if '--until' in a else 1e9
r = [json.loads(l) for l in open(a[0], encoding='utf-8')][-1]
L = r['llm']
S = [s for s in r['status'] if s['mode'] == 'llm' and s.get('llm_idx') is not None and s['t'] <= until]
random.seed(7)
for s in sorted(random.sample(S, min(n, len(S))), key=lambda s: s['t']):
    f = L[s['llm_idx']]['facts'].split('\n')
    keep = [l for l in f if not l.startswith(('Localization', 'Location', 'Announcement'))]
    ev = [l for l in keep if l.startswith('Event')][-3:]
    print(f"## t={s['t']} | {s['text']}\n   " + ' / '.join([l for l in keep if not l.startswith('Event')] + ev))
