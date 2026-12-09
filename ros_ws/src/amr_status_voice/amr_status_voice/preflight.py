"""설치 전 점검(읽기만). 노드가 받을 토픽이 실제로 들어오는지·타입이 맞는지, 젯슨 LLM 서버 응답, DDS 환경을 표로 낸다.

  ros2 run amr_status_voice preflight --config <status_voice_amr.yaml> [--seconds 10] [--json out.json]   # IPC에서 지금 들어오는 토픽
  ros2 run amr_status_voice preflight --config <yaml> --bag <rosbag 폴더>                                  # rosbag 점검(받은 녹화)
  --no-llm: LLM 서버 시험 건너뜀. --llm <주소:포트>: 설정과 다른 주소로 시험.

하는 일(아무것도 발행하지 않음·서비스 부르지 않음):
  1 설정(yaml)의 topics.remap·types·disable·inputs.vlm을 노드와 똑같이 적용해 받을 토픽 표를 만든다.
  2 토픽마다: 그래프에 있는지·발행자 수·타입 일치·메시지 패키지 있는지·N초 동안 받은 수와 주기.
  3 노드 출력 토픽 4개를 이미 다른 프로그램이 내고 있지 않은지.
  4 DDS 환경(ROS_DOMAIN_ID·RMW·탐색 범위·정적 상대·Fast DDS 설정 파일).
  5 젯슨 LLM 서버에 짧은 요청 하나(접속·인사·답·시간). 서버는 접속을 하나만 받으므로 노드가 이미 접속해 있으면
    노드 연결을 한 번 끊게 된다(노드는 다음 요청 때 자동으로 다시 접속). 노드를 켜기 전에 돌리는 것을 권장.
"""
import argparse
import json
import os
import sys
import time

from . import convert, core

OUT_KEYS = ('out.voice', 'out.voice_plain', 'out.status', 'out.summary')
OUT_DEFAULT = {'out.voice': '/amr/voice/text', 'out.voice_plain': '/amr/voice/text_plain', 'out.status': '/amr/status/text',
               'out.summary': '/amr/status/summary'}


def load_params(path):
    """노드 yaml(amr_status_voice: ros__parameters: ...)을 점 이름으로 편다."""
    if not path:
        return {}
    import yaml
    d = yaml.safe_load(open(path, encoding='utf-8')) or {}
    d = next(iter(d.values())).get('ros__parameters', {}) if d else {}
    out = {}

    def walk(x, pre=''):
        for k, v in x.items():
            if isinstance(v, dict):
                walk(v, pre + k + '.')
            else:
                out[pre + k] = v
    walk(d)
    return out


def pairs(lst):
    out = {}
    for x in lst or []:
        if x and x != '__none__' and '=' in x:
            k, v = x.split('=', 1)
            out[k.strip()] = v.strip()
    return out


def expected(params):
    """노드와 같은 규칙으로 받을 토픽 표: [(설계 이름, 실제 이름, 타입, 칸 이름)]. 끈 토픽은 빼고 따로 돌려준다."""
    remap, types = pairs(params.get('topics.remap')), pairs(params.get('topics.types'))
    disable = {x for x in params.get('topics.disable') or [] if x and x != '__none__'}
    if not params.get('inputs.vlm', False):
        disable.add('/vlm_live/situation')
    rows, off = [], []
    for tp, (key, typ, fm, _) in convert.table(core.TOPICS, types).items():
        (off if tp in disable else rows).append((tp, remap.get(tp, tp), typ, key))
    return rows, off


def dds_env():
    keys = ('ROS_DOMAIN_ID', 'RMW_IMPLEMENTATION', 'ROS_AUTOMATIC_DISCOVERY_RANGE', 'ROS_STATIC_PEERS', 'ROS_LOCALHOST_ONLY',
            'FASTRTPS_DEFAULT_PROFILES_FILE', 'FASTDDS_DEFAULT_PROFILES_FILE', 'ROS_DISTRO')
    env = {k: os.environ.get(k) for k in keys}
    notes = []
    if env['ROS_DOMAIN_ID'] != '61':
        notes.append(f"ROS_DOMAIN_ID={env['ROS_DOMAIN_ID']} (AI 쪽은 61)")
    if env['RMW_IMPLEMENTATION'] not in (None, 'rmw_fastrtps_cpp'):
        notes.append(f"RMW={env['RMW_IMPLEMENTATION']} (AI 쪽은 rmw_fastrtps_cpp)")
    prof = env['FASTRTPS_DEFAULT_PROFILES_FILE'] or env['FASTDDS_DEFAULT_PROFILES_FILE']
    if prof and not os.path.exists(prof):
        notes.append(f'Fast DDS 설정 파일 없음: {prof}')
    if not prof:
        notes.append('Fast DDS 설정 파일 없음(ipc_env.bash를 source 했는지 확인)')
    return env, notes


def llm_check(addr):
    from .llm_backends import ServerLLM
    t0 = time.monotonic()
    try:
        c = ServerLLM(addr, log=lambda *a: None, timeout_s=30)
        t1 = time.monotonic()
        text, _ = c.chat('Answer briefly.', 'Say ok.', 4)
        r = {'ok': True, 'name': c.name, 'connect_s': round(t1 - t0, 2), 'answer_s': round(time.monotonic() - t1, 2), 'answer': text[:40]}
        c.close()
        return r
    except Exception as e:
        return {'ok': False, 'error': repr(e)[:160], 'after_s': round(time.monotonic() - t0, 2)}


def live(rows, outs, seconds):
    import rclpy
    from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
    rclpy.init()
    node = rclpy.create_node('amr_status_voice_preflight')
    t_end = time.monotonic() + 3.0  # 탐색 기다림
    while time.monotonic() < t_end:
        rclpy.spin_once(node, timeout_sec=0.1)
    graph = dict(node.get_topic_names_and_types())
    counts, subs, res = {}, [], []
    qos = QoSProfile(depth=50, reliability=ReliabilityPolicy.BEST_EFFORT, durability=DurabilityPolicy.VOLATILE)
    for tp, real, typ, key in rows:
        cls = convert.load_type(typ)
        g = graph.get(real)
        r = {'topic': tp, 'real': real, 'type': typ, 'key': key, 'in_graph': g is not None, 'graph_types': g,
             'publishers': node.count_publishers(real), 'type_ok': g is None or typ in g, 'msg_pkg': cls is not None}
        res.append(r)
        if cls is not None and r['type_ok'] and g is not None:
            counts[real] = []
            subs.append(node.create_subscription(cls, real, lambda m, real=real: counts[real].append(time.monotonic()), qos))
    t0 = time.monotonic()
    while time.monotonic() - t0 < seconds:
        rclpy.spin_once(node, timeout_sec=0.05)
    for r in res:
        c = counts.get(r['real'])
        r['received'] = len(c) if c is not None else None
        r['hz'] = round((len(c) - 1) / (c[-1] - c[0]), 1) if c and len(c) > 1 and c[-1] > c[0] else None
    out_pubs = {tp: node.count_publishers(tp) for tp in outs}
    node.destroy_node()
    rclpy.shutdown()
    return res, out_pubs, seconds


def bag(rows, path):
    import rosbag2_py
    info = rosbag2_py.Info().read_metadata(path, '')
    dur = info.duration.nanoseconds / 1e9 if hasattr(info.duration, 'nanoseconds') else float(info.duration) / 1e9
    have = {t.topic_metadata.name: (t.topic_metadata.type, t.message_count) for t in info.topics_with_message_count}
    res = []
    for tp, real, typ, key in rows:
        h = have.get(real)
        res.append({'topic': tp, 'real': real, 'type': typ, 'key': key, 'in_graph': h is not None, 'graph_types': [h[0]] if h else None,
                    'publishers': None, 'type_ok': h is None or h[0] == typ, 'msg_pkg': convert.load_type(typ) is not None,
                    'received': h[1] if h else None, 'hz': round(h[1] / dur, 1) if h and dur > 0 else None})
    extra = sorted(set(have) - {r['real'] for r in res})
    return res, {'duration_s': round(dur, 1), 'topics_in_bag': len(have), 'not_used_by_node': extra}


def verdict(r):
    if not r['msg_pkg']:
        return '타입없음'
    if not r['in_graph']:
        return '없음'
    if not r['type_ok']:
        return '타입다름'
    if r['received'] == 0:
        return '있음·0건'
    return '받음'


def main():
    ap = argparse.ArgumentParser(description='amr_status_voice 설치 전 점검(읽기만)')
    ap.add_argument('--config', default='', help='노드 설정 yaml(status_voice_amr.yaml)')
    ap.add_argument('--bag', default='', help='rosbag 폴더(주면 지금 토픽 대신 녹화를 점검)')
    ap.add_argument('--seconds', type=float, default=10.0)
    ap.add_argument('--llm', default='', help='LLM 서버 주소:포트(비우면 설정 llm.server)')
    ap.add_argument('--no-llm', action='store_true')
    ap.add_argument('--json', default='')
    a, _ = ap.parse_known_args()
    params = load_params(a.config)
    rows, off = expected(params)
    outs = [params.get(k, OUT_DEFAULT[k]) for k in OUT_KEYS]
    report = {'config': a.config, 'mode': 'bag' if a.bag else 'live', 'expected_topics': len(rows), 'disabled_topics': [o[0] for o in off]}
    env, notes = dds_env()
    report['dds_env'], report['dds_notes'] = env, notes
    if a.bag:
        res, extra = bag(rows, a.bag)
        report['bag'] = extra
    else:
        res, out_pubs, sec = live(rows, outs, a.seconds)
        report['window_s'] = sec
        report['output_topic_publishers_before_node'] = out_pubs
    for r in res:
        r['verdict'] = verdict(r)
    report['topics'] = res
    if not a.no_llm and not a.bag:
        addr = a.llm or params.get('llm.server', '192.168.0.26:39511')
        report['llm'] = {'address': addr, 'backend': params.get('llm.backend'), **llm_check(addr)}
    # 출력
    print(f"== amr_status_voice 설치 전 점검 ({report['mode']}) 설정: {a.config or '(기본값)'}")
    print('DDS: ' + ', '.join(f'{k}={v}' for k, v in env.items() if v) + (('  ※ ' + '; '.join(notes)) if notes else ''))
    if a.bag:
        print(f"녹화: {report['bag']['duration_s']}초, 토픽 {report['bag']['topics_in_bag']}개")
    groups = {}
    for r in res:
        groups.setdefault(r['verdict'], []).append(r)
    print(f"받을 토픽 {len(rows)}개(끈 것 {len(off)}개: {', '.join(report['disabled_topics']) or '없음'})")
    w = max(len(r['real']) for r in res)
    print(f"{'토픽'.ljust(w)}  {'판정'.ljust(8)}  받은 수  Hz   타입")
    for r in sorted(res, key=lambda r: (r['verdict'] != '받음', r['verdict'], r['real'])):
        name = r['real'] + ('' if r['real'] == r['topic'] else f" (←{r['topic']})")
        tt = f" (실제 {','.join(r['graph_types'] or [])})" if r['verdict'] == '타입다름' else ''
        print(f"{name.ljust(w)}  {r['verdict'].ljust(8)}  {str(r['received'] if r['received'] is not None else '-').rjust(6)}  "
              f"{str(r['hz'] if r['hz'] is not None else '-').rjust(4)}  {r['type']}{tt}")
    print('요약: ' + ', '.join(f'{k} {len(v)}' for k, v in groups.items()))
    print('판정: 받음=메시지 옴 / 있음·0건=발행자는 있으나 이 시간 동안 메시지 없음(바뀔 때만 오는 토픽·액션은 정상일 수 있음) / '
          '없음=그래프에 없음 / 타입다름=실제 타입이 다름(topics.types로 맞춤) / 타입없음=메시지 패키지 없음(노드가 건너뜀)')
    if not a.bag:
        busy = {k: v for k, v in report['output_topic_publishers_before_node'].items() if v}
        print('노드 출력 토픽: ' + ('이미 다른 발행자 있음 ' + json.dumps(busy, ensure_ascii=False) if busy else '4개 모두 비어 있음(겹침 없음)'))
    if a.bag and report['bag']['not_used_by_node']:
        print(f"녹화에만 있고 노드는 안 받는 토픽 {len(report['bag']['not_used_by_node'])}개: " + ', '.join(report['bag']['not_used_by_node'][:15]))
    if 'llm' in report:
        L = report['llm']
        print(f"LLM 서버 {L['address']}: " + (f"응답 OK({L['name']}, 접속 {L['connect_s']}초, 답 {L['answer_s']}초)" if L['ok'] else f"실패 {L['error']}"))
    if a.json:
        json.dump(report, open(a.json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=str)
        print('기록:', a.json)
    return 0


if __name__ == '__main__':
    sys.exit(main())
