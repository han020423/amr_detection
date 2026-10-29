# 최종 5-class + LOCO 전체 검수본 통합 데이터셋

## 구성 변경

- 기존 Train: 18,756장 (기존 LOCO 858장)
- 새 Train 학습 노출: 21,860개 (고유 파일 20,806장, 새 LOCO 3,962장)
- 출처별 학습 노출: Addverb 15,790개, AI-Hub 2,108개, LOCO 3,962개
- 새 Train 빈 라벨 이미지: 5,781장 (탐지 대상이 없는 hard negative 포함)
- 기존 LOCO는 제거 후 새 정제본으로 교체하여 동일 원본의 중복 학습 방지
- 원본 및 기존 정제 이미지·라벨 수정 없음

## Train 클래스별 annotation 수

| 클래스 | 기존 | 재구성 후 | 증감 |
| --- | ---: | ---: | ---: |
| AMR | 3,900 | 3,900 | +0 |
| cart | 1,987 | 4,170 | +2,183 |
| forklift | 8,292 | 8,526 | +234 |
| palletjack | 7,992 | 9,417 | +1,425 |
| person | 8,838 | 9,424 | +586 |

## 누수 검사

- Train과 Validation/Test 사이 동일 파일 경로 중복 0건
- Train 내부 반복 노출: 1,054개(기존 AI-Hub 균형 샘플링 정책 유지)
- LOCO Train/Validation/Test 촬영 group 중복 0건
- 기존 Train 빈 라벨 이미지: 3,965장
