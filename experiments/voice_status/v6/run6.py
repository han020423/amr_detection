"""v6: 규칙(사실 정리) 고침 뒤 다시 시험. 지시문·기준·운행은 v4/v5와 같다. 원인 분석은 끔(v4 결론).

단계(v5와 같은 뜻) A 전부, B 경로 없음, C 주행 단계 없음, E 첫 목록만, F 최소
추가 A_stream / A_latched: 토픽은 전부 있되 route_status·velocity_status를 '바뀔 때만' 보냄
  - A_stream : 입력 층이 계속 오는 값으로 봄(3초 넘으면 모름)
  - A_latched: 바뀔 때만 오는 값으로 봄(마지막 값 유지, 60초 넘으면 모름)
그 밖의 단계는 모두 latched(기본) + 2Hz로 보냄(v5와 같은 운행).

python run6.py --llm hf:<Qwen3-4B> --name v6_q4b [--stages A,B,C,E,F,A_stream,A_latched]
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v5'))
import run5  # noqa: E402  (v5 패치: 입력 층·분석 끔·경로 없을 때 틀 문장)
from run5 import rename, keep, build, L  # noqa: E402

sys.path.insert(0, HERE)
import engine6  # noqa: E402
import inputs6  # noqa: E402

STAGES = dict(run5.STAGES)
STAGES['A_stream'] = ('전부, 바뀔 때만 + stream', None, ())
STAGES['A_latched'] = ('전부, 바뀔 때만 + latched', None, ())
CHANGE_TOPICS = ('/real_amr/saved_map/route_status', '/real_amr/saved_map/velocity_status')


def run_one(sc, cfg, model, stage):
    base = stage.split('_')[0]
    change_only = '_' in stage
    inputs6.MODE = 'stream' if stage == 'A_stream' else 'latched'
    eng = engine6.Engine(cfg, model, lift_present=sc.lift)
    last = {}
    hz = cfg['tick_hz']
    t0 = time.perf_counter()
    for i in range(int(sc.dur * hz) + 1):
        t = i / hz
        for topic, msg in sc.messages(t, i):
            for tp, m in rename(topic, msg, base):
                if not keep(tp, base):
                    continue
                if change_only and tp in CHANGE_TOPICS:
                    k = json.dumps(m, sort_keys=True, default=str)
                    if last.get(tp) == k:
                        continue
                    last[tp] = k
                eng.feed(tp, m, t)
        eng.tick(t)
    if eng.status_log:
        eng.status_log[-1]['shown_s'] = round(sc.dur - eng.status_log[-1]['t'], 1)
    kinds = [v['kind'] for v in eng.voice_log]
    return {'id': sc.id, 'stage': stage, 'title': sc.title, 'dur': sc.dur, 'status': eng.status_log, 'voice': eng.voice_log,
            'dropped': eng.dropped, 'llm': eng.llm_log, 'summaries': eng.summaries, 'events': eng.fb.events,
            'counts': {'arrive': kinds.count('arrive'), 'start': kinds.count('start'), 'obstacle_stop': kinds.count('obstacle_stop'),
                       'lift': kinds.count('lift'), 'legs': sc.legs, 'person_stops': sc.person_stops, 'lifts': sc.lifts,
                       'leg_summaries': sum(1 for x in eng.summaries if x['kind'] in ('leg_done', 'leg_end')),
                       'leg_end_unconfirmed': sum(1 for x in eng.summaries if x['kind'] == 'leg_end'),
                       'progress_summaries': sum(1 for x in eng.summaries if x['kind'] == 'progress')},
            'mode': inputs6.MODE, 'change_only': change_only, 'wall_s': round(time.perf_counter() - t0, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--llm', default='none')
    ap.add_argument('--name', required=True)
    ap.add_argument('--stages', default='A,B,C,E,F,A_stream,A_latched')
    ap.add_argument('--runs', default='R1,R2')
    a = ap.parse_args()
    cfg = json.load(open(os.path.join(HERE, '..', 'v2', 'config.json'), encoding='utf-8'))
    model = L.make(a.llm, cfg['llm']['where'])
    if model is not None:
        model.chat('test', 'ok', 4)
    out = os.path.join(HERE, '..', 'results', a.name)
    os.makedirs(out, exist_ok=True)
    runs = [s for s in build() if s.id in a.runs.split(',')]
    with open(os.path.join(out, 'runs.jsonl'), 'a', encoding='utf-8', newline='\n') as fo:
        for st in a.stages.split(','):
            for sc in runs:
                r = run_one(sc, cfg, model, st)
                r['model'] = 'none' if model is None else model.name
                fo.write(json.dumps(r, ensure_ascii=False, default=str) + '\n')
                fo.flush()
                print(f"{st}({STAGES[st][0]}) {sc.id} | 상태 {len(r['status'])} 안내 {len(r['voice'])} 요약 {len(r['summaries'])} | LLM {len(r['llm'])} | {r['counts']} | {r['wall_s']}s", flush=True)
    if model is not None:
        json.dump({'gpu_peak_mb': model.memory_mb()}, open(os.path.join(out, 'mem.json'), 'w'))
    print('끝', out)


if __name__ == '__main__':
    main()
