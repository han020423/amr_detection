# E3 LOCO 활용 비교 데이터 준비 결과

> 생성 시각: 2026-09-11T10:28:13+09:00  
> 목적: LOCO 단독·1,000장 선별 통합·전체 안전 통합의 효과 비교

## 데이터 구성

- LOCO 실제 annotation 연결 이미지: 5,097
- 사람 후보 이미지 제외: 1,566 (YOLO11s, conf 0.1)
- LOCO 단독 split: train 3,561 / valid 771 / test 765
- Addverb E2B 학습 항목: 16,696
- 선별 통합: Addverb 16,696 + LOCO 1,000
- 전체 안전 통합: Addverb 16,696 + LOCO 3,531
- 통합 validation/test: 기존 Addverb 고정 split 2,069 / 1,992
- 선별 이유: forklift 180, pallet_truck 600, 저-pallet 보충 220

## 클래스 매핑

- LOCO forklift → forklift
- LOCO pallet → pallet
- LOCO pallet_truck → palletjack
- LOCO stillage → 별도 stillage
- LOCO small_load_carrier → 별도 small_load_carrier
- Addverb AMR, cart, ladder, person → Addverb annotation만 사용

## 실험별 train bbox 분포

| 실험 | 클래스 | Addverb 유효 노출 | LOCO | 통합 bbox | 비율 |
| --- | --- | ---: | ---: | ---: | ---: |
| e3_loco_only_train | AMR | 0 | 0 | 0 | 0.00% |
| e3_loco_only_train | cart | 0 | 0 | 0 | 0.00% |
| e3_loco_only_train | forklift | 0 | 391 | 391 | 0.38% |
| e3_loco_only_train | ladder | 0 | 0 | 0 | 0.00% |
| e3_loco_only_train | pallet | 0 | 80,859 | 80,859 | 78.44% |
| e3_loco_only_train | palletjack | 0 | 2,004 | 2,004 | 1.94% |
| e3_loco_only_train | person | 0 | 0 | 0 | 0.00% |
| e3_loco_only_train | stillage | 0 | 3,236 | 3,236 | 3.14% |
| e3_loco_only_train | small_load_carrier | 0 | 16,590 | 16,590 | 16.09% |
| e3_selected_1000 | AMR | 4,008 | 0 | 4,008 | 6.25% |
| e3_selected_1000 | cart | 1,227 | 0 | 1,227 | 1.91% |
| e3_selected_1000 | forklift | 8,309 | 240 | 8,549 | 13.32% |
| e3_selected_1000 | ladder | 1,674 | 0 | 1,674 | 2.61% |
| e3_selected_1000 | pallet | 9,531 | 12,931 | 22,462 | 35.01% |
| e3_selected_1000 | palletjack | 7,731 | 1,322 | 9,053 | 14.11% |
| e3_selected_1000 | person | 8,413 | 0 | 8,413 | 13.11% |
| e3_selected_1000 | stillage | 0 | 1,125 | 1,125 | 1.75% |
| e3_selected_1000 | small_load_carrier | 0 | 7,648 | 7,648 | 11.92% |
| e3_full_safe | AMR | 4,008 | 0 | 4,008 | 2.76% |
| e3_full_safe | cart | 1,227 | 0 | 1,227 | 0.84% |
| e3_full_safe | forklift | 8,309 | 276 | 8,585 | 5.90% |
| e3_full_safe | ladder | 1,674 | 0 | 1,674 | 1.15% |
| e3_full_safe | pallet | 9,531 | 84,999 | 94,530 | 64.98% |
| e3_full_safe | palletjack | 7,731 | 1,424 | 9,155 | 6.29% |
| e3_full_safe | person | 8,413 | 0 | 8,413 | 5.78% |
| e3_full_safe | stillage | 0 | 4,128 | 4,128 | 2.84% |
| e3_full_safe | small_load_carrier | 0 | 13,754 | 13,754 | 9.45% |

## 주의사항

- 사람 자동 탐지는 완전한 annotation 보완이 아니므로 두 통합본은 비교 실험용
- confidence 0.10 미만의 사람 또는 심하게 가려진 사람은 남아 있을 가능성 존재
- LOCO 단독 모델은 AMR·cart·ladder·person 양성 label을 학습하지 않음
- LOCO 두 독립 클래스를 cart로 합치지 않아 cart 개선은 이번 실험의 직접 목표가 아님
- 원본 LOCO·Addverb 파일 변경 없음
