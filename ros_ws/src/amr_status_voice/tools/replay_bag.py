"""녹화(rosbag2 mcap)를 노드와 같은 엔진·설정으로 오프라인 재생한다(12/16, AMR-02 ACS 조그 녹화 전/후 비교). ROS 노드는 띄우지 않는다.
  python3 tools/replay_bag.py <bag 폴더> <설정 yaml> <결과 json> [--tz 9]
- 설정 yaml의 amr_status_voice.ros__parameters를 노드처럼 읽는다(engine_overrides·topics.remap·disable·change_only·고침 옵션).
- 메시지는 노드 구독과 같은 변환(convert.table)으로 받은 시각(녹화 시각)에 넣고, 10Hz로 판단한다(timer 모드와 같음).
- LLM은 쓰지 않는다(틀 문장). 녹화에 남은 실제 출력(/amr/voice/text·/amr/status/text)은 'live'로 같이 적는다.
- --synth <json>: 녹화에 없는 제어 정지 토픽을 합성해 넣는다(12/16 오후). [{"cause": "D"|"E", "from": "09:51:05", "to": "09:51:13.6"}, ...]
  /amr/safety/deceleration_stopped(D)·emergency_stopped(E)를 처음부터 10Hz로(평소 false, 구간 안에서만 그 원인 true) 판단 직전에 넣는다.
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('bag')
    ap.add_argument('config')
    ap.add_argument('out')
    ap.add_argument('--tz', type=float, default=9.0)
    ap.add_argument('--synth', default='')
    a = ap.parse_args()
    import rosbag2_py
    from rclpy.serialization import deserialize_message
    from rosidl_runtime_py.utilities import get_message

    p = flat(yaml.safe_load(open(a.config, encoding='utf-8'))['amr_status_voice']['ros__parameters'])
    ov = {k.strip(): json.loads(v) for k, v in pairs(p.get('engine_overrides')).items()}
    cfg = core.load_config(p.get('engine_config') or None, ov)
    core.set_change_only(p.get('change_only.mode', 'latched'), p.get('change_only.max_age_s', 60.0),
                         p.get('change_only.keys', ['route_status', 'velocity_status']))
    eng = core.LiveEngine(cfg, None, lift_present=p.get('lift_present', False), sync_llm=True, log=lambda *x: None,
                          people_debounce=p.get('llm.people_debounce', True), min_interval_s=float(p.get('llm.min_interval_s', 5.0)),
                          ai_rosout_separate=p.get('inputs.ai_rosout_separate', True), voice_first=False,
                          restart_after_stop=p.get('voice.restart_after_stop', True),
                          stop_signal_immediate=p.get('drive.stop_signal_immediate', True))
    remap, disable = pairs(p.get('topics.remap')), set(x for x in p.get('topics.disable', []) if x != '__none__')
    if not p.get('inputs.vlm', False):
        disable.add('/vlm_live/situation')
    tab = convert.table(core.TOPICS, pairs(p.get('topics.types')))
    real = {remap.get(tp, tp): (tp, fm) for tp, (key, typ, fm, _) in tab.items() if tp not in disable}

    r = rosbag2_py.SequentialReader()
    r.open(rosbag2_py.StorageOptions(uri=a.bag, storage_id='mcap'), rosbag2_py.ConverterOptions('', ''))
    types = {t.name: t.type for t in r.get_all_topics_and_types()}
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

    while r.has_next():
        tp, data, stamp = r.read_next()
        ts = stamp / 1e9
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
        if tp in ('/amr/voice/text', '/amr/status/text'):
            d = json.loads(deserialize_message(data, get_message(types[tp])).data)
            live['voice' if tp == '/amr/voice/text' else 'status'].append(
                {'t': round(t, 2), 'kind': d.get('kind'), 'mode': d.get('mode'), 'text': d.get('text'), 'text_ko': d.get('text_ko')})
            continue
        if tp not in real:
            continue
        etp, fm = real[tp]
        msg = deserialize_message(data, get_message(types[tp]))
        if etp == '/rosout' and getattr(msg, 'name', '').startswith('amr_status_voice'):
            continue
        v = fm(msg)
        if v is convert.SKIP:
            continue
        eng.feed(etp, v, t)
        fed += 1
    clock = lambda t: (datetime.fromtimestamp(t0 + t, tz)).strftime('%H:%M:%S.%f')[:-4]  # noqa: E731
    res = {'bag': a.bag, 'config': a.config, 'overrides': ov, 'fed': fed, 't0': t0, 'synth': synth,
           'voice': [dict(v, clock=clock(v['t'])) for v in eng.voice_log],
           'dropped': eng.dropped,
           'status': [dict(s, clock=clock(s['t'])) for s in eng.status_log],
           'events': [dict(t=round(e['t'], 2), clock=clock(e['t']), kind=e['kind'], detail=e['detail']) for e in eng.fb.events],
           'live': {k: [dict(x, clock=clock(x['t'])) for x in v] for k, v in live.items()}}
    json.dump(res, open(a.out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=str)
    print(f"넣음 {fed}, 주변 안내 {len(res['voice'])}(실제 {len(live['voice'])}), 관제 문장 {len(res['status'])}(실제 {len(live['status'])})")
    for v in res['voice']:
        print(' ', v['clock'], v['kind'], '|', v['text_ko_tmpl'])


if __name__ == '__main__':
    main()
