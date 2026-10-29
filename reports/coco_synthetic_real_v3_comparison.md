# COCO→실사 vs COCO→합성→실사 공정 비교 (새 LOCO 분할)

## 동일 조건

- 실사 Train: 동일한 22,305회 노출(고유 이미지 21,251장); LOCO v3 Train 4,407장 포함
- 실사 30 epoch, YOLO11s, 640 px, batch 32, AdamW, lr0 0.0005, seed 42
- 두 경로 모두 같은 COCO 초기 가중치에서 시작. 합성 경로만 기존 합성 30 epoch best checkpoint를 중간에 사용
- AI-Hub·Addverb·LOCO Validation mAP@50 동일 가중 평균으로 각 경로의 epoch 선택. Test는 선택 후 평가
- LOCO v3: Train 4,407 / Validation 458 / Test 429; 평가 이미지 전부 사람 검수
- 직접 경로 선택 epoch: 25; 합성 경로 선택 epoch: 28

## 고정 Test 결과

| 데이터셋 | 직접 mAP@50 | 합성 경유 mAP@50 | 차이 | 직접 mAP@50-95 | 합성 경유 mAP@50-95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| aihub | 0.6351 | 0.6152 | -0.0199 | 0.3954 | 0.3747 |
| addverb | 0.6370 | 0.5503 | -0.0867 | 0.3216 | 0.2818 |
| loco | 0.7069 | 0.6632 | -0.0437 | 0.4080 | 0.3685 |

## 해석 제한

- 합성 경로는 실사 30 epoch 전에 합성 30 epoch를 더 학습하므로 총 계산량은 동일하지 않다.
- 한 난수 seed의 비교이며 반복 실험의 오차 범위는 아직 측정하지 않았다.
- AI-Hub에는 AMR 정답이 없으므로 AMR 성능은 Addverb에서 판단한다.
- 실제 운영 현장 데이터가 없어 현장 성능을 보장하지 않는다.
- 클래스별 차이는 `reports/coco_synthetic_real_v3_class_comparison.csv`를 참고한다.

## 재현 경로

- 통합 데이터: `C:\Users\RND-001\prj\amr_detection\data\processed\final_five_coco_synthetic_comparison_v3\data.yaml`
- 실사 데이터 통계: `C:\Users\RND-001\prj\amr_detection\data\processed\final_five_coco_synthetic_comparison_v3\summary.json`
- 직접 경로: `C:\Users\RND-001\prj\amr_detection\runs\coco_synthetic_real_v3\direct_real30\fair_summary.json`
- 합성 경로: `C:\Users\RND-001\prj\amr_detection\runs\coco_synthetic_real_v3\synthetic_real30\fair_summary.json`

실사 학습 항목 검증: 22,305개 노출, 21,251개 고유 이미지.
