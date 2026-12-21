"""IPC 측정(12/15): 이미 있는 torch·numpy·openvino만 씀, 소리 재생 없음(파일도 안 냄). 한 문장 = BERT + 합성(글 처리는 개발 PC 값 따로).
  python3 bench_ipc.py <묶음 폴더> <스레드 목록> [--no-pt]
"""
import json
import os
import pickle
import statistics as st
import sys
import time

import numpy as np
import openvino as ov

D = sys.argv[1]
THREADS = [int(x) for x in sys.argv[2].split(',')]
NO_PT = '--no-pt' in sys.argv
B = pickle.load(open(os.path.join(D, 'inputs.pkl'), 'rb'))
SID, SPEED = B['sid'], 1.2
core = ov.Core()


def bert_feat(cb, p):
    res = cb({0: p['tok']['input_ids'], 1: p['tok']['token_type_ids'], 2: p['tok']['attention_mask']})[0][0]
    return np.concatenate([np.repeat(res[i:i + 1], p['w2p'][i], 0) for i in range(len(p['w2p']))], 0).T.copy()


def ov_sentence(cb, cs, item, tt):
    out = []
    for p in item['pieces']:
        a = time.perf_counter()
        ja = bert_feat(cb, p)
        tt['bert'] += time.perf_counter() - a
        a = time.perf_counter()
        n = len(p['phones'])
        o = cs({0: p['phones'][None], 1: np.array([n]), 2: np.array([SID]), 3: p['tones'][None], 4: p['langs'][None],
                5: np.zeros((1, 1024, n), np.float32), 6: ja[None], 7: np.array(0.6, np.float32), 8: np.array(1 / SPEED, np.float32),
                9: np.array(0.8, np.float32), 10: np.array(0.2, np.float32)})[0][0, 0]
        tt['synth'] += time.perf_counter() - a
        out.append(o)
    return out


def run_ov(prec, th):
    cfg = {'INFERENCE_NUM_THREADS': th, 'PERFORMANCE_HINT': 'LATENCY'}
    a = time.perf_counter()
    cb = core.compile_model(os.path.join(D, 'ir', f'bert_{prec}.xml'), 'CPU', cfg)
    cs = core.compile_model(os.path.join(D, 'ir', f'synth_{prec}.xml'), 'CPU', cfg)
    load = time.perf_counter() - a
    ov_sentence(cb, cs, B['items'][0], {'bert': 0, 'synth': 0})
    r, bb, ss, alen = [], [], [], []
    for it in B['items']:
        tt = {'bert': 0.0, 'synth': 0.0}
        a = time.perf_counter()
        out = ov_sentence(cb, cs, it, tt)
        r.append(time.perf_counter() - a)
        bb.append(tt['bert'])
        ss.append(tt['synth'])
        alen.append(sum(len(o) for o in out) / B['sr'])
    return dict(label=f'OpenVINO {prec} t{th}', med=round(st.median(r), 3), max=round(max(r), 3), bert=round(st.median(bb), 3),
                synth=round(st.median(ss), 3), load_s=round(load, 1), rtf=round(sum(r) / sum(alen), 3), each=[round(x, 2) for x in r])


def run_pt(th, cb):
    import torch
    sys.path.insert(0, os.path.join(D, 'melo_min'))
    torch.set_num_threads(th)
    m = torch.load(os.path.join(D, 'synth_pt.pt'), weights_only=False).eval()

    def sent(it):
        for p in it['pieces']:
            ja = torch.from_numpy(bert_feat(cb, p))[None]
            n = len(p['phones'])
            with torch.no_grad():
                m.infer(torch.from_numpy(p['phones'])[None], torch.LongTensor([n]), torch.LongTensor([SID]), torch.from_numpy(p['tones'])[None],
                        torch.from_numpy(p['langs'])[None], torch.zeros(1, 1024, n), ja, sdp_ratio=0.2, noise_scale=0.6,
                        noise_scale_w=0.8, length_scale=1 / SPEED)
    sent(B['items'][0])
    r = []
    for it in B['items']:
        a = time.perf_counter()
        sent(it)
        r.append(time.perf_counter() - a)
    return dict(label=f'PyTorch 합성(+OV BERT) t{th}', med=round(st.median(r), 3), max=round(max(r), 3), each=[round(x, 2) for x in r])


res = []
for th in THREADS:
    for prec in ('fp32', 'fp16'):
        res.append(run_ov(prec, th))
        print(json.dumps(res[-1], ensure_ascii=False), flush=True)
    if not NO_PT:
        cb = core.compile_model(os.path.join(D, 'ir', 'bert_fp16.xml'), 'CPU', {'INFERENCE_NUM_THREADS': th})
        res.append(run_pt(th, cb))
        print(json.dumps(res[-1], ensure_ascii=False), flush=True)
json.dump(res, open(os.path.join(D, 'bench_ipc.json'), 'w'), ensure_ascii=False, indent=1)
