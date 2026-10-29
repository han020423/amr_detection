# LOCO 잔여 1,194장 CVAT 검수 감사

> 확인일: 2026-09-23  
> CVAT Task 11~13의 저장 결과를 읽기 전용으로 내보내 검사함

## 완료 상태

- Task 11~13의 전체 12개 Job이 `completed` 상태
- 검수 이미지 1,194장, 고유 원본 이미지 1,194장
- 기존 LOCO 정제본 4,399장과 합산 시 원본 5,593장 전체의 라벨 사용 범위 확보
- 이번 1,194장은 사람이 CVAT에서 확인·저장한 검수본이다. 사용자가 검수본은 맞다고 확인했으며, 이 문서에서 추가 오라벨로 판정하지 않는다.
- 기존 4,399장 중 후보 없음으로 채택한 1,801장은 전수 수동 검수본이 아니므로 구분 유지 필요

## 자동 후보와 검수 결과

| 클래스 | 자동 후보 | 검수 후 | 증감 |
| --- | ---: | ---: | ---: |
| AMR | 0 | 0 | 0 |
| cart | 669 | 513 | -156 |
| forklift | 148 | 147 | -1 |
| palletjack | 516 | 496 | -20 |
| person | 274 | 126 | -148 |
| **전체** | **1,607** | **1,282** | **-325** |

- 박스가 있는 이미지: 399장
- 빈 라벨 이미지: 795장
- person 후보의 절반 이상이 검수 과정에서 제거되어 기존 자동 모델의 person 오탐이 많았던 것으로 확인
- forklift와 palletjack 후보는 수량 변화가 작지만, 이 사실만으로 라벨 품질이 높다고 판단할 수 없다.

## 출처 split별 확정 annotation

| 출처 split | 이미지 | cart | forklift | palletjack | person | 전체 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Validation 그룹 | 626 | 414 | 66 | 340 | 62 | 882 |
| Test 그룹 | 568 | 99 | 81 | 156 | 64 | 400 |
| **합계** | **1,194** | **513** | **147** | **496** | **126** | **1,282** |

현재 Validation/Test 표시는 기존 촬영 그룹 출처를 보존한 값이다. 최종 데이터셋을 만들 때는 기존 4,399장과 이번 1,194장을 합친 뒤 촬영 그룹 기준으로 Train·Validation·Test를 다시 고정해야 한다.

## 형식 및 오라벨 감사

- 잘못된 크기의 bbox: 0개
- 이미지 경계를 벗어난 bbox: 0개
- rectangle 이외 shape: 0개
- 완전히 중복된 bbox: 0개
- 중복 원본 이미지: 0장
- `palletjack` 496개 중 LOCO 원본 `pallet_truck`과 좌표가 일치: 494개. 이는 **정답 검증이 아니라 원본과의 일치 여부**다.
- 원본과 좌표가 달라 별도 확인한 `palletjack`: 2개
- 원본 `pallet` 박스와의 겹침을 기준으로 한 자동 고위험 후보: 0개. 이는 기하학적 대조 결과일 뿐 육안 판정은 아니다.
- 별도 육안 확인의 대상은 검수본이 아닌 자동 채택된 미검수분이다. 상세: `reports/loco_unreviewed_palletjack_audit.md`

## 산출물

- CVAT 확정본: `data/processed/cvat_loco_remaining_1194/loco_remaining_1194_reviewed_raw.json`
- palletjack 대조 결과: `reports/loco_remaining_1194_palletjack_audit.csv`
- 통계 JSON: `reports/loco_remaining_1194_review_summary.json`
- 별도 확인 이미지: `reports/figures/loco_remaining_1194_palletjack_audit/`

## 다음 단계

1. 미검수 자동 채택분의 `palletjack` 오라벨과 경계 문제를 검수 대상으로 분리
2. 기존 4,399장과 합쳐 LOCO 5,593장 통합 정제본 생성
3. 촬영 그룹 단위 Train·Validation·Test 재분할 및 누수 검사
4. 같은 통합 데이터로 COCO 사전학습 시작 모델과 기존 작업 모델 시작 조건을 각각 학습해 비교
