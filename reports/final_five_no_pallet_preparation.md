# 팔레트 제외 5-class 데이터 준비

> 기존 원본 및 6-class 데이터 무수정, 미검수 Batch2 제외

## 클래스 재매핑

- 유지: AMR(0), cart(1), forklift(2)
- 제거: pallet(기존 3)
- 변경: palletjack(기존 4 → 3), person(기존 5 → 4)
- 팔레트만 있던 이미지는 빈 label의 배경 이미지로 유지

## 데이터 구성

| 데이터 | split 항목 | 고유 이미지 | 팔레트-only→배경 | 원래 빈 label |
| --- | ---: | ---: | ---: | ---: |
| seed_v1 | train 2,218, valid 130, test 130 | 1,688 | 290 | 375 |
| addverb | test 1,992 | 1,992 | 7 | 0 |
| loco_safe | test 423 | 423 | 328 | 11 |

## Seed 학습 노출 기준 annotation

| 클래스 | bbox | 비율 |
| --- | ---: | ---: |
| AMR | 108 | 3.91% |
| cart | 704 | 25.46% |
| forklift | 401 | 14.50% |
| palletjack | 818 | 29.58% |
| person | 734 | 26.55% |

- 제거된 pallet bbox(학습 노출 기준): 9,228개
- 검증·테스트에서도 pallet 정답만 제거해 5-class 조건을 동일하게 적용
