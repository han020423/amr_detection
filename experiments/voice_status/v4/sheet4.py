"""v4 채점 화면(HTML, git 밖)과 결과표(md). python sheet4.py <결과>

표본: score4.py가 고른 sample.json(관제 실시간·요약·주변 각 20줄, 분석 전부). 한국어는 ko4.json(Claude가 직접 옮김)에서.
"""
import html
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v3'))
from report import CSS  # noqa: E402

WHO_KO = {'status': '관제 실시간', 'summary': '관제 요약', 'public': '주변 안내', 'analysis': '관제 원인 분석'}
DRIVE_RE = re.compile(r'^Drive state: (.*)$', re.M)


def situation(i):
    m = DRIVE_RE.search(i.get('facts', ''))
    extra = ''
    if i.get('kind'):
        extra = f" · {i['kind']}"
    return f"{i['run']} {i['clock']}" + (f" · {m.group(1)}" if m else '') + extra


def main():
    name = sys.argv[1]
    S = json.load(open(os.path.join(HERE, '..', 'results', name, 'sample.json'), encoding='utf-8'))
    ko = json.load(open(os.path.join(HERE, 'ko4.json'), encoding='utf-8')) if os.path.exists(os.path.join(HERE, 'ko4.json')) else {}
    rv = json.load(open(os.path.join(HERE, 'review4.json'), encoding='utf-8')) if os.path.exists(os.path.join(HERE, 'review4.json')) else {}
    need = set()
    k = lambda t: ko.get(t) or (need.add(t) or '(번역 전)')
    e = html.escape
    P = ['<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
         f'<title>상태 안내 채점 v4</title><style>{CSS}\nh3{{margin-top:28px}}</style></head><body><div class="wrap">',
         '<h2>상태 안내 채점 v4 (평소 운행 4개)</h2>',
         f'<p>LLM이 기본이고 틀 문장은 검사에 걸릴 때만 나갑니다. 아래는 실제로 나간 LLM 문장의 표본(대상별 20줄, 고정 난수)과 원인 분석 전부입니다. '
         f'평소 문장은 <b>쓸 만함 / 애매 / 못 씀</b>, 분석은 <b>맞고 쓸모 있음 / 맞지만 새 정보 없음 / 틀림</b>을 눌러 주세요. 한국어는 Claude가 직접 옮긴 것입니다(번역 모델 아님). '
         f'눌러 둔 값은 이 브라우저에 저장되고 "결과 복사"로 JSON을 얻습니다. 결과: results/{e(name)}</p>',
         '<div class="top"><span id="cnt"></span><button id="copy">결과 복사</button></div>']
    n = 0
    groups = [(w, f'{WHO_KO[w]} 표본 {len(S[w])}줄', S[w]) for w in ('status', 'summary', 'public')]
    groups.append(('flagged', f'Claude가 틀림·애매로 본 문장 전부 {len(S.get("flagged", []))}개(위 표본과 겹칠 수 있음)', S.get('flagged', [])))
    for who, head, items in groups:
        P.append(f'<h3>{e(head)}</h3>')
        for i in items:
            n += 1
            cid = f'{who}:{i["run"]}:{i["clock"]}:{n}'
            wk = i.get('who', who)
            j = rv.get(i['text'], [i.get('judge')])[0]
            jtxt = {'auto_ok': '자동 확인(단순 문장, 검사 통과)', 'ok': '맞음', 'wrong': '틀림', 'unclear': '애매'}.get(j, str(j))
            P.append(f'<div class="card" data-id="{e(cid)}"><div class="head"><span class="no">#{n}</span> <span class="tag">{WHO_KO[wk]}</span>{(' <span class=\"tag\">나간 횟수 ' + str(i['count']) + '</span>') if i.get('count') else ''} '
                     f'<span class="sit">{e(situation(i))}</span></div><div class="grid"><div><div class="lbl">LLM 문장(영어 원문)</div>'
                     f'<div class="en">{e(i["text"])}</div><div class="lbl">한국어(Claude 번역)</div><div class="ko">{e(k(i["text"]))}</div></div>'
                     f'<div><div class="lbl">같은 순간 틀 문장(영어 / 한국어)</div><div class="en">{e(i["tmpl_en"] or "")}</div><div class="ko">{e(i["tmpl_ko"] or "")}</div>'
                     f'<div class="claude">Claude 판단: {e(jtxt)}{(" — " + e(rv[i["text"]][1])) if i["text"] in rv and len(rv[i["text"]]) > 1 and rv[i["text"]][1] else ""}</div></div></div>'
                     '<details><summary>LLM에 넣은 사실 글 보기</summary><pre>' + e(i['facts']) + '</pre></details>'
                     '<div class="btns"><button data-v="쓸 만함">쓸 만함</button><button data-v="애매">애매</button><button data-v="못 씀">못 씀</button></div></div>')
    P.append(f'<h3>관제 원인 분석 전부 {len(S["analysis"])}개</h3>')
    for a in S['analysis']:
        n += 1
        d = a.get('llm') or {}
        cid = f'analysis:{a["run"]}:{a["clock"]}'
        ev = ', '.join(f'L{x}' for x in (d.get('evidence') or []))
        exp = a['expect']
        rk = rv.get('AN:' + a['run'] + ':' + a['clock'], [None, ''])
        kk = ko.get('AN:' + a['run'] + ':' + a['clock'], {})
        rep = ' <b style="color:var(--warn)">[근거 검사 탈락 → cause unclear로 바뀜]</b>' if (a.get('out') or {}).get('diag_replaced') else ''
        P.append(f'<div class="card" data-id="{e(cid)}"><div class="head"><span class="no">#{n}</span> <span class="tag">관제 원인 분석</span> '
                 f'<span class="sit">{e(a["run"])} {e(a["clock"])} · 계기 {e(a["trigger"])}</span></div><div class="grid"><div>'
                 f'<div class="lbl">LLM 분석(영어 원문)</div><div class="en"><b>situation</b> {e(d.get("situation") or "")}</div>'
                 f'<div class="en"><b>diagnosis</b> {e(d.get("diagnosis") or "")} <span class="no">(근거 {e(ev)}, 확신 {e(str(d.get("confidence")))})</span>{rep}</div>'
                 f'<div class="en"><b>action</b> {e(d.get("action") or "")}</div><div class="lbl">한국어(Claude 번역)</div>'
                 f'<div class="ko">상황: {e(kk.get("situation", "(번역 전)"))}</div><div class="ko">원인 추정: {e(kk.get("diagnosis", "(번역 전)"))}</div>'
                 f'<div class="ko">할 일: {e(kk.get("action", "(번역 전)"))}</div></div>'
                 f'<div><div class="lbl">같은 순간 틀 문장(영어 / 한국어)</div><div class="en">{e(a["tmpl_en"])}</div><div class="ko">{e(a["tmpl_ko"])}</div>'
                 f'<div class="exp"><div class="lbl">기대 원인</div>{e(exp[2] if exp else "")}<div class="lbl">기대 할 일</div>{e(exp[3] if exp else "")}</div>'
                 f'<div class="claude">Claude 판단: <b>{e(str(rk[0]))}</b> — {e(rk[1] if len(rk) > 1 else "")}</div></div></div>'
                 '<details><summary>LLM에 넣은 사실 글 보기</summary><pre>' + e('\n'.join(f'L{x + 1}: {t}' for x, t in enumerate(a['lines']))) + '</pre></details>'
                 '<div class="btns"><button data-v="맞고 쓸모 있음">맞고 쓸모 있음</button><button data-v="맞지만 새 정보 없음">맞지만 새 정보 없음</button>'
                 '<button data-v="틀림">틀림</button></div></div>')
    P.append('<textarea id="out" placeholder="결과 복사를 누르면 여기에 JSON이 나옵니다"></textarea>')
    js = open(os.path.join(HERE, '..', 'v3', 'report.py'), encoding='utf-8').read()
    js = re.search(r'JS = """(.*?)"""', js, re.S).group(1).replace("voice_v3_scores", "voice_v4_scores").replace("sheet:'voice_v3'", "sheet:'voice_v4'")
    P.append(f'<script>{js}</script></div></body></html>')
    open(os.path.join(HERE, '..', 'SCORING_SHEET_v4.html'), 'w', encoding='utf-8', newline='\n').write('\n'.join(P))
    json.dump(sorted(need), open(os.path.join(HERE, '..', 'results', name, 'ko_needed.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('카드', n, '번역 필요', len(need))


if __name__ == '__main__':
    main()
