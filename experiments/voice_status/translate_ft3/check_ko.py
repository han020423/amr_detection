"""영어 ↔ 한국어 검사(12/14). 규칙은 노드 패키지 amr_status_voice/ko_check.py 하나(낱말 표 ko_glossary.json)를 같이 쓴다.
이 폴더 glossary.json은 그 표의 사본(학습 데이터 기록용)이다.
실행: python check_ko.py data/batch_01.jsonl data/ko_01.json
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'ros_ws', 'src', 'amr_status_voice'))
from amr_status_voice.ko_check import check, nums_en, nums_ko  # noqa: E402,F401


def main():
    batch = [json.loads(l) for l in open(sys.argv[1], encoding='utf-8')]
    ko = json.load(open(sys.argv[2], encoding='utf-8'))
    bad = 0
    for r in batch:
        k = ko.get(str(r['id']))
        if not k:
            print(r['id'], '번역 없음')
            bad += 1
            continue
        p = check(r['text'], k)
        if p:
            bad += 1
            print(r['id'], p, '|', r['text'], '|', k)
    print('문제', bad, '/', len(batch))


if __name__ == '__main__':
    main()
