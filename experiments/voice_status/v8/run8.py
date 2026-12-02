"""v8 실행: v6 엔진 + v8 문장 품질 고침(engine8). 운행·단계는 v4/v6과 같다(원인 분석 끔).
  python run8.py --llm hf:<Qwen3-4B> --name v8_q4b --runs R1,R2,R3,R4 --stages A
  python run8.py --llm hf:<Qwen3-4B> --name v8_q4b_c --runs R1,R2 --stages C
  python run8.py --llm hf:<Qwen3-4B> --name v8_tune --runs TUNE8 --stages A,C     # 다듬기 전용
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v6'))
import run6  # noqa: E402  (v5 패치 + 단계·이름 바꾸기)
from run6 import build, rename, keep, L  # noqa: E402

sys.path.insert(0, HERE)
import engine8  # noqa: E402
import inputs6  # noqa: E402
from scen8 import build_tune8  # noqa: E402

STAGES = run6.STAGES


def run_one(sc, cfg, model, stage):
    base = stage.split('_')[0]
    inputs6.MODE = 'stream' if stage == 'A_stream' else 'latched'
    eng = engine8.Engine(cfg, model, lift_present=sc.lift)
    hz = cfg['tick_hz']
    t0 = time.perf_counter()
    for i in range(int(sc.dur * hz) + 1):
        t = i / hz
        for topic, msg in sc.messages(t, i):
            for tp, m in rename(topic, msg, base):
                if keep(tp, base):
                    eng.feed(tp, m, t)
        eng.tick(t)
    if eng.status_log:
        eng.status_log[-1]['shown_s'] = round(sc.dur - eng.status_log[-1]['t'], 1)
    kinds = [v['kind'] for v in eng.voice_log]
    return {'id': sc.id, 'stage': stage, 'title': sc.title, 'dur': sc.dur, 'status': eng.status_log, 'voice': eng.voice_log,
            'dropped': eng.dropped, 'llm': eng.llm_log, 'summaries': eng.summaries, 'events': eng.fb.events,
            'counts': {'arrive': kinds.count('arrive'), 'start': kinds.count('start'), 'obstacle_stop': kinds.count('obstacle_stop'),
                       'lift': kinds.count('lift'), 'legs': sc.legs, 'person_stops': sc.person_stops, 'lifts': sc.lifts},
            'wall_s': round(time.perf_counter() - t0, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--llm', default='none')
    ap.add_argument('--name', required=True)
    ap.add_argument('--stages', default='A')
    ap.add_argument('--runs', default='R1,R2,R3,R4')
    a = ap.parse_args()
    cfg = json.load(open(os.path.join(HERE, '..', 'v2', 'config.json'), encoding='utf-8'))
    model = L.make(a.llm, cfg['llm']['where'])
    if model is not None:
        model.chat('test', 'ok', 4)
    out = os.path.join(HERE, '..', 'results', a.name)
    os.makedirs(out, exist_ok=True)
    pool = list(build()) + build_tune8()
    runs = [s for s in pool if s.id in a.runs.split(',')]
    with open(os.path.join(out, 'runs.jsonl'), 'a', encoding='utf-8', newline='\n') as fo:
        for st in a.stages.split(','):
            for sc in runs:
                r = run_one(sc, cfg, model, st)
                r['model'] = 'none' if model is None else model.name
                fo.write(json.dumps(r, ensure_ascii=False, default=str) + '\n')
                fo.flush()
                print(f"{st} {sc.id} | 상태 {len(r['status'])} 안내 {len(r['voice'])} 요약 {len(r['summaries'])} | LLM {len(r['llm'])} | {r['counts']} | {r['wall_s']}s", flush=True)
    print('끝', out)


if __name__ == '__main__':
    main()
