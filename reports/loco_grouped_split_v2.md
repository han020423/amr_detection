# LOCO 5,593장 촬영 세션 분할 v2

> 이전 분할 기록. Test 세션 편중을 줄인 현재 분할은 [v3 보고서](loco_grouped_split_v3.md)를 사용한다.

## 기준

- 카메라별 37개 그룹 대신 같은 날짜·세션의 카메라를 묶은 19개 촬영 세션을 기준으로 분할
- Validation: `subset-2/2019-11-25_1`, `subset-3/2019-12-17_9`, `subset-4/2020-01-16_15`, `subset-5/2020-03-05_2`
- Test: `subset-5/2020-03-05_1`, `subset-4/2020-01-16_16`, `subset-2/2019-11-25_3`
- 평가에는 사람 검수본만 사용. 평가 세션의 미검수 이미지는 삭제하지 않고 보류
- 클래스 수와 검수 출처만 보고 세션을 고정했으며 모델 성능은 사용하지 않음

## 분할 결과

| 구분 | 이미지 | 수동 검수 | 촬영 세션 |
| --- | ---: | ---: | ---: |
| train | 4,407 | 2,845 | 12 |
| valid | 476 | 476 | 4 |
| test | 411 | 411 | 3 |
| holdout_unreviewed | 299 | 0 | 4 |

## 클래스별 bbox

| 클래스 | Train | Validation | Test |
| --- | ---: | ---: | ---: |
| AMR | 0 | 0 | 0 |
| cart | 2749 | 660 | 518 |
| forklift | 413 | 87 | 64 |
| palletjack | 2005 | 263 | 425 |
| person | 1252 | 318 | 162 |

LOCO에는 AMR 정답 박스가 없으므로 AMR 성능은 다른 데이터셋에서 평가해야 한다.

## 누수 검사

- 전체 5,593장에 대해 원본 경로·출력 이미지 경로·라벨 경로 중복 0건
- Train/Validation/Test 사이 촬영 세션 중복 0건
- 이미지 SHA-256 완전 중복 0건, split 사이 완전 중복 0건
- 평가셋의 자동 채택 라벨 0장
- 가까운 다른 세션·같은 물류창고의 *시각적으로 비슷한* 장면까지 이 검사로 배제한 것은 아님
- Validation은 서로 다른 네 촬영 세션·네 subset에서 왔지만, 같은 subset의 다른 세션과 시각적으로 비슷할 가능성은 남음
- 이전 모델은 일부 새 Test 이미지를 checkpoint 선택용 Validation으로 보았으므로, 이 Test가 모든 과거 모델에 대해 완전히 신규인 것은 아님. 새 모델끼리는 같은 split·조건으로 비교해야 함

## 산출물과 사용 제한

- 학습 설정: `C:\Users\RND-001\prj\amr_detection\data\processed\final_five_class\loco_grouped_split_v2\data.yaml`
- 상세 split manifest: `C:\Users\RND-001\prj\amr_detection\data\processed\final_five_class\loco_grouped_split_v2\manifest.csv`
- 세션 배정표: `C:\Users\RND-001\prj\amr_detection\reports\loco_grouped_split_v2_groups.csv`
- 원본·통합 풀 이미지/라벨은 수정하지 않음. 학습은 아직 실행하지 않음.
