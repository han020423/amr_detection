# E3 LOCO 활용 방식 비교 결과

> 완료 시각: 2026-09-11T13:07:41+09:00  
> 모델: YOLO11s, 세 실험 모두 같은 COCO 사전학습 weight에서 시작

## 학습 조건

- 최대 30 epochs, patience 10, 입력 640, batch 16
- AdamW, seed 42, E2B와 동일 augmentation
- 통합 모델 validation/test는 기존 Addverb 고정 split
- 원본 LOCO·Addverb 데이터 변경 없음

## 주평가 1: Addverb 고정 test

| 실험 | 학습 데이터 | 완료 epoch | Precision | Recall | mAP@50 | E2B 대비 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| E2B | Addverb | 27 | 0.6835 | 0.6486 | 0.6296 | 기준 |
| e3_selected_1000 | Addverb + LOCO 선별 1,000장 | 30 | 0.7144 | 0.6930 | 0.6587 | +0.0291 |
| e3_full_safe | Addverb + LOCO 안전본 전체 | 29 | 0.6228 | 0.6110 | 0.6326 | +0.0030 |

## 주평가 2: LOCO group-held-out test

| 실험 | 학습 데이터 | Precision | Recall | mAP@50 |
| --- | --- | ---: | ---: | ---: |
| e3_loco_only | LOCO만 | 0.6752 | 0.5226 | 0.5507 |
| e3_selected_1000 | Addverb + LOCO 선별 1,000장 | 0.5580 | 0.4083 | 0.4240 |
| e3_full_safe | Addverb + LOCO 안전본 전체 | 0.6823 | 0.5335 | 0.5913 |

## LOCO 클래스별 mAP@50 비교

| 클래스 | LOCO 단독 | 선별 1,000장 | 전체 안전본 |
| --- | ---: | ---: | ---: |
| forklift | 0.7209 | 0.6936 | 0.8005 |
| pallet | 0.6006 | 0.4006 | 0.6473 |
| palletjack | 0.4599 | 0.3690 | 0.4190 |
| stillage | 0.5276 | 0.3772 | 0.6949 |
| small_load_carrier | 0.4445 | 0.2799 | 0.3948 |

## Addverb 클래스별 mAP@50 비교

| 클래스 | E2B | 선별 1,000장 | 증감 | 전체 안전본 | 증감 |
| --- | ---: | ---: | ---: | ---: | ---: |
| AMR | 0.4572 | 0.3851 | -0.0721 | 0.4081 | -0.0490 |
| cart | 0.1901 | 0.4228 | +0.2327 | 0.1125 | -0.0777 |
| forklift | 0.8738 | 0.8521 | -0.0217 | 0.8934 | +0.0195 |
| ladder | 0.8530 | 0.9950 | +0.1420 | 0.9450 | +0.0920 |
| pallet | 0.6294 | 0.5944 | -0.0351 | 0.4922 | -0.1373 |
| palletjack | 0.8338 | 0.8043 | -0.0295 | 0.8695 | +0.0357 |
| person | 0.5695 | 0.5572 | -0.0123 | 0.7075 | +0.1380 |

## Addverb 클래스별 Recall 비교

| 클래스 | E2B | 선별 1,000장 | 전체 안전본 |
| --- | ---: | ---: | ---: |
| AMR | 0.5850 | 0.5813 | 0.5178 |
| cart | 0.0968 | 0.2902 | 0.0000 |
| forklift | 0.9014 | 0.9389 | 0.8870 |
| ladder | 0.9218 | 1.0000 | 0.9558 |
| pallet | 0.6557 | 0.6131 | 0.3515 |
| palletjack | 0.7145 | 0.6927 | 0.8073 |
| person | 0.6652 | 0.7347 | 0.7576 |

## 보조 교차평가: LOCO 단독 모델 → Addverb

- 공통 클래스 3개(forklift·pallet·palletjack) 평균 mAP@50: 0.4411
- Addverb 전체 7-class mAP@50 0.1890은 미학습 클래스 4개의 0점을 포함하므로 직접 비교에서 제외
- LOCO 자체 test와 Addverb 교차 test 차이는 촬영 환경·객체 형태의 도메인 차이 확인용

## 결과 해석

- **선별 1,000장 모델 우세:** Addverb test mAP@50 0.6587로 E2B보다 0.0291, 전체 안전본보다 0.0261 높음
- **전체 안전본의 LOCO 우세:** LOCO test mAP@50 0.5913으로 LOCO 단독 0.5507과 선별본 0.4240보다 높음
- **선별 효과:** cart와 ladder AP50은 크게 개선됐으나 AMR·pallet·palletjack AP50은 E2B보다 하락해 최종 배포 모델로 확정하기에는 부족함
- **전체 투입의 한계:** 전체 안전본은 pallet이 train annotation의 약 65%라 cart Recall 0.0000, pallet Recall 0.3515로 악화됨
- **도메인 차이:** LOCO 단독→Addverb는 전체 평균이 아닌 공통 클래스 3개 평균 mAP@50으로만 참고
- **용도별 기준:** Addverb 현장 성능은 e3_selected_1000, LOCO 장면 일반화는 e3_full_safe가 우세하며 하나의 전체 평균으로 순위를 합치지 않음
- **다음 개발 기준:** 실제 현장과 가까운 Addverb 기준 e3_selected_1000을 유지하고, AMR·pallet·palletjack 보강 및 클래스 균형 조정 후 재검증 권장
