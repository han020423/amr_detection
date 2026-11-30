"""v2: 61개 상황을 가상 시계로 돌린다(ROS 없이, 영어 문장만).

python run.py --llm none --name v2_template
python run.py --llm hf:C:/Users/RND-001/llm_models/Qwen3-4B-Instruct-2507 --name v2_q4b_en
결과: ../results/<이름>/scenarios.jsonl
"""
import argparse
import json
import os
import time

import llm as L
import writer as W
from engine import Engine
from scenarios import build

HERE = os.path.dirname(os.path.abspath(__file__))


def check_expect(f, exp):
    got = {}
    for k, v in exp.items():
        ob, b, p, r, rp = f['obstacle'], f['battery'], f['people'], f['route'], f['stop_repeat']
        if k == 'drive':
            g = f['drive']
        elif k == 'reason':
            g = f['reason']
        elif k == 'what':
            g = ob['what'] if ob else None
        elif k == 'level':
            g = b['level'] if b else '모름'
        elif k == 'people':
            g = '모름' if p is None else p['count']
        elif k == 'anomaly':
            kinds = [a['kind'] for a in f['anomalies']]
            g = v if v in kinds else kinds
        elif k == 'repeat':
            g = (rp or {}).get('count', 0)
            g = v if g >= v else g
        elif k == 'replans':
            g = v if f['replans_10min'] >= v else f['replans_10min']
        elif k == 'recovery':
            g = (f['recovery'] or {}).get('kind')
        elif k == 'wp_left':
            g = (r or {}).get('wp_left')
        elif k == 'asleep':
            g = f['asleep']
        elif k == 'remaining':
            g = (r or {}).get('remaining_m')
            if v is not None and g is not None and v[0] <= g <= v[1]:
                g = v
        else:
            raise KeyError(k)
        got[k] = g
    return {'want': exp, 'got': got, 'ok': all(got[k] == v for k, v in exp.items())}


def check_voice(sc, eng):
    kinds = [v['kind'] for v in eng.voice_log]
    nk = [n['kind'] for n in eng.notices]
    res = [{'rule': f'안내 있음:{k}', 'ok': k in kinds} for k in sc.voice_must]
    res += [{'rule': f'안내 없음:{k}', 'ok': k not in kinds} for k in sc.voice_must_not]
    for k, word in sc.voice_text.items():
        texts = [v['text'] for v in eng.voice_log if v['kind'] == k and v['mode'] == 'template']
        res.append({'rule': f'안내 글:{k}∋{word}', 'ok': bool(texts) and all(word in t for t in texts)})
    res += [{'rule': f'안내 수:{k}={n}', 'ok': kinds.count(k) == n, 'got': kinds.count(k)} for k, n in sc.voice_count.items()]
    res += [{'rule': f'관제 알림:{k}', 'ok': k in nk} for k in sc.notice_must]
    return res


def run_one(sc, cfg, wr):
    eng = Engine(cfg, wr, lift_present=sc.lift, places=cfg['places']['table'])
    hz = cfg['tick_hz']
    exp_at = {round(t * hz): e for t, e in sc.expects}
    expects, facts_at = [], []
    t0 = time.perf_counter()
    for i in range(int(sc.dur * hz) + 1):
        t = i / hz
        for topic, msg in sc.messages(t, i):
            eng.feed(topic, msg, t)
        eng.tick(t)
        if i in exp_at:
            r = check_expect(eng.f, exp_at[i])
            r['t'] = t
            expects.append(r)
            facts_at.append({'t': t, 'facts': W.render(eng.f)})
    us = sorted(eng.tmpl_us)
    return {'id': sc.id, 'cat': sc.cat, 'title': sc.title, 'robot': sc.robot, 'dur': sc.dur, 'status': eng.status_log,
            'voice': eng.voice_log, 'dropped': eng.dropped, 'notices': eng.notices, 'llm': eng.llm_log, 'shadow': eng.shadow,
            'expects': expects, 'voice_checks': check_voice(sc, eng), 'facts_at': facts_at,
            'template_us_median': us[len(us) // 2], 'template_us_max': us[-1], 'wall_s': round(time.perf_counter() - t0, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--llm', default='none')
    ap.add_argument('--name', required=True)
    ap.add_argument('--only')
    a = ap.parse_args()
    cfg = json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8'))
    model = L.make(a.llm, cfg['llm']['where'])
    wr = None
    if model is not None:
        model.chat('test', 'ok', 4)
        wr = W.Writer(model, [p['name'] for p in cfg['places']['table']], cfg['llm']['max_tokens'])
    out = os.path.join(HERE, '..', 'results', a.name)
    os.makedirs(out, exist_ok=True)
    scs = build()
    if a.only:
        scs = [s for s in scs if s.id in set(a.only.split(','))]
    with open(os.path.join(out, 'scenarios.jsonl'), 'w', encoding='utf-8', newline='\n') as fo:
        for sc in scs:
            r = run_one(sc, cfg, wr)
            r['model'] = 'template' if model is None else model.name
            fo.write(json.dumps(r, ensure_ascii=False) + '\n')
            fo.flush()
            bad = [e for e in r['expects'] if not e['ok']] + [v for v in r['voice_checks'] if not v['ok']]
            print(f"{sc.id} {sc.title} | LLM {len(r['llm'])} | 안내 {len(r['voice'])} | 알림 {len(r['notices'])} | 실패 {len(bad)} | {r['wall_s']}s", flush=True)
            for b in bad:
                print('   ', json.dumps(b, ensure_ascii=False))
    if model is not None:
        json.dump({'gpu_peak_mb': model.memory_mb()}, open(os.path.join(out, 'mem.json'), 'w'))
    print('끝', out)


if __name__ == '__main__':
    main()
