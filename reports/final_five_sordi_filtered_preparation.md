# SORDI 합성 운반장비 통합 데이터 준비

## 변환 기준

- `dolly`, `trolley`, `tugger_cart` → `cart`
- `forklift` → `forklift`
- `jack`, `electrical_jack` → `palletjack`
- 사람과 AMR은 SORDI에 없으므로 생성하지 않음
- SORDI의 나머지 113개 클래스는 annotation으로 사용하지 않음

## 데이터 구성

- SORDI 전체 후보 이미지: 44,374장
- 클래스별 최대 선별 수: 500장
- 실제 선별된 고유 합성 이미지: 673장
- 기존 학습 manifest: 18,398개
- 통합 학습 manifest: 19,071개
- Validation/Test: 기존 201/195장 그대로 유지

## 선별 합성 데이터

| 공통 클래스 | 이미지 | bbox |
| --- | ---: | ---: |
| cart | 500 | 1,338 |
| forklift | 597 | 617 |
| palletjack | 531 | 813 |

## 통합 학습 annotation 노출

| 클래스 | 기존 bbox | SORDI 추가 | 통합 bbox | 비율 |
| --- | ---: | ---: | ---: | ---: |
| AMR | 3,900 | 0 | 3,900 | 12.03% |
| cart | 1,153 | 1,338 | 2,491 | 7.69% |
| forklift | 8,274 | 617 | 8,891 | 27.43% |
| palletjack | 8,111 | 813 | 8,924 | 27.54% |
| person | 8,203 | 0 | 8,203 | 25.31% |

## 평가 원칙

- 합성 이미지는 Train에만 추가
- AI-Hub Validation/Test와 Addverb·LOCO Test는 직전 모델과 동일하게 유지
- 직전 모델을 초기 weight로 사용해 합성 데이터 추가 효과만 비교
