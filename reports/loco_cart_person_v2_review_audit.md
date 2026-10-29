# LOCO cart·person v2 검수 감사

- 검수 이미지: 1,243장
- 후보 박스: 4,458개
- 최종 박스: 3,689개
- IoU 판정 기준: 0.50

## 목적별 결과

| 구분 | 이미지 | 후보 target | 최종 target | Precision | Recall | 이미지 완전 일치 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| auto_accept_audit | 20 | 23 | 23 | 100.0% | 100.0% | 100.0% |
| candidate_empty_audit | 150 | 0 | 0 | n/a | n/a | 100.0% |
| manual_candidate | 1,073 | 3,431 | 2,678 | 74.7% | 95.7% | 41.7% |

## 클래스별 박스 변화

| 클래스 | 후보 | 검수 후 | 증감 |
| --- | ---: | ---: | ---: |
| AMR | 0 | 0 | +0 |
| cart | 2,524 | 2,150 | -374 |
| forklift | 141 | 124 | -17 |
| palletjack | 863 | 864 | +1 |
| person | 930 | 551 | -379 |

## 자동 반영 판정

- 남은 고신뢰 후보 60장 자동 채택: 가능
- 남은 후보 없음 1,801장 음성 데이터 채택: 가능
- 후보 없음 감사 표본에서 target이 발견된 이미지: 0/150장
- 보류된 집단은 이번 검수본으로 모델을 갱신한 뒤 다시 추론한다.
- Validation/Test에는 자동 후보를 정답으로 사용하지 않는다.

- 상세 CSV: `C:\Users\RND-001\prj\amr_detection\reports\loco_cart_person_v2_review_audit.csv`
- 요약 CSV: `C:\Users\RND-001\prj\amr_detection\reports\loco_cart_person_v2_review_summary.csv`
