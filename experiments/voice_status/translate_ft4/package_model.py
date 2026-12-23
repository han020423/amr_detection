"""ft4 학습 결과(results/summary.json의 best 체크포인트 CT2 폴더)를 저장소 models/quickmt_en_ko_voice_ft4_<날짜>/로 옮긴다(12/22).
노드 설정 ko.translate_model에 이 폴더 절대 경로를 넣으면 된다. model.bin은 Git LFS(.gitattributes *.bin).
실행: python package_model.py [날짜 20261214]
"""
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
BASE = Path('C:/Users/RND-001/prj/vlm/models/quickmt_en_ko_a32fa395')

date = sys.argv[1] if len(sys.argv) > 1 else '20261222'
s = json.loads((HERE / 'results' / 'summary.json').read_text(encoding='utf-8'))
src = HERE / 'work' / f"ct2_{s['best']}"
dst = REPO / 'models' / f'quickmt_en_ko_voice_ft4_{date}'
if dst.exists():
    shutil.rmtree(dst)
shutil.copytree(src, dst)
for f in ('src.spm.model', 'tgt.spm.model'):
    shutil.copy(BASE / f, dst / f)
rec = dict(name=dst.name, base='quickmt/quickmt-en-ko (VLM 저장소 models/quickmt_en_ko_a32fa395)', method='eole 추가 학습(ft2와 같은 방법), CTranslate2 int8',
           data='translate_ft3/data(ft3와 같은 1,320쌍) + translate_ft4/data(모터 사건 문장, 직접 씀)', train=s['train'], dev=s['dev'], steps=s['steps'],
           lr=s['lr'], best=s['best'], dev_scores=s['dev_scores'], heldout_eval=s['eval'])
(dst / 'source_record.json').write_text(json.dumps(rec, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
(dst / 'README.md').write_text(
    f"# {dst.name}\n\n상태 안내 노드(amr_status_voice) 영어 LLM 문장 → 한국어 번역 모델(12/14, WBS 4.2.4).\n\n"
    f"- 기본: quickmt-en-ko, ft3(quickmt_en_ko_voice_ft3_20261214)와 같은 방법으로 상태 안내 문장(모터 사건 문장 포함) {s['train']}쌍에 추가 학습.\n"
    f"- 노드 설정: `ko.translate_model: <이 폴더 절대 경로>`, `ko.threads: 2`. 번역은 ko_check(숫자·낱말 규칙·영어 남음·길이)를 통과할 때만 쓰고, 아니면 한국어 틀 문장.\n"
    f"- 필요한 파이썬 패키지: ctranslate2, sentencepiece.\n"
    f"- 학습·평가: experiments/voice_status/translate_ft4 (train_ft4.py, results/summary.json, results/REVIEW.md).\n",
    encoding='utf-8', newline='\n')
print(dst, sum(p.stat().st_size for p in dst.rglob('*') if p.is_file()) // 1e6, 'MB')
