"""v8 결과의 LLM 원문에 v9 검사를 다시 적용(LLM 다시 안 돌림).
    python recheck9.py v8_q4b:A v8_q4b_c:C

사실(f)은 LLM과 무관하게 정해지므로 같은 운행을 LLM 없이 다시 돌려 각 LLM 요청 시각의 f를 되살린다.
옛 검사(v8)를 다시 적용해 저장된 결과와 같은지 먼저 확인하고(재현), 새 검사(v9) 결과와 비교한다.
"""
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v8'))
import run8  # noqa: E402
import engine8  # noqa: E402

sys.path.insert(0, HERE)
import check9  # noqa: E402

W, W2 = check9.W, check9.W2


def snapshots(sc, stage, cfg, times):
    run8.inputs6.MODE = 'latched'
    eng = engine8.Engine(cfg, None, lift_present=sc.lift)
    out = {}
    for i in range(int(sc.dur * 10) + 1):
        t = i / 10
        for topic, msg in sc.messages(t, i):
            for tp, m in run8.rename(topic, msg, stage):
                if run8.keep(tp, stage):
                    eng.feed(tp, m, t)
        eng.tick(t)
        if round(t, 2) in times:
            out[round(t, 2)] = copy.deepcopy(eng.f)
    return out


def check_with(old, text, f, facts, who, purpose):
    W2.state_errors = check9._state_errors if old else check9.state_errors9
    W.extra_errors = check9._extra_errors if old else check9.extra_errors9
    try:
        return W.check(text, f, facts, who, purpose, [])
    finally:
        W2.state_errors, W.extra_errors = check9.state_errors9, check9.extra_errors9


def main():
    cfg = json.load(open(os.path.join(HERE, '..', 'v2', 'config.json'), encoding='utf-8'))
    pool = {s.id: s for s in list(run8.build())}
    report = {}
    for spec in sys.argv[1:]:
        name, stage = spec.split(':')
        rs = [json.loads(l) for l in open(os.path.join(HERE, '..', 'results', name, 'runs.jsonl'), encoding='utf-8')]
        rs = [r for r in rs if r['stage'] == stage]
        rep = {'used': 0, 'old_fail': 0, 'new_fail': 0, 'reproduced': 0, 'not_reproduced': 0, 'newly_passed': [], 'still_fail': [],
               'newly_failed': [], 'public_old_fail': 0, 'public_new_fail': 0}
        for r in rs:
            jobs = [x for x in r['llm'] if x.get('control_llm') is not None]
            snap = snapshots(pool[r['id']], stage, cfg, {round(x['t_start'], 2) for x in jobs})
            for x in jobs:
                f = snap[round(x['t_start'], 2)]
                o = check_with(True, x['control_llm'], f, x['facts'], 'control', x['purpose'])
                n = check_with(False, x['control_llm'], f, x['facts'], 'control', x['purpose'])
                same = o['ok'] == x['check_control']['ok'] and o['why'] == x['check_control']['why']
                rep['reproduced' if same else 'not_reproduced'] += 1
                if x.get('used') in ('yes', 'voice_only'):
                    rep['used'] += 1
                    rep['old_fail'] += not o['ok']
                    rep['new_fail'] += not n['ok']
                    item = {'run': r['id'], 't': x['t_start'], 'text': x['control_llm'], 'old': o['state'] or o['why'], 'new': n['state'] or n['why'],
                            'facts': x['facts']}
                    if not o['ok'] and n['ok']:
                        rep['newly_passed'].append(item)
                    elif not n['ok']:
                        rep['still_fail'].append(item)
                    if o['ok'] and not n['ok']:
                        rep['newly_failed'].append(item)
                if x.get('purpose') and x.get('public_llm') is not None and x.get('used') in ('yes', 'voice_only'):
                    po = check_with(True, x['public_llm'], f, x['facts'], 'public', x['purpose'])
                    pn = check_with(False, x['public_llm'], f, x['facts'], 'public', x['purpose'])
                    rep['public_old_fail'] += not po['ok']
                    rep['public_new_fail'] += not pn['ok']
        report[spec] = rep
        print(f"== {spec}: 재현 {rep['reproduced']}/{rep['reproduced'] + rep['not_reproduced']} | 관제 탈락 v8 {rep['old_fail']}/{rep['used']} → v9 {rep['new_fail']}/{rep['used']}"
              f" | 새로 통과 {len(rep['newly_passed'])}, 새로 탈락 {len(rep['newly_failed'])} | 주변 탈락 {rep['public_old_fail']} → {rep['public_new_fail']}")
        for it in rep['newly_passed']:
            print('  통과됨', it['run'], it['t'], it['old'], '|', it['text'])
        for it in rep['still_fail']:
            print('  여전히 탈락', it['run'], it['t'], it['new'], '|', it['text'])
    json.dump(report, open(os.path.join(HERE, '..', 'results', 'v9_recheck.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
