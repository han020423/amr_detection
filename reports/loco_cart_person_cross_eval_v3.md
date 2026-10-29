# LOCO cart/person 평가셋 교차 비교

| 모델 | 평가셋 | Precision | Recall | mAP@50 | mAP@50-95 | cart mAP@50 | person mAP@50 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| v1_reviewed_858 | original_test_230 | 0.7529 | 0.6394 | 0.6736 | 0.4277 | 0.4962 | 0.8511 |
| v1_reviewed_858 | balanced_test_105 | 0.6767 | 0.6524 | 0.6641 | 0.4286 | 0.4821 | 0.8461 |
| v2_full_train | original_test_230 | 0.7214 | 0.6916 | 0.7073 | 0.4389 | 0.5431 | 0.8714 |
| v2_full_train | balanced_test_105 | 0.6914 | 0.7188 | 0.6831 | 0.4321 | 0.5296 | 0.8367 |
| v3_balanced_selection | original_test_230 | 0.7214 | 0.6916 | 0.7073 | 0.4389 | 0.5431 | 0.8714 |
| v3_balanced_selection | balanced_test_105 | 0.6914 | 0.7188 | 0.6831 | 0.4321 | 0.5296 | 0.8367 |

## 분리 해석

- 같은 v2 모델의 Test 변경: mAP@50 0.7073 → 0.6831
- 같은 v3 모델의 Test 변경: mAP@50 0.7073 → 0.6831
- 기존 Test에서 v2→v3: 0.7073 → 0.7073
- Balanced Test에서 v2→v3: 0.6831 → 0.6831

Balanced Test는 촬영 그룹 비중을 완화했지만 105장으로 작아 보조 지표로 사용한다.
상세 CSV: `C:\Users\RND-001\prj\amr_detection\reports\loco_cart_person_cross_eval_v3.csv`
