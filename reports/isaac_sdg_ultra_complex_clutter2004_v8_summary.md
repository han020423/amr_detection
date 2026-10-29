# Ultra-complex synthetic dataset v8

- 목적: 실제 NVIDIA/Isaac USD 자산으로 구성한 고복잡도 물류 환경의 객체탐지 학습 후보 데이터
- 카메라: Orbbec Gemini 335L RGB 기준, 1280×800, 전면 중앙, 바닥에서 0.30 m
- 클래스: `AMR`, `cart`, `forklift`, `palletjack`, `person`
- 학습 상태: 실행하지 않음

## 생성 결과

| 장면 | 렌더 | 통과 | 제외 | 통과율 |
| --- | ---: | ---: | ---: | ---: |
| 교차통행 | 1,200 | 766 | 434 | 63.8% |
| 상하차 | 1,100 | 311 | 789 | 28.3% |
| 병목 | 950 | 474 | 476 | 49.9% |
| 저조도 혼잡 | 950 | 335 | 615 | 35.3% |
| 교차통행 보충 | 200 | 118 | 82 | 59.0% |
| **합계** | **4,400** | **2,004** | **2,396** | **45.5%** |

## 최종 구성

- train: 1,564장 / 13,592 bbox
- audit: 440장 / 3,799 bbox
- 전체: 2,004장 / 17,391 bbox
- AMR: 1,558 bbox
- cart: 4,378 bbox
- forklift: 2,781 bbox
- palletjack: 3,410 bbox
- person: 5,264 bbox
- 빈 이미지: 0
- train/audit 정확 중복: 0

## 품질 기준

- bbox 한 변 최소 12 px
- tight bbox / loose bbox 투영 면적 비율 최소 30%
- 프레임당 유효 bbox 8~16개
- 심하게 가려진 객체 라벨만 제외하고 나머지 객체가 충분한 프레임은 유지
- synthetic audit은 생성 품질 확인용이며 모델의 validation/test 성능 평가에는 사용하지 않음

## 경로

- 최종 데이터셋: `data/processed/isaac_sdg_ultra_complex_clutter2004_v8`
- 생성 설정: `configs/isaac_sdg_ultra_complex.yaml`
- 자동 감사: `reports/isaac_sdg_ultra_complex_clutter2004_v8_audit.md`
- 시각 감사: `reports/figures/isaac_sdg_ultra_complex_clutter2004_v8`
