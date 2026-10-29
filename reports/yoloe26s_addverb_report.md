# YOLOE-26S Addverb test 결과

> 실행 시각: 2026-09-10T13:50:46+09:00  
> 상태: text-prompt zero-shot inference 완료, YOLOE 학습 미실행

## 조건

- test: `addverb_v2_grouped/test.txt` 전체 1,992장
- YOLOE weight: `C:\Users\RND-001\prj\amr_detection\weights\pretrained\yoloe-26s-seg.pt`
- 입력 크기 / batch: 640 / 16
- AP용 confidence / NMS IoU: 0.001 / 0.7
- 고정 Precision·Recall: confidence 0.25, IoU 0.5
- metric: bbox-only 101-point interpolation; segmentation mask 미평가
- 환경: Python 3.12.14, PyTorch 2.12.0+cu130, CUDA 13.0, Ultralytics 8.4.146

YOLOE 공식 checkpoint는 segmentation 모델이지만 Addverb는 bbox annotation만 제공한다. 따라서 mask를 요구하는 공식 segmentation validator 대신 동일 class_id의 box를 직접 매칭했다. 비교용 fine-tuned YOLO11s도 같은 코드로 재평가했다.

## Text prompt

| Addverb 클래스 | YOLOE prompt |
| --- | --- |
| AMR | autonomous mobile robot |
| cart | warehouse cart |
| forklift | forklift |
| ladder | ladder |
| pallet | wooden pallet |
| palletjack | pallet jack |
| person | person |

## 동일 evaluator 비교

| 모델 | 학습 | Precision@0.25 | Recall@0.25 | mAP50 | mAP50-95 | 추론 ms/장 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| yoloe-26s | X | 0.2151 | 0.3040 | 0.3055 | 0.1055 | 2.54 |
| yolo11s-finetuned | O | 0.5957 | 0.5789 | 0.5983 | 0.2692 | 1.64 |

## YOLOE 세대 비교

| 모델 | Precision@0.25 | Recall@0.25 | mAP50 | mAP50-95 | 추론 ms/장 |
| --- | ---: | ---: | ---: | ---: | ---: |
| yoloe-11s | 0.2517 | 0.2788 | 0.2749 | 0.0906 | 2.35 |
| yoloe-26s | 0.2151 | 0.3040 | 0.3055 | 0.1055 | 2.54 |

26S는 11S보다 macro Recall이 +2.52%p, mAP50-95가 +1.48%p 변했다.

## 클래스별 YOLOE 결과

| 클래스 | GT bbox | 예측@0.25 | Precision | Recall | AP50 | AP50-95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| AMR | 535 | 268 | 0.0448 | 0.0224 | 0.0195 | 0.0052 |
| cart | 62 | 235 | 0.0383 | 0.1452 | 0.0348 | 0.0106 |
| forklift | 1035 | 219 | 0.1507 | 0.0319 | 0.0686 | 0.0312 |
| ladder | 294 | 368 | 0.7962 | 0.9966 | 0.9945 | 0.2380 |
| pallet | 990 | 0 | 0.0000 | 0.0000 | 0.1877 | 0.0881 |
| palletjack | 872 | 2 | 0.0000 | 0.0000 | 0.0081 | 0.0018 |
| person | 965 | 1890 | 0.4757 | 0.9316 | 0.8255 | 0.3633 |

## 해석

동일 평가기에서 fine-tuned YOLO11s는 zero-shot YOLOE보다 macro Recall이 27.50%p, mAP50-95가 16.38%p 높았다.

- YOLOE는 사용자 입력 단어를 바꿔 즉시 새 대상을 시험할 수 있다는 장점이 있지만, 현장 용어와 촬영 시점·거리·가림에 대한 보장은 없다.
- AMR·pallet jack처럼 일반 공개 데이터에서 표현이 일정하지 않은 물류 객체는 텍스트 prompt만으로 안정적인 안전 탐지를 기대하기 어렵다.
- YOLOE 결과를 pseudo-label Ground Truth로 사용하지 않았다. 향후에는 사용자 등록 후보를 찾거나 라벨링 보조용으로 활용하는 편이 적합하다.
- AMR 주행 안전 모델은 현재처럼 검수된 현장 클래스 fine-tuning 결과를 기본으로 유지해야 한다.

## 생성물

- `reports/yoloe26s_addverb_class_results.csv`: 클래스별 지표
- `reports/yoloe26s_addverb_error_images.csv`: 이미지·클래스별 TP/FP/FN
- `reports/confusion_matrix/yoloe26s_addverb_normalized.png`: 고정 threshold confusion matrix
- `reports/prediction_samples/yoloe26s_addverb/`: 오류 시각화 20장 (GT 초록, 예측 빨강)
- `reports/yoloe_model_comparison.csv`: YOLOE-11S/26S 동일 조건 비교
