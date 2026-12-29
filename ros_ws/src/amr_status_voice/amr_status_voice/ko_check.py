"""영어 안내 ↔ 한국어 번역 검사(12/14, ft3). 노드 안 번역 검사와 학습 데이터 점검(experiments/voice_status/translate_ft3)이 같이 쓴다.
check(en, ko) → 문제 목록(비면 통과). 하나라도 걸리면 노드는 한국어 틀 문장을 낸다.
- 숫자: 영어와 한국어의 숫자 모음이 같아야 한다(순서 무관, two~thirty·twice·second~sixth 낱말도 센다. one·한은 대명사로도 써서 세지 않음).
- 낱말 규칙: ko_glossary.json terms(영어에 있으면 한국어에 꼭 있어야 함, 예: lift→리프트), forbid(나오면 안 되는 말, 예: 엘리베이터).
- 영어 남음: 허용(AMR·VLM·RPM·YOLO·AI·m, 밑줄 있는 노드 이름) 밖의 영어 낱말이 있으면 안 된다.
- 길이: 한국어 글자 수가 영어 글자 수의 0.25~1.2배.
- 모터(12/22 ft4, 영어에 wheel·motor가 있을 때만): "is/are not turning" → "돌지 않"·"회전하지 않", "without a drive command" → "명령이 없"·"명령 없이",
  "although/despite … drive command" → "명령"이 있고 "명령이 없"이 없을 것(반대 뜻 번역 잡기), left·right ↔ 왼쪽·오른쪽이 같을 것.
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
    p += motor(en, ko)
    r = len(ko) / max(1, len(en))
    if not .25 <= r <= 1.2:
        p.append('길이 %.2f' % r)
    return p


NOT_TURN_EN = re.compile(r"\b(is|are)\s+not\s+(turning|rotating)\b")
NO_CMD_EN = re.compile(r"\bwithout\s+(a\s+|any\s+)?(drive\s+)?command|\bno drive command|\bthere is no (drive )?command")
CMD_EN = re.compile(r"\b(although|even though|despite|though)\s+(there is\s+)?(a\s+|the\s+)?(drive\s+)?command|\bdrive command is active|\bthere is a drive command")
NO_CMD_KO = re.compile(r"명령이? ?없|명령 없이|켜지지 않")
MOTOR_FACTS = [(r"stopped responding|not responding|stopped answering", r"응답", '응답 끊김'), (r"\bemcy\b|emergency message", r"EMCY|비상", 'EMCY'),
               (r"being enabled", r"켜", '켜는 중'), (r"wheels? (is |are )?(still |kept )?(turning|spinning|rotating)\b(?! (normally|while))|started (turning|spinning)",
                                                    r"돌|회전", '바퀴 돎'), (r"backed up|backlog", r"밀", '통신 밀림'), (r"could not be confirmed", r"확인", '확인 안 됨')]
SIDE_FALSE = re.compile(r"\bright (before|after|away|now|here|there)\b|\ball right\b")


def motor(en, ko):
    """12/22 모터 사건 문장 검사(반대 뜻·쪽 바뀜). 영어에 wheel·motor가 없으면 빈 목록."""
    el = en.lower()
    if not re.search(r"\b(wheels?|motors?)\b", el):
        return []
    p = []
    if NOT_TURN_EN.search(el) and not re.search(r"돌지 않|회전하지 않", ko):
        p.append('모터 돌지 않음 없음')
    no_cmd, cmd = bool(NO_CMD_EN.search(el)), bool(CMD_EN.search(el))
    if no_cmd and not NO_CMD_KO.search(ko):
        p.append('모터 명령 없음 없음')
    if cmd and not no_cmd and ('명령' not in ko or NO_CMD_KO.search(ko)):
        p.append('모터 명령 있음 뒤바뀜')
    for e_, k_, name in MOTOR_FACTS:  # 확정 사실(응답 끊김·EMCY·켜는 중 고장·통신 밀림·확인 안 됨)이 번역에서 빠지면 걸림
        if re.search(e_, el) and not re.search(k_, ko):
            p.append('모터 사실 %s 없음' % name)
    el2 = SIDE_FALSE.sub(' ', el)
    for e_, k_ in (('left', '왼쪽'), ('right', '오른쪽')):  # "2 waypoints left"(남음)는 쪽이 아님 → 바퀴·모터·쪽 앞이나 "on/to the"만 봄
        side = re.search(r"\b" + e_ + r"\s+(wheel|motor|side)|\b(on|to) the " + e_ + r"\b", el2)
        if side and k_ not in ko:
            p.append('모터 쪽 %s 없음' % e_)
        elif k_ in ko and not re.search(r"\b" + e_ + r"\b", el2):
            p.append('모터 쪽 %s 더함' % e_)
    return p
