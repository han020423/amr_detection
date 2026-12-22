"""MeloTTS 한국어 → OpenVINO IR(12/15). 두 모델:
  1) BERT(kykim/bert-kor-base): 노드가 쓰는 hidden_states[-3] = 10번째 층 출력이라 임베딩+1~10층만 남긴다(MLM 머리·11·12층 안 씀). 입력 길이 동적.
  2) SynthesizerTrn.infer 전체(인코더·길이 예측·정렬·flow·디코더). 음소 길이 동적, 소리 길이는 그래프 안에서 정해짐.
     noise_scale·length_scale·noise_scale_w·sdp_ratio는 입력(0차원). 그래프 안 난수(randn)는 OpenVINO 난수로 바뀐다.
FP32·FP16(가중치 압축) 두 판을 저장한다.  python convert.py <출력 폴더>
"""
import os
import sys
import time

import numpy as np
import openvino as ov
import torch
from melo import utils
from melo.api import TTS

OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)
torch.manual_seed(0)
tts = TTS(language='KR', device='cpu')
m, hps = tts.model.eval(), tts.hps
text = '앞에 사람이 있어 멈췄습니다. 비켜 주세요.'

# ---- BERT ----
from melo.text import japanese_bert  # noqa: E402
from melo.text.korean import model_id  # noqa: E402
bert_in =utils.get_text_for_tts_infer(text, 'KR', hps, 'cpu', tts.symbol_to_id)  # BERT 모델을 불러오게 함
mlm, tok = japanese_bert.models[model_id], japanese_bert.tokenizers[model_id]


class Bert10(torch.nn.Module):
    def __init__(self, mlm):
        super().__init__()
        self.bert = mlm.bert
        self.bert.encoder.layer = self.bert.encoder.layer[:10]

    def forward(self, input_ids, token_type_ids, attention_mask):
        return self.bert(input_ids=input_ids, token_type_ids=token_type_ids, attention_mask=attention_mask).last_hidden_state


inp = tok(text, return_tensors='pt')
with torch.no_grad():
    ref = mlm(**inp, output_hidden_states=True)['hidden_states'][-3]
b10 = Bert10(mlm).eval()
with torch.no_grad():
    got = b10(inp['input_ids'], inp['token_type_ids'], inp['attention_mask'])
print('BERT 10층 = 원래 hidden_states[-3] 최대 차이', float((got - ref).abs().max()))
t = time.time()
ovb = ov.convert_model(b10, example_input=(inp['input_ids'], inp['token_type_ids'], inp['attention_mask']),
                       input=[ov.PartialShape([1, -1])] * 3)
for name, fp16 in (('fp32', False), ('fp16', True)):
    ov.save_model(ovb, os.path.join(OUT, f'bert_{name}.xml'), compress_to_fp16=fp16)
print(f'BERT 변환 {time.time() - t:.1f}초')

# ---- 합성 ----
bert, ja_bert, phones, tones, langs = bert_in


class Synth(torch.nn.Module):
    def __init__(self, m):
        super().__init__()
        self.m = m

    def forward(self, x, x_lengths, sid, tone, language, bert, ja_bert, noise_scale, length_scale, noise_scale_w, sdp_ratio):
        return self.m.infer(x, x_lengths, sid, tone, language, bert, ja_bert, noise_scale=noise_scale, length_scale=length_scale,
                            noise_scale_w=noise_scale_w, sdp_ratio=sdp_ratio)[0]


ex = (phones.unsqueeze(0), torch.LongTensor([phones.size(0)]), torch.LongTensor([hps.data.spk2id['KR']]), tones.unsqueeze(0),
      langs.unsqueeze(0), bert.unsqueeze(0), ja_bert.unsqueeze(0), torch.tensor(0.6), torch.tensor(1 / 1.2), torch.tensor(0.8), torch.tensor(0.2))
t = time.time()
ovs = ov.convert_model(Synth(m), example_input=ex,
                       input=[ov.PartialShape([1, -1]), ov.PartialShape([1]), ov.PartialShape([1]), ov.PartialShape([1, -1]),
                              ov.PartialShape([1, -1]), ov.PartialShape([1, 1024, -1]), ov.PartialShape([1, 768, -1]),
                              ov.PartialShape([]), ov.PartialShape([]), ov.PartialShape([]), ov.PartialShape([])])
for name, fp16 in (('fp32', False), ('fp16', True)):
    ov.save_model(ovs, os.path.join(OUT, f'synth_{name}.xml'), compress_to_fp16=fp16)
print(f'합성 변환 {time.time() - t:.1f}초')
for f in sorted(os.listdir(OUT)):
    print(f, os.path.getsize(os.path.join(OUT, f)) // 1024, 'KB')
