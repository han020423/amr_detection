"""IPC(12/15): 문장을 조각(마침표 기준)으로 나눠 첫 조각부터 내면 소리 시작까지 얼마인지 + 조각 단위 실시간 배수. OpenVINO만, 소리 재생 없음.
  python3 first_piece.py <묶음 폴더> <prec> <스레드>
"""
import os
import pickle
import statistics as st
import sys
import time

import numpy as np
import openvino as ov

D, PREC, TH = sys.argv[1], sys.argv[2], int(sys.argv[3])
B = pickle.load(open(os.path.join(D, 'inputs.pkl'), 'rb'))
core = ov.Core()
cfg = {'INFERENCE_NUM_THREADS': TH, 'PERFORMANCE_HINT': 'LATENCY'}
cb = core.compile_model(os.path.join(D, 'ir', f'bert_{PREC}.xml'), 'CPU', cfg)
cs = core.compile_model(os.path.join(D, 'ir', f'synth_{PREC}.xml'), 'CPU', cfg)


def piece(p):
    res = cb({0: p['tok']['input_ids'], 1: p['tok']['token_type_ids'], 2: p['tok']['attention_mask']})[0][0]
    ja = np.concatenate([np.repeat(res[i:i + 1], p['w2p'][i], 0) for i in range(len(p['w2p']))], 0).T.copy()
    n = len(p['phones'])
    return cs({0: p['phones'][None], 1: np.array([n]), 2: np.array([B['sid']]), 3: p['tones'][None], 4: p['langs'][None],
               5: np.zeros((1, 1024, n), np.float32), 6: ja[None], 7: np.array(0.6, np.float32), 8: np.array(1 / 1.2, np.float32),
               9: np.array(0.8, np.float32), 10: np.array(0.2, np.float32)})[0][0, 0]


piece(B['items'][0]['pieces'][0])
first, short = [], []
for it in B['items']:
    a = time.perf_counter()
    o = piece(it['pieces'][0])
    dt = time.perf_counter() - a
    first.append(dt)
    later_ok = True
    t_audio = len(o) / B['sr']
    for p in it['pieces'][1:]:  # 다음 조각이 앞 조각 소리가 끝나기 전에 준비되는지
        a = time.perf_counter()
        o2 = piece(p)
        later_ok &= (time.perf_counter() - a) <= t_audio
        t_audio = len(o2) / B['sr']
    short.append(later_ok)
    print(f"조각 {len(it['pieces'])}개, 첫 조각 {dt:.2f}초 (소리 {len(o) / B['sr']:.2f}초), 다음 조각 제때 {later_ok}: {it['text']}", flush=True)
print(f'== {PREC} t{TH}: 소리 시작까지(첫 조각) 중앙 {st.median(first):.2f}초 최대 {max(first):.2f}초, 이어 말하기 끊김 없음 {sum(short)}/{len(short)}')
