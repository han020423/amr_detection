# LOCO 촬영 그룹 균형 평가 데이터셋 v3

## 구성

| split | 이미지 | 촬영 그룹 | 빈 라벨 | cart | person |
| --- | ---: | ---: | ---: | ---: | ---: |
| train | 3,962 | 24 | 2,010 | 3,017 | 1,221 |
| valid | 133 | 7 | 30 | 109 | 102 |
| test | 105 | 6 | 34 | 71 | 96 |

- Train은 v2와 동일한 3,962장
- Validation/Test는 수동검수 annotation만 사용
- 모델 예측값을 보지 않고 촬영 순서 기준 균등 간격 선별
- split 간 촬영 그룹 중복 0건
- 원본 및 기존 정제본 수정 없음
- data.yaml: `C:\Users\RND-001\prj\amr_detection\data\processed\final_five_class\loco_balanced_eval_v3\data.yaml`
- 그룹 선별표: `C:\Users\RND-001\prj\amr_detection\reports\loco_balanced_eval_v3_groups.csv`
