"""ft4(12/22): ft3와 같은 방법(translate_ft3/train_ft3.py 함수 그대로, eole CPU 300걸음 lr 5e-5)으로 모터 사건 관제 문장을 더 배운다.
데이터: ft3 정답 1,132쌍 + ft3 추가분 + 노드 틀 쌍(ft3와 같음) + 모터 LLM 문장 70쌍(motor_train_*) + 명령 있음/없음 맞세움 15쌍 + 모터 확정 문장 쌍(검사 통과한 것).
dev는 ft3와 같은 100문장. 평가: 기존 평가용 121·새 시험 40(ft3 data), 모터 평가용 30(data/motor_heldout.jsonl, 숫자만 다른 같은 모양까지 학습에서 뺌)을 ft3·ft4로.
실행: <VLM>/.venv-translate/Scripts/python.exe train_ft4.py [--eval-only <ct2 폴더>]
"""
import argparse
import json
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
FT3_DIR = HERE.parent / 'translate_ft3'
sys.path.insert(0, str(FT3_DIR))
import train_ft3 as F3  # noqa: E402
import check_ko  # noqa: E402

REPO = HERE.parents[2]
FT3 = REPO / 'models' / 'quickmt_en_ko_voice_ft3_20261214'
DATA = HERE / 'data'


def motor_rows():
    en = [json.loads(l) for l in open(DATA / 'motor_train_en.jsonl', encoding='utf-8')]
    ko = json.loads((DATA / 'motor_train_ko.json').read_text(encoding='utf-8'))
    rows = [dict(text=r['text'], ref=ko[str(r['id'])], kind='motor', src='motor_llm') for r in en]
    rows += [dict(json.loads(l), src='motor_contrast') for l in open(DATA / 'motor_contrast_pairs.jsonl', encoding='utf-8')]
    fixed = [json.loads(l) for l in open(DATA / 'motor_fixed_pairs.jsonl', encoding='utf-8')]
    rows += [dict(r, src='motor_fixed') for r in fixed if not check_ko.check(r['text'], r['ref'])]
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--steps', type=int, default=300)
    ap.add_argument('--lr', type=float, default=5e-5)
    ap.add_argument('--batch-tokens', type=int, default=1024)
    ap.add_argument('--save-every', type=int, default=50)
    ap.add_argument('--eval-only', default='')
    args = ap.parse_args()
    refs = F3.load_refs()
    rnd = random.Random(1)
    idx = list(range(1132))  # ft3와 같은 dev 100문장
    rnd.shuffle(idx)
    dev = [refs[i] for i in idx[:100]]
    old = [refs[i] for i in idx[100:]] + refs[1132:] + F3.load_templates()
    new = motor_rows()
    train_rows = old + new
    print(f'train {len(train_rows)} (ft3 {len(old)} + motor {len(new)}), dev {len(dev)}', flush=True)
    out = HERE / 'results'
    out.mkdir(exist_ok=True)
    work = HERE / 'work'
    if args.eval_only:
        best_path, scores, best = Path(args.eval_only), {}, Path(args.eval_only).name
    else:
        best_path, scores, best = F3.train(args, work, train_rows, dev)
    models = {'ft3': FT3, 'ft4': best_path}
    summ = {}
    for name, fn in (('old121', FT3_DIR / 'data' / 'heldout.jsonl'), ('fresh', FT3_DIR / 'data' / 'fresh_test.jsonl'),
                     ('motor', DATA / 'motor_heldout.jsonl')):
        rows = [json.loads(l) for l in open(fn, encoding='utf-8')]
        summ[name] = F3.evaluate(models, rows, out)
        (out / 'heldout_eval.jsonl').replace(out / f'{name}_eval.jsonl')
    s = dict(train=len(train_rows), train_ft3=len(old), train_motor=len(new), dev=len(dev), steps=args.steps, lr=args.lr,
             dev_scores=scores, best=best, eval=summ)
    (out / 'summary.json').write_text(json.dumps(s, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    print(json.dumps(s, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
