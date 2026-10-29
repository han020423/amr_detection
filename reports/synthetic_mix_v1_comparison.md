# Isaac Sim v1 합성 혼합 학습 비교

> 실행일: 2026-09-22  
> 동일 초기 가중치, YOLO11s, 640 px, batch 32, 10 epoch, seed 42

## 데이터 구성

| 실험 | 실사 노출 | 합성 노출 | 합성 비율 |
| --- | ---: | ---: | ---: |
| S0 | 18,756 | 0 | 0% |
| S1 | 18,756 | 2,084 | 10% |
| S2 | 18,756 | 6,252 | 25% |

- 실사 고유 이미지는 17,702장이고 기존 manifest의 재노출은 그대로 보존했다.
- 합성 학습 후보는 고유 4,215장이다. S1은 중복 없이 2,084장을 사용했다.
- S2는 4,215장을 모두 사용하고 일부를 한 번 더 노출했다(최대 2회).
- 합성 데이터는 train에만 사용했으며 AI-Hub·Addverb·LOCO validation/test는
  기존 실사 split을 고정했다.
- 각 실험의 시작점과 epoch 1~10을 AI-Hub·Addverb·LOCO Balanced validation
  mAP@50 동일 가중 평균으로 선택했다. Test는 선택 완료 후에만 평가했다.

## 선택 결과

| 실험 | 선택 checkpoint | Validation 평균 mAP@50 |
| --- | --- | ---: |
| S0 실사만 | epoch 9 | 0.6186 |
| S1 합성 10% | epoch 9 | 0.6135 |
| S2 합성 25% | 시작 모델 | 0.6118 |

S2는 학습된 어떤 checkpoint도 시작 모델을 넘지 못했다.

## 고정 실사 Test mAP@50

| 실험 | AI-Hub | Addverb | LOCO hard | LOCO balanced |
| --- | ---: | ---: | ---: | ---: |
| 시작 모델 | 0.5875 | 0.5934 | 0.4280 | 0.4576 |
| S0 선택 | 0.5903 | 0.6012 | 0.4379 | 0.4893 |
| S1 선택 | 0.5832 | 0.5752 | 0.4417 | 0.4809 |
| S2 선택 | 0.5875 | 0.5934 | 0.4280 | 0.4576 |

시작 모델 대비 증감:

| 실험 | AI-Hub | Addverb | LOCO hard | LOCO balanced |
| --- | ---: | ---: | ---: | ---: |
| S0 | +0.0027 | +0.0078 | +0.0098 | +0.0317 |
| S1 | -0.0043 | -0.0182 | +0.0137 | +0.0233 |
| S2 | +0.0000 | +0.0000 | +0.0000 | +0.0000 |

## 클래스별 핵심 관찰

- S1은 LOCO cart mAP@50을 hard `+0.032`, balanced `+0.023` 개선했다.
- 반면 S1 Addverb에서는 AMR `-0.019`, cart `-0.015`, palletjack `-0.015`,
  person `-0.039`로 하락했다.
- S1 AI-Hub cart도 `-0.031` 하락했다.
- S0는 Addverb cart `+0.045`, LOCO hard cart `+0.021`, LOCO balanced cart
  `+0.019`로 합성 없이도 더 안정적인 cart 개선을 보였다.

## 판정

- 현재 합성 데이터 10%·25% 직접 혼합은 범용 최종 모델로 **채택하지 않는다**.
- 합성 데이터가 무효한 것은 아니다. LOCO형 저시점 환경의 cart·forklift에는
  이득이 있으나, Simple Warehouse 렌더 도메인 편향이 Addverb·AI-Hub 성능을
  희생했다.
- 현 단계의 가장 안전한 후보는 S0 epoch 9이며 가중치는
  `runs/synthetic_mix_v1/yolo11s_s0_real/weights/multidomain_best.pt`다.
- 다음 실험은 합성 비율을 더 늘리는 대신 `합성 사전학습 → 실사 전용
  fine-tuning` 또는 3~5% 저비율 혼합으로 한정한다. 실제 Gemini 335L 영상이
  확보되면 그 고정 Test를 최우선 gate로 추가한다.

