"""상태 안내 음성(TTS) 노드 — MeloTTS 한국어 + OpenVINO(12/15, WBS 4.2.4).

/amr/voice/text(JSON, 상태 안내 노드 출력)의 text_ko·priority를 받아 소리로 낸다. 받기만 하고 /amr/voice/speaking(Bool)만 낸다.
- 합성: OpenVINO FP16, 스레드 2, 말 속도 1.2. 모델은 시작할 때 한 번 컴파일.
- 캐시: 같은 글은 만든 소리(wav)를 다시 씀(LRU). 틀 문장(config/prewarm_ko.txt)은 시작 뒤 뒤에서 미리 만듦(실제 안내가 오면 양보).
- 재생: pw-play(PipeWire 경유), 음량은 건드리지 않음. 시험은 play_mode:=file(소리 대신 wav 저장 + 소리 길이만큼 기다림).
- 우선순위: priority ≤ interrupt_priority(기본 1)가 오면 말하던 것을 끊고 바로. 밀린 지 max_age_s(기본 5초) 넘은 안내는 버림
  (나이는 상태 안내 노드가 붙인 stamp 기준, 없으면 받은 때부터). 같은 우선순위면 먼저 온 것부터, 숫자가 작을수록 먼저.
- 끊기(12/22): cancel_topic(/amr/voice/cancel, JSON {"kinds": [...], "stamp"})을 받으면 그 stamp 전에 받은 그 종류 안내를
  줄에서 빼고, 말하는(또는 합성 중인) 것이 그 종류면 바로 끊는다(로봇이 움직이면 장애물 정지 문장). 다른 종류 끊기 규칙은 그대로.
- 기록: log_path에 안내마다 한 줄(JSON): 받음→소리 시작 ms, 캐시 여부, 합성 ms, 소리 길이, 버림·끊김.
"""
import collections
import hashlib
import json
import os
import shutil
import subprocess
import threading
import time
import wave

import numpy as np
import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import Bool, String


class VoiceTTS(Node):
    def __init__(self):
        super().__init__('amr_voice_tts')
        P = self.declare_parameter
        P('model_dir', os.path.expanduser('~/amr_voice_tts/models/melo_kr_ov'))
        P('melo_src', '')
        P('precision', 'fp16')
        P('threads', 2)
        P('speed', 1.2)
        P('max_age_s', 5.0)
        P('interrupt_priority', 1)
        P('cache_size', 300)
        P('cache_dir', os.path.expanduser('~/.cache/amr_voice_tts'))
        P('prewarm_file', '')
        P('play_mode', 'pw-play')  # pw-play | file | none
        P('player', ['pw-play'])
        P('output_dir', '/tmp/amr_voice_tts_out')
        P('log_path', '')
        P('input_topic', '/amr/voice/text')
        P('speaking_topic', '/amr/voice/speaking')
        P('cancel_topic', '/amr/voice/cancel')
        g = lambda n: self.get_parameter(n).value  # noqa: E731
        self.max_age, self.intr, self.precision = float(g('max_age_s')), int(g('interrupt_priority')), g('precision')
        self.play_mode, self.player, self.out_dir = g('play_mode'), list(g('player')), g('output_dir')
        self.cache_dir, self.cache_n = g('cache_dir'), int(g('cache_size'))
        os.makedirs(self.cache_dir, exist_ok=True)
        if self.play_mode == 'file':
            os.makedirs(self.out_dir, exist_ok=True)
        self.log_f = open(g('log_path'), 'a', encoding='utf-8') if g('log_path') else None
        from .melo_ov import MeloOV
        self.tts = MeloOV(g('model_dir'), g('melo_src'), g('threads'), g('speed'), g('precision'))
        self.get_logger().info(f"TTS 모델 {g('model_dir')} ({g('precision')}, 스레드 {g('threads')}, 속도 {g('speed')}) 컴파일 {self.tts.compile_s:.1f}초, "
                               f"재생 {self.play_mode}, 끊는 우선순위 ≤{self.intr}, 버리는 나이 {self.max_age}초")
        self.cache = collections.OrderedDict()  # 글 → (wav 경로, 길이 초)
        self.synth_lock = threading.Lock()
        self.cv = threading.Condition()
        self.queue, self.seq = [], 0
        self.interrupt = threading.Event()
        self.proc = None
        self.speaking = None
        self.playing = None  # 12/22 지금 합성·재생 중인 안내(끊기 요청 비교용)
        self.stats = collections.Counter()
        self.pub = self.create_publisher(Bool, g('speaking_topic'),
                                         QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL))
        self._speaking(False)
        self.create_subscription(String, g('input_topic'), self._on_text, QoSProfile(depth=20, reliability=ReliabilityPolicy.RELIABLE))
        if g('cancel_topic'):
            self.create_subscription(String, g('cancel_topic'), self._on_cancel, QoSProfile(depth=20, reliability=ReliabilityPolicy.RELIABLE))
        self.running = True
        threading.Thread(target=self._worker, daemon=True).start()
        pw = g('prewarm_file')
        if pw and os.path.isfile(pw):
            lines = [x.strip() for x in open(pw, encoding='utf-8') if x.strip() and not x.startswith('#')]
            threading.Thread(target=self._prewarm, args=(lines,), daemon=True).start()

    # ---- 받기 ----
    def _on_text(self, msg):
        try:
            d = json.loads(msg.data)
        except ValueError:
            return
        text = (d.get('text_ko') or '').strip()
        if not text:
            return
        prio = d.get('priority')
        prio = 4 if prio is None else int(prio)
        now_ns = self.get_clock().now().nanoseconds
        item = dict(text=text, prio=prio, kind=d.get('kind'), mode_ko=d.get('mode_ko'), stamp=int(d.get('stamp') or now_ns),
                    recv=time.monotonic(), recv_ns=now_ns)
        with self.cv:
            self.seq += 1
            item['seq'] = self.seq
            self.queue.append(item)
            if prio <= self.intr:
                self.interrupt.set()  # 말하던 것 끊기
                self._kill()
            self.cv.notify_all()

    # ---- 합성·캐시 ----
    def _get(self, text):
        """→ (wav 경로, 길이 초, 캐시였는지, 합성 ms)."""
        if text in self.cache:
            self.cache.move_to_end(text)
            p, dur = self.cache[text]
            if os.path.isfile(p):
                return p, dur, True, 0.0
        key = hashlib.md5(f'{text}|{self.tts.speed}|{self.precision}'.encode('utf-8')).hexdigest()[:16]
        p = os.path.join(self.cache_dir, f'{key}.wav')
        if os.path.isfile(p):  # 앞서 켰을 때 만든 소리(같은 글·속도·정밀도)
            with wave.open(p, 'rb') as w:
                dur = w.getnframes() / w.getframerate()
            self.cache[text] = (p, dur)
            return p, dur, True, 0.0
        with self.synth_lock:
            if text in self.cache and os.path.isfile(self.cache[text][0]):  # 미리 만들기가 방금 만든 경우
                p, dur = self.cache[text]
                return p, dur, True, 0.0
            t = time.perf_counter()
            audio = self.tts.synthesize(text)
            ms = (time.perf_counter() - t) * 1000
        with wave.open(p, 'wb') as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(self.tts.sr)
            w.writeframes((np.clip(audio, -1, 1) * 32767).astype('<i2').tobytes())
        dur = len(audio) / self.tts.sr
        self.cache[text] = (p, dur)
        while len(self.cache) > self.cache_n:
            _, (old, _) = self.cache.popitem(last=False)
            try:
                os.remove(old)
            except OSError:
                pass
        return p, dur, False, ms

    def _prewarm(self, lines):
        t, n = time.time(), 0
        for s in lines:
            if not self.running:
                return
            while True:  # 실제 안내가 밀려 있으면 양보
                with self.cv:
                    busy = bool(self.queue)
                if not busy:
                    break
                time.sleep(0.2)
            self._get(s)
            n += 1
        self.get_logger().info(f'틀 문장 {n}개 미리 만듦({time.time() - t:.0f}초)')

    def _on_cancel(self, msg):
        try:
            d = json.loads(msg.data)
        except ValueError:
            return
        kinds = set(d.get('kinds') or [])
        if kinds:
            self._cancel(kinds, int(d.get('stamp') or self.get_clock().now().nanoseconds))

    def _cancel(self, kinds, stamp):
        """12/22 stamp 전에 받은 kinds 안내를 줄에서 빼고, 합성·재생 중인 것이 그 종류면 끊는다. 뺀 수(줄, 지금 것)를 돌려준다."""
        with self.cv:
            drop = [q for q in self.queue if q['kind'] in kinds and q['stamp'] <= stamp]
            for q in drop:
                self.queue.remove(q)
                self._log(seq=q['seq'], text=q['text'], prio=q['prio'], kind=q['kind'], mode_ko=q['mode_ko'], result='cancelled_queued')
            cur = self.playing
            now_cut = cur is not None and cur['kind'] in kinds and cur['stamp'] <= stamp and not cur.get('cancelled')
            if now_cut:
                cur['cancelled'] = True
                self.interrupt.set()
                self._kill()
            self.cv.notify_all()
        return len(drop), int(now_cut)

    # ---- 재생 ----
    def _speaking(self, v):
        if v != self.speaking:
            self.speaking = v
            self.pub.publish(Bool(data=v))

    def _kill(self):
        p = self.proc
        if p is not None and p.poll() is None:
            p.terminate()

    def _play(self, path, dur, seq):
        """끊기면 False."""
        if self.play_mode == 'pw-play':
            self.proc = subprocess.Popen(self.player + [path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            while self.proc.poll() is None:
                if self.interrupt.wait(0.02):
                    self._kill()
                    self.proc.wait()
                    return False
            return True
        if self.play_mode == 'file':
            shutil.copy(path, os.path.join(self.out_dir, f'{seq:04d}.wav'))
        return not self.interrupt.wait(dur)  # 소리 길이만큼(끊기면 바로)

    def _log(self, **kv):
        self.stats[kv.get('result')] += 1
        if self.log_f:
            self.log_f.write(json.dumps(kv, ensure_ascii=False) + '\n')
            self.log_f.flush()

    def _worker(self):
        while self.running:
            with self.cv:
                if not self.queue:
                    self._speaking(False)  # 버림 뒤 줄이 비었을 때도 꺼짐으로
                while self.running and not self.queue:
                    self.cv.wait(0.5)
                if not self.running:
                    return
                self.queue.sort(key=lambda x: (x['prio'], x['seq']))
                item = self.queue.pop(0)
                self.interrupt.clear()
                self.playing = item
            age = (self.get_clock().now().nanoseconds - item['stamp']) / 1e9
            base = dict(seq=item['seq'], text=item['text'], prio=item['prio'], kind=item['kind'], mode_ko=item['mode_ko'])
            if age > self.max_age:
                self.playing = None
                self._log(**base, result='dropped_old', age_s=round(age, 2))
                continue
            path, dur, cached, synth_ms = self._get(item['text'])
            with self.cv:
                if item.get('cancelled'):  # 12/22 합성하는 동안 끊기 요청이 옴
                    self.playing = None
                    self._log(**base, result='cancelled', cached=cached, synth_ms=round(synth_ms))
                    if not self.queue:
                        self._speaking(False)
                    continue
            with self.cv:  # 합성하는 동안 더 급한 것이 왔으면 그것부터(이 안내는 다시 줄에)
                urgent = any(q['prio'] < item['prio'] and q['prio'] <= self.intr for q in self.queue)
                if urgent:
                    self.queue.append(item)
                    continue
            start = time.monotonic()
            self._speaking(True)
            ok = self._play(path, dur, item['seq'])
            self.playing = None
            self._log(**base, result='played' if ok else 'cancelled' if item.get('cancelled') else 'interrupted', cached=cached, synth_ms=round(synth_ms),
                      wait_ms=round((start - item['recv']) * 1000), audio_s=round(dur, 2),
                      played_s=round(time.monotonic() - start, 2))
            with self.cv:
                if not self.queue:
                    self._speaking(False)

    def destroy_node(self):
        self.running = False
        self._kill()
        with self.cv:
            self.cv.notify_all()
        self.get_logger().info(f'끝: {dict(self.stats)}')
        super().destroy_node()


def main():
    rclpy.init()
    node = VoiceTTS()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, rclpy.executors.ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
