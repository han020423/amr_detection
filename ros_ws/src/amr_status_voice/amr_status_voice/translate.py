"""한국어 번역(12/14, ft3): LLM 영어 문장을 번역 모델(quickmt_en_ko_voice_ft3, CTranslate2 int8)로 옮기고 ko_check로 검사한다.
검사를 통과하면 번역 문장, 걸리면 한국어 틀 문장을 쓴다(노드 node.py _ko). 틀 영어 문장은 번역하지 않고 한국어 틀을 그대로 쓴다.
- CPU 스레드 2개(ko.threads), 같은 영어 문장은 다시 번역하지 않는다(최근 256개).
- ctranslate2·sentencepiece가 없거나 모델 폴더가 없으면 만들 때 예외 → 노드는 틀 문장으로 계속 간다.
"""
from collections import OrderedDict
import os
import time

from .ko import fix_ko
from .ko_check import check


class Translator:
    def __init__(self, model_dir, threads=2, cache=256):
        import ctranslate2
        import sentencepiece as spm
        self.src = spm.SentencePieceProcessor(model_file=os.path.join(model_dir, 'src.spm.model'))
        self.tgt = spm.SentencePieceProcessor(model_file=os.path.join(model_dir, 'tgt.spm.model'))
        self.model = ctranslate2.Translator(model_dir, device='cpu', compute_type='int8', intra_threads=int(threads), inter_threads=1)
        self.cache, self.cache_n = OrderedDict(), cache
        self.n = self.n_fail = 0

    def translate(self, en):
        res = self.model.translate_batch([self.src.encode(en, out_type=str)], beam_size=2, max_decoding_length=160)
        return self.tgt.decode(res[0].hypotheses[0])

    def __call__(self, en):
        """→ (한국어 또는 None, 문제 목록, 걸린 ms). None이면 검사에 걸림(틀 문장으로)."""
        if en in self.cache:
            self.cache.move_to_end(en)
            return self.cache[en] + (0.0,)
        t0 = time.perf_counter()
        ko = fix_ko(self.translate(en))  # 12/24 "다른 AMR" → "AMR"
        p = check(en, ko)
        ms = (time.perf_counter() - t0) * 1000
        self.n += 1
        self.n_fail += bool(p)
        self.cache[en] = (None if p else ko, p)
        if len(self.cache) > self.cache_n:
            self.cache.popitem(last=False)
        return (None if p else ko), p, ms
