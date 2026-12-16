"""가상 운행 65개(v2 61 + v4 R1~R4·TUNE)의 모든 토픽 값 → 실제 ROS 메시지 → 값 이 처음과 같은지. ROS(rclpy 메시지) 필요.
    python3 -m pytest test/test_convert_roundtrip.py  또는  python3 test/test_convert_roundtrip.py
"""
import json
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
EXP = os.path.normpath(os.path.join(HERE, '..', '..', '..', '..', 'experiments', 'voice_status'))
sys.path.insert(0, os.path.join(HERE, '..'))


def same(a, b):
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(angle(a[k], b[k]) if k == 'yaw' else same(a[k], b[k]) for k in a)
    return a == b


def angle(a, b):
    return abs(math.remainder(a - b, 2 * math.pi)) < 1e-6


# 가상 운행에 없는 토픽의 예시 값(실제 메시지 모양 확인용)
EXTRA = {
    'rosout': {'name': 'controller_server', 'msg': 'Failed to make progress'},
    'drive_cmd': 'reverse_left',  # 12/16 AMR-02 /amr/acs_drive_command
    # 12/16 map_ 표 예시 값
    'front_stop': True, 'selected_route': {'pathStampNs': 1797390000000000000, 'nodes': [[0, 0.0, 0.0], [3, 2.0, 1.0]], 'from': None, 'passed': 0},
    'acs_req': {'op': 'start_driving', 'actionId': 'drive-01', 'destinationActionId': 'dest-01', 'requestId': 'r-01'},
    'acs_res': {'requestId': 'r-01', 'actionId': 'drive-01', 'accepted': False, 'errorType': 'DRIVE_BUSY', 'errorDescription': '...'},
    'stop_target': {'x': 1.4, 'y': 0, 'yaw': 0}, 'rot_guard': {'rotating': True, 'source': 'ROTATION_SHIM', 'frameId': 'map'},
    'lift_state_raw': 'TOP', 'lift_moving': False, 'lift_ready': True, 'lift_cmd': 1,
    'transition': {'goal_state': 'inactive'},
    'decel_req': None, 'replan_req': None,
    'odom': [0.42, -0.1],
    'nav_status': 4, 'compute_status': 6,
    'plan_policy': {'keep': True, 'reason': 'still valid'},
    'path_diag': None,
    'wheel_cmd_left': 12.5, 'wheel_cmd_right': -3.0,
    'vlm_text': 'A cart blocks the aisle.',
    'collision': {'action_type': 2, 'polygon_name': 'slowdown'},
    'battery': {'percent': 28.99, 'charging': True},
}
NAV_FB = {'/real_amr/saved_map/navigate_to_pose/_action/feedback': {'distance_remaining': 12.5, 'estimated_time_remaining': 25.5},
          '/real_amr/saved_map/navigate_through_poses/_action/feedback': {'distance_remaining': 30.0, 'number_of_poses_remaining': 2}}


def roundtrip():
    from amr_status_voice import convert, core
    sys.path.insert(0, os.path.join(EXP, 'v5'))
    sys.path.insert(0, os.path.join(EXP, 'v4'))
    sys.path.insert(0, os.path.join(EXP, 'v2'))
    import scenarios as S2
    from run5 import rename
    from scen4 import build as b4
    tab = convert.table(core.TOPICS)
    n, bad, seen, done = 0, [], set(), set()
    for sc in list(S2.build()) + list(b4()):
        for i in range(int(sc.dur * 10) + 1):
            for topic, msg in sc.messages(i / 10, i):
                for stage in ('A', 'E'):
                    for tp, v in rename(topic, msg, stage):
                        sig = (tp, json.dumps(v, sort_keys=True, default=str))
                        if sig in done:  # 같은 값은 한 번만
                            continue
                        done.add(sig)
                        key, typ, fm, tm = tab[tp]
                        cls = convert.load_type(typ)
                        back = fm(tm(cls, v))
                        if key == 'transition':
                            v = {'goal_state': v['goal_state']}
                        if key in ('decel_req', 'replan_req'):
                            v = None
                        n += 1
                        seen.add(tp)
                        if not same(v, back) and len(bad) < 10:
                            bad.append((tp, v, back))
    for tp, (key, typ, fm, tm) in tab.items():  # 못 본 토픽은 예시 값으로
        if tp in seen:
            continue
        v = NAV_FB.get(tp, EXTRA.get(key, 'MISSING'))
        if v == 'MISSING':
            bad.append((tp, 'no sample', None))
            continue
        back = fm(tm(convert.load_type(typ), v))
        n += 1
        seen.add(tp)
        if not same(v, back):
            bad.append((tp, v, back))
    return n, bad, seen


@pytest.mark.skipif(not os.path.isdir(EXP), reason='experiments 폴더 없음')
def test_roundtrip():
    n, bad, seen = roundtrip()
    assert not bad, bad


if __name__ == '__main__':
    n, bad, seen = roundtrip()
    from amr_status_voice import core
    print(f'메시지 {n}개, 토픽 {len(seen)}/{len(core.TOPICS)}종, 다름 {len(bad)}')
    for b in bad:
        print(' ', b)
    sys.exit(1 if bad else 0)
