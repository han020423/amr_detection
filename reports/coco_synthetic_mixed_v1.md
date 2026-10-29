# COCO→실사+합성 동시 혼합 학습 비교

## 실험 조건

- Train: 실사 22,305회 노출 + 합성 4,860장 = 27,165회 노출
- 합성 5,000장 생성 작업 중 변환·품질 필터를 통과한 4,860장 사용(기존 합성 train 4,215 + 품질점검 audit 645). 합성은 Validation/Test에 넣지 않음
- 세 경로 모두 COCO YOLO11s 초기 가중치. 혼합 경로의 실사 분할·30 epoch·batch 32·640 px·AdamW·seed 42는 직접 경로와 동일
- epoch는 세 실사 Validation mAP@50의 동일 가중 평균으로 선택한 뒤 고정 Test 평가
- 선택 epoch: 직접 25, 합성 선행학습 28, 혼합 23

## 고정 실사 Test

| 데이터셋 | 직접 mAP@50 | 합성 선행학습 mAP@50 | 동시 혼합 mAP@50 | 혼합−직접 | 직접 mAP@50-95 | 혼합 mAP@50-95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| aihub | 0.6351 | 0.6152 | 0.6818 | +0.0467 | 0.3954 | 0.4041 |
| addverb | 0.6370 | 0.5503 | 0.6645 | +0.0275 | 0.3216 | 0.3147 |
| loco | 0.7069 | 0.6632 | 0.7099 | +0.0030 | 0.4080 | 0.4071 |

## 클래스별 실사 Test mAP@50

| 데이터셋 | 클래스 | 직접 | 혼합 | 차이 |
| --- | --- | ---: | ---: | ---: |
| aihub | cart | 0.4891 | 0.5194 | +0.0303 |
| aihub | forklift | 0.8169 | 0.8548 | +0.0379 |
| aihub | palletjack | 0.5597 | 0.6588 | +0.0991 |
| aihub | person | 0.6747 | 0.6942 | +0.0195 |
| addverb | AMR | 0.3259 | 0.4770 | +0.1510 |
| addverb | cart | 0.5040 | 0.5494 | +0.0454 |
| addverb | forklift | 0.8718 | 0.8887 | +0.0170 |
| addverb | palletjack | 0.8041 | 0.8439 | +0.0398 |
| addverb | person | 0.6792 | 0.5635 | -0.1158 |
| loco | cart | 0.6782 | 0.6868 | +0.0087 |
| loco | forklift | 0.7179 | 0.7064 | -0.0114 |
| loco | palletjack | 0.6140 | 0.6151 | +0.0011 |
| loco | person | 0.8176 | 0.8312 | +0.0136 |

## 해석 제한

- 동일 epoch지만 혼합 경로는 epoch당 4,860장을 더 보므로 학습 step·계산량도 늘어난다. 개선되어도 합성 자체의 효과와 추가 계산량의 효과를 완전히 분리할 수 없다.
- 한 seed만 비교했다. 실사 Test를 여러 실험에 반복 사용했으므로 작은 차이는 확정적 일반화 개선으로 보지 않는다.
- 합성 품질점검 audit 645장은 독립 성능 측정용이 아니며 이 실험에서는 Train에만 사용했다.
- AI-Hub에는 AMR 정답이 없고 현장 촬영 데이터도 없다. AMR 및 실제 현장 성능은 별도로 판단해야 한다.

## 재현 경로

- 혼합 데이터 설정: `C:\Users\RND-001\prj\amr_detection\data\processed\final_five_coco_synthetic_mixed_v1\data.yaml`
- 학습 요약: `C:\Users\RND-001\prj\amr_detection\runs\coco_synthetic_mixed_v1\yolo11s_coco_real_synthetic30\fair_summary.json`
