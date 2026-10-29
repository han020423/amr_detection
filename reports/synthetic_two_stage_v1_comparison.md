# 합성 사전학습 + 전체 LOCO 실데이터 미세학습 결과

> **정정:** 이 실험은 기존 실사 모델에서 시작했기 때문에 진정한 합성
> 사전학습 실험이 아니다. 정확한 명칭은 `기존 실사→합성 중간학습→전체 실사`이며,
> 합성 사전학습 효과 판단에는 사용하지 않는다. 올바른 COCO→합성→실사 결과는
> `reports/coco_synthetic_real_v2_comparison.md`를 기준으로 한다.

## 데이터와 학습 순서

- 클래스: `AMR`, `cart`, `forklift`, `palletjack`, `person`
- 합성 데이터: train 4,215장, audit 645장
- 실데이터 학습: 21,860회 노출, 20,806개 고유 이미지
- LOCO Train: 3,962장 전체 사용
  - 수동 검수 Train 2,101장(기존 858장 + 신규 1,243장)
  - 고신뢰 자동 라벨 검수 60장
  - 객체 없음 검수 1,801장
- LOCO 전체 수동 검수본은 Validation/Test를 포함해 2,538장
- LOCO Validation 207장과 Test 230장은 학습에서 제외
- 학습 순서: 기존 실사 모델 → 합성 5 epoch → 실데이터 10 epoch
- 최종 선택: AI-Hub·Addverb·LOCO Balanced Validation mAP@50 평균이 가장 높은
  실데이터 fine-tuning epoch 3

## 고정 Test mAP@50 비교

| 모델 | AI-Hub | Addverb | LOCO Hard | LOCO Balanced | 4개 평균 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 기존 실사 모델 | 0.5875 | 0.5934 | 0.4280 | 0.4576 | 0.5166 |
| 합성 사전학습 직후 | 0.3394 | 0.4223 | 0.2493 | 0.2635 | 0.3186 |
| 전체 LOCO 실사만 fine-tuning v4 | 0.6027 | 0.5513 | 0.5115 | 0.5059 | 0.5429 |
| 합성→전체 LOCO 실사, epoch 3 | **0.6030** | **0.5852** | **0.4885** | **0.5183** | **0.5487** |

## 기존 실사 모델 대비 변화

| 평가셋 | mAP@50 변화 |
| --- | ---: |
| AI-Hub | +0.0154 |
| Addverb | -0.0083 |
| LOCO Hard | +0.0605 |
| LOCO Balanced | +0.0608 |
| 4개 평균 | +0.0321 |

## 합성 없이 전체 LOCO를 학습한 v4 대비 변화

| 평가셋 | mAP@50 변화 |
| --- | ---: |
| AI-Hub | +0.0003 |
| Addverb | +0.0339 |
| LOCO Hard | -0.0230 |
| LOCO Balanced | +0.0124 |
| 4개 평균 | +0.0059 |

## 클래스별 핵심 변화

- 기존 실사 모델 대비 LOCO Hard cart는 0.3221→0.4579, forklift는
  0.3729→0.4466, person은 0.7113→0.7665로 개선됐다.
- LOCO Balanced cart는 0.3252→0.4373, forklift는 0.4639→0.5714,
  person은 0.6695→0.7365로 개선됐다.
- Addverb cart는 0.1518→0.1978로 개선됐지만 AMR은 0.5399→0.4987,
  forklift는 0.8762→0.8489로 하락했다.
- LOCO palletjack은 Hard 0.3057→0.2831, Balanced 0.3716→0.3281로 하락했다.

## 판정

- 합성 데이터만 학습하면 실제 도메인 성능이 크게 하락하므로 합성 전용 모델은
  배포하지 않는다.
- 합성 사전학습 뒤 전체 LOCO를 포함한 실데이터로 짧게 fine-tuning하는 방식은
  직접 혼합 학습보다 안정적이며, 기존 실사 모델 대비 4개 테스트 평균을 0.0321
  높였다.
- 합성 없이 전체 LOCO만 학습한 v4보다도 4개 평균이 0.0059 높아 사전학습의
  소폭 이득이 확인됐다. 다만 LOCO Hard와 palletjack은 v4 또는 기존 모델보다
  일부 낮아 범용 최종 모델 자동 교체는 보류한다.
- 현재 최종 후보는 `multidomain_best.pt`이며, 다음 단계는 실제 Gemini 335L
  영상이 확보되는 즉시 카메라 도메인 Test를 추가하고 AMR·palletjack 중심의
  오류 분석을 수행하는 것이다.

## 산출물

- 합성 사전학습 가중치:
  `runs/synthetic_two_stage_v1/yolo11s_synthetic_pretrain/weights/best.pt`
- 최종 후보 가중치:
  `runs/final_five_no_pallet/yolo11s_synthpre_loco_full_v1/weights/multidomain_best.pt`
- 세부 다중 도메인 평가:
  `reports/synthetic_two_stage_v1_multidomain.md`
- 클래스별 결과:
  `runs/final_five_no_pallet/yolo11s_synthpre_loco_full_v1/multidomain_test_class_metrics_synthpre_loco_full_v1.csv`
