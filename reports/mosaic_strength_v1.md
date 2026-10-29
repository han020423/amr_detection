# Mosaic 강도 대조 실험

- 데이터: 기존 최고 모델의 실사+합성 통합본. Train 27,165회 노출(고유 26,111장).
- seed 43의 COCO YOLO11s, 640px, 30 epoch, batch32. 확률 0.5와 0.2만 변경하고 나머지 조건은 동일.
- 기존 seed 42 최고 모델은 참고 결과로 표시하며, Mosaic 효과는 같은 seed 43의 두 모델을 비교해 판단.
- 세 실사 Validation mAP@50 평균으로 각각 checkpoint를 선택한 뒤 고정 Test 평가.
- 기존 300장/150장 검수본 및 장면 재배분본은 사용하지 않음.

| Test | 기존 seed42 | Mosaic 0.5 seed43 | Mosaic 0.2 seed43 | 0.2−0.5 |
| --- | ---: | ---: | ---: | ---: |
| aihub | 0.6818 | 0.6574 | 0.6391 | -0.0183 |
| addverb | 0.6645 | 0.6592 | 0.5548 | -0.1044 |
| loco | 0.7099 | 0.6959 | 0.7104 | +0.0145 |

| Test | 클래스 | 기존 seed42 | Mosaic 0.5 seed43 | Mosaic 0.2 seed43 |
| --- | --- | ---: | ---: | ---: |
| aihub | cart | 0.5194 | 0.4747 | 0.4393 |
| aihub | forklift | 0.8548 | 0.8679 | 0.8142 |
| aihub | palletjack | 0.6588 | 0.6217 | 0.6080 |
| aihub | person | 0.6942 | 0.6652 | 0.6948 |
| addverb | AMR | 0.4770 | 0.4972 | 0.4438 |
| addverb | cart | 0.5494 | 0.5914 | 0.0083 |
| addverb | forklift | 0.8887 | 0.8762 | 0.8733 |
| addverb | palletjack | 0.8439 | 0.8130 | 0.8156 |
| addverb | person | 0.5635 | 0.5180 | 0.6327 |
| loco | cart | 0.6868 | 0.6890 | 0.6660 |
| loco | forklift | 0.7064 | 0.7150 | 0.7492 |
| loco | palletjack | 0.6151 | 0.5802 | 0.6242 |
| loco | person | 0.8312 | 0.7996 | 0.8025 |

## 선택 및 해석

- prior_seed42: 선택 epoch 23, Validation 평균 0.6659, 가중치 `C:\Users\RND-001\prj\amr_detection\runs\coco_synthetic_mixed_v1\yolo11s_coco_real_synthetic30\weights\epoch22.pt`.
- control: 선택 epoch 21, Validation 평균 0.6586, 가중치 `C:\Users\RND-001\prj\amr_detection\runs\mosaic_strength_v1\yolo11s_mosaic50_seed43_30\weights\epoch20.pt`.
- weak: 선택 epoch 27, Validation 평균 0.6730, 가중치 `C:\Users\RND-001\prj\amr_detection\runs\mosaic_strength_v1\yolo11s_mosaic20_seed43_30\weights\epoch26.pt`.
- Mosaic 약화에 따른 Validation 평균 변화: +0.0144.
- seed 43 한 쌍의 비교다. 기존 seed 42와 seed 43의 차이만으로 무작위 변동의 전체 범위를 추정할 수는 없다.
- Test는 과거 실험에도 반복 사용됐으며, 현장 AMR 카메라의 독립 평가셋은 없다.
- 입력 무결성/구성: `C:\Users\RND-001\prj\amr_detection\runs\mosaic_strength_v1\preflight.json`
- 클래스별 지표 CSV: `C:\Users\RND-001\prj\amr_detection\reports\mosaic_strength_v1_metrics.csv`
