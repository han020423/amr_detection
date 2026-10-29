# E4R clean 데이터 재학습 결과

> 완료 시각: 2026-09-14T09:11:44+09:00  
> Addverb와 LOCO 평가는 라벨 범위가 달라 각각 별도 계산

## 학습 조건

- YOLO11s, 입력 640, 최대 30 epochs, 실제 27 epochs, best epoch 17, batch 16
- AdamW, seed 42, 기본 HSV/이동/크기/좌우반전/mosaic, mixup·copy-paste 미사용
- 통합 train 3,384장: Addverb 대표본 + LOCO 선별본
- split 사이 경로 중복 0건, SHA-256 정확 중복 0건

## 전체 성능

| 평가셋 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| Addverb Validation | 0.7607 | 0.5480 | 0.6139 | 0.3158 |
| Addverb Test | 0.5750 | 0.6007 | 0.5545 | 0.2691 |
| LOCO Validation | 0.4717 | 0.3151 | 0.3112 | 0.1409 |
| LOCO Test | 0.4244 | 0.2720 | 0.2474 | 0.1067 |

## Addverb 클래스별 Validation-Test 비교

| 클래스 | Valid mAP@50 | Test mAP@50 | 차이 | Test Recall |
| --- | ---: | ---: | ---: | ---: |
| AMR | 0.6965 | 0.5209 | -0.1756 | 0.5699 |
| forklift | 0.8933 | 0.1203 | -0.7729 | 0.3045 |
| ladder | 0.0938 | 0.9950 | +0.9012 | 1.0000 |
| pallet | 0.7068 | 0.3784 | -0.3284 | 0.6313 |
| palletjack | 0.5440 | 0.7785 | +0.2345 | 0.7180 |
| person | 0.7491 | 0.5337 | -0.2154 | 0.3803 |

## LOCO 클래스별 Test 성능

| 클래스 | Precision | Recall | mAP@50 |
| --- | ---: | ---: | ---: |
| forklift | 0.5207 | 0.4583 | 0.4482 |
| pallet | 0.5223 | 0.3033 | 0.3124 |
| palletjack | 0.3068 | 0.3152 | 0.2031 |
| stillage | 0.4828 | 0.1919 | 0.1941 |
| small_load_carrier | 0.2896 | 0.0914 | 0.0789 |

## 판단

- Addverb Validation-Test mAP@50 차이: +0.0594 (5.9%p)
- 기존 E4의 약 15.9%p에서 5.9%p로 약 10.0%p 감소
- 그러나 Addverb 6개 평가 클래스 중 5개에서 Validation-Test mAP@50 차이가 20%p 이상 발생
- 전체 평균 차이 감소는 클래스별 상승·하락이 서로 상쇄된 결과로, 분할 문제의 완전한 해결로 판단하지 않음
- 기존 E4와 E4R은 test 이미지 구성이 다르므로 절대 mAP만으로 모델 우열을 단정하지 않음
- LOCO 결과는 라벨이 존재하는 5개 클래스 평균이며 Addverb 평균과 합산하지 않음
- Addverb Test의 forklift mAP@50 0.1203과 person Recall 0.3803이 주요 취약점
- LOCO Test의 small_load_carrier Recall 0.0914와 stillage Recall 0.1919가 주요 취약점
- Addverb 클래스별 촬영 구간 편중과 LOCO 500장 선별 학습량이 추가 보완 대상
- 현재 E4R 가중치는 데이터 정제 효과 확인용이며 최종 모델로 채택하지 않음
