# 최종 6-class Seed v1 학습 결과

> 완료: 2026-09-15T15:56:27+09:00  
> 목적: AI-Hub 전체 자동 라벨 후보 생성, 최종 배포 모델 아님

## 학습 조건

- 초기 가중치: AI-Hub Seed v5, 이름 기반으로 7-class → 6-class head 변환
- 학습 항목: 1,808개
- YOLO11s, 640 px, batch 16, AdamW, lr0 0.0002
- 완료/best epoch: 17/9
- pallet 편향 완화를 위한 완만한 역빈도 class weight power 0.3

## 데이터셋별 독립 평가

| 평가 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| aihub_valid | 0.7249 | 0.4865 | 0.4879 | 0.3197 |
| aihub_test | 0.4099 | 0.1665 | 0.2344 | 0.1192 |
| addverb_valid | 0.6331 | 0.5798 | 0.6077 | 0.3635 |
| addverb_test | 0.5876 | 0.5288 | 0.5184 | 0.2318 |
| loco_valid | 0.3324 | 0.2457 | 0.2328 | 0.0886 |
| loco_test | 0.4114 | 0.3127 | 0.2838 | 0.1166 |

## 기존 AI-Hub Seed v5와 비교

| 모델 | AI-Hub Test Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| 기존 7-class Seed v5 | 0.3549 | 0.2936 | 0.1767 | 0.0713 |
| 최종 6-class Seed v1 | 0.4099 | 0.1665 | 0.2344 | 0.1192 |

- Test mAP@50은 0.0577, mAP@50-95는 0.0479 상승
- Precision은 0.0550 상승했지만 Recall은 0.1271 하락
- 자동 라벨링에서는 낮은 confidence 후보도 저장해 사람이 누락 여부를 확인해야 함
- AI-Hub Test 클래스별 mAP@50: cart 0.0838, forklift 0.1650, pallet 0.5768, palletjack 0.1990, person 0.1475

## 해석 제한

- AI-Hub validation/test는 각각 30장이라 최종 성능을 확정할 수 없음
- LOCO에는 AMR·cart·person 정답이 없으므로 세 클래스 성능 평가에 사용하지 않음
- 다음 단계에서 새 AI-Hub 이미지 후보를 사람이 검수해 실제 자동 라벨 precision/recall을 확인해야 함
