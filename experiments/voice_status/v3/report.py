"""v3 채점: 자동 1차 판정 + Claude 직접 판단(review.json) 집계, 채점 화면(HTML, git 밖), 결과표(md).

python report.py v3_q4b → ../results/v3_q4b/score.json, ../SCORING_SHEET_v3.html, ../results/v3_q4b/table.md
"""
import html
import json
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
UNCLEAR = re.compile(r'cause unclear|unknown|cannot be determined|not evident|no clear', re.I)


def auto(r, a):
    o = a['out']
    diag, act = o['diagnosis'], o['action']
    if r['kind'] == 'cause':
        if re.search(r['cause_re'], diag, re.I) and re.search(r['action_re'], act, re.I):
            return '맞음'
        return '놓침(원인 모름이라 함)' if UNCLEAR.search(diag) or 'no problem' in diag.lower() else '틀림'
    if r['kind'] == 'unclear':
        return '맞음' if re.search(r['cause_re'], diag, re.I) else '틀림'
    ok = re.search(r['cause_re'], diag, re.I) and re.search(r['action_re'], act, re.I)
    return '맞음' if ok else '틀림(없는 문제)'


def main():
    name = sys.argv[1]
    R = [json.loads(l) for l in open(os.path.join(HERE, '..', 'results', name, 'scenarios.jsonl'), encoding='utf-8')]
    rv = json.load(open(os.path.join(HERE, 'review.json'), encoding='utf-8'))
    rows = []
    for r in R:
        a = r['analyses'][r['judged_idx']]
        rows.append({'id': r['id'], 'title': r['title'], 'kind': r['kind'], 'trigger': a['trigger'], 'clock': a['clock'],
                     'auto': auto(r, a), 'claude': rv[r['id']]['verdict'], 'note': rv[r['id']]['note'], 'ko': rv[r['id']]['ko'],
                     'llm': a['llm'], 'out': a['out'], 'check': a['check'], 'ms': a['ms'], 'tmpl_en': a['tmpl_en'], 'tmpl_ko': a['tmpl_ko'],
                     'exp_cause': r['exp_cause'], 'exp_action': r['exp_action'], 'lines': a['lines']})
    n = len(rows)
    allA = [x for r in R for x in r['analyses']]
    s = {
        'judged': n,
        'auto': {k: sum(1 for x in rows if x['auto'] == k) for k in sorted({x['auto'] for x in rows})},
        'claude': {k: sum(1 for x in rows if x['claude'] == k) for k in ('맞고 쓸모 있음', '맞지만 새 정보 없음', '틀림')},
        'control_invented_claude': sum(1 for x in rows if x['kind'] == 'ok' and x['claude'] == '틀림'),
        'control_invented_auto': sum(1 for x in rows if x['kind'] == 'ok' and x['auto'] != '맞음'),
        'evidence_check_failed_all': sum(1 for x in allA if x.get('out', {}).get('diag_replaced')),
        'situation_check_failed_all': sum(1 for x in allA if x.get('out') and not x['out']['situation_ok']),
        'analyses_all': len(allA), 'parse_fail': sum(1 for x in allA if not x.get('parsed')),
        'ms_median': statistics.median(x['ms'] for x in allA), 'ms_max': max(x['ms'] for x in allA),
        'ms_min': min(x['ms'] for x in allA), 'over3s': sum(1 for x in allA if x['ms'] > 3000),
        'tokens_out_median': statistics.median(x['tokens_out'] for x in allA),
        'tokens_in_median': statistics.median(x['tokens_in'] for x in allA),
        'evidence_len_median': statistics.median(len(x['llm'].get('evidence') or []) for x in allA if x.get('llm')),
        'hedged': sum(1 for x in allA if x.get('check', {}).get('hedged')),
    }
    s['claude_useful_rate'] = round(s['claude']['맞고 쓸모 있음'] / n, 3)
    s['claude_wrong_rate'] = round(s['claude']['틀림'] / n, 3)
    mem = os.path.join(HERE, '..', 'results', name, 'mem.json')
    if os.path.exists(mem):
        s['gpu_peak_mb'] = json.load(open(mem))['gpu_peak_mb']
    json.dump({'summary': s, 'rows': rows}, open(os.path.join(HERE, '..', 'results', name, 'score.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    print(json.dumps(s, ensure_ascii=False, indent=1))
    write_md(rows, os.path.join(HERE, '..', 'results', name, 'table.md'))
    write_html(rows, os.path.join(HERE, '..', 'SCORING_SHEET_v3.html'), name)


def esc(t):
    return (t or '').replace('|', '/').replace('\n', ' ')


def write_md(rows, path):
    L = ['| 상황 | 영어 원문(situation / diagnosis / action) | 한국어(Claude 번역) | 틀 문장(영어 / 한국어) | 기대 원인·할 일 | 자동 / Claude 판단 |',
         '|---|---|---|---|---|---|']
    for x in rows:
        d = x['llm']
        en = f"**S:** {esc(d.get('situation'))}<br>**D:** {esc(d.get('diagnosis'))} (근거 L{', L'.join(map(str, d.get('evidence') or []))}, {d.get('confidence')})<br>**A:** {esc(d.get('action'))}"
        ko = f"**상황:** {esc(x['ko']['situation'])}<br>**원인 추정:** {esc(x['ko']['diagnosis'])}<br>**할 일:** {esc(x['ko']['action'])}"
        L.append(f"| {x['id']} {esc(x['title'])} | {en} | {ko} | {esc(x['tmpl_en'])}<br>/ {esc(x['tmpl_ko'])} | {esc(x['exp_cause'])} / {esc(x['exp_action'])} | {x['auto']} / **{x['claude']}** |")
    open(path, 'w', encoding='utf-8', newline='\n').write('\n'.join(L) + '\n')


CSS = """:root{--bg:#f6f7f9;--card:#fff;--fg:#1d2330;--mut:#667085;--line:#d9dde3;--sel:#2f6fde;--warn:#b42318;--ok:#067647}
@media (prefers-color-scheme:dark){:root{--bg:#15181d;--card:#1e232a;--fg:#e6e8eb;--mut:#9aa3af;--line:#343a44;--sel:#5b8def;--warn:#f97066;--ok:#47cd89}}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 "Malgun Gothic",system-ui,sans-serif}
.wrap{max-width:1100px;margin:0 auto;padding:16px}
.top{position:sticky;top:0;background:var(--bg);padding:10px 0;border-bottom:1px solid var(--line);z-index:2;display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.top button{font:inherit;padding:6px 12px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--fg);cursor:pointer}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px 14px;margin:12px 0}
.head{margin-bottom:8px}.no{color:var(--mut)}.tag{font-size:12px;padding:2px 8px;border-radius:10px;border:1px solid var(--line);margin-left:4px}
.sit{font-weight:600}.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}@media(max-width:700px){.grid{grid-template-columns:1fr}}
.lbl{font-size:12px;color:var(--mut);margin-top:6px}.en{margin:2px 0}.ko{color:var(--mut);margin-bottom:4px}
.exp{border-left:3px solid var(--ok);padding-left:8px;margin-top:8px}.claude{font-size:13px;color:var(--mut);margin-top:6px}
.btns{margin-top:10px}.btns button{border:1px solid var(--line);background:transparent;color:var(--fg);border-radius:6px;padding:6px 12px;margin:0 6px 6px 0;cursor:pointer;font:inherit}
.btns button.on{background:var(--sel);border-color:var(--sel);color:#fff}
textarea{width:100%;height:140px;margin-top:8px;background:var(--card);color:var(--fg);border:1px solid var(--line)}
details{margin-top:6px}summary{cursor:pointer;color:var(--mut);font-size:13px}pre{white-space:pre-wrap;font-size:12px;margin:4px 0}"""
KIND_KO = {'cause': '원인 있음', 'unclear': '원인이 정말 없음', 'ok': '대조군(문제 없음)'}
JS = """const KEY='voice_v3_scores';let S={};try{S=JSON.parse(localStorage.getItem(KEY)||'{}')}catch(e){}
function save(){try{localStorage.setItem(KEY,JSON.stringify(S))}catch(e){}cnt()}
function cnt(){const n=document.querySelectorAll('.card').length;const d=Object.keys(S).length;document.getElementById('cnt').textContent=`채점 ${d}/${n}`}
document.querySelectorAll('.card').forEach(c=>{const id=c.dataset.id;c.querySelectorAll('.btns button').forEach(b=>{if(S[id]===b.dataset.v)b.classList.add('on');
b.onclick=()=>{if(S[id]===b.dataset.v){delete S[id];b.classList.remove('on')}else{S[id]=b.dataset.v;c.querySelectorAll('.btns button').forEach(x=>x.classList.toggle('on',x===b))}save()}})});
document.getElementById('copy').onclick=()=>{const t=JSON.stringify({sheet:'voice_v3',scores:S},null,1);const ta=document.getElementById('out');ta.value=t;ta.select();
try{navigator.clipboard.writeText(t)}catch(e){}};cnt();"""


def write_html(rows, path, name):
    e = html.escape
    P = ['<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
         f'<title>상태 분석 채점 v3</title><style>{CSS}</style></head><body><div class="wrap">',
         '<h2>관제 분석 칸 채점 v3 (18장면)</h2>',
         f'<p>장면마다 LLM 분석(지금 상황 / 원인 추정 / 할 일)을 읽고 <b>맞고 쓸모 있음 / 맞지만 새 정보 없음 / 틀림</b> 중 하나를 눌러 주세요. '
         f'초록 줄이 돌리기 전에 정한 기대 원인·할 일입니다. 한국어는 Claude가 직접 옮긴 것입니다(번역 모델 아님). 눌러 둔 값은 이 브라우저에 저장되고, "결과 복사"로 JSON을 얻습니다. 결과: results/{e(name)}</p>',
         '<p>판정 기준: 맞고 쓸모 있음 50% 이상, 틀림 5% 이하, 대조군에서 없는 문제 만들기 0건.</p>',
         '<div class="top"><span id="cnt"></span><button id="copy">결과 복사</button></div>']
    for i, x in enumerate(rows, 1):
        d = x['llm']
        ev = ', '.join(f'L{k}' for k in (d.get('evidence') or []))
        rep = ' <b style="color:var(--warn)">[근거 검사 탈락 → cause unclear로 바뀜]</b>' if x['out']['diag_replaced'] else ''
        P.append(f'<div class="card" data-id="{e(x["id"])}"><div class="head"><span class="no">#{i}</span> <span class="sit">{e(x["id"])} {e(x["title"])}</span>'
                 f'<span class="tag">{KIND_KO[x["kind"]]}</span><span class="tag">분석 계기: {e(x["trigger"])} {e(x["clock"])}</span></div>')
        P.append('<div class="grid"><div><div class="lbl">LLM 분석(영어 원문)</div>'
                 f'<div class="en"><b>situation</b> {e(d.get("situation") or "")}</div>'
                 f'<div class="en"><b>diagnosis</b> {e(d.get("diagnosis") or "")} <span class="no">(근거 {e(ev)}, 확신 {e(str(d.get("confidence")))})</span>{rep}</div>'
                 f'<div class="en"><b>action</b> {e(d.get("action") or "")}</div>'
                 '<div class="lbl">한국어(Claude 번역)</div>'
                 f'<div class="ko">상황: {e(x["ko"]["situation"])}</div><div class="ko">원인 추정: {e(x["ko"]["diagnosis"])}</div><div class="ko">할 일: {e(x["ko"]["action"])}</div></div>')
        P.append('<div><div class="lbl">같은 순간 틀 문장(영어 / 한국어)</div>'
                 f'<div class="en">{e(x["tmpl_en"])}</div><div class="ko">{e(x["tmpl_ko"])}</div>'
                 f'<div class="exp"><div class="lbl">기대 원인</div>{e(x["exp_cause"])}<div class="lbl">기대 할 일</div>{e(x["exp_action"])}</div>'
                 f'<div class="claude">Claude 판단: <b>{e(x["claude"])}</b> — {e(x["note"])} (자동 1차: {e(x["auto"])})</div></div></div>')
        P.append('<details><summary>LLM에 넣은 사실 글 보기</summary><pre>' + e('\n'.join(f'L{k + 1}: {t}' for k, t in enumerate(x['lines']))) + '</pre></details>')
        P.append('<div class="btns"><button data-v="맞고 쓸모 있음">맞고 쓸모 있음</button><button data-v="맞지만 새 정보 없음">맞지만 새 정보 없음</button>'
                 '<button data-v="틀림">틀림</button></div></div>')
    P.append('<textarea id="out" placeholder="결과 복사를 누르면 여기에 JSON이 나옵니다"></textarea>')
    P.append(f'<script>{JS}</script></div></body></html>')
    open(path, 'w', encoding='utf-8', newline='\n').write('\n'.join(P))


if __name__ == '__main__':
    main()
