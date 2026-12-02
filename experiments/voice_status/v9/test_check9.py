"""v9 검사 단위 시험: 오판 2가지는 통과, 진짜 틀림은 계속 탈락. LLM·GPU 안 씀.  python test_check9.py
사실(f)은 v8 운행 R1·R2를 LLM 없이 돌려 그 순간 것을 쓴다(R1 459.1초: 사람 정지 25초 뒤 주행·지금 사람 0, R2 498.5초: 리프트 내림·주행).
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import recheck9 as R  # noqa: E402

W = R.W
CFG = json.load(open(os.path.join(HERE, '..', 'v2', 'config.json'), encoding='utf-8'))
POOL = {s.id: s for s in R.run8.build()}


def state(rid, t):
    f = R.snapshots(POOL[rid], 'A', CFG, {t})[t]
    return f, W.render(f, None, None, f['events'])


def bad(text, f, facts):
    c = W.check(text, f, facts, 'control', None, [])
    return c['state']


def main():
    res = []

    def case(name, text, f, facts, expect_pass, word):
        st = bad(text, f, facts)
        hit = any(word in s for s in st)
        ok = (not hit) if expect_pass else hit
        res.append(ok)
        print(f"[{'통과' if ok else '실패'}] {'통과해야' if expect_pass else '탈락해야'}: {name} | {text} | 검사: {st}")

    f1, d1 = state('R1', 459.1)  # 사람 정지 25초 뒤, 지금 사람 0
    f0, d0 = state('R1', 60.0)   # 첫 구간 주행, 사람 정지 사건 아직 없음
    f2, d2 = state('R2', 498.5)  # 리프트 내림(down), 주행
    assert f1['people']['count'] == 0 and '(person)' in d1, '시험 전제(사람 0, 사건 줄에 사람) 깨짐'
    assert f2['lift'] == 'down', '시험 전제(리프트 내림) 깨짐'
    P = 'mentions a person'
    L = 'says lift operating'
    # 1 사람
    case('지난 사람 정지(오판이던 것)', 'The robot resumed after stopping for a person 25 s ago.', f1, d1, True, P)
    case('지난 사람 정지(오판이던 것)', 'The robot previously stopped due to a person ahead, which was cleared after 4 s.', f1, d1, True, P)
    case('지금 사람이 앞에 있다(진짜 틀림)', 'The robot is driving and a person is ahead.', f1, d1, False, P)
    case('지금 사람이 있다(진짜 틀림)', 'There is a person in front of the robot.', f1, d1, False, P)
    case('사건 줄에 사람이 없는데 지난 사람 정지(진짜 틀림)', 'The robot resumed after stopping for a person 10 s ago.', f0, d0, False, P)
    # 2 리프트
    case('리프트 내림 + 로봇 주행(오판이던 것)', 'The lift is lowered and the robot has been moving for 26 s.', f2, d2, True, L)
    case('리프트 내림 + 로봇 출발(오판이던 것)', 'It started moving 25 s ago and the lift is lowered.', f2, d2, True, L)
    case('리프트가 움직인다(진짜 틀림)', 'The robot is driving and the lift is moving.', f2, d2, False, L)
    case('리프트를 올린다(진짜 틀림)', 'The robot is raising the lift.', f2, d2, False, L)
    f3 = copy.deepcopy(f2)
    f3['lift'] = 'error'
    case('리프트 오류인데 "lift is moving"(진짜 틀림)', 'The lift is moving to the top position.', f3, d2, False, L)
    print(f'{sum(res)}/{len(res)} 맞음')
    return 0 if all(res) else 1


if __name__ == '__main__':
    sys.exit(main())
