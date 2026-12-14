"""ft2·ft3 평가표(12/14): results/heldout_eval.jsonl(+fresh_eval.jsonl)과 내 판단(results/judge.json: {"held:<id>"|"fresh:<id>": [판정, 메모]})으로
results/REVIEW.md를 만든다. 판정: 좋음 | 어색(뜻은 맞음) | 뜻 틀림 | 검사→틀(검사에 걸려 노드가 틀 문장을 냄).
"""
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
R = HERE / 'results'
judge = json.loads((R / 'judge.json').read_text(encoding='utf-8')) if (R / 'judge.json').exists() else {}
summ = json.loads((R / 'summary.json').read_text(encoding='utf-8'))


def table(name, path, tag):
    rows = [json.loads(l) for l in open(path, encoding='utf-8')]
    c = Counter()
    out = [f'## {name} ({len(rows)}문장)', '', '| # | 영어 원문 | ft2 | ft3 | ft3 판단 |', '|---|---|---|---|---|']
    for r in rows:
        if r['ft3_check']:
            j, m = '검사→틀', '; '.join(r['ft3_check'])
        else:
            j, m = judge.get(f"{tag}:{r['id']}", ['좋음', ''])
        c[j] += 1
        f2 = r['ft2'] + (' ⚠' + '; '.join(r['ft2_check']) if r['ft2_check'] else '')
        out.append(f"| {r['id']} | {r['text']} | {f2} | {r['ft3']} | {j}{(' — ' + m) if m else ''} |")
    return out, c, len(rows)


lines = ['# ft2 vs ft3 상태 안내 번역 평가 (12/14)', '']
parts = [('평가용: 12/09 0.27.0 테스트 문장(학습에 안 씀, 숫자만 다른 모양도 뺌)', R / 'heldout_eval.jsonl', 'held')]
if (R / 'fresh_eval.jsonl').exists():
    parts.append(('새 시험: 1차에서 틀린 종류의 다른 기록 문장(학습에 안 씀)', R / 'fresh_eval.jsonl', 'fresh'))
body, heads = [], []
for name, p, tag in parts:
    t, c, n = table(name, p, tag)
    body += t + ['']
    heads.append(f"- {name}: 좋음 {c['좋음']}, 어색 {c['어색(뜻은 맞음)']}, 뜻 틀림 {c['뜻 틀림']} ({c['뜻 틀림'] / n * 100:.1f}%), 검사→틀 {c['검사→틀']}")
e = summ['eval']
lines += heads + ['',
                  f"- 자동 검사 걸림(평가용): ft2 {e['ft2']['check_fail']} (숫자 {e['ft2']['num_fail']}, 낱말 {e['ft2']['term_fail']}), ft3 {e['ft3']['check_fail']} (숫자 {e['ft3']['num_fail']}, 낱말 {e['ft3']['term_fail']})",
                  f"- 문장당 시간(스레드 2, 개발 PC): ft2 평균 {e['ft2']['ms']['mean']} ms(p95 {e['ft2']['ms']['p95']}), ft3 평균 {e['ft3']['ms']['mean']} ms(p95 {e['ft3']['ms']['p95']})",
                  f"- 학습 {summ['train']}쌍, dev {summ['dev']}, 체크포인트 {summ['best']}", ''] + body
(R / 'REVIEW.md').write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')
print('\n'.join(lines[:8]))
