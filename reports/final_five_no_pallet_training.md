# 팔레트 제외 5-class 모델 학습 결과

> 완료: 2026-09-16T13:41:30+09:00  
> 검수 완료 데이터만 사용, 미검수 Batch2 제외

## 학습 조건

- 클래스: AMR, cart, forklift, palletjack, person
- 학습 항목: 2,218개
- YOLO11s, 640 px, batch 16, AdamW, lr0 0.0005
- 완료/best epoch: 30/24
- 팔레트 bbox만 삭제하고 팔레트-only 이미지는 배경으로 유지

## 평가 결과

| 평가 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| aihub_expanded_val | 0.8919 | 0.5890 | 0.7049 | 0.4559 |
| aihub_expanded_test | 0.6083 | 0.5499 | 0.5277 | 0.3515 |
| addverb_test | 0.6451 | 0.4779 | 0.4773 | 0.2022 |
| loco_test | 0.5868 | 0.3918 | 0.3901 | 0.1853 |

## 기존 Seed v2와 동일 비팔레트 클래스 mAP@50 비교

| 평가 | 기존 6-class의 비팔레트 평균 | 신규 5-class | 변화 |
| --- | ---: | ---: | ---: |
| aihub_expanded_test | 0.5521 | 0.5277 | -0.0244 |
| addverb_test | 0.4674 | 0.4773 | +0.0099 |
| loco_test | 0.3476 | 0.3901 | +0.0425 |

## 해석 제한

- AI-Hub Test에는 AMR 양성이 없어 AMR은 Addverb 결과로 판단
- LOCO는 forklift·palletjack만 공정하게 평가 가능
- 전체 mAP 평균은 클래스 수가 달라 기존 6-class 전체 mAP와 직접 비교하지 않음
