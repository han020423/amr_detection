# E0 COCO 사전학습 모델 기준선

> 실행 시각: 2026-09-10T10:23:45+09:00  
> 상태: YOLO11n/YOLO11s 추론 완료, 학습 미실행

## 실행 목적과 조건

E0는 모델을 학습시키는 단계가 아니라 GPU 환경, 이미지 입력, bbox 출력, 결과 저장이 정상 동작하는지 확인하는 단계다. 누출 방지 처리된 Addverb test split에서 클래스 균형 표본을 고르고 두 모델에 완전히 같은 이미지를 입력했다.

- test manifest: `C:\Users\RND-001\prj\amr_detection\data\processed\addverb_v2_grouped\test.txt`
- 전체 test 이미지: 1,992장
- 추론 표본: 60장 (seed=42)
- 입력 크기: 640px
- confidence / NMS IoU: 0.25 / 0.7
- batch: 1
- device: NVIDIA GeForce RTX 5070 Ti (CUDA)
- Python / PyTorch / CUDA build: 3.12.14 / 2.12.0+cu130 / 13.0
- Ultralytics: 8.4.146

## 표본의 Addverb 정답 분포

| 클래스 | bbox | 포함 이미지 |
| --- | ---: | ---: |
| AMR | 20 | 14 |
| cart | 9 | 9 |
| forklift | 31 | 28 |
| ladder | 18 | 18 |
| pallet | 49 | 27 |
| palletjack | 18 | 17 |
| person | 37 | 18 |

## 모델별 실행 결과

속도는 모델별 CUDA warm-up 5회를 제외한 batch 1 결과다. FPS는 모델의 순수 inference 시간으로 계산했으므로 파일 읽기·전처리·후처리를 포함한 실제 시스템 FPS와는 다르다.

| 모델 | 파라미터 | 전처리 ms | 추론 ms | 후처리 ms | 추론 FPS | 전체 예측 bbox |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| yolo11n | 2,624,080 | 0.84 | 5.86 | 0.89 | 170.70 | 68 |
| yolo11s | 9,458,752 | 0.84 | 6.12 | 0.86 | 163.38 | 63 |

이번 60장 실행에서 두 모델의 평균 추론시간 차이는 4.5%였다. 짧은 GPU 표본 측정은 실행 순서와 시스템 부하의 영향을 받으므로, 이 값만으로 모델 속도 서열을 확정하지 않는다.

### COCO 예측 클래스 분포

- **yolo11n**: person: 43, car: 13, traffic light: 4, bus: 2, suitcase: 2, backpack: 1, airplane: 1, bicycle: 1, truck: 1
- **yolo11s**: person: 50, bus: 3, car: 3, traffic light: 1, bench: 1, skateboard: 1, airplane: 1, suitcase: 1, truck: 1, chair: 1

### person 한정 IoU 0.5 비교

Addverb와 COCO에서 이름과 의미가 직접 일치하는 person에만 정답-예측 bbox를 일대일 대응했다. 이는 60장 표본의 간이 진단이며 정식 validation 지표가 아니다.

| 모델 | TP | FP | FN | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| yolo11n | 29 | 14 | 8 | 0.674 | 0.784 |
| yolo11s | 33 | 17 | 4 | 0.660 | 0.892 |

## 해석

- COCO 사전학습 모델은 폐쇄형 80-class detector이므로 Addverb의 AMR, cart, forklift, ladder, pallet, palletjack이라는 프로젝트 클래스명을 출력할 수 없다. 비슷하게 보이는 물체를 truck, car, bench 등으로 검출해도 정답 클래스로 임의 변환하지 않았다.
- 따라서 E0의 전체 예측 bbox 수는 7-class 정확도를 뜻하지 않는다. 이 단계에서 확인 가능한 것은 추론 파이프라인, 속도, 범용 객체의 정성적 검출 양상과 person의 제한적 성능이다.
- 프로젝트 7개 클래스의 Precision/Recall/mAP는 Addverb로 fine-tuning한 E2 이후에만 올바르게 평가할 수 있다.
- 본 실행에서는 optimizer, epoch, weight update를 사용하지 않았으며 원본 및 processed 데이터도 수정하지 않았다.

## 생성물

- `reports/e0_sample_manifest.csv`: 두 모델에 공통으로 사용한 표본
- `reports/e0_image_results.csv`: 이미지별 속도 및 검출 요약
- `reports/e0_predictions.csv`: 예측 bbox 전체
- `reports/experiment_results.csv`: 모델별 기준선 요약
- `reports/e0_pretrained_baseline/<model>/`: 예측 시각화
