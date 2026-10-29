# LOCO 수동 검수 정제본 v1

## Pallet/Palletjack 확인 결과

- CVAT 최종 palletjack 836개 중 LOCO 원본 pallet_truck과 직접 일치: 833개
- 원본 큰 박스와 달라 직접 확인한 실제 palletjack: 2개
- 일반 pallet을 palletjack으로 잘못 남긴 박스: 0개
- 지게차를 palletjack으로 잘못 지정한 박스: 1개(shape 10532)
- 위 1개는 CVAT/원본을 수정하지 않고 정제본에서 forklift로 교정

## LOCO 정제본 구성

| split | 이미지 | 빈 라벨 | AMR | cart | forklift | palletjack | person |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| train | 858 | 194 | 0 | 834 | 136 | 527 | 635 |
| valid | 207 | 39 | 0 | 223 | 36 | 168 | 168 |
| test | 230 | 66 | 0 | 177 | 23 | 140 | 221 |

- 같은 촬영 group의 split 간 중복: 0건
- 이미지 저장: hardlink 1,295장, copy 0장
- 원본 LOCO 이미지 및 annotation 수정: 없음

## 다음 학습용 통합 구성

- 기존 Train: 18,398개 항목
- 기존 미재검수 LOCO 제거: 500장
- 신규 검수 LOCO Train 추가: 858장
- 최종 Train: 18,756개 항목
- 모델 선택용 기존 Validation 유지: 201장
- 고정 Test 유지: 195장
- LOCO Validation 207장과 Test 230장은 학습에서 제외하고 별도 평가에만 사용

## 생성 위치

- LOCO 정제본: `C:\Users\RND-001\prj\amr_detection\data\processed\final_five_class\loco_reviewed_v1`
- 통합 학습 설정: `C:\Users\RND-001\prj\amr_detection\data\processed\final_five_addverb_aihub400_loco_reviewed\seed_v3\data.yaml`
- 클래스 통계: `C:\Users\RND-001\prj\amr_detection\reports\loco_reviewed_class_statistics.csv`
