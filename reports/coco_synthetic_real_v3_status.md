# COCO→실사 vs COCO→합성→실사 비교 진행 상태

- 비교 실사 데이터: `data/processed/final_five_coco_synthetic_comparison_v3/data.yaml`
- 학습 노출: 22,305회, 고유 이미지 21,251장
- LOCO 새 세션 분할: Train 4,407 / Validation 458 / Test 429
- AI-Hub Validation/Test: 201 / 195장
- Addverb Validation/Test: 2,069 / 1,992장
- 직접 경로: `runs/coco_synthetic_real_v3/direct_real30`에서 30 epoch 완료
- 합성 경로: 백그라운드 첫 시도는 첫 배치에서 멈춰 `synthetic_real30_failed_background_20260928`로 보존. 일반 실행 세션에서 같은 조건으로 재시작했고 첫 epoch 완료 확인
- 두 경로 모두 3개 데이터셋 Validation 평균으로 checkpoint 선택 후 고정 Test 평가
- 최종 결과: `reports/coco_synthetic_real_v3_comparison.md` (전체 완료 시 생성)
- 실행·평가 코드: `scripts/compare_coco_synthetic_real_v3.py`
- 후속 학습·평가 실행: `scripts/finish_coco_synthetic_real_v3.ps1`

최종 결과 파일이 없거나 `fair_summary.json`이 양쪽에 모두 없으면 성능 비교가 아직
완료되지 않은 것이다. 학습 중간 Validation 수치로 합성 데이터의 효과를 결론내지 않는다.
