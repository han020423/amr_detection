"""v2 엔진: 10Hz 사실 → 관제 상태 문장(항상 최신) + 관제 알림 + 주변 안내.

주변 안내 순위(작을수록 높음):
 1 비상정지·모터 오류 — 틀, 바뀔 때
 2 후진 복구 시작 — 틀
 3 사람·장애물 정지 — 틀, 멈춘 동안 30초마다
 4 출발·도착·리프트 — LLM(검사 탈락이면 틀), 사건마다
 높은 순위가 오면 기다리던 낮은 순위는 버린다. 같은 순위는 밀어내지 않고 차례로 낸다. 같은 문장은 간격 안에 반복하지 않는다.
 1~3도 LLM이 그 순간 주변 문장을 같이 만든다(내보내지 않음, 평가용 '그림자').
관제 알림: 재계획 반복(10분 3번 이상)·경로 실패·위치 잃음/되찾음·휴면 진입/해제·노드 꺼짐/켜짐·주행 요청 거절·목적지 바뀜·취소·경유지 통과·오래 막힘(30초, VLM 설명).
"""
import time

import templates as T
import writer as W
from facts import FactBuilder
from inputs import Inputs

PRIO = {'estop': 1, 'motor_fault': 1, 'backup': 2, 'obstacle_stop': 3, 'start': 4, 'arrive': 4, 'lift': 4}
LLM_VOICE = {'start', 'arrive', 'lift'}
OB_REASONS = ('obstacle_front', 'obstacle_rear', 'safety_stop')


def state_key(f):
    ob, b, p, r, rp = f['obstacle'], f['battery'], f['people'], f['route'], f['stop_repeat']
    return (f['drive'], f['reason'], (ob['dir'], ob['what']) if ob else None, (b['level'], b['charging']) if b else None,
            tuple(sorted((a['kind'], a['what']) for a in f['anomalies'])), f['lift'], (r['sig'], r['wp_left']) if r else None,
            f['location'], None if p is None else min(p['count'], 4), bool(rp and rp['count'] >= 3), f['replans_10min'] >= 3,
            f['asleep'], f['path_fail'], tuple(e['kind'] for e in f['recent']), (f['recovery'] or {}).get('kind'),
            bool(f['vlm_text']) and (f['stopped_s'] or 0) >= 30)


class Engine:
    def __init__(self, cfg, writer=None, lift_present=False, places=None):
        self.cfg = cfg
        self.inp = Inputs(cfg['stale_s'], lift_present)
        self.fb = FactBuilder(cfg, lift_present, places)
        self.writer = writer
        self.vcfg = cfg['voice']
        self.status_log, self.voice_log, self.llm_log, self.dropped, self.notices, self.shadow = [], [], [], [], [], []
        self.status = None
        self.job = None
        self.want_llm = False
        self.queue = []
        self.speaking_until = -1
        self.speaking = None
        self.last_kind_t, self.last_text_t = {}, {}
        self.last_notice_t = {}
        self.recent_voice = None  # (t, kind)
        self.recent_notice = None
        self.prev = None
        self.f = None
        self.tmpl_us = []

    def feed(self, topic, msg, now):
        self.inp.update(topic, msg, now)

    def tick(self, now):
        f = self.fb.build(self.inp, now)
        self.f = f
        key = state_key(f)
        prev = self.prev
        changed = prev is None or state_key(prev) != key
        if self.job and now >= self.job['done_at']:
            self._finish(now, key)
        # 알림·안내 계기를 먼저 정해 LLM 목적에 쓴다
        for kind in self._notices(f, prev, now):
            self.notices.append({'t': round(now, 2), 'clock': f['clock'], 'kind': kind, 'text_tmpl': None})
            self.recent_notice = (now, kind)
            changed = True
        for kind in self._triggers(f, prev, now):
            self._request(kind, f, now)
        t0 = time.perf_counter()
        tmpl = T.control(f, 'en')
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
        for n in self.notices:
            if n['text_tmpl'] is None:
                n['text_tmpl'] = tmpl
        waiting = [q for q in self.queue if q['wait_llm'] and not q.get('asked')]
        if self.job is None and (self.want_llm or waiting):
            self._start(now, f, key)
        for q in self.queue:
            if q['wait_llm'] and now - q['t'] > self.vcfg['llm_voice_timeout_s']:
                q.update(text=T.public(q['kind'], f, 'en'), mode='template', wait_llm=False, why='llm_timeout')
        self._speak(now, f)
        self.prev = f

    # ---- 관제 ----
    def _set_status(self, now, text, mode, key, why=None, rec=None, snap=None):
        self.status = {'text': text, 'mode': mode, 'key': key, 'snap': snap or self.f}
        if self.status_log and self.status_log[-1]['text'] == text and self.status_log[-1]['mode'] == mode:
            return
        self.status_log.append({'t': round(now, 2), 'clock': self.f['clock'], 'text': text, 'mode': mode, 'why': why, 'llm_idx': rec})

    def _fresh(self, st, f):
        ok = W.allowed_numbers(W.render(f))
        s = st['snap']
        ok |= {float(s['stopped_s'] or 0)} | set(W.numbers_in(s['clock']))
        if s['recovery']:
            ok |= set(W.numbers_in(W.render(s)))
        return all(x in ok for x in W.numbers_in(st['text']))

    def _notices(self, f, p, now):
        out = [e['kind'] for e in f['events'] if e['t'] == f['t'] and e['kind'] in
               ('path_fail', 'loc_lost', 'loc_regained', 'sleep', 'wake', 'node_down', 'node_up', 'request_rejected', 'goal_changed', 'canceled', 'waypoint')]
        if f['replans_10min'] >= 3 and now - self.last_notice_t.get('replan_repeat', -1e9) >= 600:
            out.append('replan_repeat')
        if f['drive'] == 'stopped' and f['reason'] in OB_REASONS + ('path_brake',) and (f['stopped_s'] or 0) >= 30 \
                and now - self.last_notice_t.get('blocked_long', -1e9) >= 60:
            out.append('blocked_long')
        for k in out:
            self.last_notice_t[k] = now
        return out

    # ---- LLM ----
    def _start(self, now, f, key):
        wait = next((q for q in self.queue if q['wait_llm'] and not q.get('asked')), None)
        if wait:
            purpose = wait['kind']
            wait['asked'] = True
        elif self.recent_voice and now - self.recent_voice[0] <= 3:
            purpose = self.recent_voice[1]  # 그림자: 1~3순위 순간의 LLM 주변 문장(내보내지 않음)
        else:
            purpose = None
        notice = self.recent_notice[1] if self.recent_notice and now - self.recent_notice[0] <= 3 else None
        rec = self.writer.write(f, purpose, notice)
        rec['t_start'], rec['clock'], rec['state'] = round(now, 2), f['clock'], list(map(str, key))
        rec['shadow'] = bool(purpose) and purpose not in LLM_VOICE
        self.llm_log.append(rec)
        self.job = {'done_at': now + rec['llm_ms'] / 1000.0, 'rec': rec, 'key': key, 'snap': f, 'idx': len(self.llm_log) - 1, 'purpose': purpose}
        self.want_llm = False

    def _finish(self, now, key):
        job, self.job = self.job, None
        rec = job['rec']
        rec['t_done'] = round(now, 2)
        if job['key'] != key:
            rec['used'] = 'discarded_state_changed'
            self.want_llm = True
            for q in self.queue:
                if q['wait_llm'] and q['kind'] == job['purpose']:
                    q['asked'] = False
            return
        rec['used'] = 'yes'
        if self.status and self.status['key'] == key:
            if rec['control_mode'] == 'llm':
                self._set_status(now, rec['control'], 'llm', key, rec=job['idx'], snap=job['snap'])
            else:
                self._set_status(now, T.control(self.f, 'en'), 'template_fallback', key, why='check_failed', rec=job['idx'])
        for q in self.queue:
            if q['wait_llm'] and q['kind'] == job['purpose'] and q.get('asked'):
                q.update(text=rec['public'], mode='llm' if rec['public_mode'] == 'llm' else 'template_fallback', wait_llm=False, llm_idx=job['idx'])
                break
        if rec.get('shadow'):
            self.shadow.append({'idx': job['idx'], 'kind': job['purpose']})

    # ---- 주변 안내 ----
    def _triggers(self, f, p, now):
        out = []
        if p is None:
            return out
        if f['reason'] == 'estop' and p['reason'] != 'estop':
            out.append('estop')
        if f['motor_fault'] and not p['motor_fault']:
            out.append('motor_fault')
        if f['recovery'] and f['recovery']['kind'] == 'backup' and not (p['recovery'] and p['recovery']['kind'] == 'backup'):
            out.append('backup')
        ob = f['drive'] == 'stopped' and f['reason'] in OB_REASONS
        was = p['drive'] == 'stopped' and p['reason'] in OB_REASONS
        if ob and (not was or (f['obstacle'] or {}).get('what') != (p['obstacle'] or {}).get('what')):
            out.append('obstacle_stop')
        elif ob and now - self.last_kind_t.get('obstacle_stop', -1e9) >= self.vcfg['interval_s']['3']:
            out.append('obstacle_stop')
        for e in f['events']:
            if e['t'] != f['t']:
                continue
            if e['kind'] in ('start', 'arrive'):
                out.append(e['kind'])
            elif e['kind'] == 'lift' or (e['kind'] == 'error' and e['detail'].startswith('lift')):
                out.append('lift')
        return out

    def _request(self, kind, f, now):
        prio = PRIO[kind]
        self.recent_voice = (now, kind)
        llm = kind in LLM_VOICE and self.writer is not None
        item = {'prio': prio, 'kind': kind, 't': now, 'clock': f['clock'], 'wait_llm': llm,
                'text': None if llm else T.public(kind, f, 'en'), 'text_ko_tmpl': T.public(kind, f, 'ko'), 'mode': 'template'}
        self.last_kind_t[kind] = now
        higher = [q for q in self.queue if q['prio'] < prio]
        if higher:
            return self.dropped.append({'t': round(now, 2), 'kind': kind, 'why': f"lower_than_pending:{higher[0]['kind']}"})
        for q in [q for q in self.queue if q['prio'] > prio]:
            self.queue.remove(q)
            self.dropped.append({'t': round(now, 2), 'kind': q['kind'], 'why': f'replaced_by:{kind}'})
        if self.speaking and now < self.speaking_until and prio < self.speaking['priority']:
            self.speaking['cut_at'] = round(now, 2)
            self.speaking_until = now
        self.queue.append(item)

    def _valid(self, q, f):
        if q['kind'] == 'obstacle_stop':
            return f['drive'] == 'stopped' and f['reason'] in OB_REASONS
        if q['kind'] == 'estop':
            return f['reason'] == 'estop'
        if q['kind'] == 'backup':
            return bool(f['recovery'])
        return True

    def _speak(self, now, f):
        if not self.queue or now < self.speaking_until:
            return
        q = self.queue[0]
        if q['wait_llm']:
            return
        self.queue.pop(0)
        if not self._valid(q, f):
            return self.dropped.append({'t': round(now, 2), 'kind': q['kind'], 'why': 'no_longer_valid'})
        iv = max(self.vcfg['interval_s'][str(q['prio'])], 10)
        if now - self.last_text_t.get(q['text'], -1e9) < iv:
            return self.dropped.append({'t': round(now, 2), 'kind': q['kind'], 'why': 'same_text_in_interval'})
        self.last_text_t[q['text']] = now
        rec = {'t': round(now, 2), 'clock': f['clock'], 'text': q['text'], 'text_ko_tmpl': q['text_ko_tmpl'], 'priority': q['prio'],
               'kind': q['kind'], 'mode': q['mode'], 'wait_s': round(now - q['t'], 2), 'llm_idx': q.get('llm_idx'), 'why': q.get('why')}
        self.voice_log.append(rec)
        self.speaking = rec
        self.speaking_until = now + len(q['text']) * self.vcfg['speech_char_s']
