"""12/14 한국어 번역 테스트(노트북 IPC 역할 + 젯슨) 분석. python analyze_ko.py <노트북 결과 폴더(로컬로 받은 것)> [--until 초] [--json out]
- 주변(/amr/voice/text JSON)·관제(/amr/status/text)·요약(/amr/status/summary)의 mode_ko(translate|template) 비율, why_ko(번역 검사에 걸린 이유)
- /amr/voice/text_plain_ko(따로 기록한 outputs_plain_ko.jsonl)와 주변 JSON text_ko가 같은지(기록 시작 뒤 구간)
- 이상 출력: <think>·빈 답·너무 짧음·끝맺음 없음(잘림)·허용 밖 기호 — 영어·한국어 모두
- 판정표용: 주변 안내 전부, 관제 번역 표본 20(씨앗 1214)
"""
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

OK_CHARS = re.compile(r"[가-힣A-Za-z0-9 .,:;!?%()°·→'’\"\-_/+~&]")
END = re.compile(r'[.!?)%]$|요$|다$')


def odd(s):
    p = []
    if s is None or not s.strip():
        return ['빈 답']
    if re.search(r'</?think|<\|', s):
        p.append('think·특수 토큰')
    if len(s.strip()) < 8:
        p.append('너무 짧음')
    if not END.search(s.strip()):
        p.append('끝맺음 없음(잘림?)')
    bad = {c for c in s if not OK_CHARS.match(c)}
    if bad:
        p.append('기호 ' + ''.join(sorted(bad)))
    return p


def main():
    a = sys.argv[1:]
    d = Path(a[0])
    until = float(a[a.index('--until') + 1]) if '--until' in a else 1e9
    rows = [json.loads(l) for l in open(d / 'outputs.jsonl', encoding='utf-8')]
    t0 = float((d / 't0.txt').read_text().strip())
    msgs = []
    for r in rows:
        if r['wall'] - t0 > until:
            continue
        x = {'wall': r['wall'], 'topic': r['topic']}
        if r['topic'] == '/amr/voice/text_plain':
            x['text'] = r['data']
        else:
            x.update(json.loads(r['data']))
        msgs.append(x)
    res = {}
    for tp, name in (('/amr/voice/text', 'voice'), ('/amr/status/text', 'status'), ('/amr/status/summary', 'summary')):
        m = [x for x in msgs if x['topic'] == tp]
        res[name] = dict(n=len(m), mode=Counter(x.get('mode') for x in m), mode_ko=Counter(x.get('mode_ko') for x in m),
                         llm_translated=sum(x.get('mode') == 'llm' and x.get('mode_ko') == 'translate' for x in m),
                         llm=sum(x.get('mode') == 'llm' for x in m),
                         why_ko=[(x['text'], x.get('text_ko'), x['why_ko']) for x in m if x.get('why_ko')])
    # 글만 한국어 토픽
    pk = d / 'outputs_plain_ko.jsonl'
    if pk.exists():
        pr = [json.loads(l) for l in open(pk, encoding='utf-8')]
        pr = [r for r in pr if r['wall'] - t0 <= until]
        start = pr[0]['wall'] - 1 if pr else 1e18
        vj = [x for x in msgs if x['topic'] == '/amr/voice/text' and x['wall'] >= start]
        res['plain_ko'] = dict(n=len(pr), voice_json_same_period=len(vj),
                               same_text=sum(1 for r, v in zip(pr, vj) if r['data'] == v.get('text_ko')),
                               rec_start_s=round(start + 1 - t0, 1) if pr else None)
    # 이상 출력
    oddl = []
    for x in msgs:
        for key in ('text', 'text_ko'):
            if key in x:
                p = odd(x[key])
                if p:
                    oddl.append((x['topic'], key, x[key], p))
    res['odd'] = oddl
    # 판정표
    voice = [(round(x['wall'] - t0, 1), x['kind'], x['mode'], x['text'], x.get('mode_ko'), x.get('text_ko')) for x in msgs if x['topic'] == '/amr/voice/text']
    st = [x for x in msgs if x['topic'] == '/amr/status/text' and x.get('mode') == 'llm' and x.get('mode_ko') == 'translate']
    uniq = list({x['text']: x for x in st}.values())
    sample = random.Random(1214).sample(uniq, min(20, len(uniq)))
    sample.sort(key=lambda x: x['wall'])
    res['voice_table'] = voice
    res['status_sample'] = [(round(x['wall'] - t0, 1), x['text'], x['text_ko']) for x in sample]
    for k in ('voice', 'status', 'summary'):
        r = res[k]
        print(k, r['n'], dict(r['mode']), 'ko', dict(r['mode_ko']), f"LLM 문장 {r['llm']} 중 번역 {r['llm_translated']}", '검사 걸림', len(r['why_ko']))
    print('plain_ko', res.get('plain_ko'))
    print('이상 출력', len(oddl))
    for o in oddl[:20]:
        print('  ', o)
    for k in ('voice', 'status', 'summary'):
        for w in res[k]['why_ko']:
            print('why_ko', k, w)
    if '--json' in a:
        out = a[a.index('--json') + 1]
        Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1, default=dict), encoding='utf-8')


if __name__ == '__main__':
    main()
