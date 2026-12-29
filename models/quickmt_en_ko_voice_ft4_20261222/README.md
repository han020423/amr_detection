# quickmt_en_ko_voice_ft4_20261222

상태 안내 노드(amr_status_voice) 영어 LLM 문장 → 한국어 번역 모델(12/14, WBS 4.2.4).

- 기본: quickmt-en-ko, ft3(quickmt_en_ko_voice_ft3_20261214)와 같은 방법으로 상태 안내 문장(모터 사건 문장 포함) 1452쌍에 추가 학습.
- 노드 설정: `ko.translate_model: <이 폴더 절대 경로>`, `ko.threads: 2`. 번역은 ko_check(숫자·낱말 규칙·영어 남음·길이)를 통과할 때만 쓰고, 아니면 한국어 틀 문장.
- 필요한 파이썬 패키지: ctranslate2, sentencepiece.
- 학습·평가: experiments/voice_status/translate_ft4 (train_ft4.py, results/summary.json, results/REVIEW.md).
