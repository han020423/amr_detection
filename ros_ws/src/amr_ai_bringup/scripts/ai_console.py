#!/usr/bin/env python3
"""AMR-02 AI 묶음 실행 화면: 안내 문장(/amr/voice/text_plain_ko)과 묶음 로그 속 오류 줄만 보여 준다.

amr02_ai.launch.py가 상태 안내와 같은 통신 설정(ai_env.bash voice_dds)으로 켠다. 글은 --out(launch 터미널)으로 바로 쓴다.
같은 오류 줄은 30초 안에 다시 나오면 세기만 하고 다음에 몇 번 더 나왔는지 붙인다.
"""
import argparse
import glob
import os
import re
import sys
import time

import rclpy
import rclpy.executors
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import String

ERROR = re.compile(r'\[(ERROR|FATAL)\]|Traceback \(most recent call last\)|process has died|^\w*(Error|Exception)\b|비정상 종료')
NOISE = re.compile(r'\x1b\[[0-9;]*m|\[\d+\.\d+\]|\b\d+(\.\d+)?\b')
LABELS = dict(bridge='다리 노드', vision='객체탐지', acs='가짜 ACS', vlm='VLM', voice='상태 안내', record='녹화')
REPEAT_S = 30.0


def now():
    return time.strftime('%H:%M:%S')


class LogWatch:
    def __init__(self, run_dir, skip):
        self.run_dir, self.skip = run_dir, skip
        self.pos, self.rest, self.seen = {}, {}, {}

    def poll(self):
        out = []
        for path in sorted(glob.glob(os.path.join(self.run_dir, '*.log'))):
            name = os.path.basename(path)[:-4]
            if name in self.skip:
                continue
            try:
                with open(path, 'r', encoding='utf-8', errors='replace') as f:
                    f.seek(self.pos.get(path, 0))
                    data = f.read()
                    self.pos[path] = f.tell()
            except OSError:
                continue
            lines = (self.rest.get(path, '') + data).split('\n')
            self.rest[path] = lines.pop()
            for line in lines:
                line = line.rstrip()
                if line and ERROR.search(line):
                    shown = self.keep(name, line)
                    if shown:
                        out.append(f'[{now()}] 오류 {LABELS.get(name, name)}: {shown}')
        return out

    def keep(self, name, line):
        key = (name, NOISE.sub('', line))
        t = time.monotonic()
        last, count = self.seen.get(key, (None, 0))
        if last is not None and t - last < REPEAT_S:
            self.seen[key] = (last, count + 1)
            return None
        self.seen[key] = (t, 0)
        return line[:300] + (f'  (앞 {REPEAT_S:.0f}초 안 같은 줄 {count}번 더)' if count else '')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run-dir', required=True)
    ap.add_argument('--out', default='', help='글을 쓸 곳(launch 터미널). 비우면 표준 출력')
    ap.add_argument('--topic', default='/amr/voice/text_plain_ko')
    args = ap.parse_args()
    try:
        out = open(args.out, 'a', buffering=1, encoding='utf-8') if args.out else sys.stdout
    except OSError:
        out = sys.stdout

    def say(text):
        try:
            out.write(text + '\n')
            out.flush()
        except OSError:
            pass

    rclpy.init()
    node = Node('ai_console')
    qos = QoSProfile(depth=20, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.VOLATILE)
    node.create_subscription(String, args.topic, lambda m: say(f'[{now()}] 안내: {m.data}'), qos)
    watch = LogWatch(args.run_dir, skip={'console'})
    say(f'[{now()}] 안내 문장 보기 켜짐({args.topic}). 오류 줄은 로그에서 골라 보여 줌')
    try:
        while rclpy.ok():
            rclpy.spin_once(node, timeout_sec=0.5)
            for line in watch.poll():
                say(line)
    except (KeyboardInterrupt, rclpy.executors.ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
