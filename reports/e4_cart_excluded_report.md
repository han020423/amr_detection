# E4 cart 제외 학습 결과

> 완료 시각: 2026-09-11T15:58:20+09:00  
> 기준 모델: E3 selected_1000, 학습·평가에서 cart 제외

## 학습 조건

- 클래스: AMR, forklift, ladder, pallet, palletjack, person, stillage, small_load_carrier
- train/valid/test: 16,790 / 2,069 / 1,992
- YOLO11s, 입력 640, 최대 30 epochs, AdamW, seed 42
- 원본과 기존 E3 데이터는 수정하지 않음

## 전체 비교

| 기준 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| E3 저장 결과에서 cart만 계산 제외 | 0.6756 | 0.7601 | 0.6980 | 0.3295 |
| E4 cart 제외 재학습 | 0.7059 | 0.6814 | 0.6691 | 0.2809 |

## 클래스별 mAP@50

| 클래스 | E3 cart 계산 제외 | E4 재학습 | 증감 | E4 Recall |
| --- | ---: | ---: | ---: | ---: |
| AMR | 0.3851 | 0.4213 | +0.0362 | 0.5411 |
| forklift | 0.8521 | 0.8839 | +0.0318 | 0.8879 |
| ladder | 0.9950 | 0.9950 | +0.0000 | 1.0000 |
| pallet | 0.5944 | 0.4382 | -0.1562 | 0.3919 |
| palletjack | 0.8043 | 0.7888 | -0.0155 | 0.6118 |
| person | 0.5572 | 0.4872 | -0.0700 | 0.6560 |

## 판단

- 동일 6-class 기준 mAP@50 변화: -0.0289
- 동일 6-class 기준 Recall 변화: -0.0787
- AMR·forklift AP50은 개선됐지만 pallet·person 및 전체 Recall이 하락
- 따라서 E4 재학습 weight를 현재 최종 모델로 채택하지 않음
- 당장은 E3 selected_1000 모델에서 cart 예측만 출력 단계에서 거르는 방식이 더 우수

## 해석 기준

- 7-class E3 전체 mAP@50 0.6587과 직접 비교하지 않고 cart를 뺀 동일 6-class 평균과 비교
- cart 제외로 숫자만 상승한 효과와 재학습으로 다른 클래스가 변한 효과를 분리
- 실제 채택 여부는 AMR·person·forklift Recall과 클래스별 하락 여부를 함께 판단
- E4는 cart 반복 manifest 906개도 함께 제거했으므로 하락 원인을 cart class 삭제 하나로 단정하지 않음
