"""v18 부록 만들기: 직접 읽은 100개를 판별(R1·1.7B·4B·1.7B 세 문장)로 영어 + 한국어(Claude 번역, tr18.json) + 판정을 적는다.
    python appendix18.py → ../RESULT_20261203_v18_appendix.md
상황은 사실 글을 한국어로 줄여 적는다(ko_facts, 규칙으로 옮김).
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ana18 as A  # noqa: E402
from read18_judge import J, NOTE  # noqa: E402

TR = json.load(open(os.path.join(HERE, 'tr18.json'), encoding='utf-8'))
JK = {'o': '맞음', 'u': '애매', 'w': '틀림', 'f': '지어냄', 'b': '깨짐'}
COLS = [('R1', 'R1 규칙'), ('L17', '1.7B v15b'), ('L4', '4B v15b'), ('L17c', '1.7B 세 문장(v18c)')]
DRIVE = {'driving': '주행 중', 'stopped': '정지', 'idle': '대기', 'arrived': '도착', 'planning a path': '경로 계산 중',
         'lift operating': '리프트 동작 중', 'unknown': '모름'}
EV = [(r'stopped: obstacle ahead \((\w+)\), cleared after (\d+) s, robot started again', lambda m: f"앞 {ko_obj(m.group(1))} 때문에 정지, {m.group(2)}초 뒤 풀려 재출발"),
      (r'stopped: obstacle ahead \((\w+)\), not cleared yet \((\d+) s so far\)', lambda m: f"앞 {ko_obj(m.group(1))} 때문에 정지, 아직 안 풀림({m.group(2)}초째)"),
      (r'passed waypoint (\d+) of (\d+)', lambda m: f"경유지 {m.group(2)}개 중 {m.group(1)}번째 지남"),
      (r'drive request accepted', lambda m: '주행 요청 받음'), (r'new destination received', lambda m: '새 목적지 받음'),
      (r'sensors awake', lambda m: '센서 깨어남'), (r'started moving', lambda m: '출발'),
      (r'arrived at final goal', lambda m: '최종 목적지 도착'), (r'arrived \(route status or action succeeded\)', lambda m: '도착(경로 상태·동작 성공으로 판단)'),
      (r'lift raising', lambda m: '리프트 올리기 시작'), (r'lift lowering', lambda m: '리프트 내리기 시작'),
      (r'sensors asleep after arrival', lambda m: '도착 뒤 센서 잠듦'), (r'motor warnings (\d+)', lambda m: f"모터 경고 {m.group(1)}건"),
      (r'localization lost.*', lambda m: '위치 추정 잃음'), (r'localization regained', lambda m: '위치 추정 되찾음'),
      (r'(\w+) node went inactive', lambda m: f"{m.group(1)} 노드 꺼짐"), (r'(\w+) node active again', lambda m: f"{m.group(1)} 노드 다시 켜짐"),
      (r'battery low (\d+)%', lambda m: f"배터리 부족 {m.group(1)}%"), (r'battery critical (\d+)%', lambda m: f"배터리 위급 {m.group(1)}%")]
ANN = {'robot starts moving': '출발', 'robot arrived': '도착', 'stopped by a person or obstacle': '사람·장애물 때문에 정지', 'lift operation': '리프트 동작'}


def ko_obj(o):
    return {'person': '사람', 'kiosk': '키오스크'}.get(o, o)


def ko_facts(facts):
    out = []
    for l in facts.split('\n'):
        if ': ' not in l:
            continue
        k, v = l.split(': ', 1)
        if k == 'Drive state':
            if v.startswith('driving (assumed'):
                out.append('주행 중(추정: 정지 신호 풀림, 바퀴 속도·경로 상태 정보 없음)')
            elif v.startswith('waiting to start'):
                out.append('출발 대기(주행 요청 받음, 아직 안 움직임)')
            else:
                m = re.match(r'stopped for (\d+) s', v)
                out.append(f'{m.group(1)}초째 정지' if m else DRIVE.get(v, v))
        elif k == 'Stop reason':
            out.append('정지 원인: ' + {'obstacle ahead': '앞 장애물', 'cause unknown': '원인 모름'}.get(v, v))
        elif k == 'Obstacle':
            m = re.match(r'(ahead|behind) ([\d.]+) m \((\w+)\), type (\w+)', v)
            out.append(f"{'앞' if m and m.group(1) == 'ahead' else '뒤'} {m.group(2)}m 장애물({ko_obj(m.group(4))})" if m else '장애물: ' + v)
        elif k == 'Blocked for':
            out.append(f"{re.sub(r'[^0-9]', '', v.split()[0])}초 넘게 막힘")
        elif k == 'People nearby':
            m = re.match(r'(\d+)(?:, nearest ([\d.]+) m)?', v)
            out.append('주변 사람 모름' if 'unknown' in v else (f"주변 사람 {m.group(1)}명" + (f"(가장 가까운 {m.group(2)}m)" if m.group(2) else '')))
        elif k == 'Battery':
            m = re.match(r'(normal|low|critical), (\d+)%', v)
            out.append('배터리 모름' if v == 'unknown' else f"배터리 {({'normal': '정상', 'low': '부족', 'critical': '위급'})[m.group(1)]} {m.group(2)}%")
        elif k == 'Route':
            if v == 'none':
                out.append('경로 없음')
            else:
                left = re.search(r'about ([\d.]+) m left', v)
                wl = re.search(r'(\d+) of (\d+) waypoints left', v)
                wa = re.search(r'all (\d+) waypoints passed', v)
                s = '최종 목적지' + (f'까지 약 {left.group(1)}m' if left else '')
                if wl:
                    s += f', 경유지 {wl.group(2)}개 중 {wl.group(1)}개 남음'
                elif wa:
                    s += f', 경유지 {wa.group(1)}개 모두 지남'
                out.append(s)
        elif k == 'Localization' and v != 'TRACKING':
            out.append('위치 추정 모름' if v == 'unknown' else f'위치 추정 이상({v})')
        elif k == 'Lift':
            out.append('리프트 ' + {'lowered (resting down)': '내려가 쉼', 'raised (resting up)': '올라가 쉼', 'raising': '올라가는 중',
                                    'lowering': '내려가는 중', 'unknown': '모름'}.get(v, v))
        elif k == 'Sensors':
            out.append('도착 뒤 센서 잠듦')
        elif k == 'Faults' and v != 'none':
            out.append('고장: ' + v.replace('motor warnings', '모터 경고').replace('collision_monitor node down', 'collision_monitor 노드 꺼짐'))
        elif k.startswith('Event '):
            m = re.match(r'Event (\d+) (s|min) ago', k)
            t = next((fn(mm) for pat, fn in EV for mm in [re.match(pat, v)] if mm), v)
            out.append(f"{m.group(1)}{'초' if m.group(2) == 's' else '분'} 전 {t}")
        elif k == 'Announcement for people nearby' and not v.startswith('none'):
            out.append('주변 안내: ' + ANN.get(v, v))
    return ' / '.join(out)


def main():
    pick, byf, F = A.items()
    runs = {tag: {(r['run'], r['t_run']): r for n in names for r in A.load(n) if r['kind'] == 'status'} for tag, names in A.RUNS.items()}
    L = ['# 상태 안내 v18 부록 — 직접 읽은 100개(영어·한국어·판정)', '',
         '- 읽은 항목: 처음 보는 줄 중 중요한 것(주행 상태 모름·추정 주행·모터 경고·30초 넘게 막힘·키오스크·위치 잃음·노드 꺼짐)이 든 사실 글 40개 + 나머지에서 무작위 60개(씨앗 18).',
         '- 판정: 맞음 / 애매 / 틀림 / 지어냄 / 깨짐(R1에서 문장이 깨지거나 사건 글이 그대로 붙음). LLM은 LLM이 낸 문장으로 판정하고, 검사에 걸려 틀 문장이 나갔으면 "막힘"으로 적었다.',
         '- 한국어는 모두 Claude 번역. 괄호 안은 번역에 붙인 설명(틀린 곳 등).', '']
    for i, fk in enumerate(pick):
        k = byf[fk][0]
        L.append(f"## {i}. {k[0]}{' (드문 경우)' if A.P.rare(fk[0]) else ''}{' — 같은 사실 글 ' + str(len(byf[fk])) + '번' if len(byf[fk]) > 1 else ''}")
        L.append(f"- 상황: {ko_facts(fk[0])}")
        L.append('')
        L.append('| 판 | 영어 | 한국어(Claude 번역) | 판정 |')
        L.append('|---|---|---|---|')
        for ci, (tag, label) in enumerate(COLS):
            if tag == 'R1':
                t, shown = A.R1.control(fk[0]), True
            else:
                r = runs[tag][k]
                t, shown = r.get('control'), bool(r.get('check_control_ok'))
            j = JK[J[i][ci]] + ('' if shown else ' · 막힘(틀 문장 나감)')
            L.append(f"| {label} | {t} | {TR.get(t, '')} | {j} |")
        if i in NOTE:
            L.append('')
            L.append(f'- 메모: {NOTE[i]}')
        L.append('')
    open(os.path.join(HERE, '..', 'RESULT_20261203_v18_appendix.md'), 'w', encoding='utf-8').write('\n'.join(L) + '\n')
    print('ok', len(pick))


if __name__ == '__main__':
    main()
