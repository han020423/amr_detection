"""12/16 AMR-02 ACS 조그 녹화 뒤 고침 시험(가짜 입력, ROS 필요 없음). 녹화 전체 비교는 tools/replay_bag.py.
- 서 있는데 뒤로 사람이 지나가면 정지 안내 없음(①)
- 전진하다 앞 1.4m에서 서면 앞 장애물 정지(②), 앞 거리는 라이다·카메라 중 가까운 값(④)
- 조작 명령 후진이면 출발 대신 후진 안내(⑤)
- depth_valid=false는 이상 아님(⑧)
"""
import json
import os

from amr_status_voice import core

HERE = os.path.dirname(os.path.abspath(__file__))
OV = ['obstacle.near_m=1.5', 'obstacle.motion_gate=true', 'obstacle.motion_recent_s=3.0', 'obstacle.pivot_m=1.0',
      'obstacle.depth_with_lidar=true', 'obstacle.dist_hold_m=0.3', 'anomaly.depth_invalid=false', 'voice.reverse_backup=true',
      'status.same_state_hold_s=5.0']


def engine():
    cfg = core.load_config(None, {k: json.loads(v) for k, v in (x.split('=', 1) for x in OV)})
    return core.LiveEngine(cfg, None, sync_llm=True, log=lambda *a: None, people_debounce=True, min_interval_s=5.0,
                           ai_rosout_separate=True, restart_after_stop=True, stop_signal_immediate=True)


def run(steps, dur):
    """steps(t) → {토픽: 값}. 0.1초마다 넣고 판단."""
    e = engine()
    for i in range(int(dur * 10)):
        t = i / 10
        for tp, v in steps(t).items():
            e.feed(tp, v, t)
        e.tick(t)
    return e


def base(t, l=0.0, r=0.0, lf=2.5, lr=1.48, cmd='idle', df=float('nan'), dv=False):
    return {'/sensor_calibration/encoder_wheel_delta': [t, l, r], '/amr/lidar_front_distance': lf, '/amr/lidar_rear_distance': lr,
            '/amr/acs_drive_command': cmd, '/amr/depth_front_distance': df, '/amr/depth_valid': dv, '/amr/depth_obstacle': False}


def test_idle_person_behind_no_stop():
    e = run(lambda t: base(t, lr=0.6 if 3 <= t < 6 else 1.48), 10)
    assert not [v for v in e.voice_log if v['kind'] == 'obstacle_stop']
    assert all(s['snap']['drive'] != 'stopped' for s in [e.status]) and 'depth_invalid' not in json.dumps(e.status_log)


def test_forward_front_stop_and_nearest():
    def s(t):
        if t < 2:
            return base(t)
        if t < 5:
            return base(t, 300, 300, lf=2.5 - (t - 2) * 0.35, cmd='forward', df=1.3, dv=True)
        return base(t, 0, 0, lf=1.4, cmd='forward', df=1.3, dv=True)
    e = run(s, 9)
    kinds = [v['kind'] for v in e.voice_log]
    assert kinds[:2] == ['start', 'obstacle_stop'], kinds
    assert e.f['obstacle']['dir'] == 'front' and e.f['obstacle']['dist_m'] == 1.3  # 카메라가 더 가까움


def test_reverse_backup_not_start():
    def s(t):
        if t < 2:
            return base(t, lr=2.5)
        return base(t, -300, -300, lr=2.5, cmd='reverse')
    e = run(s, 5)
    kinds = [v['kind'] for v in e.voice_log]
    assert kinds == ['backup'], kinds
    assert e.voice_log[0]['text_ko_tmpl'] == '로봇이 뒤로 움직이니 비켜 서 주세요.'
