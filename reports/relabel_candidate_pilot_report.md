# Addverb 기준 반자동 재라벨링 파일럿 결과

## 목적과 범위

Addverb Warehouse의 7개 클래스를 기준으로 LOCO와 AI-Hub의 라벨 후보를
생성했다. Addverb로 학습한 YOLO11s와 Grounding DINO tiny를 함께 사용했으며,
SAM은 사용하지 않았다. 원본 이미지·annotation과 기존 학습 데이터는 수정하지
않았다.

이번 결과는 자동 확정 라벨이 아니다. 모든 출력은 `candidate_labels`와
`metadata`에 분리했고 `needs_review`, `is_ground_truth=false`로 표시했다.

## 데이터셋별 기존 라벨 처리

- LOCO: 의미가 같은 `forklift`, `pallet`, `pallet_truck→palletjack`만 보존
- LOCO: `stillage`, `small_load_carrier`는 `cart`로 추측하지 않고 배경으로 유지
- AI-Hub: 의미가 같은 `person`만 보존
- AI-Hub: `door`, `fixed_object`, `moving_object`는 Addverb 세부 클래스로 자동 변환하지 않음

## 600장 파일럿 결과

각 데이터셋의 여러 촬영 group을 순환하며 300장씩 골라 한 시퀀스에 치우치지
않도록 했다.

| 데이터셋 | 이미지 | 기존 라벨 박스 | 자동 추가 후보 | 합계 | 후보 없는 이미지 | 클래스 충돌 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| AI-Hub | 300 | 40 | 171 | 211 | 167 | 2 |
| LOCO | 300 | 8,658 | 56 | 8,714 | 4 | 2 |

### 클래스별 후보 수

| 데이터셋 | AMR | cart | forklift | ladder | pallet | palletjack | person |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| AI-Hub | 0 | 21 | 34 | 1 | 52 | 43 | 60 |
| LOCO | 0 | 21 | 37 | 2 | 8,492 | 129 | 33 |

LOCO의 `forklift`, `pallet`, `palletjack` 수에는 보존한 원본 annotation이
포함된다. LOCO에서 모델이 새로 제안한 대상은 원본에 없는 `cart`, `ladder`,
`person` 56개다. AI-Hub의 `person` 60개 중 40개는 기존 annotation이다.

## 임계값 조정 결과

1차 파일럿에서 화면 전체를 장비로 잡는 후보가 많아 클래스별 confidence와 화면
점유 면적 상한을 적용했다.

| 데이터셋 | 1차 후보 | 2차 후보 | 감소량 |
| --- | ---: | ---: | ---: |
| AI-Hub | 450 | 211 | 239개(53.1%) |
| LOCO 자동 추가분 | 313 | 56 | 257개(82.1%) |

후보 수는 줄었지만 AI-Hub에서 벽, 안내문, 산업 설비, 랙을 `cart`, `pallet`,
`palletjack` 등으로 잘못 제안하는 사례가 계속 확인됐다. 또한 같은 클래스와
IoU 0.3 이상으로 Addverb YOLO와 Grounding DINO가 동시에 동의한 후보는 파일럿
600장에서 0개였다. 현재 두 모델의 예측은 상호 검증 수단으로 보기 어렵다.

## 판단과 다음 작업

- LOCO 기존 3개 클래스와 AI-Hub `person` 원본 라벨은 통합 초안에 보존 가능
- LOCO의 누락 클래스 후보 56개는 사람이 개별 확인한 뒤에만 사용 가능
- AI-Hub 자동 후보 171개는 오탐률 산정 전에는 학습에 사용 불가
- 현재 품질로 전체 38,013장에 자동 후보를 확장하면 검수량과 잘못된 라벨이 함께 증가
- 우선 600장 후보를 `승인/클래스 수정/박스 수정/삭제`로 검수해 클래스별 precision과 장당 수정 시간을 측정
- 검수 결과가 충분한 클래스만 전량 후보 생성하고, 나머지는 수동 라벨링 대상으로 분리
- 검수 완료 전 재학습은 진행하지 않음

## 산출물

- 설정: `configs/taxonomy_addverb_v1.yaml`
- 생성기: `scripts/generate_relabel_candidates.py`
- 후보와 metadata: `data/processed/addverb_relabel_candidates_pilot_v2`
- 검수 목록: `data/processed/addverb_relabel_candidates_pilot_v2/review_manifest.csv`
- 시각화: `reports/figures/relabel_candidates`

## 검수 기반 반복 개선 현황 (2026-09-15)

- 세 번째 검수 묶음 100장: 최초 후보 310개, 최종 박스 329개
- 같은 클래스 승인 227개, 박스 수정 16개, 클래스 변경 1개, 삭제 66개, 누락 수동 추가 85개
- 후보 strict precision 0.784, recall 0.739으로 이전 묶음 0.529/0.685보다 개선
- 클래스별 후보 precision: cart 0.310, forklift 0.667, pallet 0.851, palletjack 0.000, person 0.778
- 검수 확정본 250장 중 고정 validation/test 30/30장을 유지하고 train 190장으로 Seed v3 구성
- Seed v3 고정 Test mAP@50 0.145로 Seed v2 0.103보다 개선
- YOLOE-26S visual prompt를 train-only 328장으로 누수 없이 평가: Test mAP@50 0.199
- YOLOE 개선은 person Test mAP@50 0.906에 집중되어 다음 후보에는 person 보완만 적용
- 다음 검수 100장 패키지 생성: 후보 393개, 후보 없는 이미지 29장
- 다음 후보 출처: Seed v3 360개, 기존 AI-Hub person 23개, YOLOE person 보완 10개
- Grounding DINO·SAM 미사용, 모든 후보는 계속 사람 검수 전 `needs_review` 상태

상세 결과는 `reports/aihub_seed_batch2a_review.md`,
`reports/e6_aihub_seed_v3_report.md`,
`reports/e6_yoloe26s_visual_prompt_report.md`에서 확인한다.
