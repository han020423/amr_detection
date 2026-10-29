# E6 AI-Hub 검수 50장 seed adaptation 결과

> 완료: 2026-09-14T16:08:09+09:00  
> 목적: 최종 모델이 아닌 다음 반자동 라벨 후보 개선

## 데이터와 학습

- AI-Hub 사람 검수본: train 40장 / validation 10장
- Addverb replay: 138장, AI-Hub train 5회 반복
- 통합 train manifest: 338개 항목
- YOLO11s, 낮은 학습률 0.0002, 완료/best epoch: 9/3
- validation에는 cart와 pallet만 있어 다른 5개 클래스 성능을 의미하지 않음

## 동일 AI-Hub validation 비교

| 모델 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| 기존 Addverb E2B | 0.0000 | 0.0000 | 0.0000 | 0.0000 |
| AI-Hub seed 적응 | 0.5266 | 0.2875 | 0.2765 | 0.1669 |

## 해석 제한

- validation 10장은 모델 선택용 내부 확인이며 최종 성능 지표가 아님
- 실제 개선 여부는 학습 시퀀스와 겹치지 않는 다음 100장을 사람이 검수해 판단
- 다음 100장 후보 precision/recall이 기존 0.270/0.069보다 개선되는지가 핵심

## 다음 100장 사람 검수 결과

| 항목 | 수량 |
| --- | ---: |
| seed 모델 후보 | 312 |
| 검수 완료 박스 | 241 |
| 같은 클래스 승인 | 165 |
| 클래스 변경 | 5 |
| 후보 삭제 | 142 |
| 사람이 새로 추가 | 71 |

- 후보 strict precision: 0.529(기존 50장 0.270)
- 후보 strict recall: 0.685(기존 50장 0.069)
- seed YOLO 자체 strict precision: 0.517
- Grounding DINO 미사용
- 클래스별 후보 precision: cart 0.215, forklift 0.692, pallet 0.617, palletjack 0.000, person 0.429
- 첫 seed 학습으로 후보 품질과 누락률은 크게 개선됐지만 전체 자동 승인 기준에는 아직 미달
- cart는 confidence를 높여도 precision이 개선되지 않아 추가 사람 라벨이 필요
- palletjack·ladder·AMR은 seed 양성이 없거나 부족해 자동 후보 확장을 중단
- 상세 비교: `reports/aihub_seed_batch1_review.md`
