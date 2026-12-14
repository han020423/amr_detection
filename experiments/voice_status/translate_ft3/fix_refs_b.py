"""정답 번역 표현 정리(12/14 사용자 확인 "ㅇㅇ 고쳐서 다시 학습하고 병합해", 표본 30에서 나온 것을 데이터 전체에):
1. "0초 전" → "방금"
2. 횟수를 세는 경고·오류: "모터 경고가 세 번 있습니다" → "모터 경고가 3건 있습니다" (모터 경고 N번 → N건)
3. "N초 전 시작된 앞의 사람 때문에 M초 멈춘 뒤 다시 출발했습니다" → "N초 전 앞사람 때문에 멈췄다가 M초 뒤 다시 출발했습니다"
4. 한 문장 안 이음말 반복: "있고 … 있고" → 뒤를 "있으며", "있으며 … 있으며" → 앞을 "있고"
실행: python fix_refs_b.py (data/ko_*.json 고쳐 씀, 바뀐 줄 수를 찍음)
"""
import json
import re
from pathlib import Path

D = Path(__file__).resolve().parent / 'data'
NUMW = {'한': '1', '두': '2', '세': '3', '네': '4', '다섯': '5'}


def fix(k):
    k = re.sub(r'(?<![\d.])0초 전에?', '방금', k)
    k = re.sub(r'(모터 경고(?:가|는|도)? ?)(\d+|한|두|세|네|다섯) ?번(?!째)', lambda m: m.group(1) + NUMW.get(m.group(2), m.group(2)) + '건', k)
    k = re.sub(r'(\d+)초 전 시작된 앞의 사람 때문에 (\d+)초 멈춘 뒤 다시 출발했습니다', r'\1초 전 앞사람 때문에 멈췄다가 \2초 뒤 다시 출발했습니다', k)
    k = re.sub(r'(\d+)초 전 시작된 앞의 (\S+) 때문에 (\d+)초 멈춘 뒤 다시 출발했습니다', r'\1초 전 앞의 \2 때문에 멈췄다가 \3초 뒤 다시 출발했습니다', k)
    out = []
    for seg in re.split(r'(?<=다\.) ', k):
        cons = re.findall(r'있(?:고|으며) ', seg)
        if len(cons) >= 2 and len(set(cons)) < len(cons):  # 같은 이음말이 두 번 넘으면 차례로 있고·있으며를 번갈아
            it = iter(['있고 ', '있으며 '] * 5)
            seg = re.sub(r'있(?:고|으며) ', lambda m: next(it), seg)
        out.append(seg)
    return ' '.join(out)


n = 0
for p in sorted(D.glob('ko_*.json')):
    ko = json.loads(p.read_text(encoding='utf-8'))
    for i, k in ko.items():
        f = fix(k)
        if f != k:
            n += 1
            ko[i] = f
    p.write_text(json.dumps(ko, ensure_ascii=False, indent=0) + '\n', encoding='utf-8', newline='\n')
print('바뀐 정답', n)
