"""v4 채점. python score4.py <결과> [--review]

1) 실제로 나간 문장을 나간 횟수대로 센다: 관제 실시간(status 기록의 llm), 요약(LLM이 통과한 것), 주변(voice 기록의 llm), 분석(7개).
2) 자동 확인: 검사를 통과했고 지난 일·원인·시간 낱말이 없는 단순 문장(예: "The robot is driving … 30 m …")은 자동으로 맞음.
   나머지는 Claude가 읽는다: review4.json {영어 문장: [판정, 메모]} (판정: ok | wrong | unclear).
3) 집계: 틀린 말 비율, 검사 탈락률, 시간, 끊긴 문장. 표본(대상별 20줄, 고정 난수)을 sample.json으로.
"""
import json
import os
import random
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v2'))
import writer as W2  # noqa: E402

COMPLEX = re.compile(r'\b(because|due to|after|since|ago|cleared|resum|previous|earlier|likely|again|while|but|stopp|cause|fault|error|warning|lost|regain|asleep|sleep|woke|awake|request|recover|replan|block|person|people|obstacle|lift|battery|charg)\w*', re.I)
DRIVE_KO = {'moving': '주행 중', 'rotating': '회전 중', 'planning': '경로 계산 중', 'replanning': '경로 재계산 중', 'stopped': '정지',
            'idle': '대기', 'arrived': '도착', 'canceled': '취소', 'failed': '실패', 'recovering': '복구 중', 'charging': '충전 중',
            'lift': '리프트 동작', 'unknown': '모름'}


def load(name):
    return [json.loads(l) for l in open(os.path.join(HERE, '..', 'results', name, 'runs.jsonl'), encoding='utf-8')]


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))] if xs else None


def collect(R):
    st, vo, su, an = [], [], [], []
    for r in R:
        for s in r['status']:
            if s['mode'] == 'llm':
                x = r['llm'][s['llm_idx']]
                st.append({'run': r['id'], 'clock': s['clock'], 't': s['t'], 'text': s['text'], 'facts': x['facts'],
                           'tmpl_en': x['control_tmpl'], 'tmpl_ko': x['control_tmpl_ko'], 'shown_s': s.get('shown_s')})
        for v in r['voice']:
            if v['mode'] == 'llm':
                x = r['llm'][v['llm_idx']]
                vo.append({'run': r['id'], 'clock': v['clock'], 't': v['t'], 'text': v['text'], 'kind': v['kind'], 'facts': x['facts'],
                           'tmpl_en': v['text_tmpl'], 'tmpl_ko': v['text_ko_tmpl']})
        for s in r['summaries']:
            if s.get('mode') == 'llm':
                su.append({'run': r['id'], 'clock': s['clock'], 't': s['t'], 'text': s['text'], 'kind': s['kind'],
                           'facts': '\n'.join(s['facts']), 'tmpl_en': s['tmpl_en'], 'tmpl_ko': s['tmpl_ko']})
        exp = list(r['an_expect'])
        for a in r['analyses']:
            e = next((k for k in exp if k[0] == a['trigger']), None)
            if e:
                exp.remove(e)
            an.append({'run': r['id'], 'clock': a['clock'], 'trigger': a['trigger'], 'llm': a.get('llm'), 'out': a.get('out'),
                       'check': a.get('check'), 'ms': a.get('ms'), 'lines': a['lines'], 'tmpl_en': a['tmpl_en'], 'tmpl_ko': a['tmpl_ko'],
                       'expect': e})
    return st, vo, su, an


def main():
    name = sys.argv[1]
    R = load(name)
    st, vo, su, an = collect(R)
    rv_path = os.path.join(HERE, 'review4.json')
    rv = json.load(open(rv_path, encoding='utf-8')) if os.path.exists(rv_path) else {}
    need = {}

    def judge(item, who):
        t = item['text']
        if who == 'status' and not COMPLEX.search(t):
            return 'auto_ok'
        if t in rv:
            return rv[t][0]
        need.setdefault(who, {})[t] = item['facts']
        return 'pending'

    out = {}
    for who, items in (('status', st), ('summary', su), ('public', vo)):
        js = [judge(i, who) for i in items]
        for i, j in zip(items, js):
            i['judge'] = j
        n = len(items)
        out[who] = {'exported_llm': n, 'unique': len({i['text'] for i in items}), 'auto_ok': js.count('auto_ok'),
                    'ok': js.count('ok'), 'wrong': js.count('wrong'), 'unclear': js.count('unclear'), 'pending': js.count('pending'),
                    'wrong_rate': round(js.count('wrong') / n, 4) if n else None}
    # 검사 탈락률·시간·끊긴 문장
    jobs = [x for r in R for x in r['llm']]
    used = [x for x in jobs if x.get('used') in ('yes', 'voice_only')]
    out['status']['jobs'] = len(jobs)
    out['status']['fallback'] = sum(1 for x in used if x['control_mode'] == 'template')
    out['status']['fallback_rate'] = round(out['status']['fallback'] / len(used), 4) if used else None
    out['status']['template_shown'] = sum(1 for r in R for s in r['status'] if s['mode'] != 'llm')
    out['status']['all_shown'] = sum(len(r['status']) for r in R)
    pj = [x for x in used if x['purpose']]
    out['public']['jobs'] = len(pj)
    out['public']['fallback'] = sum(1 for x in pj if x['public_mode'] == 'template')
    out['public']['fallback_rate'] = round(out['public']['fallback'] / len(pj), 4) if pj else None
    out['public']['voice_all'] = sum(len(r['voice']) for r in R)
    out['public']['voice_template_only_kinds'] = sum(1 for r in R for v in r['voice'] if v['kind'] in ('estop', 'motor_fault', 'backup'))
    out['public']['voice_modes'] = {m: sum(1 for r in R for v in r['voice'] if v['mode'] == m) for m in ('llm', 'template', 'template_fallback')}
    sums = [s for r in R for s in r['summaries']]
    out['summary']['all'] = len(sums)
    out['summary']['fallback'] = sum(1 for s in sums if s.get('mode') != 'llm')
    out['summary']['fallback_why'] = [s['check']['why'] for s in sums if s.get('mode') != 'llm']
    ms_s = [x['llm_ms'] for x in jobs]
    out['time'] = {'status_public_median_ms': pct(ms_s, .5), 'status_public_p95_ms': pct(ms_s, .95), 'status_public_max_ms': max(ms_s),
                   'status_public_over3s': sum(1 for m in ms_s if m > 3000), 'status_public_n': len(ms_s),
                   'summary_median_ms': pct([s['ms'] for s in sums], .5), 'summary_max_ms': max(s['ms'] for s in sums),
                   'summary_over3s': sum(1 for s in sums if s['ms'] > 3000),
                   'analysis_ms': [a['ms'] for a in an], 'analysis_over6s': sum(1 for a in an if a['ms'] > 6000)}
    frag = sum(len((x.get('check_control') or {}).get('fragments', [])) for x in used if x['control_mode'] == 'llm')
    nsent = sum((x.get('check_control') or {}).get('n_sent', 0) for x in used if x['control_mode'] == 'llm')
    out['status']['fragments_auto'] = f'{frag}/{nsent}'
    out['summary']['fragments_auto'] = f"{sum(len(s['check'].get('fragments', [])) for s in sums if s.get('mode') == 'llm')}/{sum(len(W2.sentences(s['text'])) for s in sums if s.get('mode') == 'llm')}"
    fab = 0
    for i in st + vo + su:
        if [n for n in W2.numbers_in(i['text']) if n not in W2.allowed_numbers(i['facts'])]:
            fab += 1
    out['fabrication_numbers'] = fab
    out['analyses'] = [{'run': a['run'], 'trigger': a['trigger'], 'clock': a['clock'], 'ms': a['ms'],
                        'replaced': (a['out'] or {}).get('diag_replaced'), 'expect': a['expect'][1:4] if a['expect'] else None,
                        'auto': auto_an(a), 'claude': rv.get('AN:' + a['run'] + ':' + a['clock'], [None])[0]} for a in an]
    out['need_review'] = {k: len(v) for k, v in need.items()}
    mem = os.path.join(HERE, '..', 'results', name, 'mem.json')
    if os.path.exists(mem):
        out['gpu_peak_mb'] = json.load(open(mem))['gpu_peak_mb']
    json.dump(out, open(os.path.join(HERE, '..', 'results', name, 'score.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump(need, open(os.path.join(HERE, '..', 'results', name, 'need_review.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    rnd = random.Random(20261201)
    sample = {'status': rnd.sample(st, min(20, len(st))), 'summary': rnd.sample(su, min(20, len(su))),
              'public': rnd.sample(vo, min(20, len(vo))), 'analysis': an}
    for k in ('status', 'summary', 'public'):
        sample[k].sort(key=lambda i: (i['run'], i['t']))
    seen, flagged = set(), []
    for who, items in (('status', st), ('summary', su), ('public', vo)):
        for i in items:
            if i.get('judge') in ('wrong', 'unclear') and i['text'] not in seen:
                seen.add(i['text'])
                flagged.append(dict(i, who=who, count=sum(1 for x in items if x['text'] == i['text'])))
    sample['flagged'] = flagged
    json.dump(sample, open(os.path.join(HERE, '..', 'results', name, 'sample.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in out.items()}, ensure_ascii=False, indent=1))


def auto_an(a):
    e = a['expect']
    if not e or not a.get('out'):
        return None
    kind, cre, are = e[1], e[4], e[5]
    d, act = a['out']['diagnosis'], a['out']['action']
    if kind == 'cause':
        return '맞음' if re.search(cre, d, re.I) and re.search(are, act, re.I) else '틀림'
    return '맞음' if re.search(cre, d, re.I) and re.search(are, act, re.I) else '틀림(없는 문제)'


if __name__ == '__main__':
    main()
