"""v2 채점표: 겹침 14상황. 형식(사용자 지시): 상황 | 대상(관제/주변) | 영어 원문(LLM) | 한국어(Claude 번역) | 틀 문장(영어 / 한국어) | 채점.

python sheet.py <결과 이름> → ../SCORING_SHEET_v2.md. 한국어는 ko_translations.json(Claude가 직접 옮김)에서 가져온다.
없는 문장은 ko_needed.json에 모아 둔다(옮긴 뒤 다시 돌림).
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TR_PATH = os.path.join(HERE, 'ko_translations.json')
TUNED = {'O01', 'R01', 'X13'}  # 본 시험 전 지시문을 다듬을 때 LLM으로 돌려 본 상황


def load(name):
    return [json.loads(l) for l in open(os.path.join(HERE, '..', 'results', name, 'scenarios.jsonl'), encoding='utf-8')]


def at(r, t):
    c = [x for x in r['llm'] if x['t_start'] <= t and x.get('used') == 'yes']
    return c[-1] if c else None


def esc(s):
    return (s or '').replace('|', '/').replace('\n', ' ')


def rows_for(R, cats=('겹침',)):
    """(상황, 시각, 대상, 종류, llm 기록, 내보낸 방식) 목록."""
    out = []
    for r in R:
        if r['cat'] not in cats:
            continue
        seen = set()
        for e in r['expects']:
            x = at(r, e['t'])
            if x is None or id(x) in seen:
                continue
            seen.add(id(x))
            out.append((r, x['clock'], '관제', '상태', x, x['control_mode']))
        for v in r['voice']:
            if v['priority'] == 4 and v.get('llm_idx') is not None:
                x = r['llm'][v['llm_idx']]
                out.append((r, v['clock'], '주변', f"{v['kind']}(내보냄)", x, x['public_mode']))
        for sh in r['shadow']:
            x = r['llm'][sh['idx']]
            out.append((r, x['clock'], '주변', f"{sh['kind']}(그림자, 안 내보냄)", x, x['public_mode']))
    return out


def main():
    name = sys.argv[1]
    R = load(name)
    tr = json.load(open(TR_PATH, encoding='utf-8')) if os.path.exists(TR_PATH) else {}
    need = {}
    ko = lambda s: tr.get(s) if s in tr else (need.setdefault(s, '') or '(번역 전)')
    L = ['# 채점표 v2 (겹침 14상황, 영어만)', '',
         f'- 결과: `results/{name}`. 개발 PC 가상 시험. 같은 순간의 LLM 문장과 틀 문장을 나란히 놓았다.',
         '- **한국어는 번역 모델이 아니라 Claude가 직접 옮긴 것이다.** 틀 문장의 한국어도 직접 옮긴 것.',
         '- 채점 칸: LLM 문장과 틀 문장 각각 **쓸 만함 / 애매 / 못 씀** 중 하나(비워 둠). 판정 기준: 겹침 상황에서 "쓸 만함"이 LLM 쪽이 틀보다 많아야 관제에 LLM을 씀.',
         '- [검사 탈락] = LLM 원문이 숫자·장소·상태·길이 검사에 걸려 실제로는 틀 문장이 나감. "그림자" = 1~3순위 순간이라 내보내지 않고 평가만 한 주변 문장.', '',
         '| # | 상황 | 대상 | 영어 원문(LLM) | 한국어(Claude 번역) | 틀 문장(영어 / 한국어) | LLM 채점 | 틀 채점 | 메모 |',
         '|---|---|---|---|---|---|---|---|---|']
    n = 0
    for r, clock, who, kind, x, mode in rows_for(R):
        n += 1
        k = 'control' if who == '관제' else 'public'
        en = x.get(k + '_llm')
        tag = '' if mode == 'llm' else f" **[검사 탈락: {','.join((x.get('check_' + k) or {}).get('why', ['parse']))}]**"
        te, tk = x.get(k + '_tmpl'), x.get(k + '_tmpl_ko')
        mark = '<br>**※지시문 다듬을 때 본 상황**' if r['id'] in TUNED else ''
        L.append(f"| {n} | {r['id']} {clock}<br>{esc(r['title'])}<br>({kind}){mark} | {who} | {esc(en) if en else '(답 없음)'}{tag} | "
                 f"{esc(ko(en)) if en else ''} | {esc(te)}<br>/ {esc(tk)} |  |  |  |")
    open(os.path.join(HERE, '..', 'SCORING_SHEET_v2.md'), 'w', encoding='utf-8', newline='\n').write('\n'.join(L) + '\n')
    json.dump(sorted(need), open(os.path.join(HERE, 'ko_needed.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('줄', n, '번역 필요', len(need))


if __name__ == '__main__':
    main()
