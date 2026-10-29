# E2B Addverb 불균형 보정 준비

> 실행 시각: 2026-09-10T14:34:49+09:00  
> 상태: validation 오류 분석 및 oversampling manifest 생성 완료, 학습 미실행

## 입력과 평가 조건

- E2 best weight: `C:\Users\RND-001\prj\amr_detection\runs\e2_addverb\yolo11s_e2_addverb\weights\best.pt`
- split: train 15,790장 / valid 2,069장 / test 1,992장
- validation 평가: confidence 0.25, IoU 0.5, image size 640
- test split은 이번 분석과 보정 결정에 사용하지 않음

## 기존 train 클래스 분포

| 클래스 | 양성 이미지 | bbox | 비율 |
| --- | ---: | ---: | ---: |
| AMR | 1,499 | 3,900 | 10.38% |
| cart | 321 | 321 | 0.85% |
| forklift | 4,815 | 7,906 | 21.04% |
| ladder | 1,580 | 1,580 | 4.20% |
| pallet | 4,253 | 9,134 | 24.31% |
| palletjack | 6,434 | 7,315 | 19.47% |
| person | 5,725 | 7,419 | 19.74% |

## YOLO11s validation 고정-threshold 오류

| 클래스 | GT | 예측 | TP | 오분류 | 미검출 | FP | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| AMR | 451 | 558 | 344 | 0 | 107 | 214 | 0.6165 | 0.7627 |
| cart | 31 | 1 | 0 | 0 | 31 | 1 | 0.0000 | 0.0000 |
| forklift | 930 | 848 | 692 | 1 | 237 | 156 | 0.8160 | 0.7441 |
| ladder | 168 | 128 | 112 | 4 | 52 | 16 | 0.8750 | 0.6667 |
| pallet | 1,390 | 1,709 | 1,195 | 0 | 195 | 514 | 0.6992 | 0.8597 |
| palletjack | 723 | 743 | 550 | 16 | 157 | 193 | 0.7402 | 0.7607 |
| person | 856 | 960 | 706 | 0 | 150 | 254 | 0.7354 | 0.8248 |

## 주요 발견

- cart: train 양성 321장이 6개 촬영 group에 포함되고, validation 31장은 2개 group에 집중됨
- cart: validation 31개 bbox를 모두 놓쳤으며 confidence 0.25 이상 cart 예측은 1개였지만 정답과 매칭되지 않음
- AMR: 어두운 이미지 FN 비율 40.0%, 일반 밝기 20.8%
- AMR: 화면 가장자리 bbox FN 비율 30.1%, 비가장자리 20.3%
- pallet: 화면 가장자리 bbox FN 비율 24.6%, 비가장자리 11.9%
- 가장 많은 클래스 오분류: GT palletjack → 예측 ladder 16건

## E2B oversampling 초안

- 새 train manifest: `C:\Users\RND-001\prj\amr_detection\data\processed\addverb_v2_balanced\train_oversampled.txt`
- 원본 train 15,790장 + 추가 노출 906회 = 총 16,696개 항목
- cart 유효 bbox 비율: 0.85% → 3.00%
- 이미지당 최대 등장 횟수: 4회
- validation/test manifest 및 원본 이미지·label 변경 없음

oversampling은 cart의 새로운 장면을 추가하지 않는다. 따라서 다음 학습에서 cart Recall이 개선되더라도 동일 장면 암기 여부를 validation 실패 이미지로 함께 확인해야 한다.

## 실패 원인 해석 범위

- bbox 면적, 영상 평균 밝기, 화면 가장자리 접촉 여부는 CSV로 자동 집계함
- 가림, 잘못된 라벨, 물체 형태의 모호함은 bbox 정보만으로 단정하지 않고 시각 검수 대상으로 유지함
- cart·AMR·pallet validation 실패 시각화 30장 생성

## 생성물

- `reports/e2b_validation_class_summary.csv`
- `reports/e2b_validation_gt_errors.csv`
- `reports/e2b_validation_false_positives.csv`
- `reports/e2b_validation_condition_summary.csv`
- `reports/e2b_train_distribution_before_after.csv`
- `reports/e2b_cart_oversampling_manifest.csv`
- `reports/prediction_samples/e2b_validation/`
- `data/processed/addverb_v2_balanced/data.yaml`

## 다음 판단

이 단계에서는 학습을 시작하지 않았다. 시각화에서 annotation 오류나 동일 장면 편중을 확인한 뒤 E2B 학습 여부를 결정한다. PROJECT_PLAN의 E3(LOCO+Addverb 통합)는 별도 후속 단계로 유지한다.
