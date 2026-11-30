"""엔진: 10Hz 사실 정리 → 관제 상태 문장(/amr/status/text) 항상 최신 + 주변 사람 안내(/amr/voice/text).

- 상태가 바뀌면 즉시 틀 문장으로 바꿔 두고 LLM에 요청한다. LLM 문장이 검사를 통과하면 교체한다.
- LLM은 한 번에 하나. 도는 중 상태가 또 바뀌면 끝난 결과는 버리고 최신 상태로 한 번 더 돌린다.
- LLM 문장의 숫자가 지금 사실과 달라지면(남은 거리 등) 틀 문장으로 되돌리고 다시 요청한다.
- 시험에서는 가상 시계로 돈다. LLM은 실제로 돌리고, 걸린 시간만큼 가상 시계 뒤에 결과가 나온 것으로 친다.

안내 순위(작을수록 높음):
 1 비상정지·모터 오류 — 틀, 바뀔 때만
 2 장애물 정지 — 틀(사람이면 "비켜 주세요"), 30초
 3 막힘 30초 넘음 — LLM(+VLM 설명), 60초
 4 배터리 단계 바뀜 — 틀
 5 출발·도착·작업 시작/완료·리프트 동작 — LLM, 사건마다
 6 같은 곳 정지 반복(10분에 3번 이상) — LLM, 10분
 높은 순위가 오면 기다리던 낮은 순위는 버린다. 같은 문장은 간격 안에 반복하지 않는다.
 3·6은 조건이 이어지는 동안 스피커가 비면 낸다(2와 같은 순간에 생겨도 2가 끝난 뒤 나갈 수 있게).
"""
import time

import templates
import writer as W
from facts import FactBuilder
from inputs import Inputs

LLM_KINDS = {'blocked_long', 'start', 'arrive', 'task_start', 'task_done', 'lift', 'repeat_stop'}
PRIO = {'estop': 1, 'motor_error': 1, 'obstacle_stop': 2, 'blocked_long': 3, 'battery': 4, 'start': 5, 'arrive': 5,
        'task_start': 5, 'task_done': 5, 'lift': 5, 'repeat_stop': 6}


def state_key(f):
    ob = f['obstacle']
    pr = f['progress'] or {}
    b = f['battery']
    p = f['people']
    rp = f['stop_repeat']
    return (f['drive'], f['stop_reason'], (ob['dir'], ob['what']) if ob else None, (b['level'], b['charging']) if b else None,
            tuple(sorted((a['kind'], a['what']) for a in f['anomalies'])), f['lift'], pr.get('task'), pr.get('status'),
            pr.get('destination'), f['location'], None if p is None else min(p['count'], 4), bool(rp and rp['count'] >= 3),
            bool(pr.get('late_min')), f['vlm_text'] is not None)


class Engine:
    def __init__(self, cfg, writer=None, lift_present=False, places=True, llm_voice_timeout_s=8.0):
        self.cfg = cfg
        self.inp = Inputs(cfg['stale_s'], lift_present)
        self.fb = FactBuilder(cfg, lift_present, places)
        self.writer = writer
        self.table = [p['name'] for p in cfg['places']['table']]
        self.vcfg = cfg['voice']
        self.timeout = llm_voice_timeout_s
        # 출력
        self.status_log, self.voice_log, self.llm_log, self.facts_log, self.dropped = [], [], [], [], []
        self.status = None  # {text, mode, key, snap}
        # LLM 일꾼
        self.job = None  # {done_at, rec, key, snap}
        self.want_llm = False
        # 안내
        self.pending = None  # {prio, kind, text, wait_llm, t}
        self.speaking_until = -1
        self.speaking = None
        self.last_kind_t = {}
        self.last_text_t = {}
        self.prev = None
        self.f = None
        self.tmpl_us = []

    # ---------- 입력 ----------
    def feed(self, topic, msg, now):
        self.inp.update(topic, msg, now)

    # ---------- 한 틱 ----------
    def tick(self, now):
        f = self.fb.build(self.inp, now)
        self.f = f
        key = state_key(f)
        prev = self.prev
        changed = prev is None or state_key(prev) != key
        # 1) LLM 결과 도착
        if self.job and now >= self.job['done_at']:
            self._finish_job(now, key)
        # 2) 관제 문장: 바뀌었으면 즉시 틀, LLM 요청
        t0 = time.perf_counter()
        tmpl = templates.control(f)
        self.tmpl_us.append((time.perf_counter() - t0) * 1e6)
        if changed or self.status is None:
            self._set_status(now, tmpl, 'template', key)
            self.want_llm = self.writer is not None
        elif self.status['mode'] in ('template', 'template_fallback'):
            if tmpl != self.status['text']:
                self._set_status(now, tmpl, self.status['mode'], key)
        elif not self._fresh(self.status, f):
            self._set_status(now, tmpl, 'template', key, why='stale_numbers')
            self.want_llm = self.writer is not None
        # 3) 안내 계기
        for kind in self._triggers(f, prev, now):
            self._request_voice(kind, f, now)
        for kind in self._conditions(f, now):
            if self.pending is None and now >= self.speaking_until:
                self._request_voice(kind, f, now)
        # 4) LLM 시작(한 번에 하나)
        if self.job is None and (self.want_llm or (self.pending and self.pending['wait_llm'] and not self.pending.get('asked'))):
            self._start_job(now, f, key)
        # 5) 안내 기다림 시간 넘김 → 틀
        if self.pending and self.pending['wait_llm'] and now - self.pending['t'] > self.timeout:
            self.pending.update(text=templates.public(self.pending['kind'], f), mode='template', wait_llm=False, why='llm_timeout')
        # 6) 말하기
        self._speak(now, f)
        self.prev = f

    # ---------- 관제 문장 ----------
    def _set_status(self, now, text, mode, key, why=None, rec=None, snap=None):
        self.status = {'text': text, 'mode': mode, 'key': key, 'snap': snap or self.f}
        if self.status_log and self.status_log[-1]['text'] == text and self.status_log[-1]['mode'] == mode:
            return
        self.status_log.append({'t': round(now, 2), 'clock': self.f['clock'], 'text': text, 'mode': mode, 'why': why,
                                'llm_idx': rec})

    def _fresh(self, st, f):
        """LLM 문장의 숫자가 지금 사실에 아직 있는지. 정지 초·시각처럼 만들 때 맞았던 시간 값은 봐준다."""
        facts_now, places, _ = W.render(f, None, 'ko')
        ok = W.allowed_numbers(facts_now, places | set(self.table))
        s = st['snap']
        ok |= {float(s['stopped_s'] or 0)} | set(W.numbers_in(s['clock']))
        nums = W.numbers_in(st['text'], places | set(self.table))
        return all(x in ok for x in nums)

    # ---------- LLM ----------
    def _start_job(self, now, f, key):
        purpose = self.pending['kind'] if self.pending and self.pending['wait_llm'] else None
        if self.pending and self.pending['wait_llm']:
            self.pending['asked'] = True
        rec = self.writer.write(f, purpose)
        rec['t_start'] = round(now, 2)
        rec['clock'] = f['clock']
        rec['state'] = list(map(str, key))
        self.llm_log.append(rec)
        self.job = {'done_at': now + rec['total_ms'] / 1000.0, 'rec': rec, 'key': key, 'snap': f, 'idx': len(self.llm_log) - 1,
                    'purpose': purpose}
        self.want_llm = False

    def _finish_job(self, now, key):
        job, self.job = self.job, None
        rec = job['rec']
        rec['t_done'] = round(now, 2)
        if job['key'] != key:
            rec['used'] = 'discarded_state_changed'
            self.want_llm = True
            if self.pending and self.pending['wait_llm']:
                self.pending['asked'] = False
            return
        rec['used'] = 'yes'
        if self.status and self.status['key'] == key:
            if rec['control_mode'] == 'llm':
                self._set_status(now, rec['control'], 'llm', key, rec=job['idx'], snap=job['snap'])
            else:  # 검사 실패 → 지금 사실로 만든 틀 문장
                self._set_status(now, templates.control(self.f), 'template_fallback', key, why='check_failed', rec=job['idx'])
        if job['purpose'] and self.pending and self.pending['wait_llm'] and self.pending['kind'] == job['purpose']:
            self.pending.update(text=rec['public'], mode='llm' if rec['public_mode'] == 'llm' else 'template_fallback',
                                wait_llm=False, llm_idx=job['idx'])

    # ---------- 안내 ----------
    def _triggers(self, f, p, now):
        """한 번만 생기는 계기(바뀜·사건)."""
        out = []
        if p is None:
            return out
        if f['stop_reason'] == 'emergency' and p['stop_reason'] != 'emergency':
            out.append('estop')
        merr = any(a['kind'] == 'motor_error' for a in f['anomalies'])
        if merr and not any(a['kind'] == 'motor_error' for a in p['anomalies']):
            out.append('motor_error')
        ob_stop = f['drive'] == '정지' and f['stop_reason'] in ('obstacle_front', 'obstacle_rear', 'decel')
        was = p['drive'] == '정지' and p['stop_reason'] in ('obstacle_front', 'obstacle_rear', 'decel')
        if ob_stop and (not was or (f['obstacle'] or {}).get('what') != (p['obstacle'] or {}).get('what')):
            out.append('obstacle_stop')
        new = [e for e in f['events'] if e['t'] == f['t']]
        for e in new:
            if e['kind'] == 'battery' and p['battery']:
                out.append('battery')
            elif e['kind'] in ('start', 'arrive', 'task_start', 'task_done'):
                out.append(e['kind'])
            elif e['kind'] == 'lift' or (e['kind'] == 'error' and e['detail'].startswith('리프트')):
                out.append('lift')
        return out

    def _conditions(self, f, now):
        """이어지는 조건(3·6)."""
        out = []
        if f['drive'] == '정지' and f['stop_reason'] in ('obstacle_front', 'obstacle_rear', 'decel') and (f['stopped_s'] or 0) >= self.vcfg['blocked_llm_after_s']:
            out.append('blocked_long')
        rp = f['stop_repeat']
        if rp and rp['count'] >= self.cfg['events']['repeat_stop_count']:
            out.append('repeat_stop')
        return [k for k in out if now - self.last_kind_t.get(k, -1e9) >= self.vcfg['interval_s'][str(PRIO[k])]]

    def _request_voice(self, kind, f, now):
        prio = PRIO[kind]
        iv = self.vcfg['interval_s'][str(prio)]
        if iv and now - self.last_kind_t.get(kind, -1e9) < iv and kind not in ('obstacle_stop',):
            return self._drop(kind, now, 'interval')
        item = {'prio': prio, 'kind': kind, 't': now, 'clock': f['clock'], 'wait_llm': kind in LLM_KINDS and self.writer is not None,
                'text': None if (kind in LLM_KINDS and self.writer is not None) else templates.public(kind, f),
                'mode': 'template'}
        self.last_kind_t[kind] = now
        if self.pending:
            if self.pending['prio'] < prio:
                return self._drop(kind, now, f"lower_than_pending:{self.pending['kind']}")
            self._drop(self.pending['kind'], now, f'replaced_by:{kind}')
        if self.speaking and now < self.speaking_until and prio < self.speaking['priority']:
            self.speaking['cut_at'] = round(now, 2)
            self.speaking_until = now
        self.pending = item

    def _drop(self, kind, now, why):
        self.dropped.append({'t': round(now, 2), 'kind': kind, 'why': why})

    def _still_valid(self, item, f):
        k = item['kind']
        if k in ('obstacle_stop', 'blocked_long'):
            return f['drive'] == '정지' and f['stop_reason'] in ('obstacle_front', 'obstacle_rear', 'decel')
        if k == 'estop':
            return f['stop_reason'] == 'emergency'
        return True

    def _speak(self, now, f):
        it = self.pending
        if it is None or it['wait_llm'] or now < self.speaking_until:
            return
        self.pending = None
        if not self._still_valid(it, f):
            return self._drop(it['kind'], now, 'no_longer_valid')
        iv = max(self.vcfg['interval_s'][str(it['prio'])], 10)
        if now - self.last_text_t.get(it['text'], -1e9) < iv:
            return self._drop(it['kind'], now, 'same_text_in_interval')
        self.last_text_t[it['text']] = now
        rec = {'t': round(now, 2), 'clock': f['clock'], 'text': it['text'], 'priority': it['prio'], 'kind': it['kind'],
               'mode': it['mode'], 'wait_s': round(now - it['t'], 2), 'llm_idx': it.get('llm_idx'), 'why': it.get('why')}
        self.voice_log.append(rec)
        self.speaking = rec
        self.speaking_until = now + len(it['text']) * self.vcfg['speech_char_s']
