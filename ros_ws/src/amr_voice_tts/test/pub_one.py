"""TTS 노드에 문장 하나만 넣고(한 번 재생) /amr/voice/speaking 바뀜을 적는다(12/15 IPC 스피커 시험).
  python3 pub_one.py '<한국어 문장>' [priority] [기록 json]
노드가 켜진 뒤 실행. 말이 끝나(speaking False) 1초 뒤 또는 30초에 끝난다.
"""
import json
import sys
import time

import rclpy
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import Bool, String

text = sys.argv[1]
prio = int(sys.argv[2]) if len(sys.argv) > 2 else 1
rclpy.init()
n = rclpy.create_node('tts_pub_one')
pub = n.create_publisher(String, '/amr/voice/text', QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.VOLATILE))
speak = []
n.create_subscription(Bool, '/amr/voice/speaking', lambda m: speak.append((round(time.time(), 3), m.data)),
                      QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL))


def spin(s, until=None):
    end = time.time() + s
    while time.time() < end and not (until and until()):
        rclpy.spin_once(n, timeout_sec=0.05)


spin(10, lambda: pub.get_subscription_count() > 0)
spin(1)
t0 = time.time()
d = {'text': '(en)', 'lang': 'en', 'kind': 'motor_fault', 'priority': prio, 'mode': 'template', 'text_ko': text, 'mode_ko': 'template',
     'stamp': n.get_clock().now().nanoseconds, 't': 0}
pub.publish(String(data=json.dumps(d, ensure_ascii=False)))
print('보냄', round(t0, 3), text, flush=True)
spin(30, lambda: any(v for _, v in speak if _ > t0) and speak[-1][1] is False and speak[-1][0] > t0)
spin(1)
res = dict(sent=round(t0, 3), text=text, prio=prio, subs=pub.get_subscription_count(), speaking=[(round(t - t0, 3), v) for t, v in speak])
print(json.dumps(res, ensure_ascii=False), flush=True)
if len(sys.argv) > 3:
    json.dump(res, open(sys.argv[3], 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
n.destroy_node()
rclpy.shutdown()
