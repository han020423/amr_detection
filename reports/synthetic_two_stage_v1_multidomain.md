# LOCO 전체 검수본 5-class 다중 도메인 평가

## Checkpoint 선택

- 선택 기준: AI-Hub·Addverb·LOCO Balanced Validation mAP@50 동일 가중 평균
- Test는 모델 선택에 사용하지 않고 선택 완료 후 시작/선택 모델 비교에만 사용

| checkpoint | AI-Hub | Addverb | LOCO | 평균 |
| --- | ---: | ---: | ---: | ---: |
| start | 0.3732 | 0.4735 | 0.2894 | 0.3787 |
| epoch_1 | 0.6520 | 0.6328 | 0.5477 | 0.6108 |
| epoch_2 | 0.6486 | 0.6430 | 0.5556 | 0.6157 |
| epoch_3 **선택** | 0.6642 | 0.6350 | 0.6090 | 0.6360 |
| epoch_4 | 0.6528 | 0.6328 | 0.5805 | 0.6220 |
| epoch_5 | 0.6639 | 0.6447 | 0.5756 | 0.6281 |
| epoch_6 | 0.6572 | 0.6381 | 0.5722 | 0.6225 |
| epoch_7 | 0.6570 | 0.6425 | 0.5945 | 0.6314 |
| epoch_8 | 0.6645 | 0.6417 | 0.5912 | 0.6325 |
| epoch_9 | 0.6644 | 0.6424 | 0.5922 | 0.6330 |
| epoch_10 | 0.6662 | 0.6407 | 0.5956 | 0.6342 |

## 고정 Test 비교

| 평가셋 | 시작 mAP@50 | 선택 mAP@50 | 증감 | 시작 Recall | 선택 Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| aihub_test | 0.3394 | 0.6030 | +0.2635 | 0.4093 | 0.5670 |
| addverb_test | 0.4223 | 0.5852 | +0.1629 | 0.5052 | 0.6145 |
| loco_hard_test | 0.2493 | 0.4885 | +0.2393 | 0.2350 | 0.4364 |
| loco_balanced_test | 0.2635 | 0.5183 | +0.2548 | 0.2498 | 0.4402 |

- 선택 checkpoint: `epoch_3`
- 선택 가중치: `C:\Users\RND-001\prj\amr_detection\runs\final_five_no_pallet\yolo11s_synthpre_loco_full_v1\weights\multidomain_best.pt`
