"""v6 엔진(+ v8 문장 품질 고침 + v23 B′ 지시문·검사)을 노드에서 쓰는 부분(ROS 없이도 돈다).

12/07 v23 B′ 반영: 관제·주변 문장은 writer23.Writer23(판 prompt_version, 기본 v23_bprime), 요약은 check23.summary_write
(배터리 줄 없으면 배터리 말하지 않기 + 배터리 없는 예시). prompt_version=v8이면 예전 Writer8·summary4 그대로.

- engine_v6/: experiments/voice_status의 v6 엔진 파일 복사본(tools/sync_engine.py). 고치지 않는다.
- 여기서 하는 일
  1) v5/run5.py가 하던 엔진 패치 3가지를 똑같이 건다(입력 층·원인 분석 끔·경로 없을 때 틀 문장). run5.py는 가상 운행까지 불러오므로 줄만 옮겼다.
  2) LiveEngine: LLM 호출만 일꾼 스레드로 넘긴다. 사실 글은 지금 시각에 만들고(v6과 같은 시각·같은 글), 답이 오면 다음 tick에 반영한다.
     오프라인 v6은 LLM 시간을 재서 '그만큼 뒤에 끝난 것으로' 처리하고, 여기서는 실제로 끝난 뒤 처리한다. 그 밖의 흐름은 같다.
  3) sync_llm=True(시험용): 오프라인과 똑같이 LLM을 기다리고 '걸린 시간 뒤에 끝난 것으로' 처리한다(재생 비교 시험).
"""
import copy
import math
import os
import queue
import sys
import threading
import time

ENGINE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'engine_v6')
sys.path.insert(0, os.path.join(ENGINE_DIR, 'v8'))
import engine8  # noqa: E402  (v6 엔진 + v8 문장 품질 고침: 사실 글 표현·지시문)
sys.path.insert(0, os.path.join(ENGINE_DIR, 'v9'))
import check9  # noqa: E402,F401  (v9 검사 오판 2가지 고침: 지난 사람 정지, lift + 동작 말)
import engine6  # noqa: E402
import engine4  # noqa: E402  (engine6이 v4 경로를 넣음)
import inputs5  # noqa: E402
import inputs6  # noqa: E402
import summary4 as SM  # noqa: E402
import writer4 as W  # noqa: E402
sys.path.insert(0, os.path.join(ENGINE_DIR, 'v23'))
import prompts23 as P23  # noqa: E402  (v23 B′: 사실 글 문장형·예시 고르기·나눠 부르기, prompts12~22 위)
import check23 as C23  # noqa: E402  (관제·주변 검사 + 전→동안 검사 + 요약 v23)

SM_WRITE_V8 = SM.write  # prompt_version=v8일 때 요약

T = engine4.T

# ---- v5/run5.py와 같은 패치(줄 그대로) ----
engine4.Inputs = inputs5.Inputs  # 고친 입력 층(engine6은 다시 inputs6으로 바꿈)
engine4.Engine._an_triggers = lambda self, f, new, now: []  # 원인 분석 끔(v4 결론)
_control = engine4.T.control


def _control_v5(f, lang='en'):
    if f['drive'] == 'moving' and not f['route']:
        s1 = '로봇이 주행 중입니다.' if lang == 'ko' else 'The robot is driving.'
        s2 = engine4.T._second(f, lang)
        return s1 + (' ' + s2 if s2 else '')
    return _control(f, lang)


engine4.T.control = _control_v5
# ---- 패치 끝 ----

TOPICS = inputs6.TOPICS  # 토픽 → (칸 이름, 종류, 설명)


def load_config(path=None, overrides=None):
    import json
    cfg = json.load(open(path or os.path.join(ENGINE_DIR, 'v2', 'config.json'), encoding='utf-8'))
    for k, v in (overrides or {}).items():
        d = cfg
        ks = k.split('.')
        for x in ks[:-1]:
            d = d.setdefault(x, {})
        d[ks[-1]] = v
    return cfg


def set_change_only(mode='latched', max_age_s=60.0, keys=None):
    """바뀔 때만 오는 토픽 설정(v6 inputs6). keys가 있으면 그 칸들로 바꾼다."""
    inputs6.MODE = mode
    inputs6.MAX_AGE_S = float(max_age_s)
    if keys is not None:
        inputs6.CHANGE_ONLY = tuple(keys)


class LLMWorker:
    """LLM 호출을 한 줄로 세워 차례로 돌리는 스레드(GPU 하나에 하나씩, 실시간·요약이 겹치지 않게)."""

    def __init__(self, model, log=print):
        self.model, self.log = model, log
        self.q = queue.Queue()
        self.th = threading.Thread(target=self._run, daemon=True)
        self.th.start()

    def submit(self, fn):
        self.q.put(fn)

    def _run(self):
        while True:
            fn = self.q.get()
            if fn is None:
                return
            try:
                fn()
            except Exception as e:  # 일꾼은 죽지 않는다(노드는 틀 문장으로 계속)
                self.log(f'LLM 일꾼 오류: {e!r}')

    def stop(self):
        self.q.put(None)


def set_summary(version='v23_bprime', no_battery_example=True):
    """요약 함수 고르기(엔진 4·노드 일꾼이 SM.write를 부른다). v8이면 예전 summary4.write."""
    if version == 'v8':
        SM.write = SM_WRITE_V8
    else:
        SM.write = lambda llm, lines, kind, n_stops: C23.summary_write(llm, lines, kind, n_stops, no_battery_example)


class LiveEngine(engine8.Engine):
    def __init__(self, cfg, model=None, lift_present=False, sync_llm=False, log=print,
                 prompt_version='v23_bprime', ago_check=True, summary_no_battery_example=True, public_reuse=64):
        super().__init__(cfg, model, lift_present)
        from . import writer23  # 순환 import 피하려고 여기서
        self.prompt_version, self.ago_check = prompt_version, ago_check
        self.pub_cache = writer23.PublicCache(public_reuse)
        self._make_writer = lambda: writer23.make_writer(model, prompt_version, ago_check, self.pub_cache)
        self.writer = self._make_writer()
        set_summary(prompt_version, summary_no_battery_example)
        self.sync_llm = sync_llm or model is None
        self.worker = None if self.sync_llm else LLMWorker(model, log)
        self.lock = threading.Lock()
        self.done_summaries = []
        self.log = log

    # 실시간 상태·주변 안내 LLM
    def _start(self, now, f, key):
        if self.sync_llm:
            return super()._start(now, f, key)
        wait = next((q for q in self.queue if q['wait_llm'] and not q.get('asked')), None)
        purpose = None
        if wait:
            purpose = wait['kind']
            wait['asked'] = True
        rec = {'kind': 'status', 'purpose': purpose, 'pending': True}
        rec['t_start'], rec['clock'] = round(now, 2), f['clock']
        self.llm_log.append(rec)
        job = {'done_at': math.inf, 'rec': rec, 'key': key, 'snap': f, 'idx': len(self.llm_log) - 1, 'purpose': purpose}
        self.job = job
        self.want_llm = False
        # 사실 글은 지금 만든다(v6과 같은 시각의 사건 목록). 일꾼은 그 사본으로 LLM만 돌린다.
        w = self._make_writer()
        w.all_events = copy.deepcopy(self.fb.events)
        fs = copy.deepcopy(f)

        def run():
            try:
                r = w.write(fs, purpose, None)
            except Exception as e:
                tp = T.public(purpose, fs, 'en') if purpose else None
                r = {'kind': 'status', 'purpose': purpose, 'raw': None, 'error': repr(e), 'llm_ms': None, 'parsed': False,
                     'public': tp, 'control': T.control(fs, 'en'), 'public_mode': 'template' if purpose else None,
                     'control_mode': 'template', 'public_llm': None, 'control_llm': None}
                self.log(f'LLM 실패, 틀 문장으로: {e!r}')
            with self.lock:
                rec.update(r)
                rec.pop('pending', None)
                job['done_at'] = -math.inf  # 다음 tick에 반영
        self.worker.submit(run)

    # 구간·주기 요약 LLM
    def _background(self, f, now):
        if self.sync_llm:
            return super()._background(f, now)
        new = [e for e in self.fb.events if e['t'] == now]
        kind = self.legs.update(f, new, now)
        if kind:
            lines = self.legs.facts(f, now, kind)
            rec = {'t': round(now, 2), 'clock': f['clock'], 'kind': kind, 'facts': lines,
                   'tmpl_en': self.legs.template(f, now, kind, 'en'), 'tmpl_ko': self.legs.template(f, now, kind, 'ko'),
                   'n_stops': len(self.legs.leg['stops'])}

            def run():
                try:
                    rec.update(SM.write(self.model, lines, kind, rec['n_stops']))
                    rec['mode'] = 'llm' if rec['check']['ok'] else 'template_fallback'
                except Exception as e:
                    rec.update(mode='template_fallback', error=repr(e))
                rec['out'] = rec['text'] if rec.get('mode') == 'llm' else rec['tmpl_en']
                with self.lock:
                    self.done_summaries.append(rec)
            self.worker.submit(run)
            self.legs.mark(now)
            if kind == 'leg_done':
                self.legs.end_leg(now)

    def tick(self, now):
        with self.lock:
            if self.done_summaries:
                self.summaries.extend(self.done_summaries)
                self.done_summaries = []
        return super().tick(now)

    def close(self):
        if self.worker:
            self.worker.stop()


def wall_ms():
    return int(time.time() * 1000)
