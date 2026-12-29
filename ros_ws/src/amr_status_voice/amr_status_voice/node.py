"""AMR 상태 안내 노드(WBS 4.2.4). v6 엔진을 그대로 쓰고 실제 토픽을 받는다.
12/07: 문장 만들기 판 llm.prompt_version(기본 v23_bprime, v22_a·v15b·v8로 되돌림), 전→동안 검사 llm.ago_check,
요약 배터리 없는 예시 llm.summary_no_battery_example, 주변 재사용 llm.public_reuse, VLM 줄 inputs.vlm(기본 끔).

내는 토픽(std_msgs/String, data = JSON {"text","lang","kind","priority","mode","stamp"})
  /amr/voice/text        주변 안내(말할 문장)       + /amr/voice/text_plain(글만)
  /amr/status/text       관제 실시간 상태 문장
  /amr/status/summary    관제 구간·주기 요약
mode: llm | template(틀 문장; LLM이 없거나 검사 탈락·시간 초과면 template, why에 이유)

tick_mode
  timer    : 실제 운용. 받은 시각을 그대로 넣고 tick_hz로 판단(노드 시계; use_sim_time이면 /clock)
  lockstep : 시험용. 재생기가 한 칸(0.1초) 메시지를 다 보낸 뒤 /amr/status_voice/test/step [t, 보낸 수]를 보내면
             받은 메시지를 그 시각으로 넣고 한 번 판단한 뒤 /amr/status_voice/test/done 으로 답한다(오프라인 v6과 같은 순서).
"""
import json
import os
import time

import rclpy
from rclpy.clock import Clock, ClockType
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from std_msgs.msg import Bool, Float64, Float64MultiArray, String

from . import convert, core, llm_backends

REL = {'reliable': ReliabilityPolicy.RELIABLE, 'best_effort': ReliabilityPolicy.BEST_EFFORT}
DUR = {'volatile': DurabilityPolicy.VOLATILE, 'transient_local': DurabilityPolicy.TRANSIENT_LOCAL}


def pairs(lst, sep='='):
    out = {}
    for x in lst or []:
        if x and sep in x:
            k, v = x.split(sep, 1)
            out[k.strip()] = v.strip()
    return out


class StatusVoiceNode(Node):
    def __init__(self, **kwargs):
        super().__init__('amr_status_voice', **kwargs)
        P = self.declare_parameter
        P('lift_present', False)
        P('tick_hz', 10.0)
        P('tick_mode', 'timer')
        P('engine_config', '')
        P('engine_overrides', ['__none__'])  # "drive.rpm_moving=1.0" (값은 JSON)
        P('llm.backend', 'none')
        P('llm.model_path', '')
        P('llm.worker_cmd', '')
        P('llm.server', '127.0.0.1:39511')  # backend llm_server
        P('llm.sync', False)  # 시험용: 오프라인처럼 LLM을 기다림
        P('llm.prompt_version', 'v23_bprime')  # v23_bprime | v22_a | v15b | v8 (writer23.py 표)
        P('llm.ago_check', True)  # "N s ago"를 정지 길이로 쓰면 틀 문장(v23 노드 반영 때 더한 검사)
        P('llm.summary_no_battery_example', True)  # 요약에 배터리 줄 없는 예시(v23 B′)
        P('llm.public_reuse', 64)  # 주변 안내 같은 입력 재사용 개수(0이면 끔)
        P('inputs.vlm', False)  # /vlm_live/situation(VLM 설명) 받기. 기본 끔(12/04 사용자 결정: AI 입력은 /amr/vision/detections만)
        # 12/07 리허설 뒤 고침(core.py 머리말). 12/08 사용자 결정으로 1·2·3 기본 켬, 미리 만들기는 끔
        P('llm.people_debounce', True)  # 1(12/08 기본 켬) 사람 수 2초 유지·거리 1m 경계만
        P('llm.min_interval_s', 5.0)  # 1 같은 큰 상태면 관제 LLM 요청 최소 간격(0이면 끔, 12/08 기본 5)
        P('inputs.ai_rosout_separate', True)  # 2(12/08 기본 켬) AI 노드 /rosout ERROR는 로봇 사건에서 빼고 상태 JSON ai_delay로만
        P('llm.voice_first', True)  # 3(12/08 기본 켬)
        P('drive.stop_signal_immediate', True)  # 12/09: 제어 비상정지·감속정지 신호가 True면 바퀴 0 1초 확인 없이 바로 정지로(끄려면 false)
        P('voice.restart_after_stop', True)  # 12/08: 정지 안내 기다리는 중 온 출발 안내를 버리지 않고 뒤에 세움(아직 주행 중일 때만 냄) 주변 안내를 LLM 요청 줄 맨 앞에(관제 요청에 묶지 않고 따로 우선)
        P('llm.voice_prebuilt', False)  # 나중 후보(이번 시험 안 씀): 시작 때 주변 안내 문장 미리 만들기
        P('llm.voice_seeds', '')  # 위 씨앗 파일(비우면 패키지 voice_seeds.json)
        P('change_only.mode', 'latched')
        P('change_only.max_age_s', 60.0)
        P('change_only.keys', ['route_status', 'velocity_status'])
        P('qos.reliability', 'best_effort')
        P('qos.durability', 'volatile')
        P('qos.depth', 10)
        P('qos.overrides', ['__none__'])  # "/토픽=reliable,transient_local,10"
        P('topics.remap', ['__none__'])  # "/원래이름=/실제이름" (배터리·리프트 가칭 등)
        P('topics.types', ['__none__'])  # "/토픽=pkg/msg/Type" (예: 배터리를 std_msgs/msg/String JSON으로)
        P('topics.disable', ['__none__'])
        P('out.voice', '/amr/voice/text')
        P('out.voice_plain', '/amr/voice/text_plain')
        P('out.voice_plain_ko', '/amr/voice/text_plain_ko')  # 12/14: 한국어 주변 안내 글만(TTS용)
        P('ko.enable', True)  # 12/14: 한국어 틀 문장 출력(새 토픽 + JSON text_ko·mode_ko). 끄려면 false
        P('ko.translate_model', '')  # 12/14 ft3: LLM 영어 문장 번역 모델 폴더(CTranslate2). 비우면 한국어는 늘 틀 문장
        P('ko.threads', 2)  # 번역 CPU 스레드
        P('out.voice_cancel', '/amr/voice/cancel')  # 12/22: 로봇이 움직이면 말하던 장애물 정지 문장 끊기 요청(JSON {"kinds", "stamp", "hold"}), TTS 노드가 받음
        P('voice.tts_speaking_topic', '/amr/voice/speaking')  # 12/22: TTS 말하는 중(Bool) — 장애물 정지 안내 반복을 말이 끝난 뒤 쉬고 냄(비우면 글 길이 어림)
        P('out.status', '/amr/status/text')
        P('out.summary', '/amr/status/summary')
        P('dump_path', '')  # 끝날 때 엔진 기록을 runs.jsonl 한 줄로(비교 시험)
        P('dump_id', 'live')
        P('dump_stage', 'live')
        g = lambda n: self.get_parameter(n).value  # noqa: E731
        lst = lambda n: [x for x in g(n) if x != '__none__']  # noqa: E731

        ov = {k: json.loads(v) for k, v in pairs(lst('engine_overrides')).items()}
        self.cfg = core.load_config(g('engine_config') or None, ov)
        core.set_change_only(g('change_only.mode'), g('change_only.max_age_s'), g('change_only.keys'))
        self.model = None
        try:
            self.model = llm_backends.make(g('llm.backend'), g('llm.model_path'), g('llm.worker_cmd'), self.get_logger().info,
                                           g('llm.server'))
        except Exception as e:
            self.get_logger().error(f'LLM 백엔드를 못 만들었습니다. 틀 문장만 냅니다: {e!r}')
        self.eng = core.LiveEngine(self.cfg, self.model, lift_present=g('lift_present'), sync_llm=g('llm.sync'),
                                   log=self.get_logger().warn, prompt_version=g('llm.prompt_version'), ago_check=g('llm.ago_check'),
                                   summary_no_battery_example=g('llm.summary_no_battery_example'), public_reuse=int(g('llm.public_reuse')),
                                   people_debounce=g('llm.people_debounce'), min_interval_s=float(g('llm.min_interval_s')),
                                   ai_rosout_separate=g('inputs.ai_rosout_separate'), voice_prebuilt=g('llm.voice_prebuilt'),
                                   voice_seeds=g('llm.voice_seeds'), voice_first=g('llm.voice_first'),
                                   restart_after_stop=g('voice.restart_after_stop'),
                                   stop_signal_immediate=g('drive.stop_signal_immediate'))
        conn = '' if getattr(self.model, 'connected_at_start', True) else ', 서버 접속 대기(뜨면 자동 접속)'
        self.get_logger().info(f"LLM: {g('llm.backend')} ({'있음' if self.model else '없음, 틀 문장만'}{conn}), 판 {g('llm.prompt_version')}, "
                               f"전→동안 검사 {g('llm.ago_check')}, VLM 줄 {g('inputs.vlm')}, 바뀔 때만 오는 토픽: "
                               f"{g('change_only.mode')} {g('change_only.max_age_s')}s, 고침 사람 {g('llm.people_debounce')} "
                               f"간격 {g('llm.min_interval_s')}s AI로그 {g('inputs.ai_rosout_separate')} 주변먼저 {g('llm.voice_first')} "
                               f"미리 {g('llm.voice_prebuilt')} 다시출발 {g('voice.restart_after_stop')} 정지신호즉시 {g('drive.stop_signal_immediate')}")

        # 구독
        remap, types, disable = pairs(lst('topics.remap')), pairs(lst('topics.types')), set(lst('topics.disable'))
        if not g('inputs.vlm'):
            disable.add('/vlm_live/situation')  # VLM 설명 줄을 사실 글에 넣지 않음
        qos_ov = pairs(lst('qos.overrides'))
        base = (g('qos.reliability'), g('qos.durability'), int(g('qos.depth')))
        self.n_recv, self.n_skipped, self.buf = 0, 0, []
        self.hold_ko = {}  # 12/22 붙잡은 장애물 정지 안내 voice_log 번호 → 한국어
        self.subs, self.missing_types = [], []
        for tp, (key, typ, fm, _) in convert.table(core.TOPICS, types).items():
            if tp in disable:
                continue
            cls = convert.load_type(typ)
            if cls is None:
                self.missing_types.append(f'{tp} ({typ})')
                continue
            real = remap.get(tp, tp)
            rel, dur, depth = base
            if real in qos_ov or tp in qos_ov:
                parts = (qos_ov.get(real) or qos_ov.get(tp)).split(',')
                rel, dur = parts[0] or rel, (parts[1] if len(parts) > 1 else dur) or dur
                depth = int(parts[2]) if len(parts) > 2 else depth
            qos = QoSProfile(depth=depth, reliability=REL[rel], durability=DUR[dur])
            self.subs.append(self.create_subscription(cls, real, self._cb(tp, fm), qos))
        if g('voice.tts_speaking_topic'):
            self.subs.append(self.create_subscription(
                Bool, g('voice.tts_speaking_topic'), lambda m: self.eng.tts_speaking(bool(m.data), self._now()),
                QoSProfile(depth=1, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.TRANSIENT_LOCAL)))
        if self.missing_types:
            self.get_logger().warn('메시지 패키지가 없어 건너뛴 토픽(엔진은 "없음"으로 처리): ' + ', '.join(self.missing_types))
        self.get_logger().info(f'구독 {len(self.subs)}개, QoS 기본 {base[0]}/{base[1]}/{base[2]}')

        # 발행
        out_qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE, durability=DurabilityPolicy.VOLATILE)
        self.pub_voice = self.create_publisher(String, g('out.voice'), out_qos)
        self.pub_plain = self.create_publisher(String, g('out.voice_plain'), out_qos)
        self.pub_cancel = self.create_publisher(String, g('out.voice_cancel'), out_qos)
        self.ko = bool(g('ko.enable'))
        self.pub_plain_ko = self.create_publisher(String, g('out.voice_plain_ko'), out_qos) if self.ko else None
        self.tr = None
        if self.ko and g('ko.translate_model'):
            try:
                from .translate import Translator
                self.tr = Translator(g('ko.translate_model'), g('ko.threads'))
                self.get_logger().info(f"한국어 번역 모델: {g('ko.translate_model')} (스레드 {g('ko.threads')})")
            except Exception as e:
                self.get_logger().error(f'번역 모델을 못 불러왔습니다. 한국어는 틀 문장만 냅니다: {e!r}')
        self.pub_status = self.create_publisher(String, g('out.status'), out_qos)
        self.pub_summary = self.create_publisher(String, g('out.summary'), out_qos)
        self.sent = {'status': 0, 'voice': 0, 'summary': 0, 'cancel': 0}

        self.mode = g('tick_mode')
        self.last_wall, self.gap_max = None, 0.0  # 판단(tick) 사이 최대 간격(LLM이 막지 않는지)
        # 엔진 시각: 단조 시계(시스템 시각이 NTP·WSL 보정으로 튀어도 '몇 초 전'·끊김 판단이 흔들리지 않게).
        # use_sim_time이면 ROS 시계(/clock)를 쓴다.
        self.sim = bool(self.get_parameter('use_sim_time').value)
        self.steady = Clock(clock_type=ClockType.STEADY_TIME)
        self.t0 = (self.get_clock() if self.sim else self.steady).now()
        if self.mode == 'lockstep':
            rel_qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.RELIABLE)
            self.create_subscription(Float64MultiArray, '/amr/status_voice/test/step', self._on_step, rel_qos)
            self.pub_done = self.create_publisher(Float64, '/amr/status_voice/test/done', rel_qos)
            self.pending = None
            self.create_timer(0.02, self._try_step)
        else:
            self.create_timer(1.0 / float(g('tick_hz')), self._on_timer, clock=None if self.sim else self.steady)

    # ---- 받기 ----
    def _now(self):
        return ((self.get_clock() if self.sim else self.steady).now() - self.t0).nanoseconds / 1e9

    def _cb(self, topic, fm):
        def cb(msg):
            if topic == '/rosout' and getattr(msg, 'name', '').startswith('amr_status_voice'):
                return  # 이 노드(와 시험 재생기)가 남긴 로그는 받지 않음
            self.n_recv += 1
            try:
                v = fm(msg)
            except Exception as e:
                self.get_logger().warn(f'{topic} 변환 실패, 넘김: {e!r}', throttle_duration_sec=10.0)
                return
            if v is convert.SKIP:
                self.n_skipped += 1
                if self.mode == 'lockstep':
                    self._try_step()
                return
            if self.mode == 'lockstep':
                self.buf.append((topic, v))
                self._try_step()
            else:
                self.eng.feed(topic, v, self._now())
        return cb

    # ---- 판단 ----
    def _on_timer(self):
        w = time.monotonic()
        if self.last_wall is not None:
            self.gap_max = max(self.gap_max, w - self.last_wall)
        self.last_wall = w
        self._tick(self._now())

    def _on_step(self, msg):
        self.pending = (float(msg.data[0]), int(msg.data[1]), time.monotonic())
        self._try_step()

    def _try_step(self):
        if self.pending is None:
            return
        t, need, since = self.pending
        if self.n_recv < need and time.monotonic() - since < 3.0:
            return
        if self.n_recv < need:
            self.get_logger().warn(f't={t}: 받은 메시지 {self.n_recv} < 보낸 {need} (3초 기다린 뒤 진행)')
        self.pending = None
        if t < 0:  # 끝 신호
            self._dump()
            self.pub_done.publish(Float64(data=t))
            return
        buf, self.buf = self.buf, []
        for tp, v in buf:
            self.eng.feed(tp, v, t)
        self._tick(t)
        self.pub_done.publish(Float64(data=t))

    def _tick(self, now):
        try:
            self.eng.tick(now)
        except Exception as e:
            self.get_logger().error(f'판단 중 오류(이번 tick 건너뜀): {e!r}', throttle_duration_sec=5.0)
            return
        self._publish()

    # ---- 내기 ----
    def _stamp(self):
        return self.get_clock().now().nanoseconds

    def _ko(self, en, mode, tmpl):
        """12/14: 한국어 → (문장, mode_ko, why_ko) 또는 None. LLM 영어는 번역 후 검사 통과면 번역, 아니면 한국어 틀 문장."""
        if not self.ko:
            return None
        if self.tr is not None and mode == 'llm' and en:
            try:
                ko, p, _ = self.tr(en)
            except Exception as e:
                self.get_logger().error(f'번역 오류(틀 문장으로): {e!r}', throttle_duration_sec=10.0)
                ko, p = None, ['번역 오류']
            if ko:
                return ko, 'translate', None
            return (tmpl, 'template', '번역 검사: ' + ', '.join(p)) if tmpl else None
        return (tmpl, 'template', None) if tmpl else None

    def _out(self, pub, text, kind, priority, mode, why=None, extra=None, ko=None):
        d = {'text': text, 'lang': 'en', 'kind': kind, 'priority': priority,
             'mode': 'llm' if mode == 'llm' else 'template', 'stamp': self._stamp()}
        if ko:  # 12/14: 한국어(mode_ko: template 틀 문장 | translate 번역 모델, 번역이 검사에 걸려 틀로 바꾸면 why_ko)
            d['text_ko'], d['mode_ko'] = ko[0], ko[1]
            if ko[2]:
                d['why_ko'] = ko[2]
        if mode not in ('llm', 'template'):
            d['why'] = why or mode
        elif why:
            d['why'] = why
        if extra:
            d.update(extra)
        pub.publish(String(data=json.dumps(d, ensure_ascii=False)))

    def _publish(self):
        e = self.eng
        ai = {'ai_delay': e.ai_state(e.f['t'] if e.f else 0)} if e.ai_rosout_separate else {}
        if ai and ai['ai_delay']['state'] != getattr(self, 'ai_last', 'ok') and e.status_log and self.sent['status'] == len(e.status_log):
            s = e.status_log[-1]  # AI 처리 지연이 생기거나 풀리면 문장이 그대로여도 상태를 다시 낸다
            self._out(self.pub_status, s['text'], 'status', None, s['mode'], s.get('why'), {'t': s['t'], **ai},
                      self._ko(s['text'], 'template' if s.get('ko_fixed') else s['mode'], s.get('tmpl_ko')))
        if ai:
            self.ai_last = ai['ai_delay']['state']
        for s in e.status_log[self.sent['status']:]:
            self._out(self.pub_status, s['text'], 'status', None, s['mode'], s.get('why'), {'t': s['t'], **ai},
                      self._ko(s['text'], 'template' if s.get('ko_fixed') else s['mode'], s.get('tmpl_ko')))
        self.sent['status'] = len(e.status_log)
        for i, v in enumerate(e.voice_log[self.sent['voice']:], self.sent['voice']):
            if v.get('repeat_of') in self.hold_ko:  # 12/22 장애물 정지 반복: 처음 말한 한국어 그대로(번역 다시 안 함, TTS도 같은 글)
                ko = self.hold_ko[v['repeat_of']]
            else:
                ko = self._ko(v['text'], v['mode'], v.get('text_ko_tmpl'))
                if ko and core._ko.PUBLIC_SPLIT and v['kind'] not in core.NO_SPLIT_KINDS:  # 12/18 주변 안내 끊어 말하기(번역 결과에도, 틀 문장은 이미 바뀜)
                    ko = (core._ko.public_ko(ko[0]),) + tuple(ko[1:])
                if v.get('hold') is not None:
                    self.hold_ko = {i: ko}
            self._out(self.pub_voice, v['text'], v['kind'], v['priority'], v['mode'], None, {'t': v['t']}, ko)
            self.pub_plain.publish(String(data=v['text']))
            if self.pub_plain_ko is not None and ko:
                self.pub_plain_ko.publish(String(data=ko[0]))
        self.sent['voice'] = len(e.voice_log)
        for c in e.voice_cancels[self.sent.get('cancel', 0):]:
            self.pub_cancel.publish(String(data=json.dumps({'kinds': c['kinds'], 'hold': c['hold'], 't': c['t'], 'stamp': self._stamp()})))
        self.sent['cancel'] = len(e.voice_cancels)
        for w in getattr(e, 'warn_log', [])[self.sent.get('warn', 0):]:  # 12/24 경고·오류 목록: 진단 원문은 노드 기록(로그)에만, LLM·토픽에는 표의 말만
            self.get_logger().info(f"경고·오류 {w['event']} {w['item']}({w['stage']}) 원문: {w['raw']}")
        self.sent['warn'] = len(getattr(e, 'warn_log', []))
        for m in e.summaries[self.sent['summary']:]:
            en = m.get('out') or m['tmpl_en']
            self._out(self.pub_summary, en, m['kind'], None, m.get('mode', 'template'), None, {'t': m['t']},
                      self._ko(en, m.get('mode', 'template'), m.get('tmpl_ko')))
        self.sent['summary'] = len(e.summaries)

    def _dump(self):
        p = self.get_parameter('dump_path').value
        if not p:
            return
        e = self.eng
        if e.status_log:
            e.status_log[-1].setdefault('shown_s', 0)
        r = {'id': self.get_parameter('dump_id').value, 'stage': self.get_parameter('dump_stage').value,
             'status': e.status_log, 'voice': e.voice_log, 'warn': getattr(e, 'warn_log', []), 'dropped': e.dropped, 'llm': e.llm_log, 'summaries': e.summaries,
             'events': e.fb.events, 'recv': self.n_recv, 'skipped': self.n_skipped, 'missing_types': self.missing_types,
             'model': getattr(self.model, 'name', 'none') if self.model else 'none', 'tick_gap_max_s': round(self.gap_max, 3),
             'prebuilt_log': e.prebuilt_log, 'prebuilt': e.prebuilt, 'prebuilt_used': e.prebuilt_used, 'ai_errors_n': e.ai_errors_n,
             'gated_n': e.gated_n, 'deferred_starts': e.deferred_starts, 'canceled_control': getattr(e, 'canceled_control', 0), 'stop_signal_used': e.stop_signal_used,
             'llm_reconnects': getattr(self.model, 'reconnects', None)}
        os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
        with open(p, 'a', encoding='utf-8') as fo:
            fo.write(json.dumps(r, ensure_ascii=False, default=str) + '\n')
        self.get_logger().info(f'기록 저장: {p} (상태 {len(e.status_log)}, 안내 {len(e.voice_log)}, 요약 {len(e.summaries)})')

    def destroy_node(self):
        if self.mode != 'lockstep':  # timer 모드: dump_path가 있으면 끝날 때 기록 저장(현장·리허설 기록용, 기본은 꺼짐)
            self._dump()
        self.eng.close()
        if self.model is not None and hasattr(self.model, 'close'):
            self.model.close()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = StatusVoiceNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, rclpy.executors.ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
