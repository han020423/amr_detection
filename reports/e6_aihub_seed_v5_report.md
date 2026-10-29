# E6 AI-Hub yolo11s_aihub_seed_v5 domain adaptation 결과

> 완료: 2026-09-15T15:04:34+09:00  
> 목적: 최종 모델이 아닌 다음 반자동 라벨 후보 개선

## 데이터와 학습

- AI-Hub validation/test: 30/30장
- 통합 train manifest: 1308개 항목
- YOLO11s, 낮은 학습률 0.0002, 완료/best epoch: 25/23
- 검수본에 없는 클래스는 평가할 수 있으나 0점으로 임의 해석하지 않음

## 동일 AI-Hub validation 비교

| 모델 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| 기존 Addverb E2B | 0.2138 | 0.0549 | 0.0588 | 0.0359 |
| AI-Hub seed 적응 | 0.8196 | 0.4572 | 0.4985 | 0.3013 |

## 고정 test 비교

| 모델 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| 기존 Addverb E2B | 0.2061 | 0.2000 | 0.0142 | 0.0100 |
| AI-Hub seed 적응 | 0.3549 | 0.2936 | 0.1767 | 0.0713 |

## 해석 제한

- 작은 seed validation은 모델 선택용 내부 확인이며 최종 성능 지표가 아님
- 실제 자동 라벨 개선 여부는 학습 시퀀스에서 새로 뽑은 다음 batch를 사람이 검수해 판단
- 기존 검수 후보 precision/recall 0.529/0.685보다 개선되는지가 핵심
