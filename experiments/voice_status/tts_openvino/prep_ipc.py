"""IPC 측정 묶음 만들기(12/15). IPC에는 아무것도 설치하지 않고 이미 있는 torch·numpy·openvino만 쓴다.
- inputs.pkl: 시험 10문장의 모델 입력(글 처리·토큰화 결과: 음소·성조·언어·word2ph·BERT 토큰) — 글 처리는 개발 PC에서 미리(시간은 따로 잼)
- synth_pt.pt: PyTorch 합성기(SynthesizerTrn) 통째 저장 + melo_min/(모델 정의 파일만, monotonic_align은 학습용이라 빈 모듈)
- ir/: OpenVINO IR(복사는 셸에서)
  python prep_ipc.py <묶음 폴더>
"""
import os
import pickle
import shutil
import sys

import torch
from melo import utils
from melo.api import TTS
from melo.text import japanese_bert, korean

D = sys.argv[1]
os.makedirs(D, exist_ok=True)
S = ["로봇이 출발하니 길에서 비켜 주세요.", "앞에 사람이 있어 멈췄습니다. 비켜 주세요.", "앞에 키오스크가 있어 멈췄습니다. 길을 비워 주세요.",
     "로봇이 목적지에 도착했습니다.", "리프트가 올라가는 중이니 떨어져 주세요.", "비상정지 중이니 로봇에서 떨어져 주세요.",
     "모터 오류로 멈췄으니 가까이 오지 마세요.", "로봇이 뒤로 움직이니 비켜 서 주세요.", "로봇이 앞 0.9m의 장애물 때문에 5초째 멈춰 있습니다.",
     "구간 완료: 2분 14초 동안 60m 주행, 정지 2번, 배터리 41%."]
tts = TTS(language='KR', device='cpu')
hps = tts.hps
cap = {}
orig = korean.get_bert_feature


def capture(text, word2ph, device=None):
    feat = orig(text, word2ph, device)  # 처음 부를 때 토크나이저를 불러옴
    tok = japanese_bert.tokenizers[korean.model_id]
    inp = tok(text, return_tensors='np')
    cap['tok'] = {k: inp[k] for k in ('input_ids', 'token_type_ids', 'attention_mask')}
    cap['w2p'] = list(word2ph)
    return feat


korean.get_bert_feature = capture
items = []
for s in S:
    pieces = []
    for t in tts.split_sentences_into_pieces(s, 'KR', True):
        bert, ja_bert, phones, tones, langs = utils.get_text_for_tts_infer(t, 'KR', hps, 'cpu', tts.symbol_to_id)
        pieces.append(dict(tok=cap['tok'], w2p=cap['w2p'], phones=phones.numpy(), tones=tones.numpy(), langs=langs.numpy()))
    items.append(dict(text=s, pieces=pieces))
pickle.dump(dict(items=items, sid=hps.data.spk2id['KR'], sr=hps.data.sampling_rate), open(os.path.join(D, 'inputs.pkl'), 'wb'))
torch.save(tts.model, os.path.join(D, 'synth_pt.pt'))
src = os.path.dirname(os.path.abspath(sys.modules['melo'].__file__))
mm = os.path.join(D, 'melo_min', 'melo')
os.makedirs(os.path.join(mm, 'monotonic_align'), exist_ok=True)
for f in ('models.py', 'modules.py', 'transforms.py', 'attentions.py', 'commons.py'):
    shutil.copy(os.path.join(src, f), mm)
open(os.path.join(mm, '__init__.py'), 'w').close()
open(os.path.join(mm, 'monotonic_align', '__init__.py'), 'w').write('# 추론에 안 씀(학습용 정렬, numba 필요) — IPC 측정용 빈 모듈\n')
print('묶음', D, sum(len(i['pieces']) for i in items), '조각')
