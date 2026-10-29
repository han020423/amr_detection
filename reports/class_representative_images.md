# Addverb·LOCO 클래스별 대표 이미지

> 생성일: 2026-09-10  
> 상태: 실제 annotation 기준 대표본 생성 완료, 원본 데이터 변경 없음

## 생성 기준

- 모델 예측이 아니라 각 데이터셋의 실제 bbox annotation을 사용함.
- 클래스마다 서로 다른 촬영 group 또는 LOCO subset·세션을 우선해 3장을 선택함.
- 개별 파일은 bbox가 표시된 전체 이미지와 해당 객체의 확대 crop을 함께 제공함.
- `selected_*_3_examples.jpg`는 클래스별 3장을 빠르게 비교하기 위한 모음 이미지임.
- `candidates_*.jpg`는 자동 선정 결과와 라벨 품질을 사람이 다시 확인하기 위한 후보 모음임.

## Addverb

실제 클래스 `AMR`, `cart`, `forklift`, `ladder`, `pallet`, `palletjack`, `person`의
대표본을 클래스당 3장, 총 21장 생성함.

- 모음 이미지: `reports/figures/addverb_class_examples/selected_<class>_3_examples.jpg`
- 개별 이미지: `reports/figures/addverb_class_examples/representative_<class>_01.jpg` ~ `_03.jpg`
- 검토 후보: `reports/figures/addverb_class_examples/candidates_<class>.jpg`
- 선정 근거: `reports/addverb_class_examples.csv`

`person` 후보 검수 중 사람 대신 팔레트 운반 장비 전체를 둘러싼 가로형 bbox가
실제 원본 라벨에 섞여 있음을 확인함. 원본 라벨은 수정하지 않았고 대표본에는
정상적인 세로형 사람 bbox 3장을 선정함. 해당 오라벨은 학습 전 정제 대상으로 유지함.

## LOCO

실제 클래스 `small_load_carrier`, `forklift`, `pallet`, `stillage`,
`pallet_truck`의 대표본을 클래스당 3장, 총 15장 생성함.

- 모음 이미지: `reports/figures/loco_class_examples/selected_<class>_3_examples.jpg`
- 개별 이미지: `reports/figures/loco_class_examples/representative_<class>_01.jpg` ~ `_03.jpg`
- 검토 후보: `reports/figures/loco_class_examples/candidates_<class>.jpg`
- 선정 근거: `reports/loco_class_examples.csv`

시각적으로 Addverb `cart`는 바퀴 달린 철제 선반·롤 케이지이고, LOCO
`stillage`는 팔레트형 철제 메쉬 적재함임. 형태가 완전히 같지는 않지만 AMR의
충돌 장애물을 넓게 탐지하는 목적에서는 `load_carrier` 통합 후보로 볼 수 있음.
LOCO `small_load_carrier`는 플라스틱 운반함이므로 별도 유지가 적절함.

## 현재 처리 상태

- 대표 이미지 및 후보 시트 생성 완료
- Addverb `person` 오라벨 사례 확인
- class mapping 원본 및 학습 설정 변경 없음
- 학습 미실행

## AI-Hub

54개 시퀀스별 JSON의 실제 `categories`를 각각 해석해 `door`, `fixed object`,
`moving object`, `person` 대표본을 클래스당 5장, 총 20장 생성함. 같은 숫자
category ID의 의미가 JSON마다 다르므로 전역 ID를 사용하지 않고 클래스 이름으로
통합했으며, 같은 연속 영상 프레임이 반복되지 않도록 서로 다른 시퀀스를 우선함.

- 모음 이미지: `reports/figures/aihub_class_examples/selected_<class>_5_examples.jpg`
- 개별 이미지: `reports/figures/aihub_class_examples/representative_<class>_01.jpg` ~ `_05.jpg`
- 검토 후보: `reports/figures/aihub_class_examples/candidates_<class>.jpg`
- 선정 근거: `reports/aihub_class_examples.csv`

시각 검수 결과 `fixed object`는 선반, 적재함, 보관소, 가스통 및 산업 설비처럼
형태가 다른 고정물을 하나로 묶은 coarse label임. `moving object`도 지게차,
팔레트 운반 장비와 사람이 운반하는 박스를 함께 포함함. 따라서 두 클래스를
LOCO/Addverb의 특정 장비 클래스 하나로 직접 매핑하면 안 되며 재분류 또는 필요한
객체만 선별하는 정제 과정이 필요함. `door`와 `person`은 의미가 비교적 일관됨.
