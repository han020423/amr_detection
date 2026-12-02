"""젯슨 VLM 시간 기록(구독만, 아무것도 보내지 않음). 운영 jetson.launch가 낸 결과의 inference_ms를 적는다.
  source /opt/ros/jazzy/setup.bash && (운영과 같은 ROS 환경, domain 61) python3 ~/Desktop/llm_c30/vlm_monitor.py <초> <표지>
/vlm_live/result(2B 이름 붙이기)·/vlm_live/situation(4B 막힘 설명) String(JSON)의 inference_ms·status를 out/vlm_<표지>_<시각>.jsonl에.
"""
import json
from pathlib import Path
import sys
import time

import rclpy
from rclpy.node import Node
from std_msgs.msg import String

H = Path(__file__).resolve().parent


def main():
    secs, tag = float(sys.argv[1]), sys.argv[2]
    (H / 'out').mkdir(exist_ok=True)
    fo = open(H / 'out' / f"vlm_{tag}_{time.strftime('%H%M%S')}.jsonl", 'w')
    rclpy.init()
    n = Node('sv_vlm_monitor')

    def cb(topic):
        def f(m):
            try:
                d = json.loads(m.data)
            except ValueError:
                d = {}
            fo.write(json.dumps({'t': round(time.time(), 2), 'topic': topic, 'inference_ms': d.get('inference_ms'),
                                 'status': d.get('status'), 'success': d.get('success')}) + '\n')
            fo.flush()
        return f
    for tp in ('/vlm_live/result', '/vlm_live/situation'):
        n.create_subscription(String, tp, cb(tp), 10)
    end = time.time() + secs
    while time.time() < end:
        rclpy.spin_once(n, timeout_sec=0.5)
    n.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
