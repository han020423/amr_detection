"""미리 만들 한국어 틀 문장 목록(config/prewarm_ko.txt)을 상태 안내 노드의 한국어 틀(ko.py + 엔진 templates)에서 뽑는다(12/15).
틀 문장이 바뀌면 다시 돌린다.  python3 tools/make_prewarm.py <amr_status_voice 패키지 폴더> <출력 txt> [--no-split]
주변 안내 틀: 비상정지·모터 오류·후진·출발·제자리 회전(12/16 map_)·도착·리프트(올림·내림·이상)·정지(사람·이름표·종류 모름 × 앞·뒤·안전 구역).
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
for kind, kv in [('estop', dict(reason='estop', drive='stopped')), ('motor_fault', dict(motor_fault='overcurrent', drive='stopped')),
                 ('backup', dict(recovery={'kind': 'backup', 'dist_m': None})), ('start', dict(drive='moving')), ('rotate', dict(drive='rotating')), ('arrive', dict(drive='arrived')),
                 ('lift', dict(lift='raising', drive='lift')), ('lift', dict(lift='lowering', drive='lift')), ('lift', dict(lift='unknown'))]:
    f = ko_cases.base()
    f.update(kv)
    out.add(T.public(kind, f, 'ko'))
for what in [None, 'person'] + list(ko.WHAT_KO):
    for d in ('front', 'rear'):
        f = ko_cases.base()
        f.update(drive='stopped', reason='obstacle_' + d, obstacle=ko_cases.ob(what, d))
        out.add(T.public('obstacle_stop', f, 'ko'))
f = ko_cases.base()
f.update(drive='stopped', reason='safety_stop', obstacle=None)
out.add(T.public('obstacle_stop', f, 'ko'))
lines = sorted(out)
open(sys.argv[2], 'w', encoding='utf-8', newline='\n').write(
    '# 시작할 때 미리 만들어 둘 한국어 틀 문장(tools/make_prewarm.py가 만듦, 한 줄 한 문장)\n' + '\n'.join(lines) + '\n')
print(len(lines), '문장')
