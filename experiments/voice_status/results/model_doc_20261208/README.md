# 모델 성능 문서용 자료 묶음 (12/08, 4.2.4 세션 측정)

경우 7개를 시나리오 앞 10분씩 측정했다(조건은 conditions.md). 객체탐지(YOLO)와 물체 노드(SAM·DINO)는 모델로 세지 않는다.
⑦은 사용자 결정에 따라 "메모리 부족"으로만 기록했다.

| 파일 | 내용 |
|---|---|
| summary.md / summary.csv | 경우 × 모델 표: 한 번 걸리는 시간 중앙/90%/최대, 호출 수, 사건→결과, 따로 대비 배수, 젯슨 메모리, GPU |
| cases.json / cases.csv | 위 표의 원자료(경우별 모든 숫자). ⑦은 verdict·mem_text만 |
| models.json | 모델 정보: 이름·폴더·크기·양자화·실행기·역할·메모리(따로 올렸을 때) |
| conditions.md | 측정 조건: 장비·버전·설정·녹화 재생·가짜 AMR·잰 방법·한계 |
| io_examples/vlm_examples.json | VLM 2B(물체 사람·물건 2개: 질문·깊이 사실·답·확률)와 4B(사진만·막힘 번호 상자 2개: 답 JSON·토큰·시간) |
| io_examples/vlm4b_prompts.json | 4B 지시문 전문(같은 함수 src/situation.build_prompt로 다시 만든 것, 두 예시) |
| io_examples/*.png | 입력 사진: 2B는 잘라 낸 사진(input_crop)과 장면에 상자 표시(scene_with_box), 4B는 3장(input_1~3, 막힘 예시는 마지막 장에 번호 상자) |
| io_examples/llm_examples.json | LLM 1.7B(③)·4B(④) 관제·주변·요약: 엔진 사실 글 → 출력 |
| io_examples/llm_inputs.json | 같은 예시에서 LLM에 실제로 들어간 입력(B′: 문장형 사실 글·★·예시 목록, 주변용 사실 줄, 요약 사실) |
| io_examples/llm_prompts.json | LLM 지시문 전문(관제·주변·요약, 한 번만) |
| io_examples/translations_ko.json | 질문·사실·출력의 한국어(Claude 번역) |
| run_cases.log | 경우마다 실행 기록(메모리 올리기 전·뒤) |
| *_sha_before/after.txt | 노트북 41·젯슨 60 운영 파일 지문(시험 전과 같음) |

주요 숫자(summary.md에서):
- 따로 실행
  - VLM 2B: 한 번 93 ms, 메모리 2.5 GB(물체 노드 포함)
  - VLM 4B: 한 번 2.96 s, 막힘→설명 6.2 s, 4.0 GB
  - LLM 1.7B: 관제 0.83 s·주변 0.45 s·요약 1.6 s, 1.3 GB
  - LLM 4B: 관제 1.39 s·주변 0.72 s·요약 2.7 s, 2.9 GB
- ⑤ VLM 2B+4B(지금 운영): 2B 182 ms(1.96배), 4B 3.74 s(1.26배), 남은 메모리 최소 4.6 GB
- ⑥ VLM 2B+4B+LLM 1.7B(배치안): 2B 192 ms(2.06배), 4B 4.16 s(1.41배), LLM 관제 1.59 s(1.91배)·사건→주변 안내 중앙 2.3 s, 남은 메모리 최소 2.2 GB
- ⑦ VLM 2B+4B+LLM 4B: 올리기는 됐으나 남은 메모리 1.49 GB, 실행 중 최소 0.75 GB → 메모리 부족

주의:
- ⑥의 "LLM 올린 뒤" 메모리 차이(2.47 GB)는 VLM이 막 올라온 뒤 더 쓰는 몫이 섞인 값이다. 모델 몫은 따로 올린 ③의 값(1.29 GB)을 쓴다.
- 입력 사진은 기록 시각으로 녹화 프레임을 다시 찾아 만들었다. 2B 사람 예시는 1장 어긋나 눈으로 확인해 고쳤다(examples_pick.json의 frame_note).
- 젯슨 쪽 스크립트가 4B LLM 서버를 띄운 뒤 기다리다 멈춰(④·⑦) 수동으로 풀었다. 측정값에는 영향이 없다(노트북 10분 실행은 풀린 뒤 시작).
