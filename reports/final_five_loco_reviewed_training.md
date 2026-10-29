# 팔레트 제외 5-class 모델 학습 결과

> 완료: 2026-09-17T16:38:02+09:00  
> 검수 완료 데이터만 사용, 미검수 데이터 제외

## 학습 조건

- 클래스: AMR, cart, forklift, palletjack, person
- 학습 항목: 18,756개
- YOLO11s, 640 px, batch 32, AdamW, lr0 0.0001
- 완료/best epoch: 10/5
- 팔레트 bbox만 삭제하고 팔레트-only 이미지는 배경으로 유지

## 평가 결과

| 평가 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| aihub_legacy_test130 | 0.7724 | 0.5733 | 0.5991 | 0.3934 |
| aihub_expanded_val | 0.7542 | 0.6077 | 0.6637 | 0.4537 |
| aihub_expanded_test | 0.6650 | 0.5643 | 0.5859 | 0.3862 |
| addverb_test | 0.5625 | 0.5883 | 0.5545 | 0.2905 |
| loco_test | 0.4290 | 0.3324 | 0.3436 | 0.1769 |

## 기존 Seed v2와 동일 비팔레트 클래스 mAP@50 비교

| 평가 | 기존 6-class의 비팔레트 평균 | 신규 5-class | 변화 |
| --- | ---: | ---: | ---: |
| aihub_expanded_test | 0.5521 | 0.5859 | +0.0338 |
| addverb_test | 0.4674 | 0.5545 | +0.0871 |
| loco_test | 0.3476 | 0.3436 | -0.0040 |

## 해석 제한

- AI-Hub Test에는 AMR 양성이 없어 AMR은 Addverb 결과로 판단
- LOCO는 forklift·palletjack만 공정하게 평가 가능
- 전체 mAP 평균은 클래스 수가 달라 기존 6-class 전체 mAP와 직접 비교하지 않음

## 직전 기준 모델과 동일 평가셋 비교

| 평가 | 직전 모델 mAP@50 | 신규 모델 mAP@50 | 변화 |
| --- | ---: | ---: | ---: |
| AI-Hub 고정 Test 130장 | 0.5686 | 0.5991 | +0.0305 |
| AI-Hub 확장 Test 195장 | 0.5565 | 0.5859 | +0.0294 |
| Addverb Test 1,992장 | 0.5788 | 0.5545 | -0.0244 |
| 기존 LOCO safe Test 423장 | 0.3535 | 0.3436 | -0.0099 |

## 신규 LOCO 검수 Test 230장 비교

| 모델 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| 직전 기준 모델 | 0.3405 | 0.2748 | 0.2537 | 0.1499 |
| LOCO 검수 추가학습 | 0.4446 | 0.3375 | 0.3701 | 0.2126 |
| 변화 | +0.1041 | +0.0627 | +0.1165 | +0.0628 |

- 클래스별 mAP@50 변화: cart +0.2553, forklift +0.0087, palletjack +0.0309, person +0.1709
- LOCO의 cart·person 보완 효과는 명확하지만 Addverb mAP@50이 0.0244 하락해 범용 최종 모델로 즉시 교체하지 않음
- LOCO 환경용 후보 모델로 보관하고, 다음 단계에서는 Addverb cart 손실을 줄이는 데이터 비율 조정이 필요

## Epoch 10 마지막 checkpoint 추가 확인

AI-Hub Validation mAP@50-95로 선택된 epoch 5 ``best.pt``와 실제 마지막
epoch 10 ``last.pt``를 각 도메인 Test에서 다시 비교했다.

| 평가 | epoch 5 best mAP@50 | epoch 10 last mAP@50 | 변화 |
| --- | ---: | ---: | ---: |
| AI-Hub 확장 Test | 0.5859 | 0.588 | 약 +0.002 |
| Addverb Test | 0.5545 | 0.593 | 약 +0.039 |
| LOCO 검수 Test | 0.3701 | 0.428 | 약 +0.058 |

- Addverb cart mAP@50: 0.0617 → 0.152로 회복
- LOCO cart mAP@50: 0.2622 → 0.322로 추가 상승
- AI-Hub mAP@50-95는 0.3862 → 0.378로 소폭 하락
- epoch 추가가 무의미한 상태가 아니라, 단일 AI-Hub Validation 기준의 조기 종료가 Addverb·LOCO 개선 중간에 학습을 멈춘 것으로 판단
- 후속 학습은 epoch 수만 늘리기보다 AI-Hub·Addverb·LOCO Validation을 모두 평가해 checkpoint를 선택해야 함
