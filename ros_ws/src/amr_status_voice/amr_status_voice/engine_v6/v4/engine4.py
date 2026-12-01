"""v4 엔진: LLM이 기본, 틀 문장은 안전장치.

| 대상 | 방식 |
| 관제 실시간 상태 | LLM(v2 방식). 검사 탈락이면 그 순간만 틀 |
| 관제 구간·주기 요약 | LLM. 구간 끝(도착) + 이동 중 5분마다. 숫자는 규칙 |
| 관제 원인 분석 | LLM(v3 세 칸), 사건 때만: 배터리 단계 변화·위치 잃음(5초)·노드 꺼짐·모터 경고 증가·오래 막힘(30초) |
| 주변: 출발·도착·리프트·사람/장애물 정지 | LLM. 검사 탈락이면 틀 |
| 주변: 비상정지·모터 오류·후진 시작 | 틀 문장만 |

LLM 일꾼은 둘로 친다: 실시간(상태·주변, 한 번에 하나, v2와 같음)과 배경(요약·분석, 생긴 순간 바로 돌려 시간만 잰다).
한 GPU에서 둘이 겹치면 실제로는 더 늦어진다(결과 문서에 적음).
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'v2'))
import templates as T  # noqa: E402
import writer as W2  # noqa: E402
from facts import FactBuilder  # noqa: E402
from inputs import Inputs  # noqa: E402

sys.path.insert(0, HERE)
import analyze4 as A  # noqa: E402
import summary4 as SM  # noqa: E402
import writer4 as W  # noqa: E402

PRIO = {'estop': 1, 'motor_fault': 1, 'backup': 2, 'obstacle_stop': 3, 'start': 4, 'arrive': 4, 'lift': 4}
LLM_VOICE = {'start', 'arrive', 'lift', 'obstacle_stop'}
OB_REASONS = ('obstacle_front', 'obstacle_rear', 'safety_stop')
ANALYSIS = ('battery', 'loc_lost', 'node_down', 'motor_warn', 'blocked_long')


def state_key(f):
    ob, b, p, r, rp = f['obstacle'], f['battery'], f['people'], f['route'], f['stop_repeat']
    return (f['drive'], f['reason'], (ob['dir'], ob['what']) if ob else None, (b['level'], b['charging']) if b else None,
            tuple(sorted((a['kind'], a['what']) for a in f['anomalies'])), f['lift'], (r['sig'], r['wp_left']) if r else None,
            f['location'], None if p is None else min(p['count'], 4), bool(rp and rp['count'] >= 3), f['replans_10min'] >= 3,
            f['asleep'], f['path_fail'], tuple(e['kind'] for e in f['recent']), (f['recovery'] or {}).get('kind'),
            bool(f['vlm_text']) and (f['stopped_s'] or 0) >= 30)


class Engine:
    def __init__(self, cfg, model=None, lift_present=False):
        self.cfg = cfg
        self.inp = Inputs(cfg['stale_s'], lift_present)
        self.fb = FactBuilder(cfg, lift_present, cfg['places']['table'])
        self.model = model
        self.writer = W.Writer(model) if model is not None else None
        self.vcfg = cfg['voice']
        self.status_log, self.voice_log, self.llm_log, self.dropped, self.notices = [], [], [], [], []
        self.summaries, self.analyses = [], []
        self.status = None
        self.job = None
        self.want_llm = False
        self.queue = []
        self.speaking_until = -1
        self.speaking = None
        self.last_kind_t, self.last_text_t = {}, {}
        self.prev = None
        self.f = None
        self.legs = SM.Legs()
        self.hist = A.History()
        self.an_done = set()
        self.an_last = {}

    def feed(self, topic, msg, now):
        self.inp.update(topic, msg, now)

    def tick(self, now):
        f = self.fb.build(self.inp, now)
        self.f = f
        # 평소 운행: 대기·도착 뒤 새 주행 요청과 함께 오는 목적지 변경은 '새 목적지 받음'으로 본다(주행 중 바뀐 것만 '목적지 바뀜')
        for e in f['events']:
            if e['t'] == now and e['kind'] == 'goal_changed' and (self.prev is None or self.prev['drive'] in ('idle', 'arrived', 'planning', 'charging')):
                e['kind'], e['detail'] = 'new_goal', 'new destination received'
        f['recent'] = [e for e in f['recent'] if e['kind'] != 'new_goal']
        if self.writer:
            self.writer.all_events = self.fb.events
        self.hist.update(f, self.inp, now)
        key = state_key(f)
        prev = self.prev
        changed = prev is None or state_key(prev) != key
        if self.job and now >= self.job['done_at']:
            self._finish(now, key)
        for kind in self._triggers(f, prev, now):
            self._request(kind, f, now)
        tmpl = T.control(f, 'en')
        if changed or self.status is None:
            self._set_status(now, tmpl, 'template', key)
            self.want_llm = self.writer is not None
        elif self.status['mode'] in ('template', 'template_fallback'):
            if tmpl != self.status['text']:
                self._set_status(now, tmpl, self.status['mode'], key)
        elif not self._fresh(self.status, f):
            self._set_status(now, tmpl, 'template', key, why='stale_numbers')
            self.want_llm = self.writer is not None
        waiting = [q for q in self.queue if q['wait_llm'] and not q.get('asked')]
        if self.job is None and (self.want_llm or waiting):
            self._start(now, f, key)
        for q in self.queue:
            if q['wait_llm'] and now - q['t'] > self.vcfg['llm_voice_timeout_s']:
                q.update(text=T.public(q['kind'], f, 'en'), mode='template', wait_llm=False, why='llm_timeout')
        self._speak(now, f)
        self._background(f, now)
        self.prev = f

    # ---- 관제 실시간 ----
    def _set_status(self, now, text, mode, key, why=None, rec=None, snap=None):
        self.status = {'text': text, 'mode': mode, 'key': key, 'snap': snap or self.f, 't': now}
        if self.status_log and self.status_log[-1]['text'] == text and self.status_log[-1]['mode'] == mode:
            return
        if self.status_log:
            self.status_log[-1]['shown_s'] = round(now - self.status_log[-1]['t'], 1)
        self.status_log.append({'t': round(now, 2), 'clock': self.f['clock'], 'text': text, 'mode': mode, 'why': why, 'llm_idx': rec,
                                'tmpl_ko': T.control(self.f, 'ko')})

    def _fresh(self, st, f):
        """LLM 문장의 숫자가 지금 사실에 아직 있는지. 만들 때의 정지 초와 'N s ago'는 봐준다."""
        ok = W2.allowed_numbers(W.render(f, None, None, self.fb.events))
        s = st['snap']
        ok |= {float(s['stopped_s'] or 0)} | set(st.get('ago_nums', ()))
        return all(x in ok for x in W2.numbers_in(st['text']))

    def _start(self, now, f, key):
        wait = next((q for q in self.queue if q['wait_llm'] and not q.get('asked')), None)
        purpose = None
        if wait:
            purpose = wait['kind']
            wait['asked'] = True
        rec = self.writer.write(f, purpose, None)
        rec['t_start'], rec['clock'] = round(now, 2), f['clock']
        self.llm_log.append(rec)
        self.job = {'done_at': now + rec['llm_ms'] / 1000.0, 'rec': rec, 'key': key, 'snap': f, 'idx': len(self.llm_log) - 1, 'purpose': purpose}
        self.want_llm = False

    def _finish(self, now, key):
        job, self.job = self.job, None
        rec = job['rec']
        rec['t_done'] = round(now, 2)
        voice_wait = any(q['wait_llm'] and q['kind'] == job['purpose'] and q.get('asked') for q in self.queue)
        if job['key'] != key and not voice_wait:
            rec['used'] = 'discarded_state_changed'
            self.want_llm = True
            return
        rec['used'] = 'yes' if job['key'] == key else 'voice_only'
        if job['key'] == key and self.status and self.status['key'] == key:
            if rec['control_mode'] == 'llm':
                self._set_status(now, rec['control'], 'llm', key, rec=job['idx'], snap=job['snap'])
                self.status['ago_nums'] = [float(x) for x in __import__('re').findall(r'(\d+) (?:s|min) ago', rec['facts'])]
            else:
                self._set_status(now, T.control(self.f, 'en'), 'template_fallback', key, why='check_failed', rec=job['idx'])
        elif job['key'] != key:
            self.want_llm = True
        for q in self.queue:
            if q['wait_llm'] and q['kind'] == job['purpose'] and q.get('asked'):
                q.update(text=rec['public'], mode='llm' if rec['public_mode'] == 'llm' else 'template_fallback', wait_llm=False, llm_idx=job['idx'])
                break

    # ---- 주변 ----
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
        llm = kind in LLM_VOICE and self.writer is not None
        item = {'prio': prio, 'kind': kind, 't': now, 'clock': f['clock'], 'wait_llm': llm,
                'text': None if llm else T.public(kind, f, 'en'), 'text_tmpl': T.public(kind, f, 'en'),
                'text_ko_tmpl': T.public(kind, f, 'ko'), 'mode': 'template'}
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
        rec = {'t': round(now, 2), 'clock': f['clock'], 'text': q['text'], 'text_tmpl': q['text_tmpl'], 'text_ko_tmpl': q['text_ko_tmpl'],
               'priority': q['prio'], 'kind': q['kind'], 'mode': q['mode'], 'wait_s': round(now - q['t'], 2), 'llm_idx': q.get('llm_idx')}
        self.voice_log.append(rec)
        self.speaking = rec
        self.speaking_until = now + len(q['text']) * self.vcfg['speech_char_s']

    # ---- 배경: 요약·분석 ----
    def _background(self, f, now):
        new = [e for e in self.fb.events if e['t'] == now]
        kind = self.legs.update(f, new, now)
        if kind:
            lines = self.legs.facts(f, now, kind)
            rec = {'t': round(now, 2), 'clock': f['clock'], 'kind': kind, 'facts': lines,
                   'tmpl_en': self.legs.template(f, now, kind, 'en'), 'tmpl_ko': self.legs.template(f, now, kind, 'ko'),
                   'n_stops': len(self.legs.leg['stops'])}
            if self.model is not None:
                rec.update(SM.write(self.model, lines, kind, rec['n_stops']))
                rec['mode'] = 'llm' if rec['check']['ok'] else 'template_fallback'
            else:
                rec['mode'] = 'template'
            rec['out'] = rec['text'] if rec.get('mode') == 'llm' else rec['tmpl_en']
            self.summaries.append(rec)
            self.legs.mark(now)
            if kind == 'leg_done':
                self.legs.end_leg(now)
        for trig in self._an_triggers(f, new, now):
            lines = A.facts_lines(f, self.fb.events, self.hist, self.inp, now, trig)
            rec = {'t': round(now, 2), 'clock': f['clock'], 'trigger': trig, 'lines': lines,
                   'tmpl_en': T.control(f, 'en'), 'tmpl_ko': T.control(f, 'ko')}
            if self.model is not None:
                raw, info, ms = A.run_llm(self.model, lines)
                d = A.parse(raw)
                rec.update(raw=raw, ms=ms, tokens_in=info.get('prompt'), tokens_out=info.get('gen'), parsed=d is not None)
                if d is not None:
                    rec['llm'] = d
                    rec['out'], rec['check'] = A.check_analysis(d, lines, f)
            self.analyses.append(rec)

    def _an_triggers(self, f, new, now):
        out = []
        for e in new:
            if e['kind'] == 'battery':
                out.append('battery')
            if e['kind'] == 'node_down':
                out.append('node_down')
            if e['kind'] == 'motor_warning' and now - self.an_last.get('motor_warn', -1e9) >= 60:
                self.an_last['motor_warn'] = now
                out.append('motor_warn')
        lost = [e for e in self.fb.events if e['kind'] == 'loc_lost']
        if f['loc_lost'] and lost and now - lost[-1]['t'] >= 5 and ('loc', lost[-1]['t']) not in self.an_done:
            self.an_done.add(('loc', lost[-1]['t']))
            out.append('loc_lost')
        stops = [e for e in self.fb.events if e['kind'] == 'stop']
        if f['drive'] == 'stopped' and stops and f['reason'] in OB_REASONS + ('path_brake',) and (f['stopped_s'] or 0) >= 30 \
                and ('blk', stops[-1]['t']) not in self.an_done:
            self.an_done.add(('blk', stops[-1]['t']))
            out.append('blocked_long')
        return out
