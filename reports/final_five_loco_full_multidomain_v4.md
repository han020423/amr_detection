# LOCO 전체 검수본 5-class 다중 도메인 평가

## Checkpoint 선택

- 선택 기준: AI-Hub·Addverb·LOCO Balanced Validation mAP@50 동일 가중 평균
- Test는 모델 선택에 사용하지 않고 선택 완료 후 시작/선택 모델 비교에만 사용

| checkpoint | AI-Hub | Addverb | LOCO | 평균 |
| --- | ---: | ---: | ---: | ---: |
| start | 0.6691 | 0.6407 | 0.5256 | 0.6118 |
| epoch_1 | 0.5610 | 0.5577 | 0.4060 | 0.5082 |
| epoch_2 | 0.6211 | 0.6480 | 0.5198 | 0.5963 |
| epoch_3 | 0.6559 | 0.6499 | 0.5931 | 0.6330 |
| epoch_4 | 0.6112 | 0.6432 | 0.5664 | 0.6070 |
| epoch_5 | 0.6254 | 0.6442 | 0.5716 | 0.6137 |
| epoch_6 | 0.6503 | 0.6481 | 0.5850 | 0.6278 |
| epoch_7 | 0.6577 | 0.6460 | 0.5961 | 0.6333 |
| epoch_8 | 0.6543 | 0.6395 | 0.6260 | 0.6400 |
| epoch_9 **선택** | 0.6601 | 0.6418 | 0.6614 | 0.6544 |
| epoch_10 | 0.6634 | 0.6483 | 0.6377 | 0.6498 |

## 고정 Test 비교

| 평가셋 | 시작 mAP@50 | 선택 mAP@50 | 증감 | 시작 Recall | 선택 Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| aihub_test | 0.5875 | 0.6027 | +0.0151 | 0.5520 | 0.6011 |
| addverb_test | 0.5934 | 0.5513 | -0.0422 | 0.6047 | 0.5382 |
| loco_hard_test | 0.4280 | 0.5115 | +0.0835 | 0.4756 | 0.4449 |
| loco_balanced_test | 0.4576 | 0.5059 | +0.0483 | 0.5006 | 0.4325 |

- 선택 checkpoint: `epoch_9`
- 선택 가중치: `C:\Users\RND-001\prj\amr_detection\runs\final_five_no_pallet\yolo11s_final_five_loco_full_v4\weights\multidomain_best.pt`
