"""44개 상황을 가상 시계로 돌린다. ROS 없이 함수·파일 출력.

python run.py --llm none                       # 규칙+틀 문장만
python run.py --llm hf:<Qwen3-4B 폴더> --lang ko
python run.py --llm hf:<Qwen3-4B 폴더> --lang en  # 영어로 만든 뒤 운영 번역기
python run.py --llm hfvl:<Qwen3-VL-4B 폴더> --lang ko
결과: results/<이름>/scenarios.jsonl (상황마다 /amr/status/text·/amr/voice/text 기록, LLM 기록, 규칙 기대값 확인)
"""
import argparse
import datetime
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
    ob, b, p, pr, rp = f['obstacle'], f['battery'], f['people'], f['progress'] or {}, f['stop_repeat']
    for k, v in exp.items():
        if k == 'drive':
            g = f['drive']
        elif k == 'reason':
            g = f['stop_reason']
        elif k == 'what':
            g = ob['what'] if ob else None
        elif k == 'level':
            g = b['level'] if b else '모름'
        elif k == 'people':
            g = '모름' if p is None else p['count']
        elif k == 'anomaly':
            kinds = [a['kind'] for a in f['anomalies']]
            g = v if v in kinds else kinds
        elif k == 'location':
            g = f['location']
        elif k == 'repeat':
            g = rp['count'] if rp else 0
            g = v if g >= v else g
        elif k == 'late':
            g = bool(pr.get('late_min'))
        else:
            raise KeyError(k)
        got[k] = g
    return {'want': exp, 'got': got, 'ok': all(got[k] == v for k, v in exp.items())}


def check_voice(sc, vlog):
    kinds = [v['kind'] for v in vlog]
    res = []
    for k in sc.voice_must:
        res.append({'rule': f'안내 있음:{k}', 'ok': k in kinds})
    for k in sc.voice_must_not:
        res.append({'rule': f'안내 없음:{k}', 'ok': k not in kinds})
    for k, word in sc.voice_text.items():
        texts = [v['text'] for v in vlog if v['kind'] == k]
        res.append({'rule': f'안내 글:{k}∋{word}', 'ok': bool(texts) and all(word in t for t in texts)})
    for k, n in sc.voice_count.items():
        res.append({'rule': f'안내 수:{k}={n}', 'ok': kinds.count(k) == n, 'got': kinds.count(k)})
    return res


def run_one(sc, cfg, wr):
    eng = Engine(cfg, wr, lift_present=sc.lift, places=sc.places)
    hz = cfg['tick_hz']
    n = int(sc.dur * hz) + 1
    exp_at = {round(t * hz): e for t, e in sc.expects}
    expects = []
    t0 = time.perf_counter()
    for i in range(n):
        t = i / hz
        for topic, msg in sc.messages(t, i):
            eng.feed(topic, msg, t)
        eng.tick(t)
        if i in exp_at:
            r = check_expect(eng.f, exp_at[i])
            r['t'] = t
            expects.append(r)
            eng.facts_log.append({'t': t, 'facts': W.render(eng.f, None, 'ko')[0]})
    return {
        'id': sc.id, 'cat': sc.cat, 'title': sc.title, 'robot': sc.robot, 'dur': sc.dur,
        'status': eng.status_log, 'voice': eng.voice_log, 'dropped': eng.dropped, 'llm': eng.llm_log,
        'expects': expects, 'voice_checks': check_voice(sc, eng.voice_log), 'facts_at': eng.facts_log,
        'template_us_median': sorted(eng.tmpl_us)[len(eng.tmpl_us) // 2], 'template_us_max': max(eng.tmpl_us),
        'wall_s': round(time.perf_counter() - t0, 1),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--llm', default='none')
    ap.add_argument('--lang', default='ko', choices=['ko', 'en'])
    ap.add_argument('--name')
    ap.add_argument('--only', help='쉼표로 상황 번호')
    a = ap.parse_args()
    cfg = json.load(open(os.path.join(HERE, 'config.json'), encoding='utf-8'))
    model = L.make(a.llm, cfg['llm']['where'])
    tr = None
    if model is not None and a.lang == 'en':
        tr = W.Translator(cfg['translator']['python'], cfg['translator']['model'])
    wr = None if model is None else W.Writer(model, a.lang, tr, [p['name'] for p in cfg['places']['table']], cfg['llm']['max_tokens'])
    if model is not None:
        model.chat('test', 'ok', 4)  # 데우기
    name = a.name or f"{'template' if model is None else model.name}_{a.lang}_{datetime.datetime.now():%Y%m%d_%H%M%S}"
    out_dir = os.path.join(HERE, 'results', name)
    os.makedirs(out_dir, exist_ok=True)
    scs = build()
    if a.only:
        keep = set(a.only.split(','))
        scs = [s for s in scs if s.id in keep]
    with open(os.path.join(out_dir, 'scenarios.jsonl'), 'w', encoding='utf-8', newline='\n') as fo:
        for sc in scs:
            r = run_one(sc, cfg, wr)
            r['model'] = 'template' if model is None else model.name
            r['lang'] = a.lang
            fo.write(json.dumps(r, ensure_ascii=False) + '\n')
            fo.flush()
            bad = [e for e in r['expects'] if not e['ok']] + [v for v in r['voice_checks'] if not v['ok']]
            print(f"{sc.id} {sc.title} | LLM {len(r['llm'])}번 | 안내 {len(r['voice'])} | 규칙 확인 실패 {len(bad)} | {r['wall_s']}s", flush=True)
            for b in bad:
                print('   ', json.dumps(b, ensure_ascii=False))
    if model is not None and hasattr(model, 'memory_mb'):
        json.dump({'gpu_peak_mb': model.memory_mb()}, open(os.path.join(out_dir, 'mem.json'), 'w'))
    print('끝', out_dir)


if __name__ == '__main__':
    main()
