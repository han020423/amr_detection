"""사용자 채점표: 겹침 12상황을 '규칙+틀 문장' vs '규칙+LLM' 나란히. 언어 비교표(한국어 바로 vs 영어+번역).

python sheet.py <한국어 결과> [<영어 결과>] → SCORING_SHEET.md (점수 칸은 비워 둠)
순간: 상황의 기대값 시각마다 그때 쓰인(또는 막 끝난) LLM 결과. 주변 안내는 LLM 방식 안내(3·5·6순위)마다.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name):
    return {json.loads(l)['id']: json.loads(l) for l in open(os.path.join(HERE, 'results', name, 'scenarios.jsonl'), encoding='utf-8')}


def at(r, t):
    c = [x for x in r['llm'] if x['t_start'] <= t and x.get('used') == 'yes']
    return c[-1] if c else None


def esc(s):
    return (s or '').replace('|', '/').replace('\n', '<br>')


def short_facts(fk):
    keep = []
    for line in fk.split('\n'):
        if line.startswith(('시각', '이번 안내', '최근 사건')) or line.startswith('- '):
            continue
        if line.endswith(': 없음') or line.endswith(': 모름') and line.startswith('리프트'):
            continue
        keep.append(line)
    ev = [l[2:] for l in fk.split('\n') if l.startswith('- ')]
    if ev:
        keep.append('최근 사건: ' + ' / '.join(ev[-3:]))
    return '<br>'.join(esc(x) for x in keep)


def llm_text(x, who):
    t = x.get(who + '_llm')
    if t is None:
        return '(LLM 답 없음)'
    mode = x.get(who + '_mode')
    tag = '' if mode == 'llm' else f" **[검사 탈락 → 틀 문장 사용: {','.join(x['check_' + who]['why'])}]**"
    return esc(t) + tag


def main():
    ko = load(sys.argv[1])
    en = load(sys.argv[2]) if len(sys.argv) > 2 else None
    L = ['# 해석 쓸모 채점표 (겹침 12상황)', '',
         f'- 규칙+LLM: `{sys.argv[1]}`. 개발 PC 가상 시험. 사실은 같은 규칙 결과이고 문장만 다르다.',
         '- 채점 칸: **나은 쪽**(틀/LLM/같음), **LLM이 더한 해석이 쓸모 있나**(0 없음·1 조금·2 쓸모 있음), 메모. 점수는 사용자가 매긴다.',
         '- [검사 탈락] 표시는 LLM 원문이 숫자·장소·길이 검사에 걸려 실제로는 틀 문장이 나간 경우다.', '']
    n = 0
    for sid, r in ko.items():
        if r['cat'] != '겹침':
            continue
        L += [f"## {sid} {r['title']}", '']
        L += ['| # | 시각 | 사실(규칙 결과) | 관제: 틀 문장 | 관제: LLM | 나은 쪽 | 해석 쓸모(0~2) | 메모 |', '|---|---|---|---|---|---|---|---|']
        seen = set()
        for e in r['expects']:
            x = at(r, e['t'])
            if x is None or id(x) in seen:
                continue
            seen.add(id(x))
            n += 1
            L.append(f"| {n} | {x['clock']} | {short_facts(x['facts_ko'])} | {esc(x['control_tmpl'])} | {llm_text(x, 'control')} |  |  |  |")
        vs = [v for v in r['voice'] if v['priority'] in (3, 5, 6)]
        if vs:
            L += ['', '| # | 시각 | 안내 계기 | 주변: 틀 문장 | 주변: LLM | 나은 쪽 | 해석 쓸모(0~2) | 메모 |', '|---|---|---|---|---|---|---|---|']
            for v in vs:
                x = r['llm'][v['llm_idx']] if v.get('llm_idx') is not None else None
                n += 1
                tm = x['public_tmpl'] if x else v['text']
                lt = llm_text(x, 'public') if x else '(LLM 결과 못 받음 → 틀)'
                L.append(f"| {n} | {v['clock']} | {v['priority']}순위 {v['kind']} | {esc(tm)} | {lt} |  |  |  |")
        L.append('')
    if en:
        L += ['# 언어 비교: 한국어 바로 vs 영어로 만든 뒤 번역 (겹침 12상황, 같은 시각)', '',
              '| 상황 | 시각 | 한국어 바로 | 영어 원문 | 영어→번역 | 더 자연스러운 쪽 | 메모 |', '|---|---|---|---|---|---|---|']
        for sid, r in ko.items():
            if r['cat'] != '겹침':
                continue
            for e in r['expects']:
                a, b = at(r, e['t']), at(en[sid], e['t'])
                if a and b:
                    L.append(f"| {sid} | {a['clock']} | {llm_text(a, 'control')} | {esc(b.get('control_en'))} | {llm_text(b, 'control')} |  |  |")
        L.append('')
    open(os.path.join(HERE, 'SCORING_SHEET.md'), 'w', encoding='utf-8', newline='\n').write('\n'.join(L))
    print('채점 줄', n)


if __name__ == '__main__':
    main()
