"""ft3: 상태 안내 문장 번역기 추가 학습(12/14). VLM 저장소 evaluation/finetune_quickmt.py(ft2)와 같은 방법(eole, CPU)으로
기본 quickmt-en-ko를 상태 안내 정답 번역에 맞춘다. VLM 저장소는 읽기만 한다(기본 모델·ft2 모델·번역 가상환경 파이썬).

데이터(translate_ft3/data)
- batch_XX.jsonl + ko_XX.json: 실험 기록에서 고른 영어 안내 문장 1,132개와 직접 쓴 한국어 정답
- template_pairs.jsonl: 노드 엔진의 영어 틀 ↔ 한국어 틀(낱말 규칙 검사를 통과한 것만)
- heldout.jsonl: 12/09 0.27.0 테스트 문장(평가 전용, 숫자만 다른 모양까지 학습에서 뺌)
나누기: 정답 문장 중 100개(seed 1)를 dev로 떼어 체크포인트를 고르고 나머지로 학습한다.
평가: heldout 문장을 ft2·ft3로 번역해 검사(숫자·낱말 규칙·영어 남음·길이) 결과와 문장당 시간(스레드 2, 한 문장씩)을 낸다.
실행: <VLM>/.venv-translate/Scripts/python.exe train_ft3.py [--steps 300 --lr 5e-5] [--eval-only <ct2 폴더>]
"""
import argparse
import json
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import sys
import time

import ctranslate2
import sacrebleu
import sentencepiece as spm

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import check_ko  # noqa: E402

VLM = Path('C:/Users/RND-001/prj/vlm')
BASE = VLM / 'models/quickmt_en_ko_a32fa395'
FT2 = VLM / 'models/quickmt_en_ko_ft2_20261119'
DATA = HERE / 'data'


def load_refs():
    out = []
    for b in sorted(DATA.glob('batch_*.jsonl')):
        ko = json.loads((DATA / b.name.replace('batch_', 'ko_').replace('.jsonl', '.json')).read_text(encoding='utf-8'))
        for line in open(b, encoding='utf-8'):
            r = json.loads(line)
            out.append(dict(text=r['text'], ref=ko[str(r['id'])], kind=r['kind'], src='ref'))
    return out


def load_templates():
    rows = [json.loads(l) for l in open(DATA / 'template_pairs.jsonl', encoding='utf-8')]
    return [dict(r, src='template') for r in rows if not check_ko.check(r['text'], r['ref'])]


class Ct2:
    def __init__(self, path, threads=2):
        self.src = spm.SentencePieceProcessor(model_file=str(BASE / 'src.spm.model'))
        self.tgt = spm.SentencePieceProcessor(model_file=str(BASE / 'tgt.spm.model'))
        self.model = ctranslate2.Translator(str(path), device='cpu', compute_type='int8', intra_threads=threads)

    def __call__(self, texts, batch=32):
        out = []
        for i in range(0, len(texts), batch):
            res = self.model.translate_batch(self.src.encode(texts[i:i + batch], out_type=str), beam_size=2, max_decoding_length=160)
            out += [self.tgt.decode(r.hypotheses[0]) for r in res]
        return out


def chrf(hyp, ref):
    return round(sacrebleu.corpus_chrf(hyp, [ref]).score, 2)


def write_lines(path, lines):
    path.write_text(''.join(x.replace('\n', ' ') + '\n' for x in lines), encoding='utf-8', newline='\n')


def train(args, work, train_rows, dev):
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    for name, items in (('train', train_rows), ('dev', dev)):
        write_lines(work / f'{name}.en', [u['text'] for u in items])
        write_lines(work / f'{name}.ko', [u['ref'] for u in items])
    vocab = json.loads((BASE / 'eole-model/vocab.json').read_text(encoding='utf-8'))
    for side in ('src', 'tgt'):
        write_lines(work / f'{side}.vocab', [f'{t}\t1' for t in vocab[side]])
        shutil.copy(BASE / f'{side}.spm.model', work / f'{side}.spm.model')
    w = work.as_posix()
    config = f"""save_data: {w}/data
overwrite: true
seed: 1234
report_every: 10
tensorboard: false
src_vocab: {w}/src.vocab
tgt_vocab: {w}/tgt.vocab
src_vocab_size: 20000
tgt_vocab_size: 20000
vocab_size_multiple: 8
share_vocab: false
n_sample: 0
data:
  corpus_1:
    path_src: {w}/train.en
    path_tgt: {w}/train.ko
  valid:
    path_src: {w}/dev.en
    path_tgt: {w}/dev.ko
transforms: [sentencepiece, filtertoolong]
transforms_configs:
  sentencepiece:
    src_subword_model: {w}/src.spm.model
    tgt_subword_model: {w}/tgt.spm.model
  filtertoolong:
    src_seq_length: 256
    tgt_seq_length: 256
training:
  train_from: {(BASE / 'eole-model').as_posix()}
  reset_optim: all
  model_path: {w}/model
  keep_checkpoint: 20
  save_checkpoint_steps: {args.save_every}
  train_steps: {args.steps}
  valid_steps: {args.save_every}
  world_size: 1
  gpu_ranks: []
  batch_type: tokens
  batch_size: {args.batch_tokens}
  valid_batch_size: 2048
  batch_size_multiple: 1
  accum_count: [1]
  accum_steps: [0]
  compute_dtype: fp32
  optim: adamw
  learning_rate: {args.lr}
  decay_method: none
  adam_beta2: 0.998
  bucket_size: 2048
  num_workers: 0
  dropout_steps: [0]
  dropout: [0.1]
  attention_dropout: [0.1]
  max_grad_norm: 2
  label_smoothing: 0.1
  normalization: tokens
"""
    (work / 'config.yaml').write_text(config, encoding='utf-8', newline='\n')
    t0 = time.time()
    with open(work / 'train.log', 'w', encoding='utf-8') as log:
        subprocess.run([sys.executable, str(HERE / 'eole_train_win.py'), 'train', '-config', str(work / 'config.yaml')],
                       check=True, stdout=log, stderr=subprocess.STDOUT, cwd=str(work))
    print(f'train {time.time() - t0:.0f} s', flush=True)
    scores, best = {}, None
    for step_dir in sorted((work / 'model').glob('step_*'), key=lambda p: int(p.name.split('_')[1])):
        ct2 = work / f'ct2_{step_dir.name}'
        subprocess.run([sys.executable, '-m', 'ctranslate2.converters.eole_ct2', '--model_path', step_dir.as_posix(),
                        '--output_dir', ct2.as_posix(), '--quantization', 'int8', '--force'], check=True, capture_output=True)
        hyp = Ct2(ct2, threads=4)([u['text'] for u in dev])
        ok = sum(not check_ko.check(u['text'], h) for u, h in zip(dev, hyp))
        scores[step_dir.name] = dict(chrf=chrf(hyp, [u['ref'] for u in dev]), check_ok=ok)
        print(step_dir.name, scores[step_dir.name], flush=True)
        if best is None or (ok, scores[step_dir.name]['chrf']) > (scores[best]['check_ok'], scores[best]['chrf']):
            best = step_dir.name
    return work / f'ct2_{best}', scores, best


def evaluate(models, held, out):
    texts = [h['text'] for h in held]
    res, timing = {}, {}
    for name, path in models.items():
        m = Ct2(path, threads=2)
        res[name] = m(texts)
        m([texts[0]], batch=1)
        ms = []
        for t in texts:
            s = time.perf_counter()
            m([t], batch=1)
            ms.append((time.perf_counter() - s) * 1000)
        timing[name] = dict(mean=round(statistics.mean(ms), 1), p95=round(sorted(ms)[int(len(ms) * .95) - 1], 1), max=round(max(ms), 1))
    rows = []
    for i, h in enumerate(held):
        rows.append(dict(h, **{n: res[n][i] for n in models}, **{n + '_check': check_ko.check(h['text'], res[n][i]) for n in models}))
    with open(out / 'heldout_eval.jsonl', 'w', encoding='utf-8', newline='\n') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    summ = {n: dict(check_fail=sum(bool(r[n + '_check']) for r in rows), ms=timing[n],
                    num_fail=sum(any(p.startswith('숫자') for p in r[n + '_check']) for r in rows),
                    term_fail=sum(any(p.startswith(('낱말', '금지')) for p in r[n + '_check']) for r in rows),
                    english_left=sum(any(p.startswith('영어') for p in r[n + '_check']) for r in rows)) for n in models}
    return summ


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--steps', type=int, default=300)
    ap.add_argument('--lr', type=float, default=5e-5)
    ap.add_argument('--batch-tokens', type=int, default=1024)
    ap.add_argument('--save-every', type=int, default=50)
    ap.add_argument('--eval-only', default='')
    args = ap.parse_args()
    refs = load_refs()
    rnd = random.Random(1)
    idx = list(range(1132))  # dev는 1차 정답 1,132쌍에서만(1차와 같은 100문장), 2차 추가분(batch_13·14)은 모두 학습
    rnd.shuffle(idx)
    dev = [refs[i] for i in idx[:100]]
    train_rows = [refs[i] for i in idx[100:]] + refs[1132:] + load_templates()
    held = [json.loads(l) for l in open(DATA / 'heldout.jsonl', encoding='utf-8')]
    print(f'train {len(train_rows)}, dev {len(dev)}, heldout {len(held)}', flush=True)
    out = HERE / 'results'
    out.mkdir(exist_ok=True)
    work = HERE / 'work'
    if args.eval_only:
        best_path, scores, best = Path(args.eval_only), {}, Path(args.eval_only).name
    else:
        best_path, scores, best = train(args, work, train_rows, dev)
    summ = evaluate({'ft2': FT2, 'ft3': best_path}, held, out)
    fresh = [json.loads(l) for l in open(DATA / 'fresh_test.jsonl', encoding='utf-8')] if (DATA / 'fresh_test.jsonl').exists() else []
    if fresh:  # 2차: 1차에서 틀린 종류의 새 문장(학습에 안 씀)
        (out / 'heldout_eval.jsonl').replace(out / 'heldout_eval.tmp')
        summ['fresh'] = evaluate({'ft2': FT2, 'ft3': best_path}, fresh, out)
        (out / 'heldout_eval.jsonl').replace(out / 'fresh_eval.jsonl')
        (out / 'heldout_eval.tmp').replace(out / 'heldout_eval.jsonl')
    s = dict(train=len(train_rows), dev=len(dev), heldout=len(held), steps=args.steps, lr=args.lr, dev_scores=scores, best=best, eval=summ)
    (out / 'summary.json').write_text(json.dumps(s, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps(s, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
