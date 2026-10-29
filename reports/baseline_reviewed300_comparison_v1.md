# 검수 300장 라벨 반영 모델 비교

- 기존/신규 모두 COCO YOLO11s부터 실사+합성 30 epoch, 640 px, batch 32, seed 42
- 신규 모델은 실사 Train의 고유 이미지 300장 라벨만 CVAT 검수본으로 대체
- 각 모델은 AI-Hub·Addverb·LOCO Validation mAP@50 평균으로 epoch를 선택한 뒤 고정 Test 평가
- 반복적인 Test 확인은 연구용 비교이며 독립 현장 성능 보증이 아님
- 기존 선택 epoch 23, 신규 선택 epoch 19

| Test | 기존 mAP@50 | 신규 mAP@50 | 차이 |
| --- | ---: | ---: | ---: |
| aihub | 0.6818 | 0.6673 | -0.0145 |
| addverb | 0.6645 | 0.6437 | -0.0207 |
| loco | 0.7099 | 0.6929 | -0.0170 |

| Test | 클래스 | 기존 mAP@50 | 신규 mAP@50 | 차이 |
| --- | --- | ---: | ---: | ---: |
| aihub | cart | 0.5194 | 0.5699 | +0.0505 |
| aihub | forklift | 0.8548 | 0.8684 | +0.0136 |
| aihub | palletjack | 0.6588 | 0.5705 | -0.0883 |
| aihub | person | 0.6942 | 0.6604 | -0.0338 |
| addverb | AMR | 0.4770 | 0.3196 | -0.1574 |
| addverb | cart | 0.5494 | 0.4744 | -0.0750 |
| addverb | forklift | 0.8887 | 0.9173 | +0.0286 |
| addverb | palletjack | 0.8439 | 0.8779 | +0.0340 |
| addverb | person | 0.5635 | 0.6296 | +0.0661 |
| loco | cart | 0.6868 | 0.6718 | -0.0150 |
| loco | forklift | 0.7064 | 0.7280 | +0.0215 |
| loco | palletjack | 0.6151 | 0.5754 | -0.0397 |
| loco | person | 0.8312 | 0.7964 | -0.0348 |

- 신규 모델: `C:\Users\RND-001\prj\amr_detection\runs\coco_synthetic_mixed_reviewed300_v1\yolo11s_coco_real_synthetic_reviewed300_30\weights\epoch18.pt`
- 검수 감사: `C:\Users\RND-001\prj\amr_detection\reports\baseline_error_review_v1_result.md`
