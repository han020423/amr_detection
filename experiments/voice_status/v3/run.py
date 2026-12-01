"""v3: 분석 순간(사건 때만)에 LLM 분석 칸을 만든다. 실시간 상태 문장은 v2 그대로라 여기서는 틀 문장만 같이 적는다.

python run.py --llm none --name v3_dry          # 분석 순간·사실 글만(LLM 없음)
python run.py --llm hf:<Qwen3-4B> --name v3_q4b    # 본 시험 18개
python run.py --llm hf:<Qwen3-4B> --name v3_tune --tune   # 다듬기용 3개
"""
import argparse
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v2'))
import llm as L  # noqa: E402
import templates as T  # noqa: E402
from facts import FactBuilder  # noqa: E402
from inputs import Inputs  # noqa: E402

import analyze as A  # noqa: E402
from scen3 import build  # noqa: E402

OB = ('obstacle_front', 'obstacle_rear', 'safety_stop', 'path_brake')


class Triggers:
    def __init__(self):
        self.last = {}
        self.done_stop = set()
        self.pending = []  # (시각, 종류)

    def ok(self, kind, now, cool):
        if now - self.last.get(kind, -1e9) < cool:
            return False
        self.last[kind] = now
        return True

    def check(self, f, fb, hist, now):
        out = []
        new = [e for e in fb.events if e['t'] == now]
        evs = fb.events
        for e in new:
            k = e['kind']
            if k == 'stop' and e['pose']:
                same = [x for x in evs if x['kind'] == 'stop' and x['pose'] and now - x['t'] <= 3600
                        and math.hypot(x['pose']['x'] - e['pose']['x'], x['pose']['y'] - e['pose']['y']) <= 1.5]
                if len(same) >= 3 and self.ok('repeat_stop', now, 120):
                    out.append('repeat_stop')
                if f['reason'] == 'stale_cmd' and sum(1 for x in evs if x['kind'] == 'stop' and 'stale' in x['detail'] and now - x['t'] <= 600) >= 2:
                    out.append('stale_repeat')
            if k == 'path_fail':
                out.append('path_fail')
            if k == 'loc_regained':
                out.append('loc_regained')
            if k == 'battery':
                out.append('battery')
            if k == 'motor_warning' and self.ok('motor_warn', now, 60):
                out.append('motor_warn')
            if k == 'error' and e['detail'].startswith('motor'):
                out.append('motor_fault')
            if k == 'node_down':
                out.append('node_down')
            if k == 'recovery_end' and sum(1 for x in evs if x['kind'] == 'recovery_start' and now - x['t'] <= 600) >= 2:
                self.pending.append((now + 5, 'recovery_repeat'))
            if k == 'error' and 'RPM topic timeout' in e['detail'] and sum(1 for x in evs if x['kind'] == 'error' and 'RPM topic timeout' in x['detail'] and now - x['t'] <= 600) >= 2:
                out.append('sensor_fault')
        if f['replans_10min'] >= 3 and self.ok('replan_repeat', now, 600):
            out.append('replan_repeat')
        if f['loc_lost'] and fb.prev and f['drive'] == 'stopped':
            pass
        lost_since = [e for e in evs if e['kind'] == 'loc_lost']
        if f['loc_lost'] and lost_since and now - lost_since[-1]['t'] >= 5 and ('loc_lost', lost_since[-1]['t']) not in self.done_stop:
            self.done_stop.add(('loc_lost', lost_since[-1]['t']))
            out.append('loc_lost')
        stops = [e for e in evs if e['kind'] == 'stop']
        if f['drive'] == 'stopped' and stops:
            key = stops[-1]['t']
            if f['reason'] in OB and (f['stopped_s'] or 0) >= 30 and ('blocked', key) not in self.done_stop:
                self.done_stop.add(('blocked', key))
                out.append('blocked_long')
            if f['reason'] == 'unknown' and (f['stopped_s'] or 0) >= 10 and ('unknown', key) not in self.done_stop:
                self.done_stop.add(('unknown', key))
                out.append('unknown_stop')
        if hist.asleep_since is not None and now - hist.asleep_since >= 1200 and 'idle_long' not in self.last:
            self.last['idle_long'] = now
            out.append('idle_long')
        if hist.request_t is not None and not hist.moved_since_request and now - hist.request_t >= 30 and ('nomo', hist.request_t) not in self.done_stop:
            self.done_stop.add(('nomo', hist.request_t))
            out.append('no_motion')
        for p in [p for p in self.pending if p[0] <= now]:
            self.pending.remove(p)
            out.append(p[1])
        return out


def run_one(sc, cfg, model):
    inp = Inputs(cfg['stale_s'], sc.lift)
    fb = FactBuilder(cfg, sc.lift, cfg['places']['table'])
    hist = A.History()
    trig = Triggers()
    hz = cfg['tick_hz']
    out = []
    for i in range(int(sc.dur * hz) + 1):
        t = i / hz
        for topic, msg in sc.messages(t, i):
            inp.update(topic, msg, t)
        f = fb.build(inp, t)
        hist.update(f, inp, t)
        for kind in trig.check(f, fb, hist, t):
            lines = A.facts_lines(f, fb.events, hist, inp, t, kind)
            rec = {'t': t, 'clock': f['clock'], 'trigger': kind, 'lines': lines, 'tmpl_en': T.control(f, 'en'), 'tmpl_ko': T.control(f, 'ko')}
            if model is not None:
                raw, info, ms = A.run_llm(model, lines)
                d = A.parse(raw)
                rec.update(raw=raw, ms=ms, tokens_in=info.get('prompt'), tokens_out=info.get('gen'), parsed=d is not None)
                if d is not None:
                    rec['llm'] = d
                    rec['out'], rec['check'] = A.check_analysis(d, lines, f)
            out.append(rec)
    judged = [r for r in out if r['trigger'] == sc.judge]
    return {'id': sc.id, 'title': sc.title, 'dur': sc.dur, 'kind': sc.kind, 'judge': sc.judge, 'exp_cause': sc.exp_cause,
            'exp_action': sc.exp_action, 'cause_re': sc.cause_re, 'action_re': sc.action_re,
            'analyses': out, 'judged_idx': out.index(judged[0]) if judged else None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--llm', default='none')
    ap.add_argument('--name', required=True)
    ap.add_argument('--tune', action='store_true')
    a = ap.parse_args()
    cfg = json.load(open(os.path.join(HERE, '..', 'v2', 'config.json'), encoding='utf-8'))
    model = L.make(a.llm, cfg['llm']['where'])
    if model is not None:
        model.chat('test', 'ok', 4)
    outd = os.path.join(HERE, '..', 'results', a.name)
    os.makedirs(outd, exist_ok=True)
    with open(os.path.join(outd, 'scenarios.jsonl'), 'w', encoding='utf-8', newline='\n') as fo:
        for sc in build(a.tune):
            r = run_one(sc, cfg, model)
            r['model'] = 'none' if model is None else model.name
            fo.write(json.dumps(r, ensure_ascii=False) + '\n')
            j = r['analyses'][r['judged_idx']] if r['judged_idx'] is not None else None
            print(f"{sc.id} {sc.title} | 분석 {len(r['analyses'])}번 {[x['trigger'] for x in r['analyses']]} | 판정 대상 {'있음' if j else '없음!'}"
                  + (f" | {j.get('ms')}ms" if j and j.get('ms') else ''), flush=True)
            if j and j.get('llm'):
                print('    D:', j['llm'].get('diagnosis'), j['llm'].get('evidence'), '| A:', j['llm'].get('action'), '| replaced' if j['out']['diag_replaced'] else '', j['check']['diag_why'])
    if model is not None:
        json.dump({'gpu_peak_mb': model.memory_mb()}, open(os.path.join(outd, 'mem.json'), 'w'))
    print('끝', outd)


if __name__ == '__main__':
    main()
