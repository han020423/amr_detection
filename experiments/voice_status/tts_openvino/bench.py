"""MeloTTS 한국어 PyTorch vs OpenVINO 속도·음질(12/15). 말 속도 1.2(length_scale 1/1.2), 한 문장 전체(글 처리→BERT→합성) 시간.
  python bench.py <IR 폴더> <wav 출력 폴더> <스레드 목록 예: 2,4,6> [--no-pt] [--prec fp32,fp16]
음질: noise_scale=0·noise_scale_w=0(난수 없음)으로 같은 입력을 넣어 파형·멜 스펙트럼 차이를 잰다. 소리 파일 ov_XX.wav는 평소 값(0.6·0.8).
"""
import json
import os
import statistics as st
import sys
import time

import numpy as np
import openvino as ov
import soundfile as sf
import torch

IR, OUTW = sys.argv[1], sys.argv[2]
THREADS = [int(x) for x in sys.argv[3].split(',')]
NO_PT = '--no-pt' in sys.argv
PRECS = sys.argv[sys.argv.index('--prec') + 1].split(',') if '--prec' in sys.argv else ['fp32', 'fp16']
S = ["로봇이 출발하니 길에서 비켜 주세요.", "앞에 사람이 있어 멈췄습니다. 비켜 주세요.", "앞에 키오스크가 있어 멈췄습니다. 길을 비워 주세요.",
     "로봇이 목적지에 도착했습니다.", "리프트가 올라가는 중이니 떨어져 주세요.", "비상정지 중이니 로봇에서 떨어져 주세요.",
     "모터 오류로 멈췄으니 가까이 오지 마세요.", "로봇이 뒤로 움직이니 비켜 서 주세요.", "로봇이 앞 0.9m의 장애물 때문에 5초째 멈춰 있습니다.",
     "구간 완료: 2분 14초 동안 60m 주행, 정지 2번, 배터리 41%."]
SPEED = 1.2
os.makedirs(OUTW, exist_ok=True)

from melo import utils  # noqa: E402
from melo.api import TTS  # noqa: E402
from melo.text import japanese_bert, korean  # noqa: E402

tts = TTS(language='KR', device='cpu')
hps, sid = tts.hps, tts.hps.data.spk2id['KR']
PT_BERT = korean.get_bert_feature
core = ov.Core()
STAGE = {}


def ov_bert_fn(cb):
    def f(text, word2ph, device=None):
        tok = japanese_bert.tokenizers[korean.model_id]
        inp = tok(text, return_tensors='np')
        res = cb({0: inp['input_ids'], 1: inp['token_type_ids'], 2: inp['attention_mask']})[0][0]
        feat = np.concatenate([np.repeat(res[i:i + 1], word2ph[i], 0) for i in range(len(word2ph))], 0)
        return torch.from_numpy(feat.T.copy())
    return f


def synth(text, backend, noise=(0.6, 0.8), seed=None):
    """backend: ('pt',) 또는 ('ov', bert_compiled, synth_compiled)."""
    pieces, out = tts.split_sentences_into_pieces(text, 'KR', True), []
    tt = {'text': 0.0, 'bert': 0.0, 'synth': 0.0}
    korean.get_bert_feature = PT_BERT if backend[0] == 'pt' else ov_bert_fn(backend[1])
    for t in pieces:
        a = time.perf_counter()
        norm, ph, tone, w2p = utils.clean_text(t, 'KR')  # 글 처리 시간만 따로(아래에서 BERT 포함 다시 함)
        tt['text'] += time.perf_counter() - a
        a = time.perf_counter()
        bert, ja_bert, phones, tones, langs = utils.get_text_for_tts_infer(t, 'KR', hps, 'cpu', tts.symbol_to_id)
        tt['bert'] += time.perf_counter() - a  # 글 처리 + BERT
        a = time.perf_counter()
        if seed is not None:
            torch.manual_seed(seed)
        if backend[0] == 'pt':
            with torch.no_grad():
                o = tts.model.infer(phones.unsqueeze(0), torch.LongTensor([phones.size(0)]), torch.LongTensor([sid]), tones.unsqueeze(0),
                                    langs.unsqueeze(0), bert.unsqueeze(0), ja_bert.unsqueeze(0), sdp_ratio=0.2, noise_scale=noise[0],
                                    noise_scale_w=noise[1], length_scale=1 / SPEED)[0][0, 0].numpy()
        else:
            o = backend[2]({0: phones.unsqueeze(0).numpy(), 1: np.array([phones.size(0)]), 2: np.array([sid]), 3: tones.unsqueeze(0).numpy(),
                            4: langs.unsqueeze(0).numpy(), 5: bert.unsqueeze(0).numpy(), 6: ja_bert.unsqueeze(0).numpy(),
                            7: np.array(noise[0], np.float32), 8: np.array(1 / SPEED, np.float32), 9: np.array(noise[1], np.float32),
                            10: np.array(0.2, np.float32)})[0][0, 0]
        tt['synth'] += time.perf_counter() - a
        out.append(o)
    tt['bert'] -= tt['text']
    korean.get_bert_feature = PT_BERT
    return tts.audio_numpy_concat(out, sr=hps.data.sampling_rate, speed=SPEED), tt


def compile_ov(prec, th):
    cfg = {'INFERENCE_NUM_THREADS': th, 'PERFORMANCE_HINT': 'LATENCY'}
    return ('ov', core.compile_model(os.path.join(IR, f'bert_{prec}.xml'), 'CPU', cfg),
            core.compile_model(os.path.join(IR, f'synth_{prec}.xml'), 'CPU', cfg))


def run(backend, label):
    synth(S[0], backend)  # 예열
    r, parts = [], []
    for s in S:
        a = time.perf_counter()
        audio, tt = synth(s, backend)
        r.append(time.perf_counter() - a)
        parts.append(tt)
    res = dict(label=label, med=round(st.median(r), 3), max=round(max(r), 3), mean=round(st.mean(r), 3),
               text=round(st.median(p['text'] for p in parts), 3), bert=round(st.median(p['bert'] for p in parts), 3),
               synth=round(st.median(p['synth'] for p in parts), 3), each=[round(x, 2) for x in r])
    print(json.dumps(res, ensure_ascii=False), flush=True)
    return res


results = []
for th in THREADS:
    if not NO_PT:
        torch.set_num_threads(th)
        results.append(run(('pt',), f'PyTorch t{th}'))
    for prec in PRECS:
        results.append(run(compile_ov(prec, th), f'OpenVINO {prec} t{th}'))

# 음질 비교(난수 없음) + 소리 파일
if not NO_PT:
    torch.set_num_threads(4)
    import librosa
    sr = hps.data.sampling_rate
    q = []
    for prec in PRECS:
        be = compile_ov(prec, 4)
        for i, s in enumerate(S[:4], 1):
            a, _ = synth(s, ('pt',), noise=(0.0, 0.0))
            b, _ = synth(s, be, noise=(0.0, 0.0))
            n = min(len(a), len(b))
            ma = librosa.power_to_db(librosa.feature.melspectrogram(y=a[:n], sr=sr, n_mels=80))
            mb = librosa.power_to_db(librosa.feature.melspectrogram(y=b[:n], sr=sr, n_mels=80))
            q.append(dict(prec=prec, i=i, len_pt=len(a), len_ov=len(b), corr=round(float(np.corrcoef(a[:n], b[:n])[0, 1]), 4),
                          maxdiff=round(float(np.abs(a[:n] - b[:n]).max()), 4), mel_db_l1=round(float(np.abs(ma - mb).mean()), 3)))
            print(json.dumps(q[-1]), flush=True)
            if prec == PRECS[-1]:
                sf.write(os.path.join(OUTW, f'cmp_pt_{i:02d}.wav'), a, sr)
                sf.write(os.path.join(OUTW, f'cmp_ov_{i:02d}.wav'), b, sr)
    results.append({'quality': q})
be = compile_ov(PRECS[-1], 4)
for i, s in enumerate(S, 1):
    a, _ = synth(s, be)
    sf.write(os.path.join(OUTW, f'ov_{i:02d}.wav'), a, hps.data.sampling_rate)
json.dump(results, open(os.path.join(OUTW, 'bench.json'), 'w'), ensure_ascii=False, indent=1)
print('저장', OUTW)
