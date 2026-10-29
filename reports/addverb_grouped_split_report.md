# Addverb group 기반 재분할 보고서

<!-- ADDVERB_GROUPED_SPLIT_START -->
## Addverb group 기반 재분할

> 생성 시각: 2026-09-09T17:08:57+09:00  
> 입력: `C:\Users\RND-001\prj\amr_detection\data\processed\addverb_v1`  
> 출력: `C:\Users\RND-001\prj\amr_detection\data\processed\addverb_v2_grouped`  
> 상태: split manifest 생성 및 검증 완료, 학습 미실행

### 정정한 Audit 판단

순수 숫자 파일명은 서로 다른 촬영본에서 번호가 재사용되므로 같은 숫자를 동일 원본으로 판단하지 않았다. 이전 305개 동일-key 후보 중 numeric 계열 41개는 확정 누출에서 제외하고, timestamp+camera가 같은 264개만 신뢰 가능한 key 누출로 분류한다.

### 분할 정책

- timestamp 데이터: 모든 카메라를 합친 30초 block, block 사이 2초 제외
- 명시적 frame 데이터: 100 frame block, block 사이 5 frame 제외
- 순수 숫자/해석 불가 파일: 출처 오판을 피하기 위해 train 전용
- group 배치: seed=42, 이미지 수와 클래스별 bbox 수를 함께 고려한 80/10/10 최적화
- 저장 방식: 이미지를 복사하지 않고 addverb_v1의 절대 경로 manifest 사용

### 결과 이미지 수

| split | 이미지 | 비율 | bbox |
| --- | ---: | ---: | ---: |
| train | 15790 | 79.54% | 37575 |
| valid | 2069 | 10.42% | 4549 |
| test | 1992 | 10.03% | 4753 |
| guard 제외 | 1256 | 5.95% (v1 기준) | 3048 |

### 클래스별 bbox

| class | train | valid | test | 전체 |
| --- | ---: | ---: | ---: | ---: |
| AMR | 3900 | 451 | 535 | 4886 |
| cart | 321 | 31 | 62 | 414 |
| forklift | 7906 | 930 | 1035 | 9871 |
| ladder | 1580 | 168 | 294 | 2042 |
| pallet | 9134 | 1390 | 990 | 11514 |
| palletjack | 7315 | 723 | 872 | 8910 |
| person | 7419 | 856 | 965 | 9240 |

### 검증

- 유지 이미지: 19,851장
- 제외 이미지: 1,256장
- 신뢰 가능한 source key의 교차 split 누출: 0개
- timestamp 교차 split 최소 간격: 2.301614046초
- frame 계열 교차 split 최소 간격: {'frame': 6.0, 'pframe_us': 6.0, 'pframe': 6.0, 'fframe': None}
- 유지 group: 50개
- 각 manifest 경로의 이미지와 대응 label 존재 및 split 간 경로 중복 없음
- 원본, addverb_v1, annotation, taxonomy는 수정하지 않았으며 학습도 실행하지 않음

<!-- ADDVERB_GROUPED_SPLIT_END -->
