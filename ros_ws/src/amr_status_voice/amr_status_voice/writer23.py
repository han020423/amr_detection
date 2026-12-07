"""관제·주변 문장 만들기 판(12/07 v23 B′ 반영). 사실 글은 v8 엔진(render8) 그대로이고, 지시문·호출·검사만 판마다 다르다.

| prompt_version | 내용 | 시험 결과 문서 |
|---|---|---|
| v23_bprime (기본) | 나눠 부르기(주변·관제 따로) + ④ 사실 글 문장형(정지 문장 w1) + ① 예시 2개 골라 넣기 + D·S·E·C, 문장만 출력 | RESULT_20261207_v23_options.md |
| v22_a | ④ 사실 글 문장형(v22 정지 문장) + D·S·E·C, 예시 고정 4개 | RESULT_20261207_v22_facts_examples.md |
| v15b | 나눠 부르기 + 사실 글 쉽게 + 예시 3, 문장만 출력 | RESULT_20261203_v15_best.md |
| v8 | 한 번 부르기(JSON public/control), 노드 v8·v9 판 | RESULT_20261202_v8.md |

검사(check23): 주변 = v15 검사, 관제 = v15 검사 + v19 보강(v15b는 v15 검사만) + "N s ago를 정지 길이로" 검사(ago_check, 기본 켬).
검사에 걸리거나 답을 못 읽으면 틀 문장(templates). 주변 안내는 같은 입력이면 LLM을 다시 부르지 않고 앞 답을 쓴다(LRU, public_reuse 개).
"""
import collections
import json
import time

from . import core

P23, C23 = core.P23, core.C23
P15, E8 = P23.P15, core.engine8
T = core.T
VERSIONS = {'v23_bprime': ('P', 'w1'), 'v22_a': ('A', None), 'v15b': ('v15b', None), 'v8': (None, None)}


class PublicCache:
    """주변 안내 호출 재사용(같은 지시문·입력·예시면 앞 답). 여러 Writer23가 함께 쓴다."""

    def __init__(self, cap=64):
        self.cap, self.d = int(cap), collections.OrderedDict()

    def get(self, key):
        if self.cap <= 0 or key not in self.d:
            return None
        self.d.move_to_end(key)
        return self.d[key]

    def put(self, key, val):
        if self.cap <= 0:
            return
        self.d[key] = val
        self.d.move_to_end(key)
        while len(self.d) > self.cap:
            self.d.popitem(last=False)


class Writer23(E8.Writer8):
    def __init__(self, llm, version='v23_bprime', ago_check=True, cache=None):
        super().__init__(llm)
        if version not in VERSIONS or version == 'v8':
            raise ValueError(f'Writer23가 모르는 판: {version}')
        self.version = version
        self.method, self.word = VERSIONS[version]
        self.ago_check = ago_check
        self.cache = cache if cache is not None else PublicCache(64)

    def calls(self, facts, purpose):
        """[(이름, 지시문, 사용자 글, 예시, 최대 토큰)] — 시험 bench23/bench15와 같은 호출."""
        if self.version == 'v15b':
            return [tuple(c) for c in P15.build('v15b', facts, purpose)]
        P23.WORD = self.word or P23.WORD
        return [c[:5] for c in P23.build(self.method, facts, purpose)]

    def parse(self, outs):
        return P15.parse('v15b', outs) if self.version == 'v15b' else P23.parse(self.method, outs)

    def write(self, f, purpose, notice):
        return self.write_facts(f, E8.render8(f, purpose, notice, self.all_events), purpose, notice)

    def write_facts(self, f, facts, purpose, notice=None):
        """사실 글을 받아 문장을 만든다(오프라인 비교 시험 tools/compare_v23.py도 이것을 부른다)."""
        tp = T.public(purpose, f, 'en') if purpose else None
        tc = T.control(f, 'en')
        rec = {'kind': 'status', 'purpose': purpose, 'notice': notice, 'facts': facts, 'version': self.version,
               'public_tmpl': tp, 'control_tmpl': tc, 'public_tmpl_ko': T.public(purpose, f, 'ko') if purpose else None,
               'control_tmpl_ko': T.control(f, 'ko'), 'calls': []}
        outs, ms_all, tin, tout = {}, 0, 0, 0
        for name, sys_, user, shots, mt in self.calls(facts, purpose):
            key = (sys_, user, json.dumps(shots, ensure_ascii=False)) if name == 'public' else None
            hit = self.cache.get(key) if key else None
            if hit is not None:
                outs[name] = hit
                rec['calls'].append({'call': name, 'ms': 0, 'reused': True})
                continue
            t0 = time.perf_counter()
            raw, info = self.llm.chat(sys_, user, mt, shots=shots)
            ms = round((time.perf_counter() - t0) * 1e3)
            outs[name] = raw
            if key:
                self.cache.put(key, raw)
            ms_all, tin, tout = ms_all + ms, tin + ((info or {}).get('prompt') or 0), tout + ((info or {}).get('gen') or 0)
            rec['calls'].append({'call': name, 'ms': ms, 'tin': (info or {}).get('prompt'), 'tout': (info or {}).get('gen')})
        pc = self.parse(outs)
        rec.update(raw=json.dumps(outs, ensure_ascii=False), outs=outs, llm_ms=ms_all, tokens_in=tin, tokens_out=tout, parsed=pc is not None)
        if pc is None:
            rec.update(public=tp, control=tc, public_mode='template' if purpose else None, control_mode='template',
                       public_llm=None, control_llm=None, why=['parse'])
            return rec
        pub, ctl = pc[0].strip(), pc[1].strip()
        rec['public_llm'], rec['control_llm'] = (pub if purpose else None), ctl
        okc, whyc = C23.check_control(ctl, f, facts, purpose, ago=self.ago_check, extra19=self.version != 'v15b')
        rec['check_control'] = {'ok': okc, 'why': whyc}
        rec['control'], rec['control_mode'] = (ctl, 'llm') if okc else (tc, 'template')
        if purpose:
            okp, whyp = C23.check_public(pub, f, facts, purpose)
            rec['check_public'] = {'ok': okp, 'why': whyp}
            rec['public'], rec['public_mode'] = (pub, 'llm') if okp else (tp, 'template')
        else:
            rec['public'], rec['public_mode'] = None, None
        return rec


def make_writer(llm, version='v23_bprime', ago_check=True, cache=None):
    if llm is None:
        return None
    if version == 'v8':
        return E8.Writer8(llm)
    return Writer23(llm, version, ago_check, cache)
