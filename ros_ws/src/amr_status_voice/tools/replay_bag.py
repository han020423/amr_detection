"""녹화(rosbag2 mcap)를 노드와 같은 엔진·설정으로 오프라인 재생한다(12/16, AMR-02 ACS 조그 녹화 전/후 비교). ROS 노드는 띄우지 않는다.
  python3 tools/replay_bag.py <bag 폴더 | 입력 jsonl> <설정 yaml> <결과 json> [--tz 9]
- 설정 yaml의 amr_status_voice.ros__parameters를 노드처럼 읽는다(engine_overrides·topics.remap·disable·change_only·고침 옵션).
- 메시지는 노드 구독과 같은 변환(convert.table)으로 받은 시각(녹화 시각)에 넣고, 10Hz로 판단한다(timer 모드와 같음).
- LLM은 기본으로 쓰지 않는다(틀 문장). 녹화에 남은 실제 출력(/amr/voice/text·/amr/status/text)은 'live'로 같이 적는다.
- --synth <json>: 녹화에 없는 제어 정지 토픽을 합성해 넣는다(12/16 오후). [{"cause": "D"|"E", "from": "09:51:05", "to": "09:51:13.6"}, ...]
  /amr/safety/deceleration_stopped(D)·emergency_stopped(E)를 처음부터 10Hz로(평소 false, 구간 안에서만 그 원인 true) 판단 직전에 넣는다.
12/21(map_ 주행 bag, 개발 PC LLM으로 문장 만들기 확인):
- --dump-out <jsonl>: bag에서 변환한 입력(시각·엔진 토픽·값)을 jsonl로 저장(ROS가 있는 WSL에서). 첫 줄은 {"t0": 녹화 시작 epoch}.
- 첫 인자가 .jsonl이면 bag 대신 그 입력을 읽는다(ROS 없이, 예: Windows .venv의 GPU로 LLM 재생).
- --llm hf_inproc:<모델 폴더>: LLM을 같은 프로세스에서 돌려(동기, 걸린 시간만큼 녹화 시각으로 늦게 반영) LLM 문장까지 만든다.
- --translate <ft3 모델 폴더>: LLM 영어를 노드처럼 ft3로 한국어 번역(ctranslate2가 있을 때).
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
from amr_status_voice import convert, core  # noqa: E402


def flat(d, pre=''):
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            out.update(flat(v, pre + k + '.'))
        else:
            out[pre + k] = v
    return out


def pairs(lst):
    return dict(x.split('=', 1) for x in lst or [] if x and x != '__none__' and '=' in x)


def bag_events(path, real):
    """bag → (epoch 초, 종류, 값). 종류 'feed'는 (엔진 토픽, 변환 값), 'live'는 (voice|status, 기록)."""
    import rosbag2_py
    from rclpy.serialization import deserialize_message
    from rosidl_runtime_py.utilities import get_message
    r = rosbag2_py.SequentialReader()
    r.open(rosbag2_py.StorageOptions(uri=path, storage_id='mcap'), rosbag2_py.ConverterOptions('', ''))
    types = {t.name: t.type for t in r.get_all_topics_and_types()}
    while r.has_next():
        tp, data, stamp = r.read_next()
        ts = stamp / 1e9
        if tp in ('/amr/voice/text', '/amr/status/text'):
            d = json.loads(deserialize_message(data, get_message(types[tp])).data)
            yield ts, 'live', ('voice' if tp == '/amr/voice/text' else 'status',
                               {'kind': d.get('kind'), 'mode': d.get('mode'), 'text': d.get('text'), 'text_ko': d.get('text_ko')})
            continue
        if tp not in real:
            yield ts, 'skip', None  # 시각만(판단 시계를 녹화 끝까지 돌리려고)
            continue
        etp, fm = real[tp]
        msg = deserialize_message(data, get_message(types[tp]))
        if etp == '/rosout' and getattr(msg, 'name', '').startswith('amr_status_voice'):
            yield ts, 'skip', None  # 판단 시각 격자는 예전처럼 모든 메시지 시각으로
            continue
        v = fm(msg)
        if v is convert.SKIP:
            yield ts, 'skip', None
            continue
        yield ts, 'feed', (etp, v)


def dump_events(path):
    with open(path, encoding='utf-8') as fi:
        for line in fi:
            d = json.loads(line)
            if 'ts' in d:
                yield d['ts'], d['k'], d.get('v')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('bag')
    ap.add_argument('config')
    ap.add_argument('out')
    ap.add_argument('--tz', type=float, default=9.0)
    ap.add_argument('--synth', default='')
    ap.add_argument('--dump-out', default='')
    ap.add_argument('--llm', default='')
    ap.add_argument('--translate', default='')
    ap.add_argument('--set', action='append', default=[], help='엔진 설정 덮어쓰기 key=JSON값(예: anomaly.warn_on_s=0), 여러 번')
    a = ap.parse_args()

    p = flat(yaml.safe_load(open(a.config, encoding='utf-8'))['amr_status_voice']['ros__parameters'])
    ov = {k.strip(): json.loads(v) for k, v in pairs(p.get('engine_overrides')).items()}
    ov.update({k.strip(): json.loads(v) for k, v in (x.split('=', 1) for x in a.set)})
    cfg = core.load_config(p.get('engine_config') or None, ov)
    core.set_change_only(p.get('change_only.mode', 'latched'), p.get('change_only.max_age_s', 60.0),
                         p.get('change_only.keys', ['route_status', 'velocity_status']))
    model = None
    if a.llm:
        from amr_status_voice import llm_backends
        kind, path = a.llm.split(':', 1)
        model = llm_backends.make(kind, path)
    tr = None
    if a.translate:
        from amr_status_voice.translate import Translator
        tr = Translator(a.translate, 2)
    eng = core.LiveEngine(cfg, model, lift_present=p.get('lift_present', False), sync_llm=True, log=lambda *x: None,
                          people_debounce=p.get('llm.people_debounce', True), min_interval_s=float(p.get('llm.min_interval_s', 5.0)),
                          ai_rosout_separate=p.get('inputs.ai_rosout_separate', True), voice_first=False,
                          restart_after_stop=p.get('voice.restart_after_stop', True),
                          stop_signal_immediate=p.get('drive.stop_signal_immediate', True))
    remap, disable = pairs(p.get('topics.remap')), set(x for x in p.get('topics.disable', []) if x != '__none__')
    if not p.get('inputs.vlm', False):
        disable.add('/vlm_live/situation')
    tab = convert.table(core.TOPICS, pairs(p.get('topics.types')))
    real = {remap.get(tp, tp): (tp, fm) for tp, (key, typ, fm, _) in tab.items() if tp not in disable}

    events = dump_events(a.bag) if a.bag.endswith('.jsonl') else bag_events(a.bag, real)
    dump = open(a.dump_out, 'w', encoding='utf-8') if a.dump_out else None
    tz = timezone(timedelta(hours=a.tz))
    t0 = None
    nxt = 0.0
    live = {'voice': [], 'status': []}
    fed = 0
    synth = json.load(open(a.synth, encoding='utf-8')) if a.synth else None
    spans = []

    def rel(clock_s, t0):
        h, m, x = clock_s.split(':')
        d0 = datetime.fromtimestamp(t0, tz)
        return d0.replace(hour=int(h), minute=int(m), second=0, microsecond=0).timestamp() + float(x) - t0

    for ts, k, v in events:
        if dump:
            dump.write(json.dumps({'ts': ts, 'k': k, 'v': v}, ensure_ascii=False, default=str) + '\n')
        if t0 is None:
            t0 = ts
            spans = [(x['cause'], rel(x['from'], t0), rel(x['to'], t0)) for x in synth or []]
        t = ts - t0
        while nxt <= t:
            if synth is not None:
                cause = next((c for c, f0, f1 in spans if f0 <= nxt < f1), None)
                eng.feed('/amr/safety/deceleration_stopped', cause == 'D', nxt)
                eng.feed('/amr/safety/emergency_stopped', cause == 'E', nxt)
            eng.tick(nxt)
            nxt = round(nxt + 0.1, 6)
        if k == 'live':
            live[v[0]].append(dict(v[1], t=round(t, 2)))
        elif k == 'feed':
            eng.feed(v[0], v[1], t)
            fed += 1
    if dump:
        dump.close()
    clock = lambda t: (datetime.fromtimestamp(t0 + t, tz)).strftime('%H:%M:%S.%f')[:-4]  # noqa: E731

    def ko(en, mode, tmpl):
        if tr is not None and mode == 'llm' and en:
            out, why, _ = tr(en)
            return (out, 'translate') if out else (tmpl, 'template(번역 검사: ' + ', '.join(why) + ')')
        return tmpl, 'template'

    voice = []
    for v in eng.voice_log:
        if v.get('repeat_of') is not None:  # 12/22 장애물 정지 반복: 처음 문장의 한국어 그대로(노드와 같음, 번역 다시 안 함)
            src = voice[v['repeat_of']]
            voice.append(dict(v, clock=clock(v['t']), text_ko=src['text_ko'], mode_ko=src['mode_ko']))
            continue
        k_, m_ = ko(v['text'], v['mode'], v.get('text_ko_tmpl'))
        split = core._ko.PUBLIC_SPLIT and v['kind'] not in core.NO_SPLIT_KINDS
        voice.append(dict(v, clock=clock(v['t']), text_ko=core._ko.public_ko(k_) if split else k_, mode_ko=m_))
    status = []
    for s in eng.status_log:
        k_, m_ = ko(s['text'], 'template' if s.get('ko_fixed') else s['mode'], s.get('tmpl_ko'))  # 12/22 모터 사건: 한국어 확정 문장
        status.append(dict(s, clock=clock(s['t']), text_ko=k_, mode_ko=m_))
    res = {'bag': a.bag, 'config': a.config, 'overrides': ov, 'fed': fed, 't0': t0, 'synth': synth, 'llm': a.llm or None,
           'voice': voice, 'dropped': eng.dropped, 'status': status, 'voice_cancels': getattr(eng, 'voice_cancels', []),
           'motor_llm': getattr(eng, 'motor_llm_log', []), 'warn_log': getattr(eng, 'warn_log', []),  # 12/24 진단 원문은 여기에만
           'summaries': [dict(m, clock=clock(m['t'])) for m in eng.summaries],
           'llm_log': eng.llm_log,
           'events': [dict(t=round(e['t'], 2), clock=clock(e['t']), kind=e['kind'], detail=e['detail']) for e in eng.fb.events],
           'live': {k: [dict(x, clock=clock(x['t'])) for x in v] for k, v in live.items()}}
    json.dump(res, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=str)
    print(f"넣음 {fed}, 주변 안내 {len(res['voice'])}(실제 {len(live['voice'])}), 관제 문장 {len(res['status'])}(실제 {len(live['status'])})"
          + (f", LLM 호출 {len(eng.llm_log)}" if model else ''))
    for v in res['voice']:
        print(' ', v['clock'], v['kind'], v['mode'], '|', v['text'], '|', v['text_ko'])


if __name__ == '__main__':
    main()
