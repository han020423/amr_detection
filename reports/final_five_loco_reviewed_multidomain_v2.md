# 추가학습 다중 도메인 checkpoint 선택

## 선택 원칙

- 모델 선택: AI-Hub·Addverb·LOCO Validation mAP@50의 동일 가중 평균
- Test: 선택 완료 후 최종 checkpoint에만 1회 사용
- 시작 checkpoint도 후보에 포함해 추가학습 성능 퇴행 방지

## Validation 결과

| checkpoint | AI-Hub | Addverb | LOCO | 평균 |
| --- | ---: | ---: | ---: | ---: |
| start **선택** | 0.6691 | 0.6407 | 0.5518 | 0.6205 |
| epoch0 | 0.5830 | 0.5995 | 0.4429 | 0.5418 |
| epoch1 | 0.6345 | 0.6322 | 0.4957 | 0.5874 |
| epoch2 | 0.6515 | 0.6455 | 0.5168 | 0.6046 |
| epoch3 | 0.6607 | 0.6468 | 0.5285 | 0.6120 |
| epoch4 | 0.6602 | 0.6481 | 0.5498 | 0.6194 |
| epoch5 | 0.6581 | 0.6548 | 0.5370 | 0.6166 |
| epoch6 | 0.6666 | 0.6491 | 0.5352 | 0.6170 |
| epoch7 | 0.6625 | 0.6441 | 0.5371 | 0.6145 |
| epoch8 | 0.6647 | 0.6443 | 0.5418 | 0.6169 |
| epoch9 | 0.6639 | 0.6442 | 0.5374 | 0.6151 |

## 선택 모델 Test 결과

| 평가 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| aihub_expanded_test | 0.6664 | 0.5520 | 0.5875 | 0.3778 |
| addverb_test | 0.6633 | 0.6047 | 0.5934 | 0.3209 |
| loco_reviewed_test | 0.4761 | 0.4756 | 0.4280 | 0.2395 |

- 선택 checkpoint: `start`
- 최종 weight: `C:\Users\RND-001\prj\amr_detection\runs\final_five_no_pallet\yolo11s_final_five_loco_reviewed_continue_v2\weights\multidomain_best.pt`
- 전체 수치 CSV: `C:\Users\RND-001\prj\amr_detection\runs\final_five_no_pallet\yolo11s_final_five_loco_reviewed_continue_v2\multidomain_validation_metrics.csv`
