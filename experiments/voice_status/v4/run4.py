"""v4 실행: 평소 운행 4개(또는 --tune 1개)를 가상 시계로.

python run4.py --name v4_dry                     # LLM 없이(틀 문장만): 흐름·사건·기대값 점검
python run4.py --llm hf:<Qwen3-4B> --name v4_q4b
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v2'))
import llm as L  # noqa: E402

sys.path.insert(0, HERE)
from engine4 import Engine  # noqa: E402
from scen4 import build  # noqa: E402


def run_one(sc, cfg, model):
    eng = Engine(cfg, model, lift_present=sc.lift)
    hz = cfg['tick_hz']
    t0 = time.perf_counter()
    for i in range(int(sc.dur * hz) + 1):
        t = i / hz
        for topic, msg in sc.messages(t, i):
            eng.feed(topic, msg, t)
        eng.tick(t)
    if eng.status_log:
        eng.status_log[-1]['shown_s'] = round(sc.dur - eng.status_log[-1]['t'], 1)
    kinds = [v['kind'] for v in eng.voice_log]
    checks = {
        'arrive': (kinds.count('arrive'), sc.legs), 'start_at_least': (kinds.count('start'), sc.legs),
        'obstacle_stop_at_least': (kinds.count('obstacle_stop'), sc.person_stops), 'lift': (kinds.count('lift'), sc.lifts),
        'leg_summaries': (sum(1 for x in eng.summaries if x['kind'] == 'leg_done'), sc.legs),
        'analyses': ([a['trigger'] for a in eng.analyses], [a[0] for a in sc.an_expect]),
        'danger_voice': (sum(1 for k in kinds if k in ('estop', 'motor_fault', 'backup')), 0),
    }
    return {'id': sc.id, 'title': sc.title, 'robot': sc.robot, 'dur': sc.dur, 'status': eng.status_log, 'voice': eng.voice_log,
            'dropped': eng.dropped, 'llm': eng.llm_log, 'summaries': eng.summaries, 'analyses': eng.analyses,
            'an_expect': sc.an_expect, 'checks': checks, 'events': eng.fb.events, 'wall_s': round(time.perf_counter() - t0, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--llm', default='none')
    ap.add_argument('--name', required=True)
    ap.add_argument('--tune', action='store_true')
    ap.add_argument('--only')
    a = ap.parse_args()
    cfg = json.load(open(os.path.join(HERE, '..', 'v2', 'config.json'), encoding='utf-8'))
    model = L.make(a.llm, cfg['llm']['where'])
    if model is not None:
        model.chat('test', 'ok', 4)
    out = os.path.join(HERE, '..', 'results', a.name)
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, 'runs.jsonl'), 'w', encoding='utf-8', newline='\n') as fo:
        for sc in build(a.tune):
            if a.only and sc.id not in a.only.split(','):
                continue
            r = run_one(sc, cfg, model)
            r['model'] = 'none' if model is None else model.name
            fo.write(json.dumps(r, ensure_ascii=False, default=str) + '\n')
            fo.flush()
            print(f"{sc.id} | 상태 {len(r['status'])} 안내 {len(r['voice'])} 요약 {len(r['summaries'])} 분석 {len(r['analyses'])} | LLM {len(r['llm'])} | {r['wall_s']}s", flush=True)
            for k, v in r['checks'].items():
                ok = (v[0] >= v[1]) if k.endswith('_at_least') else (sorted(v[0]) == sorted(v[1]) if k == 'analyses' else v[0] == v[1])
                print(f"   {'OK ' if ok else 'BAD'} {k}: {v[0]} / 기대 {v[1]}")
    if model is not None:
        json.dump({'gpu_peak_mb': model.memory_mb()}, open(os.path.join(out, 'mem.json'), 'w'))
    print('끝', out)


if __name__ == '__main__':
    main()
