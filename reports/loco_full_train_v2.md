# LOCO 전체 Train 확장본 v2

## 구성

- Train: 3,962장
- Validation: 207장
- Test: 230장
- 이전 수동 검수: 1,295장
- 신규 수동 검수: 1,243장
- 감사 통과 고신뢰 자동 라벨: 60장
- 감사 통과 후보 없음 이미지: 1,801장

## Train 클래스별 annotation

| 클래스 | 수량 |
| --- | ---: |
| AMR | 0 |
| cart | 3,017 |
| forklift | 370 |
| palletjack | 1,952 |
| person | 1,221 |

- Validation/Test는 이전 사람 검수본을 그대로 유지함
- 자동 라벨은 Train에만 포함함
- 원본 LOCO 데이터는 수정하지 않음
- data.yaml: `C:\Users\RND-001\prj\amr_detection\data\processed\final_five_class\loco_full_train_v2\data.yaml`
- 통계 CSV: `C:\Users\RND-001\prj\amr_detection\reports\loco_full_train_v2_class_statistics.csv`
