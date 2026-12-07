"""시험용 재생기: v4/v6 가상 운행(R1·R2 등)을 실제 ROS 메시지로 발행한다.

단계는 v5/v6과 같다. A 전부, B 경로 없음, C 주행 단계 없음, D 배터리 없음, E 첫 목록만, F 최소, A_stream/A_latched 바뀔 때만.
lockstep: 0.1초 칸마다 메시지를 다 보낸 뒤 /amr/status_voice/test/step [t, 지금까지 보낸 수]를 보내고 노드 답(done)을 기다린다.
realtime: 실제 시간으로 보낸다(--speed 배속, --until 초까지). 노드는 timer 모드.

  ros2 run amr_status_voice replay --exp <experiments/voice_status> --run R1 --stage A        # 노드와 다른 프로세스
  ros2 run amr_status_voice replay_check --exp ... --run R1 --stage A --dump <runs.jsonl>     # 노드와 한 프로세스(개발 PC WSL)
12/07 가짜 AMR 발행기(실제 배치 리허설): 시나리오 파일과 토픽 고르기
  ros2 run amr_status_voice replay --exp <exp> --scen-file <exp>/v23/scen_rehearsal.py --run REH --mode realtime       --exclude /amr/vision/detections,/vlm_live/situation --window /amr/vision/detections@925-980 --cut <토픽,...>@<t0>-<t1> --t0-file <파일>
  --exclude: 안 냄(카메라·AI 쪽이 실제로 내는 토픽), --window: 그 구간에만 냄, --cut: 그 구간에 안 냄(끊김 시험), 여러 번 가능.
개발 PC WSL은 Hyper-V 방화벽이 도메인 61 포트만 열어 둬서 다른 도메인에서는 프로세스끼리 통신이 안 된다. 그래서 replay_check는
노드와 재생기를 한 프로세스(같은 DDS 참여자)에 넣어 돌린다. 메시지 타입·QoS·변환·구독은 실제와 같다.
"""
import argparse
import json
import os
import sys
import time

import rclpy
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import QoSProfile, ReliabilityPolicy
from std_msgs.msg import Float64, Float64MultiArray

from . import convert, core

CHANGE_TOPICS = ('/real_amr/saved_map/route_status', '/real_amr/saved_map/velocity_status')


def args_parser():
    ap = argparse.ArgumentParser()
    ap.add_argument('--exp', required=True, help='experiments/voice_status 경로')
    ap.add_argument('--run', default='R1')
    ap.add_argument('--stage', default='A')
    ap.add_argument('--mode', default='lockstep')
    ap.add_argument('--speed', type=float, default=1.0)
    ap.add_argument('--until', type=float, default=None)
    ap.add_argument('--reliability', default='reliable')
    ap.add_argument('--scen-file', default='', help='build()로 운행 목록을 내는 시나리오 파일(가짜 AMR 리허설)')
    ap.add_argument('--exclude', default='', help='안 낼 토픽(쉼표)')
    ap.add_argument('--window', action='append', default=[], help='토픽,...@t0-t1: 그 구간에만 냄')
    ap.add_argument('--cut', action='append', default=[], help='토픽,...@t0-t1: 그 구간에 안 냄')
    ap.add_argument('--t0-file', default='', help='시나리오 0초의 벽시계(epoch 초)를 적을 파일')
    return ap


def _spans(items):
    out = {}
    for it in items:
        tps, span = it.rsplit('@', 1)
        a, b = (float(x) for x in span.split('-'))
        for tp in tps.split(','):
            out.setdefault(tp.strip(), []).append((a, b))
    return out


class Replayer(Node):
    def __init__(self, a):
        super().__init__('amr_status_voice_replay')
        self.a = a
        sys.path.insert(0, os.path.join(a.exp, 'v5'))
        sys.path.insert(0, os.path.join(a.exp, 'v4'))
        from run5 import build, keep, rename  # 가상 운행·단계·이름 바꾸기(v5/v6 시험과 같은 것)
        if a.scen_file:
            import importlib.util
            spec = importlib.util.spec_from_file_location('scen_extra', a.scen_file)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            build = mod.build
        self.sc = next(s for s in build() if s.id == a.run)
        self.exclude = {x.strip() for x in a.exclude.split(',') if x.strip()}
        self.windows, self.cuts = _spans(a.window), _spans(a.cut)
        self.rename = rename
        self.base = a.stage.split('_')[0]
        self.change_only = '_' in a.stage
        qos = QoSProfile(depth=50, reliability=ReliabilityPolicy.RELIABLE if a.reliability == 'reliable' else ReliabilityPolicy.BEST_EFFORT)
        self.pubs = {}
        for tp, (key, typ, fm, tm) in convert.table(core.TOPICS).items():
            if not keep(tp, self.base) or (tp in self.exclude and tp not in self.windows):
                continue
            cls = convert.load_type(typ)
            if cls is None:
                self.get_logger().warn(f'타입 없음, 안 보냄: {tp} {typ}')
                continue
            self.pubs[tp] = (self.create_publisher(cls, tp, qos), cls, tm)
        rq = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)
        self.step_pub = self.create_publisher(Float64MultiArray, '/amr/status_voice/test/step', rq)
        self.done = None
        self.create_subscription(Float64, '/amr/status_voice/test/done', self._on_done, rq)

    def _on_done(self, m):
        self.done = m.data

    def wait_match(self, ex, timeout=20.0):
        """노드와 연결될 때까지 기다림(연결 전 메시지는 버려지므로)."""
        t_end = time.monotonic() + timeout
        while time.monotonic() < t_end:
            ex.spin_once(timeout_sec=0.1)
            if all(p.get_subscription_count() > 0 for p, _, _ in self.pubs.values()) and \
                    (self.a.mode != 'lockstep' or self.step_pub.get_subscription_count() > 0):
                return []
        return [tp for tp, (p, _, _) in self.pubs.items() if p.get_subscription_count() == 0]

    def _wait_done(self, ex, t):
        while self.done != t:
            ex.spin_once(timeout_sec=1.0)

    def run(self, ex):
        a, sc = self.a, self.sc
        sent, last = 0, {}
        n = int(sc.dur * 10) + 1
        if a.until is not None:
            n = min(n, int(a.until * 10) + 1)
        w0 = time.monotonic()
        if a.t0_file:
            with open(a.t0_file, 'w') as fo:
                fo.write(f'{time.time():.3f}\n')

        def off(tp, t):
            if tp in self.windows and not any(x <= t < y for x, y in self.windows[tp]):
                return True
            return any(x <= t < y for x, y in self.cuts.get(tp, ()))
        for i in range(n):
            t = i / 10
            for topic, msg in sc.messages(t, i):
                for tp, m in self.rename(topic, msg, self.base):
                    if tp not in self.pubs or off(tp, t):
                        continue
                    if self.change_only and tp in CHANGE_TOPICS:
                        k = json.dumps(m, sort_keys=True, default=str)
                        if last.get(tp) == k:
                            continue
                        last[tp] = k
                    p, cls, tm = self.pubs[tp]
                    p.publish(tm(cls, m))
                    sent += 1
            if a.mode == 'lockstep':
                self.done = None
                self.step_pub.publish(Float64MultiArray(data=[t, float(sent)]))
                self._wait_done(ex, t)
            else:
                until = w0 + (i + 1) * 0.1 / a.speed
                # 대기 시간을 매번 바꿔 spin_once를 부르면 rclpy가 대기 집합을 매번 새로 만들어 한 번에 콜백 하나만 처리한다(밀림).
                # 같은 값(5ms)으로 불러 준비된 콜백을 차례로 처리하게 한다.
                while time.monotonic() < until:
                    ex.spin_once(timeout_sec=0.005)
            if i % 3000 == 0:
                self.get_logger().info(f'{a.run}/{a.stage} t={t:.0f}s 보낸 메시지 {sent}')
        if a.mode == 'lockstep':
            self.done = None
            self.step_pub.publish(Float64MultiArray(data=[-1.0, float(sent)]))
            self._wait_done(ex, -1.0)
        self.get_logger().info(f'끝: {a.run}/{a.stage} {n}칸, 메시지 {sent}개, {time.monotonic() - w0:.0f}초')
        return sent


def main():
    """노드와 다른 프로세스로 재생(다른 장비·방화벽이 열린 환경)."""
    a, rest = args_parser().parse_known_args()
    rclpy.init(args=rest)
    rp = Replayer(a)
    ex = SingleThreadedExecutor()
    ex.add_node(rp)
    miss = rp.wait_match(ex)
    if miss:
        rp.get_logger().warn(f'구독자 없는 토픽 {len(miss)}개: {miss[:5]}')
    time.sleep(0.5)
    rp.run(ex)
    rp.destroy_node()
    rclpy.shutdown()


def check_main():
    """노드와 한 프로세스로 재생하고 노드 기록을 저장(개발 PC WSL 비교 시험)."""
    ap = args_parser()
    ap.add_argument('--dump', required=True)
    ap.add_argument('--param', action='append', default=[], help='노드 파라미터 이름=값(JSON), 여러 번')
    a, rest = ap.parse_known_args()
    rclpy.init(args=rest)
    from .node import StatusVoiceNode
    params = [Parameter('tick_mode', value='lockstep' if a.mode == 'lockstep' else 'timer'),
              Parameter('lift_present', value=a.run == 'R2'),
              Parameter('change_only.mode', value='stream' if a.stage == 'A_stream' else 'latched'),
              Parameter('dump_path', value=a.dump), Parameter('dump_id', value=a.run), Parameter('dump_stage', value=a.stage)]
    for p in a.param:
        k, v = p.split('=', 1)
        try:
            v = json.loads(v)
        except ValueError:
            pass
        params.append(Parameter(k, value=v))
    node = StatusVoiceNode(parameter_overrides=params)
    rp = Replayer(a)
    # 노드가 낸 토픽을 실제로 받아 세고 처음 몇 개를 남김(출력 형식 확인)
    from std_msgs.msg import String
    heard = {}
    for name in ('out.voice', 'out.voice_plain', 'out.status', 'out.summary'):
        tp = node.get_parameter(name).value
        heard[tp] = []
        rp.create_subscription(String, tp, lambda m, tp=tp: heard[tp].append(m.data), 100)
    ex = SingleThreadedExecutor()
    ex.add_node(node)
    ex.add_node(rp)
    miss = rp.wait_match(ex)
    if miss:
        rp.get_logger().warn(f'구독자 없는 토픽 {len(miss)}개: {miss[:5]}')
    t0 = time.monotonic()
    rp.run(ex)
    if a.mode != 'lockstep':  # 실시간: 남은 LLM 답을 조금 기다린 뒤 저장
        t_end = time.monotonic() + 15
        while time.monotonic() < t_end:
            ex.spin_once(timeout_sec=0.1)  # 기록은 node.destroy_node()가 저장
    for tp, xs in heard.items():
        node.get_logger().info(f'출력 {tp}: {len(xs)}개' + (f', 처음: {xs[0][:200]}' if xs else ''))
    node.get_logger().info(f'받은 메시지 {node.n_recv}(넘김 {node.n_skipped}), {time.monotonic() - t0:.0f}초, 판단 간격 최대 {node.gap_max:.3f}초')
    node.destroy_node()
    rp.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
