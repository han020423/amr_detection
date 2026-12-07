"""v6 엔진 + v8 문장 품질 고침(engine8) + v23 B′ 지시문·검사(prompts12~23, check23) 파일을 experiments/voice_status에서 패키지(amr_status_voice/engine_v6)로 그대로 복사한다.

엔진(사실 정리·말할 순간·지시문·검사·틀 문장)은 고치지 않고 복사만 한다. 고칠 일이 있으면 experiments 쪽을 고친 뒤 이것을 다시 돌린다.
    python tools/sync_engine.py          # 복사
    python tools/sync_engine.py --check  # 같은지만 확인(다르면 종료 코드 1)
"""
import filecmp
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.join(HERE, '..', 'amr_status_voice', 'engine_v6')
SRC = os.path.normpath(os.path.join(HERE, '..', '..', '..', '..', 'experiments', 'voice_status'))
FILES = ['v2/templates.py', 'v2/writer.py', 'v2/facts.py', 'v2/inputs.py', 'v2/llm.py', 'v2/config.json',
         'v3/analyze.py',
         'v4/engine4.py', 'v4/writer4.py', 'v4/summary4.py', 'v4/analyze4.py',
         'v5/inputs5.py',
         'v6/facts6.py', 'v6/inputs6.py', 'v6/engine6.py',
         'v8/engine8.py',
         'v9/check9.py',
         # v23 B′(12/07): 지시문·사실 글 문장형·예시 고르기·검사·요약
         'v12/prompts12.py', 'v13/prompts13.py', 'v15/prompts15.py', 'v19/prompts19.py', 'v20/prompts20.py',
         'v22/prompts22.py', 'v22/examples22.json', 'v23/prompts23.py', 'v23/check23.py']


def main():
    check = '--check' in sys.argv
    bad = []
    for f in FILES:
        s, d = os.path.join(SRC, f), os.path.join(PKG, f)
        if check:
            if not (os.path.exists(d) and filecmp.cmp(s, d, shallow=False)):
                bad.append(f)
            continue
        os.makedirs(os.path.dirname(d), exist_ok=True)
        shutil.copyfile(s, d)
    if check:
        print('같음' if not bad else '다름: ' + ', '.join(bad))
        return 1 if bad else 0
    print(f'{len(FILES)}개 복사: {SRC} → {os.path.normpath(PKG)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
