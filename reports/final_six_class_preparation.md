# 최종 6-class 데이터셋 변환 결과

> 원본 및 기존 processed 데이터 수정 없음, 학습 미실행

## 실제 변환 입력

- Addverb: `data/processed/addverb_v2_grouped`의 기존 group-safe split
- AI-Hub: `data/processed/aihub_seed_v5/images`의 사람 검수 확정본 450장
- LOCO: `data/processed/e4r_clean_cart_excluded`의 person Missing Annotation 제외 대표본

## 최종 클래스

| ID | 클래스 |
| ---: | --- |
| 0 | AMR |
| 1 | cart |
| 2 | forklift |
| 3 | pallet |
| 4 | palletjack |
| 5 | person |

## 데이터셋별 결과

| 데이터셋 | split | 이미지 | 변환 전 bbox | 변환 후 bbox | 제외 bbox | 변환 후 background |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| addverb | train | 15,790 | 37,575 | 35,995 | 1,580 | 382 |
| addverb | valid | 2,069 | 4,549 | 4,381 | 168 | 83 |
| addverb | test | 1,992 | 4,753 | 4,459 | 294 | 0 |
| aihub_reviewed | train | 390 | 1,266 | 1,266 | 0 | 138 |
| aihub_reviewed | valid | 30 | 86 | 86 | 0 | 8 |
| aihub_reviewed | test | 30 | 60 | 60 | 0 | 12 |
| loco_safe | train | 500 | 9,144 | 5,577 | 3,567 | 38 |
| loco_safe | valid | 483 | 12,485 | 11,203 | 1,282 | 4 |
| loco_safe | test | 423 | 15,550 | 12,467 | 3,083 | 11 |

## 전체 클래스별 annotation 수

| ID | 클래스 | bbox | 비율 |
| ---: | --- | ---: | ---: |
| 0 | AMR | 4,886 | 6.47% |
| 1 | cart | 560 | 0.74% |
| 2 | forklift | 10,127 | 13.41% |
| 3 | pallet | 40,594 | 53.77% |
| 4 | palletjack | 9,964 | 13.20% |
| 5 | person | 9,363 | 12.40% |

## 처리 원칙과 검증

- Addverb ladder 박스만 제외하고 이미지와 기존 group split은 유지
- AI-Hub는 CVAT 사람 검수 확정본 450장만 사용
- LOCO는 person Missing Annotation 후보를 제외한 5초 대표본만 사용
- LOCO stillage·small_load_carrier는 cart로 합치지 않고 background 처리
- 모든 출력 이미지와 라벨 1:1 존재 및 class ID 0~5 확인
- 동일 원본 경로의 split 간 중복 0건 확인
- 이미지 연결 방식: hardlink 21,707장, copy 0장
- 하드링크 이미지는 원본과 바이트가 동일하며 스크립트는 이미지를 수정하지 않음

## 남은 한계

- Addverb cart 표본 부족 문제는 그대로 남음
- AI-Hub validation/test 30장씩은 최종 성능 검증용으로 부족
- LOCO는 person 미라벨 위험 때문에 안전 대표본만 사용하며 person 성능 평가는 하지 않음
- 제외된 LOCO 이미지는 삭제하지 않으며 전체 5,593장은 별도 `loco_full_relabel_pool`에서 재검수 대상으로 보존
- 데이터셋별 annotation 범위가 다르므로 Test 성능은 데이터셋별로 분리해 보고해야 함
