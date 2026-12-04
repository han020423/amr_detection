"""v21 R1+판(공정 비교용 규칙 문장): v17 R1 문장 뒤에 aug21 새 줄을 규칙으로 붙인다. 다듬기 표본(T21A·T21B)만 보고 만들었다.
  YOLO: "YOLO sees …."(사람 말고 다른 물체나 등록 물체가 있을 때만; 사람 수·거리는 R1이 이미 말함)
  VLM: "Camera (VLM, N s ago): <4B 글 그대로>"
  같은 곳 정지: "This is stop number N at this spot in the last 10 min."
  정지 누적: "It has stopped for S s over N stops in the last 10 min."
  배터리 추세: "Battery: P0% M min ago, P1% now (about R% per min)."
  사건 사슬: "Recent events: a 41 s ago, b 30 s ago, c 9 s ago."
요약: R1 요약 + "It stopped N times at the same spot." + "Camera: <4B 글>."
"""
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v17'))
import rule17 as R  # noqa: E402


def get(facts, key):
    m = re.search(rf'^{re.escape(key)}[^:]*: (.*)$', facts, re.M)
    return m.group(1) if m else None


def control(facts_aug):
    s = R.control(facts_aug)
    add = []
    y = get(facts_aug, 'Seen now (YOLO)')
    if y and re.search(r'pallet|cart|registered', y):
        add.append(f'YOLO sees {y}.')
    v = re.search(r'^Camera description \(VLM, (\d+) s ago\): (.*)$', facts_aug, re.M)
    if v:
        add.append(f'Camera (VLM, {v.group(1)} s ago): {v.group(2)}')
    r = re.search(r'^Stops at this same spot: (\d+) in the last 10 min', facts_aug, re.M)
    if r and get(facts_aug, 'Drive state').startswith('stopped'):
        add.append(f'This is stop number {r.group(1)} at this spot in the last 10 min.')
    st = re.search(r'^Stopped time in the last 10 min: (\d+) s over (\d+) stops', facts_aug, re.M)
    if st:
        add.append(f'It has stopped for {st.group(1)} s over {st.group(2)} stops in the last 10 min.')
    b = get(facts_aug, 'Battery trend')
    if b:
        add.append(f'Battery: {b}.')
    c = get(facts_aug, 'Recent events')
    if c:
        add.append('Recent events: ' + c.replace(' → ', ', ') + '.')
    return ' '.join([s] + add)


def summary(lines):
    s = R.summary([l for l in lines if not l.startswith(('Repeated stops', 'Main blocking cause'))])
    for l in lines:
        m = re.match(r'Repeated stops at one spot \(within 2 m, last 10 min\): (\d+)', l)
        if m:
            s += f' It stopped {m.group(1)} times at the same spot in the last 10 min.'
        m = re.match(r'Main blocking cause seen by camera \(VLM\): (.*)$', l)
        if m:
            s += f' Camera: {m.group(1)}'
    return s


if __name__ == '__main__':
    import aug21 as A
    st, su = A.build('tune')
    for k, x in st:
        if x['new']:
            print(k, x['t_start'], x['new'], '|', control(x['facts_aug']))
    for k, m in su:
        print('SUM', k, m['t'], '|', summary(m['facts_aug']))
