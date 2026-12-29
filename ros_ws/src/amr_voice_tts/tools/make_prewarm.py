"""미리 만들 한국어 틀 문장 목록(config/prewarm_ko.txt)을 상태 안내 노드의 한국어 틀(ko.py + 엔진 templates)에서 뽑는다(12/15).
틀 문장이 바뀌면 다시 돌린다.  python3 tools/make_prewarm.py <amr_status_voice 패키지 폴더> <출력 txt> [--no-split]
주변 안내 틀: 비상정지·후진·출발·제자리 회전(12/16 map_)·도착·리프트(올림·내림·이상)·정지(사람·이름표·종류 모름 × 앞·뒤·안전 구역).
12/23 고장 주변 안내(관제 확정 원인 문장): 모터 고장 원인 모름(AMR-02는 고장 글 없음)·이상 동작 3가지(한쪽은 왼·오)·주행 고장 정지 3가지.
코드 번호·받은 고장 글이 들어가는 문장은 넣지 않음.
12/24 경고·오류 목록(config/warn_list_amr02.yaml)의 주변 오류 문장(장치 이름이 들어가는 줄은 뺌).
"""
import os
import sys

PKG = sys.argv[1]
sys.path.insert(0, PKG)
sys.path.insert(0, os.path.join(PKG, 'test'))
import ko_cases  # noqa: E402
from amr_status_voice import core, ko  # noqa: E402
ko.PUBLIC_SPLIT = '--no-split' not in sys.argv  # 12/18: AMR-01·02 설정 voice.ko_split=true와 같게 끊어 말하는 문장으로(끄려면 --no-split)

T = core.engine4.T
out = set()
for kind, kv in [('estop', dict(reason='estop', drive='stopped')), ('motor_fault', dict(motor_fault='fault', drive='stopped')),
                 ('backup', dict(recovery={'kind': 'backup', 'dist_m': None})), ('start', dict(drive='moving')), ('rotate', dict(drive='rotating')), ('cancel', dict(drive='canceled')), ('arrive', dict(drive='arrived')),
                 ('lift', dict(lift='raising', drive='lift')), ('lift', dict(lift='lowering', drive='lift')), ('lift', dict(lift='unknown'))]:
    f = ko_cases.base()
    f.update(kv)
    out.add(T.public(kind, f, 'ko'))
for kind, side in [('no_turn', None), ('one_side', 'left'), ('one_side', 'right'), ('spin', None)]:  # 12/23 모터 이상 동작
    f = ko_cases.base()
    f.update(drive='moving', motor_issue={'kind': kind, 'side': side})
    out.add(T.public('motor_abnormal', f, 'ko'))
for cause in ('rpm', 'velocity', 'exit'):  # 12/23 주행 중 고장 정지(원인 정해진 뒤)
    f = ko_cases.base()
    f.update(drive='stopped', fault={'t': 0.0, 'cause': cause})
    out.add(T.public('fault_stop', f, 'ko'))
for what in [None, 'person'] + list(ko.WHAT_KO):
    for d in ('front', 'rear'):
        f = ko_cases.base()
        f.update(drive='stopped', reason='obstacle_' + d, obstacle=ko_cases.ob(what, d))
        out.add(T.public('obstacle_stop', f, 'ko'))
f = ko_cases.base()
f.update(drive='stopped', reason='safety_stop', obstacle=None)
out.add(T.public('obstacle_stop', f, 'ko'))
# 12/18: 틀이 아닌 LLM(ft3 번역) 문장 중 AMR-02 조그 녹화(bag_1218_1405)에서 매번 나온 것 — 처음 한 번 합성 지연(1.4~2초)을 없앰
LLM_COMMON = ['로봇이 출발하니 길에서 비켜 주세요.', '앞에 장애물이 있어 멈췄습니다. 비켜 주세요.', '뒤에 장애물이 있어 멈췄습니다. 비켜 주세요.']
out.update(ko.public_ko(s) if ko.PUBLIC_SPLIT else s for s in LLM_COMMON)
# 12/24 경고·오류 목록(AMR-02)의 주변 오류 문장(표에 적은 한국어 그대로, 끊어 말하기 안 함)
from amr_status_voice import warn_list  # noqa: E402
out.update(warn_list.WarnList.load(warn_list.find_file('warn_list_amr02.yaml')).public_texts('ko'))
lines = sorted(out)
open(sys.argv[2], 'w', encoding='utf-8', newline='\n').write(
    '# 시작할 때 미리 만들어 둘 한국어 틀 문장(tools/make_prewarm.py가 만듦, 한 줄 한 문장)\n' + '\n'.join(lines) + '\n')
print(len(lines), '문장')
