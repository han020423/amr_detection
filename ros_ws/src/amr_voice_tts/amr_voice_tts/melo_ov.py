"""MeloTTS 한국어 → 소리(OpenVINO, torch 없음). 12/15.

모델 폴더(model_dir):
  bert_fp16.xml/.bin   kykim/bert-kor-base 임베딩+1~10층(MeloTTS가 쓰는 hidden_states[-3]), 입력 길이 동적
  synth_fp16.xml/.bin  SynthesizerTrn.infer 전체(인코더·길이 예측·정렬·flow·디코더), 음소 길이 동적
  config.json          MeloTTS-Korean 설정(symbols·spk2id·sampling_rate·add_blank)
  hf/                  BERT 토크나이저 파일만(HF 캐시 구조, kykim/bert-kor-base의 vocab.txt·tokenizer_config.json·config.json)
글 처리(정규화·g2p·토큰화)는 MeloTTS 소스(melo_src)의 melo.text를 그대로 쓴다(transformers 토크나이저·g2pkk·mecab·jamo·num2words·anyascii 필요).
변환 방법: experiments/voice_status/tts_openvino/convert.py, 측정: RESULT_20261215_tts_openvino.md.
"""
import json
import os
import re
import sys
import time

import numpy as np


def split_ko(text, min_len=10):
    """MeloTTS split_sentences_zh와 같은 규칙(torchaudio 없이): 문장부호 뒤에서 나누고 짧은 조각은 붙인다."""
    text = re.sub('[。！？；]', '.', text)
    text = re.sub('[，]', ',', text)
    text = re.sub('[\n\t ]+', ' ', text)
    text = re.sub('([,.!?;])', r'\1 $#!', text)
    sents = [s.strip() for s in text.split('$#!')]
    if sents and not sents[-1]:
        sents.pop()
    out, cur, n = [], [], 0
    for i, s in enumerate(sents):
        cur.append(s)
        n += len(s)
        if n > min_len or i == len(sents) - 1:
            out.append(' '.join(cur))
            cur, n = [], 0
    merged = []
    for s in out:
        if merged and len(merged[-1]) <= 2:
            merged[-1] += ' ' + s
        else:
            merged.append(s)
    if len(merged) > 1 and len(merged[-1]) <= 2:
        merged[-2] += ' ' + merged.pop()
    return [s for s in merged if s]


class MeloOV:
    def __init__(self, model_dir, melo_src='', threads=2, speed=1.2, precision='fp16', sdp_ratio=0.2, noise_scale=0.6, noise_scale_w=0.8):
        hf = os.path.join(model_dir, 'hf')
        if os.path.isdir(hf):  # 토크나이저를 받지 않고 폴더 안 사본으로
            os.environ.setdefault('HF_HOME', hf)
            os.environ['HF_HUB_OFFLINE'] = '1'
            os.environ.setdefault('TRANSFORMERS_OFFLINE', '1')
        os.environ.setdefault('TOKENIZERS_PARALLELISM', 'false')
        os.environ.setdefault('USE_TORCH', '0')  # 토크나이저만 씀 → transformers가 torch를 불러오지 않게(IPC 묶음에는 torch 없음)
        os.environ.setdefault('USE_TF', '0')
        nd = os.path.join(os.path.dirname(os.path.abspath(melo_src)), 'nltk_data') if melo_src else ''
        if nd and os.path.isdir(nd):  # 영어 g2p용 cmudict(묶음 안 사본, melo_src 옆 nltk_data/)
            os.environ.setdefault('NLTK_DATA', nd)
        if melo_src and melo_src not in sys.path:
            sys.path.insert(0, melo_src)
        import openvino as ov
        from melo.text import cleaned_text_to_sequence
        from melo.text import korean
        from melo.text.cleaner import clean_text
        self._clean, self._seq, self._tok = clean_text, cleaned_text_to_sequence, korean.tokenizer
        hp = json.load(open(os.path.join(model_dir, 'config.json'), encoding='utf-8'))
        self.sr = hp['data']['sampling_rate']
        self.add_blank = hp['data'].get('add_blank', True)
        self.sid = hp['data']['spk2id']['KR']
        self.sym = {s: i for i, s in enumerate(hp['symbols'])}
        self.speed, self.sdp, self.ns, self.nsw = speed, sdp_ratio, noise_scale, noise_scale_w
        core = ov.Core()
        cfg = {'INFERENCE_NUM_THREADS': int(threads), 'PERFORMANCE_HINT': 'LATENCY'}
        t = time.time()
        self.bert = core.compile_model(os.path.join(model_dir, f'bert_{precision}.xml'), 'CPU', cfg)
        self.synth = core.compile_model(os.path.join(model_dir, f'synth_{precision}.xml'), 'CPU', cfg)
        self.compile_s = time.time() - t

    def _piece(self, text):
        norm, phone, tone, w2p = self._clean(text, 'KR')
        phone, tone, lang = self._seq(phone, tone, 'KR', self.sym)
        if self.add_blank:
            ins = lambda xs: [0] + [v for x in xs for v in (x, 0)]  # noqa: E731  commons.intersperse(xs, 0)
            phone, tone, lang = ins(phone), ins(tone), ins(lang)
            w2p = [w * 2 for w in w2p]
            w2p[0] += 1
        inp = self._tok(norm, return_tensors='np')
        res = self.bert({0: inp['input_ids'], 1: inp['token_type_ids'], 2: inp['attention_mask']})[0][0]
        ja = np.concatenate([np.repeat(res[i:i + 1], w2p[i], 0) for i in range(len(w2p))], 0).T.astype(np.float32)
        n = len(phone)
        assert ja.shape[1] == n, (ja.shape, n)
        o = self.synth({0: np.array([phone], np.int64), 1: np.array([n], np.int64), 2: np.array([self.sid], np.int64),
                        3: np.array([tone], np.int64), 4: np.array([lang], np.int64), 5: np.zeros((1, 1024, n), np.float32),
                        6: ja[None], 7: np.array(self.ns, np.float32), 8: np.array(1.0 / self.speed, np.float32),
                        9: np.array(self.nsw, np.float32), 10: np.array(self.sdp, np.float32)})[0]
        return o.reshape(-1).astype(np.float32)

    def synthesize(self, text):
        """→ float32 모노 파형(sr). 조각 사이 0.05초/속도 무음(MeloTTS audio_numpy_concat과 같음)."""
        gap = np.zeros(int(self.sr * 0.05 / self.speed), np.float32)
        parts = []
        for p in split_ko(text):
            parts += [self._piece(p), gap]
        return np.concatenate(parts) if parts else np.zeros(0, np.float32)
