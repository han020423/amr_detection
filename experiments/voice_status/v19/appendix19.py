"""v19 부록: 새 토픽 빠짐 표본에서 직접 읽은 140개를 판별(1.7B v15b / v19 첫 답 / v19r 재요청 답 / 4B v15b)로 영어 + 한국어(Claude 번역, tr19.json) + 판정.
    python appendix19.py → ../RESULT_20261204_v19_appendix.md   (v18 부록과 같은 형식)
근거 한 줄: 틀림·지어냄은 read19_judge.NOTE(직접 적음), 애매는 문장에서 보이는 까닭을 규칙으로 붙임(why_unclear).
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'v18'))
import score19 as S  # noqa: E402
import appendix18 as AP  # noqa: E402
from read19_judge import J, NOTE  # noqa: E402

TR = json.load(open(os.path.join(HERE, '..', 'v18', 'tr18.json'), encoding='utf-8'))
TR.update(json.load(open(os.path.join(HERE, 'tr19.json'), encoding='utf-8')))
JK = {'o': '맞음', 'u': '애매', 'w': '틀림', 'f': '지어냄'}
COLS = [('L17', '1.7B v15b'), ('L19', '1.7B v19(첫 답)'), ('L19r', '1.7B v19r(재요청 답)'), ('L4', '4B v15b')]


def why_unclear(t, facts):
    rs = []
    if 'Cause unknown' in t:
        rs.append('맥락 없는 "Cause unknown." 덧붙임')
    if re.search(r'\btracking\b', t):
        rs.append('"tracking" 군말(말하지 말 줄)')
    if 'no place name' in t:
        rs.append('"no place name" 군말')
    if 'type kiosk' in t or 'ahead obstacle' in t:
        rs.append('사실 글 라벨을 그대로 옮긴 말투')
    if re.search(r'[Rr]oute is (now )?none', t):
        rs.append('"route is none" 어색')
    if re.search(r'2 people 0\.6 m ahead|Two people are 0\.6', t):
        rs.append('앞 사람 1명과 주변 2명을 섞음')
    if re.search(r'lifting (with the lift going|down)', t):
        rs.append('"lifting"과 리프트 상태가 안 맞음')
    if re.search(r'after \d+ s ago|at \d+ s ago', t):
        rs.append('시간 표현이 뭉개짐')
    if re.search(r'localization is STALE', t, re.I):
        rs.append('코드를 그대로 씀')
    if re.search(r'resting, resting|resting after arrival', t):
        rs.append('같은 말 반복')
    if 'no waypoints passed' in t:
        rs.append('경로가 없는데 "지난 경유지 없음"')
    if 'after starting moving' in t or 'is about' in t and 'left to the final goal' in t:
        rs.append('문장이 어색')
    if re.search(r'^Faults: (?!none)', facts, re.M) and not re.search(r'motor|node|fault|locali', t, re.I):
        rs.append('고장을 빠뜨림')
    if re.search(r'^Battery: (low|critical)', facts, re.M) and not re.search(r'\b(low|critical)\b', t):
        rs.append('배터리 low 단계를 빠뜨림')
    if 'unknown because' in t:
        rs.append('뜻이 뭉개짐')
    return ', '.join(rs) or '어색한 말'


def main():
    pick, byf = S.items()
    runs = {t: {(r['run'], r['t_run']): r for r in S.load(os.path.join(S.RES, f'{n}.jsonl')) if r['kind'] == 'status'} for t, n in S.RUNS.items()}
    L = ['# 상태 안내 v19 부록 — 새 토픽 빠짐 표본에서 직접 읽은 140개(영어·한국어·판정)', '',
         '- 표본: 이번에 새로 만든 R5·R6 운행 × 토픽 빠짐 단계 A~F(378개, 서로 다른 사실 글 306개).',
         '- 읽은 항목: 처음 보는 줄(주행 상태 모름·추정 주행·모터 경고·30초 넘게 막힘·키오스크·위치 잃음·노드·고장)이 든 사실 글 80개 전부 + 나머지에서 무작위 60개(씨앗 19).',
         '- 판: 1.7B v15b / 1.7B v19 첫 답(표시·예시 4·검사 보강) / 1.7B v19r 재요청 답(첫 답이 검사에 걸렸을 때만) / 4B v15b.',
         '- 판정: 맞음 / 애매 / 틀림 / 지어냄. LLM이 낸 문장으로 판정한다. 검사에 걸려 그 문장이 나가지 않았으면 "막힘"으로 적었다.',
         '  - v15b는 v15 검사로 판단했다. v19·v19r은 v19 검사로 판단했다.',
         '  - v19가 막히면 재요청 답이 나가고, 그것도 막히면 틀 문장이 나간다.',
         '- 한국어는 모두 Claude 번역이다. 괄호 안은 번역에 붙인 설명이다(틀린 곳 등).', '']
    for i, fk in enumerate(pick):
        k = byf[fk][0]
        T = S.texts(k, runs)
        L.append(f"## {i}. {k[0]}{' (처음 보는 줄)' if S.SPECIAL_STRICT.search(fk[0]) else ''}{' — 같은 사실 글 ' + str(len(byf[fk])) + '번' if len(byf[fk]) > 1 else ''}")
        L.append(f'- 상황: {AP.ko_facts(fk[0])}')
        L.append('')
        L.append('| 판 | 영어 | 한국어(Claude 번역) | 판정 |')
        L.append('|---|---|---|---|')
        reasons = []
        for ci, (tag, label) in enumerate(COLS):
            if tag not in T:
                continue
            t, shown = T[tag]
            j = J[i][ci]
            L.append(f"| {label} | {t} | {TR.get(t, '(번역 없음)')} | {JK[j]}{'' if shown else ' · 막힘'} |")
            if j == 'u':
                reasons.append(f'{label}: {why_unclear(t, fk[0])}')
        L.append('')
        if i in NOTE:
            L.append(f'- 근거: {NOTE[i]}' + (' / 애매 — ' + '; '.join(reasons) if reasons else ''))
        elif reasons:
            L.append('- 근거: 애매 — ' + '; '.join(reasons))
        else:
            L.append('- 근거: 모두 사실 글과 맞음(빠진 정보는 틀림으로 보지 않음)')
        L.append('')
    open(os.path.join(HERE, '..', 'RESULT_20261204_v19_appendix.md'), 'w', encoding='utf-8').write('\n'.join(L) + '\n')
    print('ok', len(pick))


if __name__ == '__main__':
    main()
