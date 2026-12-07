"""v23: v22 위에
 B′ = v22 B(④+①)에서 재출발 사건 문장을 숫자가 덜 헷갈리게 바꿈(WORD) + 요약 예시에 배터리 줄 없는 예시 더함(bench23).
   v22 문장 "It stopped 17 s ago because of a person ahead and started again after 4 s." 은 "a 17 s stop"으로 잘못 읽혔다.
   (사건 시각 17 s ago는 정지가 시작된 때다. 정지가 끝난 때가 아니다.)
   w1: "It started again after a 4 s stop for a person ahead; that stop began 17 s ago."
   w2: "It started again after a 4 s stop for a person ahead."  (시각을 빼고, 가장 최근 것만 남김)
 옵션(B′ 위에 하나씩):
   ⑦ 'g'  숫자 제한 생성: 관제 출력에 사실 글에 있는 숫자만 나오게 정규식으로 묶음(Edge-LLM guided_decoding regex).
   ⑧ 's'  지시문 줄이기: 규칙 10개 → 6개, 빠진 규칙은 고정 예시 하나(원인 모름 + 모터 경고)로.
   ⑨ 't'  문장 하나씩 따로: 관제를 두 번 부름(① 상태·원인 한 문장, ② 남은 것 중 가장 중요한 한 문장 또는 NONE).
   ⑩ 'n'  바뀐 점 알려 주기: 같은 운행의 직전 요청과 비교해 바뀐 것을 "★ New since the last message: …" 줄로 맨 앞에 붙임.
방법 이름: 'A'(v22 A 그대로), 'B'(v22 B 그대로), 'P'(B′), 'P'+옵션 글자(예 'Pg', 'Psn').
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v22'))
import prompts22 as P22  # noqa: E402
P20, P15, P12 = P22.P20, P22.P15, P22.P12
STAR = P22.STAR

WORD = 'w1'
RESTART = re.compile(r'^(★ )?It stopped (\d+) s ago because of (.+?) ahead and started again after (\d+) s\.$')


def rew_lines(lines, word=None):
    """문장형 사실 줄 목록에서 재출발 문장 표현만 바꿈."""
    word = word or WORD
    hits = [i for i, l in enumerate(lines) if RESTART.match(l)]
    star_any = any(RESTART.match(lines[i]).group(1) for i in hits)
    out = []
    for i, l in enumerate(lines):
        m = RESTART.match(l)
        if not m or word not in ('w1', 'w2'):
            out.append(l)
            continue
        st, ago, what, dur = m.group(1) or '', m.group(2), m.group(3), m.group(4)
        if word == 'w1':
            out.append(f'{st}It started again after a {dur} s stop for {what} ahead; that stop began {ago} s ago.')
        elif i == hits[-1]:  # w2: 가장 최근 재출발만 남김(사건 줄은 오래된 것부터), ★은 하나라도 있었으면 붙임
            out.append(f'{STAR if star_any else ""}It started again after a {dur} s stop for {what} ahead.')
    return out


def rew_text(text, word=None):
    return '\n'.join(rew_lines(text.split('\n'), word))


def facts23(facts, word=None):
    return rew_text(P22.facts22(facts), word)


# ---------- ⑩ 바뀐 점 ----------
def _fields(facts):
    f = P15.facts15(facts)
    g = lambda k: (re.search(rf'^{k}: (.*)$', f, re.M) or [None, None])[1]  # noqa: E731
    st = g('Drive state') or ''
    drive = ('stopped' if st.startswith('stopped') else 'driving' if st.startswith('driving') else st.split(' (')[0])
    bat = g('Battery') or ''
    lvl = (re.search(r'\((low|critical|normal)\)', bat) or [None, 'unknown' if 'unknown' in bat else None])[1]
    ob = g('Obstacle')
    return {'drive': drive, 'bat': lvl, 'batpct': (re.search(r'(\d+)%', bat) or [None, None])[1], 'blocked': bool(g('Blocked for')),
            'loc': (g('Localization') if (g('Localization') or 'TRACKING') not in ('TRACKING', 'unknown') else None), 'lift': g('Lift'),
            'faults': (g('Faults') if (g('Faults') or 'none') != 'none' else None), 'ob': (re.search(r'type (\w+)', ob or '') or [None, None])[1]}


DRIVE_WORD = {'stopped': 'stopped', 'driving': 'driving', 'idle': 'idle', 'arrived': 'arrived', 'planning a path': 'planning a path',
              'lift in operation': 'not driving while the lift operates', 'unknown': 'in an unknown drive state'}


def changes(prev, cur):
    """직전 요청 사실 글(prev)과 지금(cur)을 비교한 바뀐 점 문장 목록(규칙)."""
    if prev is None:
        return []
    a, b = _fields(prev), _fields(cur)
    out = []
    if a['drive'] != b['drive'] and b['drive']:
        out.append(f"the drive state changed from {DRIVE_WORD.get(a['drive'], a['drive'])} to {DRIVE_WORD.get(b['drive'], b['drive'])}")
    if b['blocked'] and not a['blocked']:
        out.append('the stop has now lasted over 30 s')
    if a['bat'] != b['bat'] and b['bat'] in ('low', 'critical'):
        out.append(f"the battery became {b['bat']} ({b['batpct']}%)")
    if b['loc'] and not a['loc']:
        out.append('localization was lost')
    if a['loc'] and not b['loc']:
        out.append('localization is back')
    if b['faults'] and b['faults'] != a['faults'] and not (b['faults'] or '').startswith('localization'):
        out.append(f"new fault: {b['faults']}")
    if a['faults'] and not b['faults'] and not a['faults'].startswith('localization'):
        out.append('the fault is gone')
    if a['lift'] != b['lift'] and b['lift'] and a['lift'] is not None:
        out.append(f"the lift is now {b['lift'].replace(', resting', '')}")
    if b['ob'] and not a['ob'] and b['drive'] == 'driving':
        out.append(f"a {b['ob'] if b['ob'] != 'unknown' else 'obstacle'} is now ahead")
    return out


def new_line(prev, cur):
    ch = changes(prev, cur)
    return (STAR + 'New since the last message: ' + '; '.join(ch) + '.') if ch else None


RULE_N = ('If [Facts] has a line starting with "New since the last message", say that change first, in your own words. '
          'If there is no such line, do not say that anything changed.')

# ---------- ⑧ 짧은 지시문 ----------
SYS_SHORT = '''You write short status messages for the control room of a logistics AMR (autonomous mobile robot). Use only what is in [Facts].
Rules
1. Write at most two complete sentences, never a list or labels like "Battery: 80%.". Put the current state and its cause first.
2. The lines marked ★ must be in your sentences. Add other lines only if they still fit.
3. Never add a number, cause, place or plan that is not in [Facts]. Copy numbers and "ago" times exactly; do not turn "N s ago" into a duration.
4. If the battery is low or critical, write that word with the percent ("The battery is low at 27%."). If there is no battery line, do not mention the battery.
5. Mention the lift or waypoints only if [Facts] has them, exactly as written (up stays up, down stays down; never write "lifting").
6. Output only the control sentences, nothing else.'''
SHOT_SHORT = ['[Facts]\n★ The robot has stopped, and the cause is unknown.\n★ There are 3 motor warnings, the last reported 12 s ago.\nThe battery is normal at 64%.\nThe final goal is about 25 m away.',
              'The robot has stopped and the cause is unknown, with about 25 m left to the final goal. There are 3 motor warnings, the last reported 12 s ago.']

# ---------- ⑨ 두 번 부르기 ----------
RULE4_OLD = '4. At most two sentences for the control room, never a third:'
SYS_T1_RULE4 = ('4. Write exactly one sentence: the current state, its cause, and the most important numbers. '
                'Mention past events only if they explain the current state.')
SYS_T2 = '''You add one sentence to a status message for the control room of a logistics AMR (autonomous mobile robot). Use only what is in [Facts].
You get [Facts] and [First sentence], which is already written.
Rules
1. Write exactly one complete sentence with the most important fact from [Facts] that [First sentence] does not already say. Lines marked ★ come first.
2. Never repeat what [First sentence] says. Never add a number, cause, place or plan that is not in [Facts]. Copy numbers and "ago" times exactly.
3. If the battery is low or critical, write that word with the percent. If there is no battery line, do not mention the battery.
4. Mention the lift or waypoints only if [Facts] has them, exactly as written; never write "lifting".
5. If nothing important is left, output only NONE.
6. Output only the sentence (or NONE), nothing else.'''


def split2(answer):
    s = [x.strip() for x in re.split(r'(?<=[.!?])\s+', answer.strip()) if x.strip()]
    return (s[0] if s else ''), (' '.join(s[1:]) if len(s) > 1 else 'NONE')


# ---------- ⑦ 숫자 제한 ----------
NUM = re.compile(r'\d+(?:\.\d+)?')


def num_regex(facts_text):
    nums = sorted(set(NUM.findall(facts_text)), key=lambda x: (-len(x), x))
    if not nums:
        return r'[^0-9\n]*'
    alt = '|'.join(re.escape(n) for n in nums)
    return rf'([^0-9\n]|({alt})[^0-9\n])*({alt})?'


# ---------- 짜 맞추기 ----------
def opts_of(method):
    return set(method[1:]) if method.startswith('P') else set()


def sys_c(method):
    o = opts_of(method)
    if 's' in o:
        s = SYS_SHORT
        if 'n' in o:
            s = s.replace('\n6. Output only', '\n6. ' + RULE_N + '\n7. Output only')
        return s
    s = P22.sys_c('B')
    if 'n' in o:
        s = s.replace('\n10. Output only', '\n10. ' + RULE_N + '\n11. Output only')
    if 't' in o:
        assert RULE4_OLD in s
        s = re.sub(r'4\. At most two sentences for the control room, never a third:[^\n]*', SYS_T1_RULE4, s)
        s = s.replace('Join the most important facts into at most two sentences of your own', 'Join the most important facts into one sentence of your own')
        s = s.replace('Add other lines only if they still fit in two sentences.', 'Put the ★ lines about the current state and its cause in this sentence.')
    return s


def shots_c(method, facts):
    """(사실 글 문장형, 답) 예시. B·P는 고정 4 + 골라 넣기 2, A는 고정 4."""
    word = None if method in ('A', 'B') else WORD
    rw = (lambda t: t) if word is None else (lambda t: rew_text(t, word))
    shots = [[rw(u), a] for u, a in P22.fixed_shots('B')]
    if 's' in opts_of(method):
        shots.append(SHOT_SHORT)
    if method != 'A':
        for e in P22.pick(facts):
            shots.append(['[Facts]\n' + rw(P22.facts22(e['facts'])), e['answer']])
    return shots


def user_c(method, facts, prev=None):
    word = None if method in ('A', 'B') else WORD
    t = P22.facts22(facts) if word is None else facts23(facts, word)
    if 'n' in opts_of(method):
        nl = new_line(prev, facts)
        if nl:
            t = nl + '\n' + t
    return '[Facts]\n' + t


def build(method, facts, purpose, prev=None):
    """[(이름, 지시문, 사용자 글, 예시, 최대 토큰, guided)]. ⑨는 'control'(첫 문장)만 여기서, 둘째는 bench가 만듦."""
    out = []
    for name, sys_, user, shots, mt in P15.build('v15b', facts, purpose):
        g = None
        if name == 'control':
            sys_, user, shots = sys_c(method), user_c(method, facts, prev), shots_c(method, facts)
            o = opts_of(method)
            if 't' in o:
                shots = [[u, split2(a)[0]] for u, a in shots]
            if 'n' in o:  # 예시에는 New 줄이 없으니 그대로(규칙만)
                pass
            if 'g' in o:
                g = {'regex': num_regex(user)}
        out.append((name, sys_, user, shots, mt, g))
    return out


def build_t2(method, facts, user, first):
    """⑨ 둘째 부름."""
    shots = []
    for u, a in shots_c(method, facts):
        s1, s2 = split2(a)
        shots.append([u + '\n[First sentence]\n' + s1, s2])
    return SYS_T2, user + '\n[First sentence]\n' + first, shots, 80


def parse(method, outs):
    return P15.parse('v15b', outs)
