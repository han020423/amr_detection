"""출력 토픽 4개를 받은 벽시계와 함께 jsonl로 남김(리허설 판정용). 노드와 같은 ROS 환경에서 실행.
    python3 tools/record_outputs.py <출력 jsonl> [--seconds N]
"""
import argparse
import json
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from std_msgs.msg import String

TOPICS = ('/amr/voice/text', '/amr/voice/text_plain', '/amr/status/text', '/amr/status/summary')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('out')
    ap.add_argument('--seconds', type=float, default=0.0)
    a, rest = ap.parse_known_args()
    rclpy.init(args=rest)
    n = Node('amr_status_voice_recorder')
    fo = open(a.out, 'a', encoding='utf-8')
    qos = QoSProfile(depth=50, reliability=ReliabilityPolicy.RELIABLE)

    def cb(tp):
        def f(m):
            fo.write(json.dumps({'wall': round(time.time(), 3), 'topic': tp, 'data': m.data}, ensure_ascii=False) + '\n')
            fo.flush()
        return f
    for tp in TOPICS:
        n.create_subscription(String, tp, cb(tp), qos)
    t_end = time.time() + a.seconds if a.seconds else None
    try:
        while rclpy.ok() and (t_end is None or time.time() < t_end):
            rclpy.spin_once(n, timeout_sec=0.2)
    except KeyboardInterrupt:
        pass
    fo.close()
    n.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
