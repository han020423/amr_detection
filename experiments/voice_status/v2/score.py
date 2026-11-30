"""v2 채점. python score.py <결과 이름>... → ../results/<이름>/score.json + 화면 요약.

틀린 말 자동 표시는 writer.state_errors(실시간 검사와 같은 규칙)와 숫자·장소 검사. 내보낸 LLM 문장은 따로 직접 읽어 정한다(review).
"""
import json
import os
import re
import sys

import writer as W

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name):
    return [json.loads(l) for l in open(os.path.join(HERE, '..', 'results', name, 'scenarios.jsonl'), encoding='utf-8')]


def omission(text, facts, who, purpose, notice):
    t = text.lower()
    g = lambda k: (re.search(rf'^{k}: (.*)$', facts, re.M) or [None, ''])[1].lower()
    miss = []
    if who == 'public':
        words = {'start': r'start|mov|leav|depart|go', 'arrive': r'arriv|reach', 'lift': r'lift'}
        if purpose in words and not re.search(words[purpose], t):
            miss.append('event')
        return miss
    drive, reason = g('Drive state'), g('Stop reason')
    if drive.startswith('stopped'):
        keys = {'emergency': 'emergency', 'motor': 'motor', 'localization': 'locali|position', 'safety zone': 'safety|zone',
                'path brake': 'brake|path', 'obstacle': 'obstacle|person|people|kiosk|chair|forklift|cart|amr|object|something',
                'drive on hold': 'hold', 'stale': 'stale|command', 'cause unknown': 'unknown'}
        k = next((v for kk, v in keys.items() if reason.startswith(kk)), None)
        if k and not re.search(k, t):
            miss.append('stop reason')
    if g('Recovery') and not re.search(r'back|revers|rotat|turn|spin|wait|recover', t):
        miss.append('recovery')
    if re.search(r'\((low|critical)\)', g('Battery')) and 'battery' not in t:
        miss.append('battery')
    if 'motor' in g('Faults') and 'motor' not in t:
        miss.append('motor')
    if g('Localization') not in ('tracking', 'unknown', '') and not re.search('locali|position', t):
        miss.append('localization')
    m = re.search(r'replans in last 10 min: (\d+)', facts.lower())
    if m and int(m.group(1)) >= 3 and not re.search('replan|path', t):
        miss.append('replans')
    if g('Path failure') and not re.search('fail|no path|path', t):
        miss.append('path failure')
    nk = {'request_rejected': 'reject|request', 'goal_changed': 'goal|destination|chang', 'canceled': 'cancel',
          'loc_lost': 'locali|position', 'loc_regained': 'locali|position', 'node_down': 'node|monitor', 'sleep': 'sleep|asleep|sensor',
          'wake': 'wake|awake|sensor', 'path_fail': 'fail|path', 'replan_repeat': 'replan', 'blocked_long': 'block|stopped',
          'waypoint': 'waypoint'}
    if notice in nk and not re.search(nk[notice], t):
        miss.append('notice:' + notice)
    return miss


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))] if xs else None


def score(name):
    R = load(name)
    o = {'run': name, 'model': R[0]['model']}
    ex = [e for r in R for e in r['expects']]
    vc = [v for r in R for v in r['voice_checks']]
    o['rule_expect'] = f"{sum(e['ok'] for e in ex)}/{len(ex)}"
    o['voice_expect'] = f"{sum(v['ok'] for v in vc)}/{len(vc)}"
    o['rule_fail'] = [(r['id'], x) for r in R for x in r['expects'] + r['voice_checks'] if not x['ok']]
    o['template_us_median'] = round(sorted(r['template_us_median'] for r in R)[len(R) // 2], 1)
    o['template_us_max'] = round(max(r['template_us_max'] for r in R), 1)
    if R[0]['model'] == 'template':
        return o
    rows = []
    for r in R:
        for i, x in enumerate(r['llm']):
            for who in ('control', 'public'):
                if who == 'public' and not x['purpose']:
                    continue
                txt, ck = x.get(who + '_llm'), x.get('check_' + who)
                row = {'id': r['id'], 'cat': r['cat'], 'i': i, 'who': who, 'purpose': x['purpose'], 'notice': x['notice'],
                       'shadow': x.get('shadow') and who == 'public', 'used': x.get('used'), 'llm': txt, 'tmpl': x.get(who + '_tmpl'),
                       'final_mode': x.get(who + '_mode'), 'why': ck['why'] if ck else ['parse'], 'state': ck['state'] if ck else [],
                       'fragments': ck['fragments'] if ck else [], 'n_sent': ck['n_sent'] if ck else 0,
                       'miss': omission(txt, x['facts'], who, x['purpose'], x['notice']) if txt else [],
                       'miss_tmpl': omission(x.get(who + '_tmpl') or '', x['facts'], who, x['purpose'], x['notice'])}
                rows.append(row)
    o['rows'] = rows
    got = [r for r in rows if r['llm'] is not None]
    o['llm_calls'] = sum(len(r['llm']) for r in R)
    o['parse_fail'] = sum(1 for r in R for x in r['llm'] if not x['parsed'])
    for who in ('control', 'public'):
        g = [r for r in got if r['who'] == who]
        sent = sum(r['n_sent'] for r in g)
        frag = sum(len(r['fragments']) for r in g)
        passed = [r for r in g if r['final_mode'] == 'llm']
        o[who] = {
            'llm_sentences': len(g),
            'fail_number': sum('number' in r['why'] for r in g), 'fail_place': sum('place' in r['why'] for r in g),
            'fail_state': sum('state' in r['why'] for r in g), 'fail_length': sum('length' in r['why'] for r in g),
            'fail_empty': sum('empty' in r['why'] for r in g), 'passed': len(passed),
            'fragment_sentences': f'{frag}/{sent}', 'fragment_rate': round(frag / sent, 3) if sent else None,
            'miss_llm_passed': f"{sum(1 for r in passed if r['miss'])}/{len(passed)}",
            'miss_tmpl_same': f"{sum(1 for r in passed if r['miss_tmpl'])}/{len(passed)}",
        }
        if who == 'public':
            sh = [r for r in g if r['shadow']]
            o['public']['shadow'] = {'n': len(sh), 'fail_any': sum(1 for r in sh if r['why']), 'fail_state': sum('state' in r['why'] for r in sh)}
    # 내보낸 문장
    exp_c = [(r['id'], s, r['llm'][s['llm_idx']]) for r in R for s in r['status'] if s['mode'] == 'llm']
    exp_v = [(r['id'], v, r['llm'][v['llm_idx']]) for r in R for v in r['voice'] if v['mode'] == 'llm']
    fab = 0
    for rid, s, x in exp_c + exp_v:
        if [n for n in W.numbers_in(s['text']) if n not in W.allowed_numbers(x['facts'])]:
            fab += 1
    o['exported'] = {'status_all': sum(len(r['status']) for r in R), 'status_llm': len(exp_c),
                     'status_llm_unique': len({s['text'] for _, s, _ in exp_c}), 'voice_all': sum(len(r['voice']) for r in R),
                     'voice_llm': len(exp_v), 'fabrication': fab,
                     'voice_modes': {m: sum(1 for r in R for v in r['voice'] if v['mode'] == m) for m in ('template', 'llm', 'template_fallback')}}
    ms = [x['llm_ms'] for r in R for x in r['llm']]
    o['time_ms'] = {'median': pct(ms, .5), 'p95': pct(ms, .95), 'max': max(ms), 'over3s': sum(m > 3000 for m in ms), 'n': len(ms)}
    d = sorted(x['t_done'] - x['t_start'] for r in R for x in r['llm'] if x.get('used') == 'yes')
    o['replace_delay_s'] = {'median': round(pct(d, .5), 2), 'max': round(d[-1], 2)} if d else None
    o['tokens'] = {'in_median': pct([x['tokens_in'] for r in R for x in r['llm']], .5), 'out_median': pct([x['tokens_out'] for r in R for x in r['llm']], .5)}
    o['discarded'] = sum(1 for r in R for x in r['llm'] if x.get('used') == 'discarded_state_changed')
    mem = os.path.join(HERE, '..', 'results', name, 'mem.json')
    if os.path.exists(mem):
        o['gpu_peak_mb'] = json.load(open(mem))['gpu_peak_mb']
    return o


def main():
    for name in sys.argv[1:]:
        o = score(name)
        json.dump(o, open(os.path.join(HERE, '..', 'results', name, 'score.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(json.dumps({k: v for k, v in o.items() if k not in ('rows',)}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
