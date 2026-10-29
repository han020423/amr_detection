# SORDI-only 4-class YOLO11s 성능

> 완료: 2026-09-18T09:06:30+09:00  
> 합성 SORDI Industrial Scene 01 외 학습 이미지 미사용

## 조건

- 클래스: dolly, jack, electrical_jack, forklift
- split 이미지: train 36,261 / val 4,552 / test 5,455
- split group: 연속 번호 100장 단위, seed 42
- YOLO11s, 640px, batch 32, AdamW, lr0 0.001
- 완료/best epoch: 15/15
- trolley와 tugger_cart는 annotation 0개라 제외

## 전체 성능

| 평가 | Precision | Recall | mAP@50 | mAP@50-95 | 추론 ms/img |
| --- | ---: | ---: | ---: | ---: | ---: |
| sordi_test_all | 0.9331 | 0.8180 | 0.8876 | 0.7688 | 1.06 |
| sordi_test_dr1 | 0.9400 | 0.8141 | 0.8874 | 0.7727 | 1.26 |
| sordi_test_dr2 | 0.9310 | 0.8201 | 0.8877 | 0.7681 | 1.07 |

## 클래스별 test_all

| 클래스 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| dolly | 0.9218 | 0.7522 | 0.8420 | 0.6812 |
| jack | 0.9112 | 0.7989 | 0.8764 | 0.7448 |
| electrical_jack | 0.9368 | 0.8186 | 0.8862 | 0.7754 |
| forklift | 0.9627 | 0.9023 | 0.9455 | 0.8737 |

## 해석 제한

- 이 점수는 합성 SORDI test에 대한 in-domain 성능이다.
- 실사 창고 성능은 실사 test set에서 별도로 평가해야 한다.
- 다른 32개 SORDI 클래스는 비대상으로 처리했다.
