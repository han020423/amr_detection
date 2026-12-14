"""영어 안내 ↔ 한국어 번역 검사(12/14, ft3). 노드 안 번역 검사와 학습 데이터 점검(experiments/voice_status/translate_ft3)이 같이 쓴다.
check(en, ko) → 문제 목록(비면 통과). 하나라도 걸리면 노드는 한국어 틀 문장을 낸다.
- 숫자: 영어와 한국어의 숫자 모음이 같아야 한다(순서 무관, two~thirty·twice·second~sixth 낱말도 센다. one·한은 대명사로도 써서 세지 않음).
- 낱말 규칙: ko_glossary.json terms(영어에 있으면 한국어에 꼭 있어야 함, 예: lift→리프트), forbid(나오면 안 되는 말, 예: 엘리베이터).
- 영어 남음: 허용(AMR·VLM·RPM·YOLO·AI·m, 밑줄 있는 노드 이름) 밖의 영어 낱말이 있으면 안 된다.
- 길이: 한국어 글자 수가 영어 글자 수의 0.25~1.2배.
"""
import json
import os
import re

G = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ko_glossary.json'), encoding='utf-8'))
NUM = re.compile(r'\d+(?:\.\d+)?')
WORDS = {'two': '2', 'three': '3', 'four': '4', 'five': '5', 'six': '6', 'seven': '7', 'eight': '8', 'nine': '9', 'ten': '10',
         'fifteen': '15', 'twenty': '20', 'thirty': '30', 'second': '2', 'third': '3', 'fourth': '4', 'fifth': '5', 'sixth': '6'}
KO_WORDS = {'두': '2', '세': '3', '네': '4', '다섯': '5', '여섯': '6', '일곱': '7', '여덟': '8', '아홉': '9', '열': '10'}


def nums_en(s):
    s = re.sub(r'(?<![\d.])0 (s|sec|seconds?) ago', 'just now', s.lower())  # "0 s ago" = 방금(12/14)
    out = NUM.findall(s)
    out += [WORDS[w] for w in re.findall(r'\b(two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty)\b', s)]
    out += [WORDS[w] for w in re.findall(r'\b(second|third|fourth|fifth|sixth)\b(?= (?:stop|time))', s)]
    out += ['2' for _ in re.findall(r'\btwice\b', s)]
    return sorted(out)


def nums_ko(s):
    s = re.sub(r'(?<![\d.])0초 전', '방금', s)
    out = NUM.findall(s)
    out += [KO_WORDS[w] for w in re.findall(r'(?<![가-힣])(두|세|네|다섯|여섯|일곱|여덟|아홉|열)(?= ?(?:번|명|곳|개|가지|대|군데))', s)]
    return sorted(out)


def english_left(ko):
    allowed = set(G['allowed_english'])
    s = re.sub(G['allowed_english_pattern'], '', ko)
    return [w for w in re.findall(r'[A-Za-z]+', s) if w not in allowed]


def check(en, ko):
    if not ko or not ko.strip():
        return ['빈 번역']
    p = []
    if nums_en(en) != nums_ko(ko):
        p.append('숫자 %s≠%s' % (nums_en(en), nums_ko(ko)))
    el = en.lower()
    for t, k in G['terms'].items():
        if re.search(r'\b' + re.escape(t.lower()), el) and k not in ko:
            p.append('낱말 %s→%s 없음' % (t, k))
    for t, bads in G['forbid'].items():
        if t == '*' or t in el:
            p += ['금지 ' + b for b in bads if b in ko]
    e = english_left(ko)
    if e:
        p.append('영어 ' + ','.join(e))
    r = len(ko) / max(1, len(en))
    if not .25 <= r <= 1.2:
        p.append('길이 %.2f' % r)
    return p
