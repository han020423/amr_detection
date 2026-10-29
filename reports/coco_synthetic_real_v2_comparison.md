# COCO → 합성 → 전체 실사 학습 결과

## 실험 설계

- 초기 가중치: `weights/pretrained/yolo11s.pt` (COCO 80-class)
- 합성 단계: Isaac Sim train 4,215장, 30 epoch, 640 px, AdamW, lr0 0.001
- 합성 선택: 합성 audit 645장 기준 best epoch 29
- 실사 단계: 21,860회 노출(20,806개 고유 이미지), 30 epoch,
  640 px, AdamW, lr0 0.0005
- LOCO Train 3,962장 전체 사용, LOCO Validation 207장과 Test 230장은 학습 제외
- 최종 선택: AI-Hub·Addverb·LOCO Balanced Validation mAP@50 동일 가중 평균
- 기존 실사 학습 가중치는 초기화나 중간 단계에 사용하지 않음

## 합성 단계

| 항목 | 값 |
| --- | ---: |
| 합성 best epoch | 29 |
| 합성 audit mAP@50 | 0.9698 |
| 합성 audit mAP@50-95 | 0.8379 |

합성 best를 실제 데이터에 바로 적용하면 고정 Test mAP@50은 AI-Hub 0.0041,
Addverb 0.0301, LOCO Hard 0.0151, LOCO Balanced 0.0243으로 매우 낮다.
합성 단독 모델은 배포할 수 없고 실사 fine-tuning이 필수다.

## 실사 단계 checkpoint 선택

- 선택 checkpoint: epoch 25
- Validation mAP@50: AI-Hub 0.6330, Addverb 0.6313,
  LOCO Balanced 0.6953
- 세 도메인 평균: 0.6532
- epoch 30 평균은 0.6401로, 마지막 checkpoint보다 epoch 25가 우수했다.

## 고정 Test mAP@50 비교

| 모델 | AI-Hub | Addverb | LOCO Hard | LOCO Balanced | 4개 평균 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 기존 실사 모델 | 0.5875 | 0.5934 | 0.4280 | 0.4576 | 0.5166 |
| 잘못 설계한 실사→합성→실사 | 0.6030 | 0.5852 | 0.4885 | 0.5183 | 0.5487 |
| **COCO→합성→전체 실사** | **0.6208** | **0.6191** | **0.6150** | **0.6332** | **0.6220** |

## 기존 실사 모델 대비 변화

| 평가셋 | mAP@50 변화 |
| --- | ---: |
| AI-Hub | +0.0333 |
| Addverb | +0.0257 |
| LOCO Hard | +0.1870 |
| LOCO Balanced | +0.1756 |
| 4개 평균 | +0.1054 |

## 클래스별 핵심 결과

- AI-Hub: cart 0.4823, forklift 0.8654, palletjack 0.5203, person 0.6151
- Addverb: AMR 0.4054, cart 0.2690, forklift 0.8920,
  palletjack 0.8807, person 0.6483
- LOCO Hard: cart 0.5241, forklift 0.5811, palletjack 0.5122, person 0.8427
- LOCO Balanced: cart 0.4989, forklift 0.6511, palletjack 0.5463, person 0.8367
- 가장 큰 잔여 약점은 Addverb AMR이며, 기존 실사 모델 0.5399보다 낮다.
- Addverb cart Recall은 0.1101로 낮아 운영 임계값 조정과 추가 데이터가 필요하다.

## 판정과 제한

- 요청한 `동일한 YOLO11s COCO 가중치 → 합성 → 전체 실사` 순서를 준수했다.
- 기존 후보보다 네 고정 Test 모두 개선됐으며 현재 최우선 후보로 보관한다.
- 다만 이번 개선은 합성 단계뿐 아니라 실사 학습을 30 epoch로 늘리고 학습률을
  재설정한 효과도 포함한다. 합성 데이터의 순수 기여도를 분리하려면 동일한
  COCO 가중치에서 합성 단계를 생략한 `COCO→전체 실사 30 epoch` 대조군이 필요하다.
- 실제 Gemini 335L 현장 Test가 없으므로 현재 수치는 기존 공개/보유 도메인에 대한
  결과이며 최종 현장 배포 성능을 보장하지 않는다.

## 산출물

- 합성 best:
  `runs/coco_synthetic_real_v2/yolo11s_coco_synthetic30/weights/best.pt`
- 최종 다중 도메인 best:
  `runs/final_five_no_pallet/yolo11s_coco_synth30_real30/weights/multidomain_best.pt`
- 전체 checkpoint 평가:
  `reports/coco_synthetic_real_v2_multidomain.md`
- 클래스별 Test 결과:
  `runs/final_five_no_pallet/yolo11s_coco_synth30_real30/multidomain_test_class_metrics_coco_synth30_real30.csv`
- 학습 곡선:
  `reports/figures/coco_synthetic_real_v2_training_curves.png`
