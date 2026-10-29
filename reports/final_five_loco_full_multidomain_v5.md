# LOCO 전체 검수본 5-class 다중 도메인 평가

## Checkpoint 선택

- 선택 기준: AI-Hub·Addverb·LOCO Balanced Validation mAP@50 동일 가중 평균
- Test는 모델 선택에 사용하지 않고 선택 완료 후 시작/선택 모델 비교에만 사용

| checkpoint | AI-Hub | Addverb | LOCO | 평균 |
| --- | ---: | ---: | ---: | ---: |
| start | 0.6691 | 0.6407 | 0.5256 | 0.6118 |
| epoch_1 | 0.6704 | 0.6478 | 0.5396 | 0.6193 |
| epoch_2 | 0.6642 | 0.6436 | 0.5365 | 0.6148 |
| epoch_3 | 0.6552 | 0.6571 | 0.5533 | 0.6219 |
| epoch_4 | 0.6610 | 0.6421 | 0.5903 | 0.6311 |
| epoch_5 | 0.6517 | 0.6432 | 0.6134 | 0.6361 |
| epoch_6 | 0.6590 | 0.6482 | 0.6004 | 0.6359 |
| epoch_7 **선택** | 0.6507 | 0.6463 | 0.6127 | 0.6366 |
| epoch_8 | 0.6450 | 0.6442 | 0.6103 | 0.6331 |

## 고정 Test 비교

| 평가셋 | 시작 mAP@50 | 선택 mAP@50 | 증감 | 시작 Recall | 선택 Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| aihub_test | 0.5875 | 0.6023 | +0.0147 | 0.5520 | 0.5755 |
| addverb_test | 0.5934 | 0.5678 | -0.0256 | 0.6047 | 0.5934 |
| loco_hard_test | 0.4280 | 0.4980 | +0.0699 | 0.4756 | 0.4664 |
| loco_balanced_test | 0.4576 | 0.5187 | +0.0612 | 0.5006 | 0.4342 |

- 선택 checkpoint: `epoch_7`
- 선택 가중치: `C:\Users\RND-001\prj\amr_detection\runs\final_five_no_pallet\yolo11s_final_five_loco_full_v5_cart_replay\weights\multidomain_best.pt`

## 클래스별 핵심 변화

- AI-Hub: forklift 0.8231→0.8457, palletjack 0.4758→0.5225, person 0.6499→0.6546
- Addverb: AMR 0.5399→0.5588, cart 0.1518→0.0484, person 0.6027→0.5797
- LOCO Hard: cart 0.3221→0.4809, palletjack 0.3057→0.3587, person 0.7113→0.7626
- LOCO Balanced: cart 0.3252→0.4552, forklift 0.4639→0.4955, person 0.6695→0.7452
- LOCO forklift Recall은 Hard 0.5217→0.2609, Balanced 0.6429→0.2103으로 하락

## 판단

- 세 주 평가셋(AI-Hub, Addverb, LOCO Hard) mAP@50 평균은 0.5363→0.5560으로 0.0197 상승
- v4의 Addverb Test 하락 폭 -0.0422를 v5에서 -0.0256으로 완화
- Addverb cart는 v4의 0.0193보다 회복됐지만 시작 모델 0.1518에는 미달
- LOCO cart/person 개선은 확실하지만 Addverb cart와 LOCO forklift의 성능 교환이 남아 범용 최종 모델 자동 교체는 보류
- v5는 LOCO 대응 후보 모델로 보관하고, 실제 운영 도메인 우선순위가 정해진 뒤 최종 모델을 선택하는 것이 안전
