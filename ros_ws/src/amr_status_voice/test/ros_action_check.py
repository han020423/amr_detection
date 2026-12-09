"""12/09 구조 변경 A 통합 확인(ROS 필요, 개발 PC WSL에서): 젯슨 LLM 노드(가짜 모델)가 떠 있을 때
  python3 ros_action_check.py
- 클라이언트(RosActionLLM)로 한 번 요청 → 'ok: ...'
- 우선순위: 첫 요청이 생성 중일 때 요약(2)·관제(1)·주변(0)을 차례로 넣으면 주변 → 관제 → 요약 순으로 끝남
- 취소: 대기 중 목표 취소 → 바로 canceled, 생성 중 목표 취소 → 끝난 뒤 canceled(결과 버림)
- /diagnostics의 jetson_llm 상태
결과를 JSON 한 줄로 출력.
"""
import json
import threading
import time

import rclpy
from rclpy.action import ActionClient
from action_msgs.msg import GoalStatus
from amr_llm_msgs.action import GenerateText
from diagnostic_msgs.msg import DiagnosticArray

from amr_status_voice.llm_backends import RosActionLLM


def main():
    rclpy.init()
    out = {}
    probe = rclpy.create_node('ros_action_probe')  # WSL은 탐색이 몇 초 늦을 때가 있어 서버가 보일 때까지 기다림(최대 20초)
    pc = ActionClient(probe, GenerateText, '/amr/llm/generate_text')
    t0 = time.monotonic()
    out['server_found'] = pc.wait_for_server(timeout_sec=20)
    out['server_wait_s'] = round(time.monotonic() - t0, 1)
    probe.destroy_node()
    c = RosActionLLM('/amr/llm/generate_text', log=print, timeout_s=20)
    out['server_at_start'] = c.connected_at_start
    t0 = time.monotonic()
    while not c.client.server_is_ready() and time.monotonic() - t0 < 20:  # 클라이언트 노드도 서버를 볼 때까지(WSL 탐색 느림)
        time.sleep(0.2)
    out['client_wait_s'] = round(time.monotonic() - t0, 1)
    try:
        _run(c, out)
    except Exception as e:
        out['error'] = repr(e)[:120]
        out['client_graph'] = [x for x in c.node.get_topic_names_and_types() if 'llm' in x[0]][:3]
        out['client_nodes'] = c.node.get_node_names()
    finally:
        print(json.dumps(out, ensure_ascii=False), flush=True)
        c.close()
        rclpy.shutdown()


def _run(c, out):
    out['single'] = c.chat('control room sys', 'hello', 8)[0]
    node = rclpy.create_node('ros_action_check')
    ac = ActionClient(node, GenerateText, '/amr/llm/generate_text')
    ac.wait_for_server(5)
    diag = []
    node.create_subscription(DiagnosticArray, '/diagnostics', lambda m: diag.extend(s for s in m.status if s.name == 'jetson_llm'), 10)
    done, handles = [], {}

    def send(tag, prio):
        g = GenerateText.Goal(kind=tag, system='sys', user=tag, max_tokens=8, priority=prio)
        f = ac.send_goal_async(g)
        rclpy.spin_until_future_complete(node, f, timeout_sec=5)
        h = f.result()
        handles[tag] = h
        rf = h.get_result_async()
        rf.add_done_callback(lambda fut, tag=tag: done.append((tag, fut.result().status, time.monotonic())))
        return h
    send('first', 1)  # 생성 중이 됨(가짜 0.5초)
    time.sleep(0.1)
    send('summary', 2)
    send('control', 1)
    send('public', 0)
    send('to_cancel_waiting', 3)
    rclpy.spin_once(node, timeout_sec=0.05)
    t_c = time.monotonic()
    handles['to_cancel_waiting'].cancel_goal_async()
    t_end = time.monotonic() + 10
    while time.monotonic() < t_end and len(done) < 5:
        rclpy.spin_once(node, timeout_sec=0.05)
    names = {GoalStatus.STATUS_SUCCEEDED: 'ok', GoalStatus.STATUS_CANCELED: 'canceled', GoalStatus.STATUS_ABORTED: 'aborted'}
    out['order'] = [(t, names.get(s, s)) for t, s, _ in done]
    out['cancel_waiting_s'] = round(next(x[2] for x in done if x[0] == 'to_cancel_waiting') - t_c, 2) if any(x[0] == 'to_cancel_waiting' for x in done) else None
    # 생성 중 취소
    done.clear()
    h = send('running', 1)
    time.sleep(0.15)
    h.cancel_goal_async()
    t_end = time.monotonic() + 5
    while time.monotonic() < t_end and not done:
        rclpy.spin_once(node, timeout_sec=0.05)
    out['cancel_running'] = [(t, names.get(s, s)) for t, s, _ in done]
    # 관제 취소(클라이언트 cancel_control)
    res = {}
    th = threading.Thread(target=lambda: res.setdefault('r', _try(c, 'control room sys')))
    th.start()
    time.sleep(0.1)
    out['cancel_control_n'] = c.cancel_control()
    th.join(5)
    out['client_cancel_result'] = res.get('r')
    t_end = time.monotonic() + 2.5
    while time.monotonic() < t_end:
        rclpy.spin_once(node, timeout_sec=0.05)
    out['diag'] = {kv.key: kv.value for kv in diag[-1].values} if diag else None
    out['diag_level'] = int.from_bytes(diag[-1].level, 'little') if diag and isinstance(diag[-1].level, bytes) else (diag[-1].level if diag else None)
    node.destroy_node()


def _try(c, system):
    try:
        return c.chat(system, 'x', 8)[0]
    except Exception as e:
        return repr(e)[:80]


if __name__ == '__main__':
    main()
