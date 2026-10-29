# E4 cart 제외 데이터 준비 결과

> 생성 시각: 2026-09-11T15:04:29+09:00  
> 기준: E3 selected_1000의 촬영 구간 분리 유지

## 클래스 구성

- 제외: `cart`
- 유지(8개): AMR, forklift, ladder, pallet, palletjack, person, stillage, small_load_carrier
- LOCO `stillage`, `small_load_carrier`는 요청 범위가 아니므로 유지

## split별 변환 결과

| split | 원본 manifest 항목 | 고유 이미지 | 반복 제거 | cart 이미지 | cart-only | cart+다른 클래스 | 제거 bbox | 남은 bbox |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| train | 17696 | 16790 | 906 | 321 | 57 | 264 | 321 | 60520 |
| valid | 2069 | 2069 | 0 | 31 | 12 | 19 | 31 | 4518 |
| test | 1992 | 1992 | 0 | 62 | 25 | 37 | 62 | 4691 |

## 처리 원칙

- cart와 함께 나온 이미지는 유지하고 cart 행만 제거
- cart-only 이미지는 의도적인 배경(negative) 이미지로 유지
- E2B의 cart oversampling으로 생긴 동일 경로 반복은 train에서 제거
- validation/test 촬영 group과 이미지 구성은 바꾸지 않음
- 원본 및 기존 processed 데이터는 수정하지 않음
- 새 데이터셋: `C:\Users\RND-001\prj\amr_detection\data\processed\e4_cart_excluded`
