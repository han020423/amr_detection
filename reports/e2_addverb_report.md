# E2 Addverb fine-tuning 결과

> 갱신 시각: 2026-09-10T12:08:59+09:00  
> 데이터: group 기반 누출 방지 split  
> 완료 모델: yolo11n, yolo11s

## 학습 조건

- data.yaml: `C:\Users\RND-001\prj\amr_detection\data\processed\addverb_v2_grouped\data.yaml`
- 클래스: AMR, cart, forklift, ladder, pallet, palletjack, person
- split: train 15,790 / valid 2,069 / test 1,992
- 입력 크기 / batch: 640 / 16
- 최대 epochs / early stopping patience: 30 / 10
- optimizer: AdamW, lr0=0.001, cosine decay, weight_decay=0.0005
- augmentation: HSV, translate=0.1, scale=0.5, horizontal flip=0.5, mosaic=1.0, 마지막 10 epoch mosaic 해제
- seed: 42, deterministic=True, AMP=True
- 환경: Python 3.12.14, PyTorch 2.12.0+cu130, CUDA 13.0, Ultralytics 8.4.146

첫 E2 기준선에서는 클래스 oversampling이나 class weight를 적용하지 않았다. 특히 cart 데이터 부족에 따른 Recall/AP 저하를 실제 결과로 확인한 뒤 보정 여부를 결정한다.

## 전체 test 결과

| 모델 | 완료 epoch | best epoch | Precision | Recall | mAP50 | mAP50-95 | 추론 ms/장 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| yolo11n | 30 | 24 | 0.5672 | 0.6126 | 0.5647 | 0.2420 | 0.97 |
| yolo11s | 27 | 17 | 0.5632 | 0.6228 | 0.5890 | 0.2843 | 1.97 |

## 클래스별 test 결과

### yolo11n

| 클래스 | Precision | Recall | AP50 | AP50-95 |
| --- | ---: | ---: | ---: | ---: |
| AMR | 0.4520 | 0.4916 | 0.3386 | 0.0895 |
| cart | 0.1445 | 0.0645 | 0.0248 | 0.0059 |
| forklift | 0.6352 | 0.9120 | 0.8996 | 0.4227 |
| ladder | 0.9939 | 0.9966 | 0.9950 | 0.1260 |
| pallet | 0.4014 | 0.3989 | 0.3219 | 0.2036 |
| palletjack | 0.8118 | 0.7271 | 0.8134 | 0.6261 |
| person | 0.5318 | 0.6974 | 0.5594 | 0.2199 |

### yolo11s

| 클래스 | Precision | Recall | AP50 | AP50-95 |
| --- | ---: | ---: | ---: | ---: |
| AMR | 0.5567 | 0.5888 | 0.4861 | 0.1458 |
| cart | 0.0563 | 0.0161 | 0.0094 | 0.0022 |
| forklift | 0.6361 | 0.9256 | 0.9076 | 0.4972 |
| ladder | 0.9250 | 0.9231 | 0.9173 | 0.2593 |
| pallet | 0.4922 | 0.4465 | 0.4511 | 0.2522 |
| palletjack | 0.8317 | 0.7424 | 0.8299 | 0.6341 |
| person | 0.4447 | 0.7171 | 0.5216 | 0.1994 |

## 모델 비교 판단

YOLO11s는 YOLO11n보다 test Recall이 +1.02%p, mAP50-95가 +4.23%p 높다. 프로젝트가 False Negative와 Recall을 우선하므로 현재 Addverb 기준 주력 후보는 YOLO11s다. 다만 현장 외부 데이터 검증 전이므로 최종 모델로 확정하지 않는다.

- YOLO11s 개선: AMR, forklift, pallet, palletjack, person의 Recall과 전체 mAP 향상
- YOLO11n 장점: 더 짧은 추론시간과 더 높은 ladder/cart Recall. 단, cart는 두 모델 모두 실사용 불가 수준
- 가장 큰 공통 문제: cart 극심한 미검출, pallet·AMR의 낮은 Recall, person의 낮은 Precision

## 실제 오류 분석

YOLO11s normalized confusion matrix에서 cart 정답은 거의 모두 background로 빠졌다. pallet과 AMR도 background 방향의 누락이 크며, person은 미검출과 background 오검출이 함께 나타난다. 반면 forklift와 ladder의 대각선 비율은 높아 클래스 구분 자체는 비교적 안정적이다.

ladder는 Recall/AP50은 높지만 AP50-95가 상대적으로 낮다. 이는 물체 존재는 찾더라도 bbox 위치가 엄격한 IoU 기준에서 충분히 정확하지 않다는 뜻이다. cart는 학습 bbox 자체가 매우 적으므로 단순 epoch 추가보다 데이터 추가 또는 검수된 oversampling이 먼저 필요하다.

- confusion matrix: `reports/confusion_matrix/e2_<model>_normalized.png`
- 정답/예측 비교: `reports/prediction_samples/e2/<model>/`

## 해석 기준

- 모델 선택은 mAP만 보지 않고 프로젝트 우선 지표인 Recall과 클래스별 False Negative를 함께 본다.
- test는 validation으로 best weight를 고른 뒤 한 번 평가했으며 모델 선택이나 학습에 사용하지 않았다.
- cart는 전체 Addverb bbox의 1% 미만인 희소 클래스이므로 다른 클래스보다 결과 변동이 클 수 있다.
- 다음 단계에서는 confusion matrix와 실제 실패 이미지를 확인한 뒤 데이터 보정 또는 학습 조건 변경을 결정한다.
