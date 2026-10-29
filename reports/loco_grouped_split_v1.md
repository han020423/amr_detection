# LOCO 5,593장 촬영 세션 분할 v1

> 이전 분할 기록. Validation을 여러 촬영 세션으로 넓힌 현재 분할은 [v2 보고서](loco_grouped_split_v2.md)를 사용한다.

## 기준

- 카메라별 37개 그룹 대신 같은 날짜·세션의 카메라를 묶은 19개 촬영 세션을 기준으로 분할
- Validation: `subset-3/2019-12-17_10`; Test: `subset-5/2020-03-05_1`, `subset-4/2020-01-16_16`, `subset-2/2019-11-25_3`
- 평가에는 사람 검수본만 사용. 평가 세션의 미검수 이미지는 삭제하지 않고 보류
- 클래스 수와 검수 출처만 보고 세션을 고정했으며 모델 성능은 사용하지 않음

## 분할 결과

| 구분 | 이미지 | 수동 검수 | 촬영 세션 |
| --- | ---: | ---: | ---: |
| train | 4,414 | 2,872 | 15 |
| valid | 449 | 449 | 1 |
| test | 411 | 411 | 3 |
| holdout_unreviewed | 319 | 0 | 1 |

## 클래스별 bbox

| 클래스 | Train | Validation | Test |
| --- | ---: | ---: | ---: |
| AMR | 0 | 0 | 0 |
| cart | 3355 | 56 | 518 |
| forklift | 399 | 92 | 64 |
| palletjack | 2164 | 105 | 425 |
| person | 1430 | 141 | 162 |

LOCO에는 AMR 정답 박스가 없으므로 AMR 성능은 다른 데이터셋에서 평가해야 한다.

## 누수 검사

- 전체 5,593장에 대해 원본 경로·출력 이미지 경로·라벨 경로 중복 0건
- Train/Validation/Test 사이 촬영 세션 중복 0건
- 이미지 SHA-256 완전 중복 0건, split 사이 완전 중복 0건
- 평가셋의 자동 채택 라벨 0장
- 가까운 다른 세션·같은 물류창고의 *시각적으로 비슷한* 장면까지 이 검사로 배제한 것은 아님
- Validation은 한 세션 449장이며 cart 56개로 분포가 치우쳐 있어, 단독 조기 종료 지표로 쓰기보다 Addverb·AI-Hub Validation과 함께 판단해야 함
- 이전 모델은 일부 새 Test 이미지를 checkpoint 선택용 Validation으로 보았으므로, 이 Test가 모든 과거 모델에 대해 완전히 신규인 것은 아님. 새 모델끼리는 같은 split·조건으로 비교해야 함

## 산출물과 사용 제한

- 학습 설정: `C:\Users\RND-001\prj\amr_detection\data\processed\final_five_class\loco_grouped_split_v1\data.yaml`
- 상세 split manifest: `C:\Users\RND-001\prj\amr_detection\data\processed\final_five_class\loco_grouped_split_v1\manifest.csv`
- 세션 배정표: `C:\Users\RND-001\prj\amr_detection\reports\loco_grouped_split_v1_groups.csv`
- 원본·통합 풀 이미지/라벨은 수정하지 않음. 학습은 아직 실행하지 않음.
