"""사용자 확인용 정답 번역 표본 30쌍(12/14): 주변 8·관제 14·요약 8, 고르게(seed 30)."""
import json
import random
from pathlib import Path

import train_ft3

HERE = Path(__file__).resolve().parent
refs = train_ft3.load_refs()
r = random.Random(30)
pick = []
for kind, n in (('public', 8), ('control', 11), ('example', 3), ('summary', 8)):
    pool = [x for x in refs if x['kind'] == kind and len(x['text']) < 260]
    pick += [dict(x, kind='control' if kind == 'example' else kind) for x in r.sample(pool, n)]
name = {'public': '주변', 'control': '관제', 'summary': '요약'}
lines = ['# ft3 정답 번역 표본 30쌍 (12/14, 사용자 확인용)', '',
         '정답 1,132쌍(직접 씀) 중 무작위 30쌍. 낱말 규칙: lift→리프트, kiosk→키오스크, waypoint→경유지, final goal→최종 목적지, leg→구간,',
         'emergency stop→비상정지, motor fault→모터 오류, overcurrent→과전류 등(glossary.json). 숫자·단위는 영어와 같게(0.9m, 23%, 7초).', '',
         '| # | 종류 | 영어 | 한국어 정답 |', '|---|---|---|---|']
lines += [f"| {i} | {name[x['kind']]} | {x['text']} | {x['ref']} |" for i, x in enumerate(pick, 1)]
(HERE / 'SAMPLE30.md').write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')
print('\n'.join(lines))
