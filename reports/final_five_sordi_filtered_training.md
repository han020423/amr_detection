# SORDI 합성 운반장비 통합 학습 결과

> 완료: 2026-09-17 16:02 KST  
> 직전 `Addverb 전체 + AI-Hub 검수 400장` 모델과 동일 평가셋 비교

## 학습 조건

- 클래스: `AMR`, `cart`, `forklift`, `palletjack`, `person`
- 기존 학습 manifest 18,398개에 SORDI 합성 이미지 673장 추가
- SORDI 변환: `dolly`→cart, `forklift`→forklift, `jack`·`electrical_jack`→palletjack
- SORDI 추가 bbox: cart 1,338개, forklift 617개, palletjack 813개
- YOLO11s, 640 px, batch 32, AdamW, lr0 0.0001
- 초기 가중치: 직전 `yolo11s_final_five_addverb_aihub400_v1` best checkpoint
- 10 epoch 조기 종료, best epoch 5
- 합성 이미지는 Train에만 추가하고 모든 Validation/Test는 직전 실험과 동일하게 유지

## 전체 평가 비교

| 평가셋 | 직전 mAP@50 | SORDI 통합 | 변화 | 직전 mAP@50-95 | SORDI 통합 | 변화 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| AI-Hub 고정 Test 130 | 0.5686 | 0.5798 | +0.0112 | 0.3722 | 0.3892 | +0.0170 |
| AI-Hub 확장 Test 195 | 0.5565 | 0.5752 | +0.0187 | 0.3674 | 0.3822 | +0.0148 |
| Addverb Test 1,992 | 0.5788 | 0.5337 | **-0.0451** | 0.2978 | 0.2996 | +0.0018 |
| LOCO Test 423 | 0.3535 | 0.3768 | +0.0233 | 0.1678 | 0.1836 | +0.0157 |

## 주요 클래스별 mAP@50 변화

| 평가셋 | 클래스 | 직전 | SORDI 통합 | 변화 |
| --- | --- | ---: | ---: | ---: |
| AI-Hub 고정 Test | cart | 0.3138 | 0.2498 | -0.0640 |
| AI-Hub 고정 Test | palletjack | 0.4748 | 0.6483 | **+0.1736** |
| AI-Hub 고정 Test | person | 0.6640 | 0.6016 | -0.0625 |
| AI-Hub 확장 Test | cart | 0.3745 | 0.3290 | -0.0456 |
| AI-Hub 확장 Test | forklift | 0.7763 | 0.8100 | +0.0337 |
| AI-Hub 확장 Test | palletjack | 0.4234 | 0.5511 | **+0.1278** |
| Addverb Test | cart | 0.2084 | 0.0192 | **-0.1891** |
| Addverb Test | forklift | 0.8555 | 0.8137 | -0.0419 |
| Addverb Test | palletjack | 0.7686 | 0.7994 | +0.0308 |
| Addverb Test | person | 0.5830 | 0.5561 | -0.0269 |
| LOCO Test | forklift | 0.5370 | 0.5632 | +0.0262 |
| LOCO Test | palletjack | 0.1700 | 0.1904 | +0.0203 |

## 해석

- `jack`·`electrical_jack` 합성 데이터는 palletjack을 보강해 AI-Hub와 LOCO에서 일관된 개선을 보임
- SORDI의 `dolly`는 적재함 전체가 아니라 아래쪽 바퀴 받침을 주로 표시해 Addverb의 cart 정의와 시각적 범위가 다름
- 이 라벨 범위 차이로 AI-Hub cart도 하락했고 Addverb cart는 사실상 탐지하지 못하는 수준으로 악화됨
- 합성 이미지에 없는 person과 AMR도 일부 하락해 합성 도메인 미세조정에 따른 기존 지식 손실이 확인됨
- 전체 mAP가 오른 평가셋도 Precision 하락과 Recall 상승이 함께 발생해 오탐 증가 가능성이 있음

## 결정

- SORDI 통합 모델은 최종 모델로 채택하지 않음
- 직전 `yolo11s_final_five_addverb_aihub400_v1` 모델을 현재 범용 기준 모델로 유지
- 다음 합성 실험에서는 `dolly`를 cart에서 제외하고 `jack`, `electrical_jack`, `forklift`만 제한적으로 사용하는 것이 적절함

## 산출물

- 데이터: `data/processed/final_five_sordi_filtered/seed_v1/data.yaml`
- 준비 보고서: `reports/final_five_sordi_filtered_preparation.md`
- best weight: `runs/final_five_no_pallet/yolo11s_final_five_sordi_filtered_v1/weights/best.pt`
- 상세 지표: `runs/final_five_no_pallet/yolo11s_final_five_sordi_filtered_v1/summary.json`
