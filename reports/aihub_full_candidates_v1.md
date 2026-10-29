# AI-Hub 전체 6-class 자동 라벨 후보 생성 결과

> 완료: 2026-09-15  
> 상태: 사람 검수 전 `needs_review`, 학습 미사용

## 적용 기준

- 최종 클래스: `AMR`, `cart`, `forklift`, `pallet`, `palletjack`, `person`
- 사용 모델: 최종 6-class Seed v1
- 후보 confidence: 0.05
- 기존 CVAT 검수 450장은 원본 경로 기준으로 정확히 제외
- AI-Hub 원본 `person` 박스만 의미가 같아 보존
- `door`, `fixed_object`, `moving_object`는 최종 세부 클래스와 의미가 달라 자동 변환하지 않음
- Grounding DINO·SAM 미사용
- 원본 이미지와 원본 annotation 수정 없음

0.05는 고정 AI-Hub Test 30장에서 0.03과 Recall 차이가 없었고, 600장
파일럿에서 후보 수를 433개에서 313개로 28% 줄여 저신뢰 오탐 검수 부담을
낮춘 값이다. 자동 후보의 confidence이므로 배포 추론 임계값으로 해석하지 않는다.

## 생성 결과

| 항목 | 수량 |
| --- | ---: |
| AI-Hub 전체 이미지 | 32,420 |
| 기존 사람 검수 이미지 | 450 |
| 이번 자동 후보 생성 이미지 | 31,970 |
| 후보가 1개 이상인 이미지 | 25,975 |
| 후보가 없는 이미지 | 5,995 |
| 전체 후보 박스 | 199,835 |
| Seed v1 모델 후보 | 194,243 |
| 보존한 AI-Hub 원본 person 박스 | 5,592 |

## 클래스별 후보 분포

| 클래스 | 후보 수 | 비율 |
| --- | ---: | ---: |
| AMR | 6 | 0.00% |
| cart | 14,047 | 7.03% |
| forklift | 3,575 | 1.79% |
| pallet | 162,482 | 81.31% |
| palletjack | 2,323 | 1.16% |
| person | 17,402 | 8.71% |

모델 후보 194,243개 중 confidence 0.05~0.10은 45,194개, 0.10~0.25는
46,082개, 0.25~0.50은 37,657개, 0.50 이상은 65,310개다. 후보가 20개를
초과한 이미지는 2,073장이며 50개를 초과한 이미지는 5장이다.

## 무결성 검사

- manifest 행 31,970개 및 고유 image key 31,970개 일치
- 후보 label 파일 31,970개 존재
- 상세 후보 CSV 행 199,835개와 요약 후보 수 일치
- 누락된 후보 label 경로 0건
- 허용 범위를 벗어난 class ID 0건
- 원본 split별 대상: train 24,792장, valid 3,564장, test 3,614장

## 해석과 다음 작업

- 모든 후보는 검수 편의를 위한 시작점이며 정답 annotation이 아님
- pallet 후보가 81.31%여서 전체를 그대로 승인·학습하면 기존 클래스 편향 반복 가능
- AMR 후보가 6개뿐이므로 AI-Hub에 실제 AMR 양성이 적거나 Seed가 거의 찾지 못한 상태
- 연속 영상 프레임이 많으므로 31,970장을 순서대로 모두 검수하지 않고, 시퀀스·시간
  간격·희소 클래스·낮은 confidence를 함께 고려한 검수 묶음 선정 필요
- 다음 Seed 재학습은 새 묶음을 사람이 검수한 뒤에만 진행

## 결과 위치

- 전체 목록: `data/processed/final_six_class/aihub_full_relabel_pool/relabel_manifest.csv`
- 검수 manifest: `data/processed/final_six_class/aihub_full_candidates_v1/review_manifest.csv`
- YOLO 후보: `data/processed/final_six_class/aihub_full_candidates_v1/candidate_labels`
- 후보 상세: `data/processed/final_six_class/aihub_full_candidates_v1/candidate_details.csv`
- 통계: `data/processed/final_six_class/aihub_full_candidates_v1/candidate_summary.csv`
- 시각 확인용 샘플: `data/processed/final_six_class/aihub_full_candidates_v1/visualizations`

