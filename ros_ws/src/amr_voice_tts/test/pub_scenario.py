"""TTS 노드 시험 문장 넣기(12/15, 개발 PC). /amr/voice/text에 상태 안내 노드와 같은 JSON을 낸다. /amr/voice/speaking 바뀜도 센다.
  python3 pub_scenario.py <기록 json>
순서: 처음 문장(새로 합성) → 같은 문장(캐시) → 틀 문장(미리 만든 것) → 긴 새 문장 뒤 2초에 priority 1(합성 중 끼어듦) →
틀 문장 재생 1.5초 뒤 priority 1(재생 끊기) → 7초 묵은 안내(버림) → 새 문장 3개 연달아(밀림).
"""
import json
import sys
import time

import rclpy
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import Bool, String

rclpy.init()
n = rclpy.create_node('tts_scenario')
pub = n.create_publisher(String, '/amr/voice/text', QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.VOLATILE))
speak = []
n.create_subscription(Bool, '/amr/voice/speaking', lambda m: speak.append((round(time.time(), 2), m.data)),
                      QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL))
sent = []


def wait(s):
    end = time.time() + s
    while time.time() < end:
        rclpy.spin_once(n, timeout_sec=0.05)


def send(text, prio, kind='obstacle_stop', age_s=0.0, note=''):
    stamp = n.get_clock().now().nanoseconds - int(age_s * 1e9)
    d = {'text': '(en)', 'lang': 'en', 'kind': kind, 'priority': prio, 'mode': 'llm', 'text_ko': text, 'mode_ko': 'translate', 'stamp': stamp, 't': 0}
    pub.publish(String(data=json.dumps(d, ensure_ascii=False)))
    sent.append(dict(t=round(time.time(), 2), text=text, prio=prio, note=note))
    print('보냄', note, prio, text, flush=True)


wait(3)  # 연결
send('로봇이 출발하니 길에서 비켜 주세요.', 4, 'start', note='처음(새로 합성)')
wait(6)
send('로봇이 출발하니 길에서 비켜 주세요.', 4, 'start', note='같은 문장(캐시)')
wait(5)
send('앞에 사람이 있어 멈췄습니다. 길을 비켜 주세요.', 3, note='틀 문장(미리 만듦)')
wait(6)
send('구간 완료: 2분 14초 동안 60m 주행, 정지 2번, 배터리 41%.', 3, note='긴 새 문장(끊길 것)')
wait(2.0)
send('비상정지 중이니 로봇에서 떨어져 주세요.', 1, 'estop', note='priority 1(끊기)')
wait(6)
send('앞에 장애물이 있어 멈췄습니다. 길을 비워 주세요.', 3, note='틀 문장 재생 중')
wait(1.5)
send('모터 오류로 멈췄으니 가까이 오지 마세요.', 1, 'motor_fault', note='재생 중 priority 1(끊기)')
wait(6)
send('앞에 키오스크가 있어 멈췄습니다. 길을 비워 주세요.', 3, age_s=7.0, note='7초 묵은 안내(버릴 것)')
wait(2)
for i, s in enumerate(['로봇이 앞 0.9m의 장애물 때문에 5초째 멈춰 있습니다.', '리프트가 올라가는 중이니 떨어져 주세요.', '로봇이 뒤로 움직이니 비켜 서 주세요.'], 1):
    send(s, 4, 'start', note=f'연달아 {i}')
    wait(0.1)
wait(14)
json.dump(dict(sent=sent, speaking=speak), open(sys.argv[1], 'w'), ensure_ascii=False, indent=1)
n.destroy_node()
rclpy.shutdown()
