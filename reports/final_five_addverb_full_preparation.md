# 팔레트 제외 + Addverb Train 전체 데이터 준비

## 학습 구성

- 기존 Seed의 비 Addverb 항목: 2,080개
- 기존 Addverb replay 제거: 138개
- Addverb Train 전체 추가: 15,790장
- 최종 학습 항목: 17,870개
- 고유 이미지(Validation/Test 포함): 17,340장
- 제거된 pallet bbox(학습 노출 기준): 18,291개
- Addverb Validation 2,069장과 Test 1,992장은 학습 미사용

## 학습 annotation 분포

| 클래스 | bbox | 비율 |
| --- | ---: | ---: |
| AMR | 3,900 | 13.31% |
| cart | 985 | 3.36% |
| forklift | 8,255 | 28.18% |
| palletjack | 8,087 | 27.61% |
| person | 8,068 | 27.54% |
