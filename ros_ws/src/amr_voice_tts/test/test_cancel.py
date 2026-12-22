"""12/22 끊기 요청 시험(모델·ROS 통신 없이): 로봇이 움직이면 /amr/voice/cancel로 장애물 정지 문장을 끊는다.
- 재생 중인 장애물 정지 문장은 바로 끊김, 줄에 있던 것도 빠짐
- 끊기 요청 뒤에 받은 같은 종류(다시 서서 낸 문장)는 그대로
- 다른 종류(비상정지 등)는 안 끊김. 우선 1이 말하던 것을 끊는 규칙은 그대로
"""
import collections
import threading
import time

from amr_voice_tts.node import VoiceTTS


class Clock:
    def now(self):
        return type('T', (), {'nanoseconds': time.time_ns()})()


def make():
    n = VoiceTTS.__new__(VoiceTTS)
    n.cv, n.queue, n.seq = threading.Condition(), [], 0
    n.interrupt, n.proc, n.playing, n.speaking = threading.Event(), None, None, None
    n.stats, n.log_f, n.max_age, n.intr, n.play_mode = collections.Counter(), None, 5.0, 1, 'none'
    n.logs, n.spoke = [], []
    n.get_clock = Clock
    n._log = lambda **kv: n.logs.append(kv)
    n._speaking = lambda v: n.spoke.append(v)
    n._get = lambda text: ('x.wav', 2.0, True, 0.0)  # 소리 2초
    n.running = True
    return n


def put(n, kind, prio, text='글'):
    with n.cv:
        n.seq += 1
        n.queue.append(dict(text=text, prio=prio, kind=kind, mode_ko='template', stamp=time.time_ns(), recv=time.monotonic(), seq=n.seq))
        if prio <= n.intr:
            n.interrupt.set()
        n.cv.notify_all()


def run(n):
    th = threading.Thread(target=n._worker, daemon=True)
    th.start()
    return th


def stop(n, th):
    n.running = False
    with n.cv:
        n.cv.notify_all()
    th.join(2)


def test_cancel_playing_obstacle_and_queued():
    n = make()
    put(n, 'obstacle_stop', 3, '앞에 장애물이 있어 멈췄습니다.')
    put(n, 'obstacle_stop', 3, '앞에 장애물이 있어 멈췄습니다.')
    th = run(n)
    time.sleep(0.3)
    assert n._cancel({'obstacle_stop'}, time.time_ns()) == (1, 1)
    time.sleep(0.3)
    put(n, 'start', 4, '출발합니다.')  # 끊긴 뒤 출발 안내는 바로
    time.sleep(0.3)
    playing = n.playing
    stop(n, th)
    res = [(x['kind'], x['result']) for x in n.logs]
    assert res[:2] == [('obstacle_stop', 'cancelled_queued'), ('obstacle_stop', 'cancelled')], res
    cut = [x for x in n.logs if x['result'] == 'cancelled'][0]
    assert cut['played_s'] < 0.5
    assert playing is not None and playing['kind'] == 'start'  # 끊긴 뒤 출발 안내가 바로 재생(2초 소리 중)


def test_new_obstacle_after_cancel_kept_and_other_kinds_untouched():
    n = make()
    put(n, 'estop', 1, '비상정지')
    th = run(n)
    time.sleep(0.2)
    t_cancel = time.time_ns()
    time.sleep(0.01)
    put(n, 'obstacle_stop', 3, '앞에 장애물이 있어 멈췄습니다.')  # 끊기 요청 뒤(다시 섬)
    assert n._cancel({'obstacle_stop'}, t_cancel) == (0, 0)  # 비상정지 재생도, 뒤에 온 장애물 문장도 그대로
    time.sleep(2.3)
    stop(n, th)
    res = [(x['kind'], x['result']) for x in n.logs]
    assert ('estop', 'played') in res and not [r for r in res if r[1].startswith('cancelled')], res


def test_priority1_still_interrupts_obstacle():
    n = make()
    put(n, 'obstacle_stop', 3)
    th = run(n)
    time.sleep(0.3)
    put(n, 'estop', 1, '비상정지')
    time.sleep(0.3)
    stop(n, th)
    assert ('obstacle_stop', 'interrupted') in [(x['kind'], x['result']) for x in n.logs]
