# Addverb Train 전체 추가 5-class 모델 학습 결과

> 완료: 2026-09-16T14:04:18+09:00  
> 검수 완료 데이터만 사용, 미검수 Batch2 제외  
> Addverb Validation·Test는 학습에서 분리해 평가 누수 방지

## 학습 조건

- 클래스: AMR, cart, forklift, palletjack, person
- 학습 항목: 17,870개
  - Addverb Train 전체: 15,790장
  - AI-Hub 검수 Train: 790장 × 2회
  - LOCO 안전 표본: 500장
- 기존 Addverb replay 138장은 전체 Train과 중복되므로 별도 반복 제거
- YOLO11s, 640 px, batch 32, AdamW, lr0 0.0001
- 완료/best epoch: 11/7
- 팔레트 bbox만 삭제하고 팔레트-only 이미지는 배경으로 유지
- 원본 데이터는 수정하지 않고 별도 processed 데이터셋으로 구성

## 평가 결과

| 평가 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| aihub_expanded_val | 0.8635 | 0.6063 | 0.6962 | 0.4385 |
| aihub_expanded_test | 0.7695 | 0.4962 | 0.5629 | 0.3879 |
| addverb_test | 0.6092 | 0.6005 | 0.5646 | 0.2904 |
| loco_test | 0.5265 | 0.3804 | 0.3433 | 0.1509 |

## 바로 이전 5-class 모델과 비교

| 평가 | 이전 5-class mAP@50 | Addverb 전체 추가 | 변화 |
| --- | ---: | ---: | ---: |
| AI-Hub Test | 0.5277 | 0.5629 | **+0.0352** |
| Addverb Test | 0.4773 | 0.5646 | **+0.0873** |
| LOCO Test | 0.3901 | 0.3433 | **-0.0468** |

| 평가 | 이전 mAP@50-95 | Addverb 전체 추가 | 변화 |
| --- | ---: | ---: | ---: |
| AI-Hub Test | 0.3515 | 0.3879 | +0.0364 |
| Addverb Test | 0.2022 | 0.2904 | +0.0882 |
| LOCO Test | 0.1853 | 0.1509 | -0.0344 |

## Addverb Test 클래스별 변화

| 클래스 | 이전 mAP@50 | Addverb 전체 추가 | 변화 |
| --- | ---: | ---: | ---: |
| AMR | 0.2407 | 0.5262 | **+0.2855** |
| cart | 0.3082 | 0.1026 | **-0.2056** |
| forklift | 0.6938 | 0.8658 | +0.1719 |
| palletjack | 0.6631 | 0.7674 | +0.1043 |
| person | 0.4804 | 0.5611 | +0.0807 |

## 기존 Seed v2와 동일 비팔레트 클래스 mAP@50 비교

| 평가 | 기존 6-class의 비팔레트 평균 | 신규 5-class | 변화 |
| --- | ---: | ---: | ---: |
| aihub_expanded_test | 0.5521 | 0.5629 | +0.0109 |
| addverb_test | 0.4674 | 0.5646 | +0.0972 |
| loco_test | 0.3476 | 0.3433 | -0.0043 |

## 해석 제한

- AI-Hub Test에는 AMR 양성이 없어 AMR은 Addverb 결과로 판단
- LOCO는 forklift·palletjack만 공정하게 평가 가능
- 전체 mAP 평균은 클래스 수가 달라 기존 6-class 전체 mAP와 직접 비교하지 않음

## 판단

- Addverb 전체 Train 추가로 Addverb 환경과 AI-Hub Test 성능은 개선됨
- AMR·forklift·palletjack·person은 개선됐지만, 희소한 cart는 mAP@50이 0.1026으로 크게 하락함
- LOCO Test도 하락해 Addverb 데이터 비중 증가에 따른 촬영 환경 편향이 확인됨
- 따라서 이 모델은 Addverb 중심 후보로 보관하되 범용 최종 모델로 바로 채택하지 않음
- 다음 실험은 cart 보강과 데이터셋별 샘플링 비율 조정이 우선임
