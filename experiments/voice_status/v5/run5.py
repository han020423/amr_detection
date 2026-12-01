"""v5: 일부 토픽만 있을 때 품질. v4 엔진·지시문·기준 그대로, 입력만 줄인다(빠진 토픽은 처음부터 안 옴). 원인 분석은 끔.

단계
 A 전부           v4 그대로(v5 입력 층: 고친 토픽 이름)
 B 경로 없음      위치·마커·/plan·candidate_plan·follow_path 피드백·navigate 피드백 없음
 C 주행 단계 없음 route_status·velocity_status·geometry_hold·perception_awake 없음(주행 상태는 RPM으로만)
 D 배터리 없음    /amr/battery 없음
 E 첫 목록만      11/30 첫 목록(라이다·깊이·IMU·바퀴 지령 RPM·모터·RPM 시간 초과·진단) + 정지 토픽 + AI 결과
 F 최소           정지 토픽 + 모터 상태 + 라이다 + AI 결과
운행: v4 R1(2호기 45분)·R2(1호기 리프트 45분) 두 개.

python run5.py --llm hf:<Qwen3-4B> --name v5_q4b [--stages A,B,...]
"""
import argparse
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
V4 = os.path.join(HERE, '..', 'v4')
sys.path.insert(0, os.path.join(HERE, '..', 'v2'))
import llm as L  # noqa: E402

sys.path.insert(0, V4)
import engine4  # noqa: E402
from scen4 import build  # noqa: E402

sys.path.insert(0, HERE)
import inputs5  # noqa: E402

engine4.Inputs = inputs5.Inputs  # 고친 입력 층
engine4.Engine._an_triggers = lambda self, f, new, now: []  # 원인 분석 끔(v4 결론)

# 틀 문장 고침: 경로 정보가 없으면 "final goal"을 말하지 않는다(v2 틀은 "driving to the final goal, distance unknown"이라 없는 목적지를 말함)
_control = engine4.T.control


def _control_v5(f, lang='en'):
    if f['drive'] == 'moving' and not f['route']:
        s1 = '로봇이 주행 중입니다.' if lang == 'ko' else 'The robot is driving.'
        s2 = engine4.T._second(f, lang)
        return s1 + (' ' + s2 if s2 else '')
    return _control(f, lang)


engine4.T.control = _control_v5

ROUTE = ('/real_amr/localization/pose', '/real_amr/saved_map/route_markers', '/plan', '/frontier_sketch/candidate_plan',
         '/follow_path/_action/feedback', '/real_amr/saved_map/navigate_')
PHASE = ('/real_amr/saved_map/route_status', '/real_amr/saved_map/velocity_status', '/real_amr/saved_map/geometry_hold',
         '/real_amr/saved_map/perception_awake')
BAT = ('/amr/battery',)
SAFETY = ('/amr/safety/',)
LIDAR = ('/amr/lidar_',)
AI = ('/amr/vision/', '/vlm_live/')
FIRST = LIDAR + ('/amr/depth_', '/amr/imu/rpy', '/wheel_rpm_', '/amr_motor_state', '/rpm_topic_timeout', '/diagnostics') + SAFETY + AI
MIN = SAFETY + ('/amr_motor_state',) + LIDAR + AI
STAGES = {
    'A': ('전부', None, ()),
    'B': ('경로 없음', None, ROUTE),
    'C': ('주행 단계 없음', None, PHASE),
    'D': ('배터리 없음', None, BAT),
    'E': ('첫 목록만', FIRST, ()),
    'F': ('최소', MIN, ()),
}


def rename(topic, msg, stage):
    """시험 운행이 내는 옛 이름 → 받은 목록 이름. E단계는 실제 RPM 대신 바퀴 지령값."""
    if topic == '/navigate_to_pose/_action/feedback':
        return [('/real_amr/saved_map/navigate_to_pose/_action/feedback', msg)]
    if topic == '/transition_event':
        return [(f"/{msg['node']}/transition_event", {'goal_state': msg['goal_state']})]
    if topic == '/sensor_calibration/encoder_wheel_delta' and stage == 'E':
        return [('/wheel_rpm_left', msg[1]), ('/wheel_rpm_right', msg[2])]
    return [(topic, msg)]


def keep(topic, stage):
    _, only, drop = STAGES[stage]
    if only is not None and not topic.startswith(only):
        return False
    return not topic.startswith(drop) if drop else True


def run_one(sc, cfg, model, stage):
    eng = engine4.Engine(cfg, model, lift_present=sc.lift)
    hz = cfg['tick_hz']
    t0 = time.perf_counter()
    for i in range(int(sc.dur * hz) + 1):
        t = i / hz
        for topic, msg in sc.messages(t, i):
            for tp, m in rename(topic, msg, stage):
                if keep(tp, stage):
                    eng.feed(tp, m, t)
        eng.tick(t)
    if eng.status_log:
        eng.status_log[-1]['shown_s'] = round(sc.dur - eng.status_log[-1]['t'], 1)
    kinds = [v['kind'] for v in eng.voice_log]
    return {'id': sc.id, 'stage': stage, 'title': sc.title, 'dur': sc.dur, 'status': eng.status_log, 'voice': eng.voice_log,
            'dropped': eng.dropped, 'llm': eng.llm_log, 'summaries': eng.summaries, 'events': eng.fb.events,
            'counts': {'arrive': kinds.count('arrive'), 'start': kinds.count('start'), 'obstacle_stop': kinds.count('obstacle_stop'),
                       'lift': kinds.count('lift'), 'legs': sc.legs, 'person_stops': sc.person_stops, 'lifts': sc.lifts,
                       'leg_summaries': sum(1 for x in eng.summaries if x['kind'] == 'leg_done'),
                       'progress_summaries': sum(1 for x in eng.summaries if x['kind'] == 'progress')},
            'wall_s': round(time.perf_counter() - t0, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--llm', default='none')
    ap.add_argument('--name', required=True)
    ap.add_argument('--stages', default='A,B,C,D,E,F')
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
