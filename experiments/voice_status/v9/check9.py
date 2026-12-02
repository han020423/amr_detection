"""v9: 검사 오판 2가지 고침(2026-12-02). 지시문·사실 글·규칙은 v8 그대로, 검사 코드만.

1 "사실에 없는 사람"(v2 state_errors 'mentions a person (none in facts)')
  지금 주변 사람이 0이어도, 사실 글 사건 줄에 사람 정지("(person)")가 있고 문장이 그것을 지난 일로 말하면 통과.
  지금 사람이 있다고 말하면(현재형 "a person is ahead" 등) 계속 탈락.
2 "리프트 동작 중이라 함"(v4 extra_errors 'says lift operating')
  lift와 동작 말이 붙어 있을 때만 리프트 동작으로 본다("lift is moving/raising/lowering", "raising/lowering the lift", "lift operation").
  "The lift is lowered and the robot has been moving"은 통과.

이 파일을 import하면 v2 writer.state_errors와 v4 writer4.extra_errors를 감싼다(원본 결과에서 위 두 오판만 뺀다).
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v8'))
import engine8  # noqa: E402,F401  (v8 엔진·지시문)
import writer4 as W  # noqa: E402

W2 = W.W2

PERSON = re.compile(r'\b(person|persons|people|someone|pedestrian)\b', re.I)
# 지금 사람이 있다는 말(현재형): 이런 말이 있으면 사건 줄에 사람이 있어도 탈락
PRESENT = re.compile(r'\b(a |the |one |two )?(person|persons|people|someone|pedestrian)s? (is|are|remains?|stands?|standing|blocks?|blocking)\b'
                     r'|\bthere (is|are) (a |one |two |some )?(person|people|someone|pedestrian)', re.I)
# 지난 일로 말하는 표지
PAST = re.compile(r'\b(stopped|stopping|was|were|had|previously|earlier|ago|after|cleared|resumed|before)\b', re.I)
LIFT_ACTIVE = re.compile(r'\blift (is |was |has been )?(currently |now |still )?(operating|moving|working|raising|lowering|going (up|down)|in operation|in progress)\b'
                         r'|\b(raising|lowering|operating|moving|lifting) (the |its )?lift\b|\blift operation\b|\blifting\b', re.I)


def person_ok(text, facts):
    """사람 말이 사건 줄의 지난 사람 정지를 가리키면 True."""
    if not re.search(r'^Event .*\(person\)', facts, re.M):
        return False
    if PRESENT.search(text):
        return False
    sents = [s for s in W2.sentences(text) if PERSON.search(s)]
    return bool(sents) and all(PAST.search(s) for s in sents)


_state_errors = W2.state_errors


def state_errors9(text, f, facts, purpose):
    bad = _state_errors(text, f, facts, purpose)
    if 'mentions a person (none in facts)' in bad and person_ok(text, facts):
        bad = [b for b in bad if b != 'mentions a person (none in facts)']
    return bad


_extra_errors = W.extra_errors


def extra_errors9(text, f, facts, who, purpose):
    bad = _extra_errors(text, f, facts, who, purpose)
    return [b for b in bad if not (b.startswith('says lift operating') and not LIFT_ACTIVE.search(text))]


W2.state_errors = state_errors9
W.extra_errors = extra_errors9
