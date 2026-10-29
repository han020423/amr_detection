# LOCO 클래스와 Addverb cart 통합 검토

> 상태: 실제 LOCO COCO annotation 대표 이미지 확인 완료, class mapping 변경 전

## 실제 LOCO 클래스

| LOCO 클래스 | bbox 수 | 대표 형태 | Addverb와의 관계 |
| --- | ---: | --- | --- |
| `small_load_carrier` | 22,151 | 빨강·파랑 플라스틱 운반함/토트 | `cart`와 다름, 별도 유지 권장 |
| `forklift` | 598 | 사람이 탑승하거나 운전하는 지게차 | Addverb `forklift`와 직접 통합 |
| `pallet` | 120,445 | 목재·플라스틱 팔레트 | Addverb `pallet`과 직접 통합 |
| `stillage` | 5,407 | 팔레트형 철제 메쉬 적재함 | Addverb `cart`와 외형 일부 중첩 |
| `pallet_truck` | 2,827 | 전동 또는 수동 팔레트 운반차 | Addverb `palletjack`과 직접 통합 |

## cart 관련 판단

Addverb `cart` 대표 물체는 바퀴가 달린 철제 선반/롤 케이지이며, LOCO
`stillage`는 철제 메쉬 적재함이다. 외형과 AMR 충돌 장애물이라는 역할은
겹치지만 이동 장치 여부와 구조는 완전히 같지 않다.

- 물체 종류를 구분해야 하면 `cart`와 `stillage`를 별도 유지한다.
- AMR 주행에서 넓은 적재 운반체를 하나로 탐지하는 것이 목적이면 두 클래스를
  `load_carrier`로 통합하는 것이 `stillage -> cart`보다 의미가 정확하다.
- `small_load_carrier`는 플라스틱 상자 자체이므로 `load_carrier` 통합 대상에서
  제외한다.

현재 권장 초안은 `cart + stillage -> load_carrier`이며, 사용자 확인 전에는
`configs/taxonomy.yaml`과 `reports/class_mapping.csv`를 변경하지 않는다.

## 대표 이미지 위치

- `reports/figures/loco_class_examples/representative_small_load_carrier.jpg`
- `reports/figures/loco_class_examples/representative_forklift.jpg`
- `reports/figures/loco_class_examples/representative_pallet.jpg`
- `reports/figures/loco_class_examples/representative_stillage.jpg`
- `reports/figures/loco_class_examples/representative_pallet_truck.jpg`
- 선정 근거: `reports/loco_class_examples.csv`
