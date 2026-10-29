# 실사 장면 노출 균형 실험

- 기준 모델과 동일: COCO YOLO11s, 640px, 30 epoch, batch 32, seed 42, 합성 4,860장, 실사 22,305회 노출, 평가 분할.
- 차이: Addverb의 중복/흔한 파생 장면 700회 노출을 Addverb AMR·cart 장면에 재배분. 이미지·라벨 원본 불변.
- 정확 동일 경로 재노출 제거 390회, 비희소 Addverb 파생 이미지 축소 310회.
- 이전 300장/150장 CVAT 검수 라벨은 이 실험에 미반영.
- 기준 선택 epoch 23, 새 모델 선택 epoch 29: 세 실사 Validation mAP@50 평균 기준.

| 도메인 | 기준 Val mAP@50 | 신규 Val mAP@50 | 기준 Test mAP@50 | 신규 Test mAP@50 |
| --- | ---: | ---: | ---: | ---: |
| aihub | 0.6824 | 0.7155 | 0.6818 | 0.6637 |
| addverb | 0.6524 | 0.6499 | 0.6645 | 0.6297 |
| loco | 0.6628 | 0.6794 | 0.7099 | 0.7157 |

| 도메인 | 클래스 | 기준 Test mAP@50 | 신규 Test mAP@50 |
| --- | --- | ---: | ---: |
| aihub | cart | 0.5194 | 0.5297 |
| aihub | forklift | 0.8548 | 0.8458 |
| aihub | palletjack | 0.6588 | 0.6038 |
| aihub | person | 0.6942 | 0.6756 |
| addverb | AMR | 0.4770 | 0.3885 |
| addverb | cart | 0.5494 | 0.5942 |
| addverb | forklift | 0.8887 | 0.8432 |
| addverb | palletjack | 0.8439 | 0.7762 |
| addverb | person | 0.5635 | 0.5465 |
| loco | cart | 0.6868 | 0.6906 |
| loco | forklift | 0.7064 | 0.7357 |
| loco | palletjack | 0.6151 | 0.6153 |
| loco | person | 0.8312 | 0.8211 |

## 결론

- 세 Validation 평균 mAP@50: 0.6659 → 0.6816 (+0.0157).
- 세 고정 Test 평균 mAP@50: 0.6854 → 0.6697 (-0.0157).
- Addverb cart는 0.5494 → 0.5942로 올랐으나 AMR은 0.4770 → 0.3885로 하락.
- 전체 모델 교체는 보류하고 기존 혼합 모델을 유지한다. 희소 클래스 재노출만으로 전반적인 일반화 성능이 개선됐다는 근거는 없다.

## 해석 제한

- 한 seed의 비교이며, 반복 사용한 Test의 작은 차이는 현장 일반화 개선을 입증하지 않는다.
- 샘플링 변경으로 기준 모델과 epoch당 노출 수는 같지만 이미지 종류와 일부 원본의 재노출 횟수가 다르다.
- AI-Hub/LOCO에는 AMR 정답이 없어 해당 도메인에서 AMR 성능을 판단할 수 없다.
- 실제 AMR 카메라 현장 데이터는 평가에 없고 Hailo-10H 성능도 별도 확인이 필요하다.

- 학습 목록: `C:\Users\RND-001\prj\amr_detection\data\processed\final_five_coco_synthetic_scene_balanced_v1\train.txt`
- 평가 결과: `C:\Users\RND-001\prj\amr_detection\runs\coco_synthetic_scene_balanced_v1\yolo11s_coco_scene_balanced30\fair_summary.json`
