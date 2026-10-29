# 팔레트 제외 5-class 모델 학습 결과

> 완료: 2026-09-17T17:32:32+09:00  
> 검수 완료 데이터만 사용, 미검수 데이터 제외

## 학습 조건

- 클래스: AMR, cart, forklift, palletjack, person
- 학습 항목: 18,756개
- YOLO11s, 640 px, batch 32, AdamW, lr0 5e-05
- 완료/best epoch: 10/7
- 팔레트 bbox만 삭제하고 팔레트-only 이미지는 배경으로 유지

## 평가 결과

| 평가 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| aihub_legacy_test130 | 0.7298 | 0.5604 | 0.6131 | 0.4004 |
| aihub_expanded_val | 0.7393 | 0.5980 | 0.6666 | 0.4406 |
| aihub_expanded_test | 0.7229 | 0.5535 | 0.5847 | 0.3849 |
| addverb_test | 0.6689 | 0.6007 | 0.5773 | 0.3067 |
| loco_test | 0.4781 | 0.3388 | 0.3230 | 0.1554 |

## 기존 Seed v2와 동일 비팔레트 클래스 mAP@50 비교

| 평가 | 기존 6-class의 비팔레트 평균 | 신규 5-class | 변화 |
| --- | ---: | ---: | ---: |
| aihub_expanded_test | 0.5521 | 0.5847 | +0.0327 |
| addverb_test | 0.4674 | 0.5773 | +0.1100 |
| loco_test | 0.3476 | 0.3230 | -0.0246 |

## 해석 제한

- AI-Hub Test에는 AMR 양성이 없어 AMR은 Addverb 결과로 판단
- LOCO는 forklift·palletjack만 공정하게 평가 가능
- 전체 mAP 평균은 클래스 수가 달라 기존 6-class 전체 mAP와 직접 비교하지 않음
