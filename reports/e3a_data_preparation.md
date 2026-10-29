# E3A LOCO + Addverb 데이터 준비 결과

> 생성 시각: 2026-09-10T17:10:23+09:00  
> 목적: LOCO의 공통 물류 클래스를 추가하되, person 미라벨 영향을 빠르게 차단

## 데이터 구성

- Addverb E2B 학습 항목: 16,696
- LOCO 실제 annotation 연결 이미지: 5,097
- 사람 후보 이미지 제외: 1,566 (YOLO11s, conf 0.1)
- 최종 LOCO 선택 이미지: 2,500
- 희소 공통 클래스 우선 선택: 903
- 촬영 group 순환 추가 선택: 1,597
- 통합 train manifest 항목: 19,196
- validation/test: 기존 Addverb 고정 split 2,069 / 1,992

## 클래스 매핑

- LOCO forklift → forklift
- LOCO pallet → pallet
- LOCO pallet_truck → palletjack
- LOCO stillage → 별도 stillage
- LOCO small_load_carrier → 별도 small_load_carrier
- Addverb AMR, cart, ladder, person → Addverb annotation만 사용

## 통합 train bbox 분포

| 클래스 | Addverb 유효 노출 | LOCO 추가 | 통합 bbox | 비율 |
| --- | ---: | ---: | ---: | ---: |
| AMR | 4,008 | 0 | 4,008 | 3.20% |
| cart | 1,227 | 0 | 1,227 | 0.98% |
| forklift | 8,309 | 276 | 8,585 | 6.85% |
| ladder | 1,674 | 0 | 1,674 | 1.33% |
| pallet | 9,531 | 71,226 | 80,757 | 64.40% |
| palletjack | 7,731 | 1,424 | 9,155 | 7.30% |
| person | 8,413 | 0 | 8,413 | 6.71% |
| stillage | 0 | 3,490 | 3,490 | 2.78% |
| small_load_carrier | 0 | 8,099 | 8,099 | 6.46% |

## 주의사항

- 사람 자동 탐지는 완전한 annotation 보완이 아니므로 E3A는 빠른 비교 실험용
- confidence 0.10 미만의 사람 또는 심하게 가려진 사람은 남아 있을 가능성 존재
- LOCO 두 독립 클래스를 cart로 합치지 않아 cart 개선은 이번 실험의 직접 목표가 아님
- 원본 LOCO·Addverb 파일 변경 없음
