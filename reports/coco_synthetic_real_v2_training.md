# 팔레트 제외 5-class 모델 학습 결과

> 완료: 2026-09-23T10:40:35+09:00  
> 검수 완료 데이터만 사용, 미검수 데이터 제외

## 학습 조건

- 클래스: AMR, cart, forklift, palletjack, person
- 학습 항목: 21,860개
- YOLO11s, 640 px, batch 32, AdamW, lr0 0.0005
- 완료/best epoch: 30/27
- 팔레트 bbox만 삭제하고 팔레트-only 이미지는 배경으로 유지

## 평가 결과

| 평가 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| aihub_expanded_val | 0.7712 | 0.5549 | 0.6440 | 0.4303 |
| aihub_expanded_test | 0.6367 | 0.6307 | 0.6253 | 0.4048 |
| addverb_test | 0.7771 | 0.5487 | 0.5531 | 0.2860 |
| loco_test | 0.6610 | 0.4563 | 0.4833 | 0.2634 |

## 기존 Seed v2와 동일 비팔레트 클래스 mAP@50 비교

| 평가 | 기존 6-class의 비팔레트 평균 | 신규 5-class | 변화 |
| --- | ---: | ---: | ---: |
| aihub_expanded_test | 0.5521 | 0.6253 | +0.0732 |
| addverb_test | 0.4674 | 0.5531 | +0.0857 |
| loco_test | 0.3476 | 0.4833 | +0.1357 |

## 해석 제한

- AI-Hub Test에는 AMR 양성이 없어 AMR은 Addverb 결과로 판단
- LOCO는 forklift·palletjack만 공정하게 평가 가능
- 전체 mAP 평균은 클래스 수가 달라 기존 6-class 전체 mAP와 직접 비교하지 않음
