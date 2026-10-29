# AMR 객체탐지 프로젝트 보고서

> 생성 시각: 2026-09-10T09:48:31+09:00  
> 현재 단계: Dataset Audit 완료, taxonomy 사용자 승인 대기  
> 학습 상태: 시작하지 않음

## 1. 프로젝트 개요

산업용 AMR의 RGB 영상에서 사람, 운반 장비, 물류 적재물과 주요 장애물을 탐지하기 위한 PoC다. 이번 갱신은 `PROJECT_PLAN.md` 20~21절의 Dataset Audit 단계만 수행했다.

## 2. 시스템 적용 목표

추후 실제 AMR 카메라 데이터로 fine-tuning하고 ROS2 시스템에 연결할 수 있는 detection 모델의 데이터 기반을 만든다. 현재 Audit은 안전 LiDAR를 대체하거나 추적·분할 기능을 구현하지 않는다.

## 3. 사용 데이터셋

| 데이터셋 | 상태 | 실제 이미지 | bbox | 클래스 | 무 annotation 이미지 | 정확 중복 | partition 간 중복 | 구조 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| LOCO | 사용 가능 | 5593 | 151428 | 5 | 496 | 0 | 0 | subset-4:1231; subset-1:1140; subset-2:1109; subset-3:1107; subset-5:1006 |
| Addverb Warehouse | 사용 가능 | 21392 | 50636 | 7 | 0 | 0 | 0 | train:19795; valid:1185; test:412 |
| AI-Hub 로봇 관점 주행 영상 | 사용 가능 | 32420 | 161491 | 4 | 598 | 0 | 0 | Training:28764; Validation:3656 |

### LOCO

- 실제 경로: `C:\Users\RND-001\prj\amr_detection\loco`
- 상태/형식: 사용 가능 / COCO JSON
- 목적: 물류 운반 장비와 적재물의 세부 클래스를 확보
- 이미지/bbox: 5,593 / 151,428
- 실제 원본 클래스: small_load_carrier, forklift, pallet, stillage, pallet_truck
- 이미지 크기 분포: 1920x1080:1655; 1280x720:1460; 640x480:805; 1280x960:617; 1280x800:560
- YAML 선언 split 경로: 해당 없음/미확인
- 장점: 물류 특화 5개 클래스와 많은 bbox를 COCO 구조로 제공
- 한계: 공식 train/validation/test 분할이 없고 person·cart·amr·ladder 라벨 정의가 없음
- 확인 메모: 공식 train/validation/test 분할은 없고 subset-1~5 및 촬영 세션 폴더로 구성됩니다. 실제 이미지 5,593장 중 JSON에 등록되지 않은 496장은 annotation 없는 원본으로 분리 집계했습니다.
### Addverb Warehouse

- 실제 경로: `C:\Users\RND-001\prj\amr_detection\Warehouse_v1i`
- 상태/형식: 사용 가능 / YOLO txt + data.yaml
- 목적: 사람·AMR·카트·사다리를 포함한 창고 장애물 범위를 보완
- 이미지/bbox: 21,392 / 50,636
- 실제 원본 클래스: AMR, cart, forklift, ladder, pallet, palletjack, person
- 이미지 크기 분포: 640x640:21392
- YAML 선언 split 경로: train=../train/images(미존재); val=../valid/images(미존재); test=../test/images(미존재)
- 장점: train/valid/test가 분리되어 있고 초기 taxonomy 9개 중 7개 의미를 포함
- 한계: small_load_carrier·stillage 라벨 정의가 없고 data.yaml의 상대 split 경로가 실제 폴더와 맞지 않으며 촬영 시퀀스 누출 여부는 별도 확인 필요
- 확인 메모: train/valid/test가 분리된 YOLO 구조이며 class 이름과 순서는 data.yaml을 기준으로 했습니다.
### AI-Hub 로봇 관점 주행 영상

- 실제 경로: `C:\Users\RND-001\Downloads\121.로봇 관점 주행 영상 데이터`
- 상태/형식: 사용 가능 / 시퀀스별 COCO JSON
- 목적: 로봇 관점 국내 환경의 외부 검증/검수 후보 데이터
- 이미지/bbox: 32,420 / 161,491
- 실제 원본 클래스: door, fixed object, moving object, person
- 이미지 크기 분포: 3840x2160:32420
- YAML 선언 split 경로: 해당 없음/미확인
- 장점: Training/Validation이 주행 시퀀스 단위로 분리된 4K 로봇 관점 데이터
- 한계: moving/fixed object가 세부 장비를 합친 coarse label이고 별도 Test가 없으며 category ID 순서가 JSON마다 다름
- 확인 메모: Training 48개와 Validation 6개 시퀀스의 이미지/COCO JSON을 검사했습니다. 각 시퀀스 처음·마지막 이미지 108장을 실제로 열어 크기를 확인했고, 동영상 ZIP 3개는 열거나 해제하지 않았습니다. category ID는 JSON마다 달라 이름 기준으로 집계했고, 대소문자와 실제 'movin object' 오타만 명시적으로 정규화했습니다.

## 4. 데이터셋 분석 결과

| 데이터셋 | 원본 ID | 실제 클래스 | bbox 수 | 이미지 수 |
| --- | --- | --- | --- | --- |
| LOCO | 3 | small_load_carrier | 22151 | 1102 |
| LOCO | 5 | forklift | 598 | 449 |
| LOCO | 7 | pallet | 120445 | 4727 |
| LOCO | 10 | stillage | 5407 | 1111 |
| LOCO | 11 | pallet_truck | 2827 | 1502 |
| Addverb Warehouse | 0 | AMR | 5194 | 2362 |
| Addverb Warehouse | 1 | cart | 443 | 443 |
| Addverb Warehouse | 2 | forklift | 10555 | 6583 |
| Addverb Warehouse | 3 | ladder | 2217 | 2217 |
| Addverb Warehouse | 4 | pallet | 12722 | 5713 |
| Addverb Warehouse | 5 | palletjack | 9513 | 8477 |
| Addverb Warehouse | 6 | person | 9992 | 7436 |
| AI-Hub 로봇 관점 주행 영상 | 파일별 상이(1,2,3,4) | door | 6729 | 5255 |
| AI-Hub 로봇 관점 주행 영상 | 파일별 상이(1,2,3,4) | fixed object | 148564 | 30959 |
| AI-Hub 로봇 관점 주행 영상 | 파일별 상이(1,2,3,4) | moving object | 528 | 521 |
| AI-Hub 로봇 관점 주행 영상 | 파일별 상이(1,2,3,4) | person | 5670 | 4966 |

- LOCO JSON의 최상위 key는 `images`, `categories`, `annotations`이며 `path`, `image_id`, `category_id`, `bbox`를 실제로 사용했다. 실제 파일 5,593장 중 JSON 등록 5,097장과 미등록 496장을 구분했다.
- Addverb는 `data.yaml`의 실제 names 순서와 split별 `images`/`labels`를 사용했다.
- Addverb의 실제 split 폴더는 `Warehouse_v1i/train|valid|test/images`지만 원본 `data.yaml`은 `../train|valid|test/images`를 가리켜 YAML 위치 기준으로 모두 존재하지 않는다. 원본을 수정하지 않았으며 학습 전 별도 설정에서 바로잡아야 한다.
- Addverb에서 byte가 완전히 같은 중복 이미지 0장(0그룹)을 찾았다. partition 간 중복은 0장이고, 동일 이미지 그룹의 label 불일치는 0그룹이다.
- AI-Hub는 시퀀스별 COCO JSON 54개를 실제로 확인했다. 네 클래스의 숫자 ID 순서가 JSON마다 달라 각 파일의 `categories`를 거쳐 이름 기준으로만 집계했다. 동영상 ZIP 3개는 열거나 해제하지 않았다.
- 상세 수치와 검증 필드는 `dataset_statistics.csv`, `class_statistics.csv`, 문제 상세는 `audit_issues.csv`에 있다.
- bbox 샘플은 LOCO 20장, Addverb 20장, AI-Hub 20장을 생성했다.

## 5. 데이터셋 간 라벨 문제

| 공통 클래스 | LOCO | Addverb | AI-Hub |
| --- | --- | --- | --- |
| person | 없음 | 있음 | 있음 |
| forklift | 있음 | 있음 | 없음 |
| pallet_truck | 있음 | 있음 | 없음 |
| cart | 없음 | 있음 | 없음 |
| amr | 없음 | 있음 | 없음 |
| pallet | 있음 | 있음 | 없음 |
| small_load_carrier | 있음 | 없음 | 없음 |
| stillage | 있음 | 없음 | 없음 |
| ladder | 없음 | 있음 | 없음 |

`없음`은 해당 원본 taxonomy에 그 클래스 정의가 없다는 뜻이지, 이미지에 객체가 실제로 존재한다는 뜻은 아니다. 다만 통합 taxonomy로 그대로 학습할 때 그 객체가 등장하면 background로 학습될 수 있으므로 시각 검수와 후속 누락 후보 탐지가 필요하다. `있음`도 개별 instance가 모두 라벨링됐음을 보장하지 않는다.

## 6. Taxonomy 설계

현재 `configs/taxonomy.yaml`은 person, forklift, pallet_truck, cart, amr, pallet, small_load_carrier, stillage, ladder의 9-class 초안이다. Audit 결과를 사용자가 승인하기 전에는 최종 taxonomy가 아니다.

## 7. Class Mapping

| 데이터셋 | 원본 클래스 | 공통 클래스 초안 | 판정 | 상태 |
| --- | --- | --- | --- | --- |
| LOCO | small_load_carrier | small_load_carrier | 유지 | 사용자 승인 대기 |
| LOCO | forklift | forklift | 유지 | 사용자 승인 대기 |
| LOCO | pallet | pallet | 유지 | 사용자 승인 대기 |
| LOCO | stillage | stillage | 유지 | 사용자 승인 대기 |
| LOCO | pallet_truck | pallet_truck | 유지 | 사용자 승인 대기 |
| Addverb Warehouse | AMR | amr | 유지 | 사용자 승인 대기 |
| Addverb Warehouse | cart | cart | 유지 | 사용자 승인 대기 |
| Addverb Warehouse | forklift | forklift | 유지 | 사용자 승인 대기 |
| Addverb Warehouse | ladder | ladder | 유지 | 사용자 승인 대기 |
| Addverb Warehouse | pallet | pallet | 유지 | 사용자 승인 대기 |
| Addverb Warehouse | palletjack | pallet_truck | 통합 | 사용자 승인 대기 |
| Addverb Warehouse | person | person | 유지 | 사용자 승인 대기 |
| AI-Hub 로봇 관점 주행 영상 | door | (유보) | 재라벨링 필요 | 사용자 승인 대기 |
| AI-Hub 로봇 관점 주행 영상 | fixed object | (유보) | 재라벨링 필요 | 사용자 승인 대기 |
| AI-Hub 로봇 관점 주행 영상 | moving object | (유보) | 재라벨링 필요 | 사용자 승인 대기 |
| AI-Hub 로봇 관점 주행 영상 | person | person | 유지 | 사용자 승인 대기 |

LOCO의 실제 이름은 공백형 예상치가 아니라 underscore 형식이었다. Addverb의 원본 `AMR`은 대소문자만 정규화해 `amr`로 유지하고, `palletjack`만 의미가 대응되는 `pallet_truck` 통합 초안으로 두었다. AI-Hub에서는 `person`만 공통 person으로 유지하며, `moving object`, `fixed object`, `door`는 세부 의미를 임의로 추측하지 않고 매핑을 유보했다.

## 8. Missing Annotation 보완

현재 단계에서는 원본 annotation을 수정하거나 pseudo-label을 만들지 않았다. 다음 단계가 승인되면 pretrained detector의 누락 후보를 별도 저장하고 bbox 시각화 후 사람이 검수한 것만 병합해야 한다. 우선 검토 대상은 LOCO의 person/cart/amr/ladder, Addverb의 small_load_carrier/stillage, AI-Hub coarse label 내부의 실제 장비 종류다.

## 9. 모델 학습 조건

아직 정의하거나 실행하지 않았다. Dataset Audit과 taxonomy 승인 전에는 학습하지 않는 계획을 유지한다.

## 10. 모델 비교 결과

학습 전 단계이므로 결과 없음.

## 11. 오류 분석

Audit 검증 이슈는 총 1,106건이다. `audit_issues.csv`에서 누락 파일, 손상 이미지, 잘못된 class ID/bbox 등을 구분한다. bbox 샘플은 `reports/figures/bbox_samples`에서 사람이 직접 확인할 수 있다.

| 데이터셋 | 이슈 유형 | 건수 |
| --- | --- | --- |
| AI-Hub 로봇 관점 주행 영상 | category_id_order_varies_by_json | 1 |
| AI-Hub 로봇 관점 주행 영상 | category_name_typo | 1 |
| AI-Hub 로봇 관점 주행 영상 | category_name_variant | 4 |
| AI-Hub 로봇 관점 주행 영상 | invalid_bbox | 3 |
| AI-Hub 로봇 관점 주행 영상 | registered_without_annotation_review | 598 |
| Addverb Warehouse | yaml_split_path_mismatch | 3 |
| LOCO | image_not_registered_in_coco | 496 |

## 12. 최종 모델 선정

학습 전 단계이므로 선정하지 않음.

## 13. 한계

- AI-Hub는 별도 Test split이 없고 moving/fixed object가 세부 장비를 구분하지 않는 coarse label이다.
- AI-Hub category ID 의미가 JSON마다 달라 전역 ID mapping을 사용할 수 없다.
- Missing Annotation은 라벨 정의의 유무로 위험을 선별했을 뿐, 모든 이미지의 실제 누락 객체를 확정한 결과가 아니다.
- LOCO의 JSON 미등록 이미지 496장은 어떤 클래스 객체가 들어 있는지 아직 사람 검수하지 않았다. 통합 학습에 사용해서는 안 된다.
- 정확 중복 검사는 파일 byte가 완전히 같은 경우만 찾으므로 재인코딩·crop·augmentation 유사 이미지는 포함하지 않는다.
- 연속 프레임 또는 동일 촬영 장면이 Addverb split 사이에 섞였는지는 이번 파일/annotation Audit만으로 확정하지 않았다.

## 14. 향후 계획

1. 사용자가 9-class taxonomy와 mapping 초안을 검토·승인한다.
2. AI-Hub는 주행 시퀀스 단위로 train/validation/test 후보를 나누고 클래스 분포를 비교한다.
3. coarse label 처리 방침 승인 후에만 YOLO 변환, 통합 데이터셋 구축, Missing Annotation 후보 검수로 진행한다.
4. Dataset Audit과 split 승인 전에는 모델 학습을 시작하지 않는다.

<!-- ADDVERB_PREPARATION_START -->
## Addverb-only 정제본 준비 결과

> 갱신 시각: 2026-09-09T16:08:22+09:00  
> 학습 상태: 시작하지 않음

- 원본: `C:\Users\RND-001\prj\amr_detection\Warehouse_v1i`
- 정제본: `C:\Users\RND-001\prj\amr_detection\data\processed\addverb_v1`
- 정제본 설정: `C:\Users\RND-001\prj\amr_detection\data\processed\addverb_v1\data.yaml`
- 중복 판정: 이미지 byte SHA-256 완전 일치
- 보존 정책: 그룹당 한 이미지-label 쌍, 교차 split 중복이면 test > valid > train 우선
- 클래스 처리: 원본 7개 class ID와 이름을 그대로 보존, mapping/변환 없음
- 원본 수정: 없음. 정제본은 독립 파일 복사본이다.

| split | 원본 이미지 | 정제 이미지 | 제외 | 원본 bbox | 정제 bbox |
| --- | --- | --- | --- | --- | --- |
| train | 19795 | 19510 | 285 | 46925 | 46214 |
| valid | 1185 | 1185 | 0 | 2783 | 2783 |
| test | 412 | 412 | 0 | 928 | 928 |
| total | 21392 | 21107 | 285 | 50636 | 49925 |

| 원본 ID | 클래스 | 원본 bbox | 정제 bbox | 제외 bbox |
| --- | --- | --- | --- | --- |
| 0 | AMR | 5194 | 5144 | 50 |
| 1 | cart | 443 | 441 | 2 |
| 2 | forklift | 10555 | 10406 | 149 |
| 3 | ladder | 2217 | 2180 | 37 |
| 4 | pallet | 12722 | 12524 | 198 |
| 5 | palletjack | 9513 | 9387 | 126 |
| 6 | person | 9992 | 9843 | 149 |

제외한 이미지와 대응 label은 285쌍이다. 모든 중복 그룹에서 label 의미가 같음을 확인했다. 제거 상세와 SHA-256은 `reports/addverb_duplicate_report.csv`, 전후 통계는 `reports/addverb_processed_statistics.csv`에 기록했다.
<!-- ADDVERB_PREPARATION_END -->

<!-- CLASS_DISTRIBUTION_START -->
## 클래스 분포 분석

> 갱신 시각: 2026-09-09T16:28:33+09:00  
> 대상: LOCO 원본, Addverb 원본, Addverb 정확 중복 제거 정제본  
> AI-Hub: 이 LOCO/Addverb 전용 분석에서는 제외하며 `aihub_audit_report.md`에서 별도 집계

### LOCO 원본

| ID | 클래스 | bbox | bbox 비율 | 포함 이미지 | 이미지 비율 | 양성 이미지당 bbox |
| --- | --- | --- | --- | --- | --- | --- |
| 7 | pallet | 120,445 | 79.54% | 4,727 | 92.74% | 25.48 |
| 3 | small_load_carrier | 22,151 | 14.63% | 1,102 | 21.62% | 20.10 |
| 10 | stillage | 5,407 | 3.57% | 1,111 | 21.80% | 4.87 |
| 11 | pallet_truck | 2,827 | 1.87% | 1,502 | 29.47% | 1.88 |
| 5 | forklift | 598 | 0.39% | 449 | 8.81% | 1.33 |

최다 클래스는 `pallet` 79.54%, 최소 클래스는 `forklift` 0.39%이며 bbox 최대/최소 비율은 201.41:1이다.

| partition | small_load_carrier | forklift | pallet | stillage | pallet_truck | 전체 bbox |
| --- | --- | --- | --- | --- | --- | --- |
| subset-1 | 8911 | 5 | 13275 | 1978 | 594 | 24763 |
| subset-2 | 4299 | 138 | 34016 | 2997 | 231 | 41681 |
| subset-3 | 2281 | 188 | 23448 | 402 | 308 | 26627 |
| subset-4 | 0 | 119 | 39022 | 29 | 559 | 39729 |
| subset-5 | 6660 | 148 | 10684 | 1 | 1135 | 18628 |
### Addverb 원본

| ID | 클래스 | bbox | bbox 비율 | 포함 이미지 | 이미지 비율 | 양성 이미지당 bbox |
| --- | --- | --- | --- | --- | --- | --- |
| 4 | pallet | 12,722 | 25.12% | 5,713 | 26.71% | 2.23 |
| 2 | forklift | 10,555 | 20.84% | 6,583 | 30.77% | 1.60 |
| 6 | person | 9,992 | 19.73% | 7,436 | 34.76% | 1.34 |
| 5 | palletjack | 9,513 | 18.79% | 8,477 | 39.63% | 1.12 |
| 0 | AMR | 5,194 | 10.26% | 2,362 | 11.04% | 2.20 |
| 3 | ladder | 2,217 | 4.38% | 2,217 | 10.36% | 1.00 |
| 1 | cart | 443 | 0.87% | 443 | 2.07% | 1.00 |

최다 클래스는 `pallet` 25.12%, 최소 클래스는 `cart` 0.87%이며 bbox 최대/최소 비율은 28.72:1이다.

| partition | AMR | cart | forklift | ladder | pallet | palletjack | person | 전체 bbox |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| train | 4900 | 412 | 9777 | 2084 | 11863 | 8698 | 9191 | 46925 |
| valid | 251 | 24 | 565 | 117 | 661 | 577 | 588 | 2783 |
| test | 43 | 7 | 213 | 16 | 198 | 238 | 213 | 928 |
### Addverb 정제본

| ID | 클래스 | bbox | bbox 비율 | 포함 이미지 | 이미지 비율 | 양성 이미지당 bbox |
| --- | --- | --- | --- | --- | --- | --- |
| 4 | pallet | 12,524 | 25.09% | 5,631 | 26.68% | 2.22 |
| 2 | forklift | 10,406 | 20.84% | 6,483 | 30.71% | 1.61 |
| 6 | person | 9,843 | 19.72% | 7,326 | 34.71% | 1.34 |
| 5 | palletjack | 9,387 | 18.80% | 8,363 | 39.62% | 1.12 |
| 0 | AMR | 5,144 | 10.30% | 2,340 | 11.09% | 2.20 |
| 3 | ladder | 2,180 | 4.37% | 2,180 | 10.33% | 1.00 |
| 1 | cart | 441 | 0.88% | 441 | 2.09% | 1.00 |

최다 클래스는 `pallet` 25.09%, 최소 클래스는 `cart` 0.88%이며 bbox 최대/최소 비율은 28.40:1이다.

| partition | AMR | cart | forklift | ladder | pallet | palletjack | person | 전체 bbox |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| train | 4850 | 410 | 9628 | 2047 | 11665 | 8572 | 9042 | 46214 |
| valid | 251 | 24 | 565 | 117 | 661 | 577 | 588 | 2783 |
| test | 43 | 7 | 213 | 16 | 198 | 238 | 213 | 928 |

### 해석

- LOCO는 `pallet` 비중이 매우 높고 `forklift`가 매우 적어 Addverb와 함께 사용하지 않더라도 단독 학습 시 강한 불균형 대응이 필요하다.
- LOCO의 환경별 편차도 크다. `small_load_carrier`는 subset-4에 0개이고, `stillage`는 subset-5에 1개뿐이며, `forklift`는 subset-1에 5개뿐이다.
- Addverb는 pallet/forklift/person/palletjack 네 클래스가 비교적 비슷하지만 `cart`가 1% 미만으로 가장 부족하다.
- Addverb 정제본 test의 bbox는 `cart` 7개, `ladder` 16개, `AMR` 43개뿐이다. 현재 test에서 이 클래스들의 AP/Recall은 표본 수가 작아 변동성이 클 수 있다.
- 정확 중복 제거로 Addverb bbox 711개가 제외됐지만 클래스별 비율은 거의 변하지 않았다. 정제본의 분포가 원본과 구조적으로 같다는 뜻이다.
- 클래스 포함 이미지 비율은 한 이미지에 여러 클래스가 함께 등장하므로 합계가 100%가 되지 않는다.
- 현재 Addverb 정제본은 원본 이름 `AMR`, `palletjack`과 원본 ID를 유지한다. taxonomy 승인 전이므로 `amr`, `pallet_jack` 변환은 아직 하지 않았다.
- 수치 분포만으로 일반화 가능성을 판단할 수 없다. 특히 `cart`가 여러 촬영 시퀀스와 환경에 분산되어 있는지 다음 split/유사 프레임 검사에서 확인해야 한다.
<!-- CLASS_DISTRIBUTION_END -->

<!-- ADDVERB_SPLIT_AUDIT_START -->
## Addverb split 품질 Audit

> 갱신 시각: 2026-09-09T17:14:14+09:00  
> 대상: `C:\Users\RND-001\prj\amr_detection\data\processed\addverb_v1`  
> 상태: 현재 split은 학습/공식 평가에 사용하기 전에 재구성 필요

### source key 누출과 숫자 파일명 오탐 정정

Roboflow 파일명의 `.rf.<hash>` 앞부분이 여러 split에 나타난 그룹은 총 **305개**다. 이 중 timestamp/frame 계보가 있는 **264개, 1,029장**만 신뢰 가능한 동일 source key로 분류한다. 순수 숫자 파일명의 **41개 그룹**은 서로 다른 촬영본에서 번호가 재사용된 충돌이며 동일 사진으로 확정하지 않는다.

| split | 전체 이미지 | 신뢰 가능한 동일 key 이미지 | 비율 |
| --- | --- | --- | --- |
| train | 19510 | 765 | 3.92% |
| valid | 1185 | 264 | 22.28% |
| test | 412 | 0 | 0.00% |

| split 조합 | 원본 frame key 그룹 |
| --- | --- |
| train+valid | 264 |

신뢰 가능한 key 기준으로 valid 이미지의 22.28%가 train과 같은 timestamp+camera key에 연결된다. 숫자 이름 오탐은 이 비율에 포함하지 않았다.

### Perceptual hash 후보

64-bit pHash Hamming distance 8 이하인 교차 split 최근접 후보는 1,532장이다. 이 중 신뢰 가능한 동일 source key 후보는 55장, 숫자 이름이 우연히 같은 후보는 17장, key가 다른 추가 시각 유사 후보는 1,460장이다. pHash가 같아도 다른 사진일 수 있으므로 모두 확정 중복이 아닌 검수 후보로만 취급한다.

| split/거리 구간 | 가장 가까운 후보 이미지 수 |
| --- | --- |
| train-test:0-2 | 242 |
| train-test:3-4 | 38 |
| train-test:5-8 | 43 |
| train-valid:0-2 | 735 |
| train-valid:3-4 | 74 |
| train-valid:5-8 | 119 |
| valid-test:0-2 | 197 |
| valid-test:3-4 | 38 |
| valid-test:5-8 | 46 |

### 연속 프레임 근접도

| 형식 | 그룹 | 대상 split | 이미지 | 중앙 최근접 거리 | 동일 값 | 매우 근접 |
| --- | --- | --- | --- | --- | --- | --- |
| timestamp | camera1 | valid | 234 | 0.611984 seconds | 0 | 183 |
| timestamp | camera1 | test | 105 | 0.60062 seconds | 0 | 88 |
| timestamp | camera2 | valid | 221 | 0.600438 seconds | 0 | 180 |
| timestamp | camera2 | test | 103 | 0.617177 seconds | 0 | 82 |
| timestamp | camera3 | valid | 104 | 0.599961 seconds | 0 | 84 |
| timestamp | camera3 | test | 57 | 0.584114 seconds | 0 | 47 |
| timestamp | camera4 | valid | 380 | 0.0 seconds | 264 | 375 |
| timestamp | camera4 | test | 34 | 0.589319 seconds | 0 | 32 |
| frame | frame | valid | 108 | 1.0 frames | 0 | 96 |
| frame | frame | test | 44 | 1.0 frames | 0 | 37 |
| pframe | pframe | valid | 61 | 1.0 frames | 0 | 56 |
| pframe | pframe | test | 25 | 1.0 frames | 0 | 25 |

timestamp와 frame 번호가 인접한 이미지는 byte나 source key가 달라도 거의 같은 촬영 장면일 수 있다. 파일명만으로 촬영 장소 경계를 완전히 복원할 수 없으므로, 같은 카메라의 연속 구간을 하나의 group으로 묶은 뒤 group 단위로 split해야 한다.

### 결론과 재구성 원칙

- exact duplicate 285장을 제거한 현재 `addverb_v1`에도 timestamp 및 연속 촬영 구간 누출이 남아 있다.
- timestamp/frame 계보가 분명한 같은 source key의 augmentation만 같은 split에 둔다.
- 순수 숫자 파일명은 같은 숫자라는 이유로 합치지 않고 평가 split에서 제외한다.
- timestamp-camera 연속 구간, `frame_*`, `pframe_*` 연속 구간도 가능한 한 같은 split에 둔다.
- test와 valid를 우선 고정한 뒤 같은 source/sequence의 train 이미지를 이동 또는 제외해 평가 오염을 막는다.
- `cart`, `ladder`, `AMR`의 test 표본이 이미 적으므로 단순 삭제보다 group 기반 80/10/10 재분할안을 먼저 산출해야 한다.
- 이 Audit에서는 split 이동·삭제, taxonomy 변환, 학습을 수행하지 않았다.
- 상세 그룹은 `reports/addverb_split_source_leakage.csv`, pHash 후보는 `reports/addverb_near_duplicate_pairs.csv`에 있다. 동일 source 비교 12장과 source가 다른 pHash 후보 비교 12장은 `reports/figures/addverb_split_leakage`에 있다.
<!-- ADDVERB_SPLIT_AUDIT_END -->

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

<!-- E0_PRETRAINED_BASELINE_START -->
## E0 COCO 사전학습 모델 기준선

> 실행 시각: 2026-09-10T10:23:45+09:00  
> 상태: YOLO11n/YOLO11s 추론 완료, 학습 미실행

## 실행 목적과 조건

E0는 모델을 학습시키는 단계가 아니라 GPU 환경, 이미지 입력, bbox 출력, 결과 저장이 정상 동작하는지 확인하는 단계다. 누출 방지 처리된 Addverb test split에서 클래스 균형 표본을 고르고 두 모델에 완전히 같은 이미지를 입력했다.

- test manifest: `C:\Users\RND-001\prj\amr_detection\data\processed\addverb_v2_grouped\test.txt`
- 전체 test 이미지: 1,992장
- 추론 표본: 60장 (seed=42)
- 입력 크기: 640px
- confidence / NMS IoU: 0.25 / 0.7
- batch: 1
- device: NVIDIA GeForce RTX 5070 Ti (CUDA)
- Python / PyTorch / CUDA build: 3.12.14 / 2.12.0+cu130 / 13.0
- Ultralytics: 8.4.146

## 표본의 Addverb 정답 분포

| 클래스 | bbox | 포함 이미지 |
| --- | ---: | ---: |
| AMR | 20 | 14 |
| cart | 9 | 9 |
| forklift | 31 | 28 |
| ladder | 18 | 18 |
| pallet | 49 | 27 |
| palletjack | 18 | 17 |
| person | 37 | 18 |

## 모델별 실행 결과

속도는 모델별 CUDA warm-up 5회를 제외한 batch 1 결과다. FPS는 모델의 순수 inference 시간으로 계산했으므로 파일 읽기·전처리·후처리를 포함한 실제 시스템 FPS와는 다르다.

| 모델 | 파라미터 | 전처리 ms | 추론 ms | 후처리 ms | 추론 FPS | 전체 예측 bbox |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| yolo11n | 2,624,080 | 0.84 | 5.86 | 0.89 | 170.70 | 68 |
| yolo11s | 9,458,752 | 0.84 | 6.12 | 0.86 | 163.38 | 63 |

이번 60장 실행에서 두 모델의 평균 추론시간 차이는 4.5%였다. 짧은 GPU 표본 측정은 실행 순서와 시스템 부하의 영향을 받으므로, 이 값만으로 모델 속도 서열을 확정하지 않는다.

### COCO 예측 클래스 분포

- **yolo11n**: person: 43, car: 13, traffic light: 4, bus: 2, suitcase: 2, backpack: 1, airplane: 1, bicycle: 1, truck: 1
- **yolo11s**: person: 50, bus: 3, car: 3, traffic light: 1, bench: 1, skateboard: 1, airplane: 1, suitcase: 1, truck: 1, chair: 1

### person 한정 IoU 0.5 비교

Addverb와 COCO에서 이름과 의미가 직접 일치하는 person에만 정답-예측 bbox를 일대일 대응했다. 이는 60장 표본의 간이 진단이며 정식 validation 지표가 아니다.

| 모델 | TP | FP | FN | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| yolo11n | 29 | 14 | 8 | 0.674 | 0.784 |
| yolo11s | 33 | 17 | 4 | 0.660 | 0.892 |

## 해석

- COCO 사전학습 모델은 폐쇄형 80-class detector이므로 Addverb의 AMR, cart, forklift, ladder, pallet, palletjack이라는 프로젝트 클래스명을 출력할 수 없다. 비슷하게 보이는 물체를 truck, car, bench 등으로 검출해도 정답 클래스로 임의 변환하지 않았다.
- 따라서 E0의 전체 예측 bbox 수는 7-class 정확도를 뜻하지 않는다. 이 단계에서 확인 가능한 것은 추론 파이프라인, 속도, 범용 객체의 정성적 검출 양상과 person의 제한적 성능이다.
- 프로젝트 7개 클래스의 Precision/Recall/mAP는 Addverb로 fine-tuning한 E2 이후에만 올바르게 평가할 수 있다.
- 본 실행에서는 optimizer, epoch, weight update를 사용하지 않았으며 원본 및 processed 데이터도 수정하지 않았다.

## 생성물

- `reports/e0_sample_manifest.csv`: 두 모델에 공통으로 사용한 표본
- `reports/e0_image_results.csv`: 이미지별 속도 및 검출 요약
- `reports/e0_predictions.csv`: 예측 bbox 전체
- `reports/experiment_results.csv`: 모델별 기준선 요약
- `reports/e0_pretrained_baseline/<model>/`: 예측 시각화
<!-- E0_PRETRAINED_BASELINE_END -->

<!-- E2_ADDVERB_START -->
## E2 Addverb fine-tuning 결과

> 갱신 시각: 2026-09-10T12:08:59+09:00  
> 데이터: group 기반 누출 방지 split  
> 완료 모델: yolo11n, yolo11s

## 학습 조건

- data.yaml: `C:\Users\RND-001\prj\amr_detection\data\processed\addverb_v2_grouped\data.yaml`
- 클래스: AMR, cart, forklift, ladder, pallet, palletjack, person
- split: train 15,790 / valid 2,069 / test 1,992
- 입력 크기 / batch: 640 / 16
- 최대 epochs / early stopping patience: 30 / 10
- optimizer: AdamW, lr0=0.001, cosine decay, weight_decay=0.0005
- augmentation: HSV, translate=0.1, scale=0.5, horizontal flip=0.5, mosaic=1.0, 마지막 10 epoch mosaic 해제
- seed: 42, deterministic=True, AMP=True
- 환경: Python 3.12.14, PyTorch 2.12.0+cu130, CUDA 13.0, Ultralytics 8.4.146

첫 E2 기준선에서는 클래스 oversampling이나 class weight를 적용하지 않았다. 특히 cart 데이터 부족에 따른 Recall/AP 저하를 실제 결과로 확인한 뒤 보정 여부를 결정한다.

## 전체 test 결과

| 모델 | 완료 epoch | best epoch | Precision | Recall | mAP50 | mAP50-95 | 추론 ms/장 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| yolo11n | 30 | 24 | 0.5672 | 0.6126 | 0.5647 | 0.2420 | 0.97 |
| yolo11s | 27 | 17 | 0.5632 | 0.6228 | 0.5890 | 0.2843 | 1.97 |

## 클래스별 test 결과

### yolo11n

| 클래스 | Precision | Recall | AP50 | AP50-95 |
| --- | ---: | ---: | ---: | ---: |
| AMR | 0.4520 | 0.4916 | 0.3386 | 0.0895 |
| cart | 0.1445 | 0.0645 | 0.0248 | 0.0059 |
| forklift | 0.6352 | 0.9120 | 0.8996 | 0.4227 |
| ladder | 0.9939 | 0.9966 | 0.9950 | 0.1260 |
| pallet | 0.4014 | 0.3989 | 0.3219 | 0.2036 |
| palletjack | 0.8118 | 0.7271 | 0.8134 | 0.6261 |
| person | 0.5318 | 0.6974 | 0.5594 | 0.2199 |

### yolo11s

| 클래스 | Precision | Recall | AP50 | AP50-95 |
| --- | ---: | ---: | ---: | ---: |
| AMR | 0.5567 | 0.5888 | 0.4861 | 0.1458 |
| cart | 0.0563 | 0.0161 | 0.0094 | 0.0022 |
| forklift | 0.6361 | 0.9256 | 0.9076 | 0.4972 |
| ladder | 0.9250 | 0.9231 | 0.9173 | 0.2593 |
| pallet | 0.4922 | 0.4465 | 0.4511 | 0.2522 |
| palletjack | 0.8317 | 0.7424 | 0.8299 | 0.6341 |
| person | 0.4447 | 0.7171 | 0.5216 | 0.1994 |

## 모델 비교 판단

YOLO11s는 YOLO11n보다 test Recall이 +1.02%p, mAP50-95가 +4.23%p 높다. 프로젝트가 False Negative와 Recall을 우선하므로 현재 Addverb 기준 주력 후보는 YOLO11s다. 다만 현장 외부 데이터 검증 전이므로 최종 모델로 확정하지 않는다.

- YOLO11s 개선: AMR, forklift, pallet, palletjack, person의 Recall과 전체 mAP 향상
- YOLO11n 장점: 더 짧은 추론시간과 더 높은 ladder/cart Recall. 단, cart는 두 모델 모두 실사용 불가 수준
- 가장 큰 공통 문제: cart 극심한 미검출, pallet·AMR의 낮은 Recall, person의 낮은 Precision

## 실제 오류 분석

YOLO11s normalized confusion matrix에서 cart 정답은 거의 모두 background로 빠졌다. pallet과 AMR도 background 방향의 누락이 크며, person은 미검출과 background 오검출이 함께 나타난다. 반면 forklift와 ladder의 대각선 비율은 높아 클래스 구분 자체는 비교적 안정적이다.

ladder는 Recall/AP50은 높지만 AP50-95가 상대적으로 낮다. 이는 물체 존재는 찾더라도 bbox 위치가 엄격한 IoU 기준에서 충분히 정확하지 않다는 뜻이다. cart는 학습 bbox 자체가 매우 적으므로 단순 epoch 추가보다 데이터 추가 또는 검수된 oversampling이 먼저 필요하다.

- confusion matrix: `reports/confusion_matrix/e2_<model>_normalized.png`
- 정답/예측 비교: `reports/prediction_samples/e2/<model>/`

## 해석 기준

- 모델 선택은 mAP만 보지 않고 프로젝트 우선 지표인 Recall과 클래스별 False Negative를 함께 본다.
- test는 validation으로 best weight를 고른 뒤 한 번 평가했으며 모델 선택이나 학습에 사용하지 않았다.
- cart는 전체 Addverb bbox의 1% 미만인 희소 클래스이므로 다른 클래스보다 결과 변동이 클 수 있다.
- 다음 단계에서는 confusion matrix와 실제 실패 이미지를 확인한 뒤 데이터 보정 또는 학습 조건 변경을 결정한다.
<!-- E2_ADDVERB_END -->

<!-- YOLOE_ADDVERB_TEST_START -->
## YOLOE-11S Addverb test 결과

> 실행 시각: 2026-09-10T13:24:14+09:00  
> 상태: text-prompt zero-shot inference 완료, YOLOE 학습 미실행

## 조건

- test: `addverb_v2_grouped/test.txt` 전체 1,992장
- YOLOE weight: `C:\Users\RND-001\prj\amr_detection\weights\pretrained\yoloe-11s-seg.pt`
- 입력 크기 / batch: 640 / 16
- AP용 confidence / NMS IoU: 0.001 / 0.7
- 고정 Precision·Recall: confidence 0.25, IoU 0.5
- metric: bbox-only 101-point interpolation; segmentation mask 미평가
- 환경: Python 3.12.14, PyTorch 2.12.0+cu130, CUDA 13.0, Ultralytics 8.4.146

YOLOE 공식 checkpoint는 segmentation 모델이지만 Addverb는 bbox annotation만 제공한다. 따라서 mask를 요구하는 공식 segmentation validator 대신 동일 class_id의 box를 직접 매칭했다. 비교용 fine-tuned YOLO11s도 같은 코드로 재평가했다.

## Text prompt

| Addverb 클래스 | YOLOE prompt |
| --- | --- |
| AMR | autonomous mobile robot |
| cart | warehouse cart |
| forklift | forklift |
| ladder | ladder |
| pallet | wooden pallet |
| palletjack | pallet jack |
| person | person |

## 동일 evaluator 비교

| 모델 | 학습 | Precision@0.25 | Recall@0.25 | mAP50 | mAP50-95 | 추론 ms/장 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| yoloe-11s | X | 0.2517 | 0.2788 | 0.2749 | 0.0906 | 2.35 |
| yolo11s-finetuned | O | 0.5957 | 0.5789 | 0.5983 | 0.2692 | 1.65 |

## 클래스별 YOLOE 결과

| 클래스 | GT bbox | 예측@0.25 | Precision | Recall | AP50 | AP50-95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| AMR | 535 | 51 | 0.0196 | 0.0019 | 0.0022 | 0.0011 |
| cart | 62 | 195 | 0.0410 | 0.1290 | 0.0193 | 0.0062 |
| forklift | 1035 | 200 | 0.3000 | 0.0580 | 0.1359 | 0.0544 |
| ladder | 294 | 259 | 0.9421 | 0.8299 | 0.9040 | 0.1944 |
| pallet | 990 | 0 | 0.0000 | 0.0000 | 0.0211 | 0.0107 |
| palletjack | 872 | 0 | 0.0000 | 0.0000 | 0.0085 | 0.0052 |
| person | 965 | 1961 | 0.4590 | 0.9326 | 0.8335 | 0.3625 |

## 해석

동일 평가기에서 fine-tuned YOLO11s는 zero-shot YOLOE보다 macro Recall이 30.01%p, mAP50-95가 17.86%p 높았다.

- YOLOE는 사용자 입력 단어를 바꿔 즉시 새 대상을 시험할 수 있다는 장점이 있지만, 현장 용어와 촬영 시점·거리·가림에 대한 보장은 없다.
- AMR·pallet jack처럼 일반 공개 데이터에서 표현이 일정하지 않은 물류 객체는 텍스트 prompt만으로 안정적인 안전 탐지를 기대하기 어렵다.
- YOLOE 결과를 pseudo-label Ground Truth로 사용하지 않았다. 향후에는 사용자 등록 후보를 찾거나 라벨링 보조용으로 활용하는 편이 적합하다.
- AMR 주행 안전 모델은 현재처럼 검수된 현장 클래스 fine-tuning 결과를 기본으로 유지해야 한다.

## 생성물

- `reports/yoloe_addverb_class_results.csv`: 클래스별 지표
- `reports/yoloe_addverb_error_images.csv`: 이미지·클래스별 TP/FP/FN
- `reports/confusion_matrix/yoloe11s_addverb_normalized.png`: 고정 threshold confusion matrix
- `reports/prediction_samples/yoloe_addverb/`: 오류 시각화 20장 (GT 초록, 예측 빨강)
<!-- YOLOE_ADDVERB_TEST_END -->

<!-- YOLOE26S_ADDVERB_TEST_START -->
## YOLOE-26S Addverb test 결과

> 실행 시각: 2026-09-10T13:50:46+09:00  
> 상태: text-prompt zero-shot inference 완료, YOLOE 학습 미실행

## 조건

- test: `addverb_v2_grouped/test.txt` 전체 1,992장
- YOLOE weight: `C:\Users\RND-001\prj\amr_detection\weights\pretrained\yoloe-26s-seg.pt`
- 입력 크기 / batch: 640 / 16
- AP용 confidence / NMS IoU: 0.001 / 0.7
- 고정 Precision·Recall: confidence 0.25, IoU 0.5
- metric: bbox-only 101-point interpolation; segmentation mask 미평가
- 환경: Python 3.12.14, PyTorch 2.12.0+cu130, CUDA 13.0, Ultralytics 8.4.146

YOLOE 공식 checkpoint는 segmentation 모델이지만 Addverb는 bbox annotation만 제공한다. 따라서 mask를 요구하는 공식 segmentation validator 대신 동일 class_id의 box를 직접 매칭했다. 비교용 fine-tuned YOLO11s도 같은 코드로 재평가했다.

## Text prompt

| Addverb 클래스 | YOLOE prompt |
| --- | --- |
| AMR | autonomous mobile robot |
| cart | warehouse cart |
| forklift | forklift |
| ladder | ladder |
| pallet | wooden pallet |
| palletjack | pallet jack |
| person | person |

## 동일 evaluator 비교

| 모델 | 학습 | Precision@0.25 | Recall@0.25 | mAP50 | mAP50-95 | 추론 ms/장 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| yoloe-26s | X | 0.2151 | 0.3040 | 0.3055 | 0.1055 | 2.54 |
| yolo11s-finetuned | O | 0.5957 | 0.5789 | 0.5983 | 0.2692 | 1.64 |

## YOLOE 세대 비교

| 모델 | Precision@0.25 | Recall@0.25 | mAP50 | mAP50-95 | 추론 ms/장 |
| --- | ---: | ---: | ---: | ---: | ---: |
| yoloe-11s | 0.2517 | 0.2788 | 0.2749 | 0.0906 | 2.35 |
| yoloe-26s | 0.2151 | 0.3040 | 0.3055 | 0.1055 | 2.54 |

26S는 11S보다 macro Recall이 +2.52%p, mAP50-95가 +1.48%p 변했다.

## 클래스별 YOLOE 결과

| 클래스 | GT bbox | 예측@0.25 | Precision | Recall | AP50 | AP50-95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| AMR | 535 | 268 | 0.0448 | 0.0224 | 0.0195 | 0.0052 |
| cart | 62 | 235 | 0.0383 | 0.1452 | 0.0348 | 0.0106 |
| forklift | 1035 | 219 | 0.1507 | 0.0319 | 0.0686 | 0.0312 |
| ladder | 294 | 368 | 0.7962 | 0.9966 | 0.9945 | 0.2380 |
| pallet | 990 | 0 | 0.0000 | 0.0000 | 0.1877 | 0.0881 |
| palletjack | 872 | 2 | 0.0000 | 0.0000 | 0.0081 | 0.0018 |
| person | 965 | 1890 | 0.4757 | 0.9316 | 0.8255 | 0.3633 |

## 해석

동일 평가기에서 fine-tuned YOLO11s는 zero-shot YOLOE보다 macro Recall이 27.50%p, mAP50-95가 16.38%p 높았다.

- YOLOE는 사용자 입력 단어를 바꿔 즉시 새 대상을 시험할 수 있다는 장점이 있지만, 현장 용어와 촬영 시점·거리·가림에 대한 보장은 없다.
- AMR·pallet jack처럼 일반 공개 데이터에서 표현이 일정하지 않은 물류 객체는 텍스트 prompt만으로 안정적인 안전 탐지를 기대하기 어렵다.
- YOLOE 결과를 pseudo-label Ground Truth로 사용하지 않았다. 향후에는 사용자 등록 후보를 찾거나 라벨링 보조용으로 활용하는 편이 적합하다.
- AMR 주행 안전 모델은 현재처럼 검수된 현장 클래스 fine-tuning 결과를 기본으로 유지해야 한다.

## 생성물

- `reports/yoloe26s_addverb_class_results.csv`: 클래스별 지표
- `reports/yoloe26s_addverb_error_images.csv`: 이미지·클래스별 TP/FP/FN
- `reports/confusion_matrix/yoloe26s_addverb_normalized.png`: 고정 threshold confusion matrix
- `reports/prediction_samples/yoloe26s_addverb/`: 오류 시각화 20장 (GT 초록, 예측 빨강)
- `reports/yoloe_model_comparison.csv`: YOLOE-11S/26S 동일 조건 비교
<!-- YOLOE26S_ADDVERB_TEST_END -->

<!-- E2B_ADDVERB_PREPARATION_START -->
## E2B Addverb 불균형 보정 준비

> 실행 시각: 2026-09-10T14:34:49+09:00  
> 상태: validation 오류 분석 및 oversampling manifest 생성 완료, 학습 미실행

## 입력과 평가 조건

- E2 best weight: `C:\Users\RND-001\prj\amr_detection\runs\e2_addverb\yolo11s_e2_addverb\weights\best.pt`
- split: train 15,790장 / valid 2,069장 / test 1,992장
- validation 평가: confidence 0.25, IoU 0.5, image size 640
- test split은 이번 분석과 보정 결정에 사용하지 않음

## 기존 train 클래스 분포

| 클래스 | 양성 이미지 | bbox | 비율 |
| --- | ---: | ---: | ---: |
| AMR | 1,499 | 3,900 | 10.38% |
| cart | 321 | 321 | 0.85% |
| forklift | 4,815 | 7,906 | 21.04% |
| ladder | 1,580 | 1,580 | 4.20% |
| pallet | 4,253 | 9,134 | 24.31% |
| palletjack | 6,434 | 7,315 | 19.47% |
| person | 5,725 | 7,419 | 19.74% |

## YOLO11s validation 고정-threshold 오류

| 클래스 | GT | 예측 | TP | 오분류 | 미검출 | FP | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| AMR | 451 | 558 | 344 | 0 | 107 | 214 | 0.6165 | 0.7627 |
| cart | 31 | 1 | 0 | 0 | 31 | 1 | 0.0000 | 0.0000 |
| forklift | 930 | 848 | 692 | 1 | 237 | 156 | 0.8160 | 0.7441 |
| ladder | 168 | 128 | 112 | 4 | 52 | 16 | 0.8750 | 0.6667 |
| pallet | 1,390 | 1,709 | 1,195 | 0 | 195 | 514 | 0.6992 | 0.8597 |
| palletjack | 723 | 743 | 550 | 16 | 157 | 193 | 0.7402 | 0.7607 |
| person | 856 | 960 | 706 | 0 | 150 | 254 | 0.7354 | 0.8248 |

## 주요 발견

- cart: train 양성 321장이 6개 촬영 group에 포함되고, validation 31장은 2개 group에 집중됨
- cart: validation 31개 bbox를 모두 놓쳤으며 confidence 0.25 이상 cart 예측은 1개였지만 정답과 매칭되지 않음
- AMR: 어두운 이미지 FN 비율 40.0%, 일반 밝기 20.8%
- AMR: 화면 가장자리 bbox FN 비율 30.1%, 비가장자리 20.3%
- pallet: 화면 가장자리 bbox FN 비율 24.6%, 비가장자리 11.9%
- 가장 많은 클래스 오분류: GT palletjack → 예측 ladder 16건

## E2B oversampling 초안

- 새 train manifest: `C:\Users\RND-001\prj\amr_detection\data\processed\addverb_v2_balanced\train_oversampled.txt`
- 원본 train 15,790장 + 추가 노출 906회 = 총 16,696개 항목
- cart 유효 bbox 비율: 0.85% → 3.00%
- 이미지당 최대 등장 횟수: 4회
- validation/test manifest 및 원본 이미지·label 변경 없음

oversampling은 cart의 새로운 장면을 추가하지 않는다. 따라서 다음 학습에서 cart Recall이 개선되더라도 동일 장면 암기 여부를 validation 실패 이미지로 함께 확인해야 한다.

## 실패 원인 해석 범위

- bbox 면적, 영상 평균 밝기, 화면 가장자리 접촉 여부는 CSV로 자동 집계함
- 가림, 잘못된 라벨, 물체 형태의 모호함은 bbox 정보만으로 단정하지 않고 시각 검수 대상으로 유지함
- cart·AMR·pallet validation 실패 시각화 30장 생성

## 생성물

- `reports/e2b_validation_class_summary.csv`
- `reports/e2b_validation_gt_errors.csv`
- `reports/e2b_validation_false_positives.csv`
- `reports/e2b_validation_condition_summary.csv`
- `reports/e2b_train_distribution_before_after.csv`
- `reports/e2b_cart_oversampling_manifest.csv`
- `reports/prediction_samples/e2b_validation/`
- `data/processed/addverb_v2_balanced/data.yaml`

## 다음 판단

이 단계에서는 학습을 시작하지 않았다. 시각화에서 annotation 오류나 동일 장면 편중을 확인한 뒤 E2B 학습 여부를 결정한다. PROJECT_PLAN의 E3(LOCO+Addverb 통합)는 별도 후속 단계로 유지한다.
<!-- E2B_ADDVERB_PREPARATION_END -->

<!-- LOCO_CART_MAPPING_REVIEW_START -->
## LOCO 클래스와 Addverb cart 통합 검토

실제 LOCO COCO annotation에서 클래스별 대표 이미지를 생성해 확인했다.

| LOCO 클래스 | bbox 수 | 실제 대표 형태 | 통합 검토 |
| --- | ---: | --- | --- |
| small_load_carrier | 22,151 | 플라스틱 운반함/토트 | cart와 다르므로 별도 유지 |
| forklift | 598 | 지게차 | Addverb forklift와 직접 통합 |
| pallet | 120,445 | 팔레트 | Addverb pallet과 직접 통합 |
| stillage | 5,407 | 철제 메쉬 적재함 | Addverb cart와 일부 중첩 |
| pallet_truck | 2,827 | 전동·수동 팔레트 운반차 | Addverb palletjack과 직접 통합 |

Addverb cart는 바퀴 달린 철제 선반/롤 케이지이고 LOCO stillage는 팔레트형
철제 적재함이다. AMR 충돌 장애물을 넓게 탐지하려는 목적이면 두 클래스를
`load_carrier`로 통합할 수 있다. `small_load_carrier`는 플라스틱 상자 자체이므로
이 통합에서 제외한다. 현재 권장 초안은 `cart + stillage -> load_carrier`이며,
사용자 확인 전 class mapping 자체는 변경하지 않았다.

상세 내용과 대표 이미지 경로는 `reports/loco_cart_mapping_review.md` 및
`reports/figures/loco_class_examples/`에 기록했다.
<!-- LOCO_CART_MAPPING_REVIEW_END -->

<!-- CLASS_REPRESENTATIVE_IMAGES_START -->
## Addverb·LOCO 클래스별 대표 이미지 추가 검수

실제 annotation을 기준으로 Addverb 7개 클래스와 LOCO 5개 클래스에서 각 3장의
대표 이미지를 생성했다. 동일 촬영 장면의 연속 프레임만 반복되지 않도록 Addverb는
서로 다른 group, LOCO는 서로 다른 subset·촬영 세션을 우선했다. 원본 이미지와
annotation은 수정하지 않았고 학습도 실행하지 않았다.

- Addverb: 클래스당 3장, 총 21장
- LOCO: 클래스당 3장, 총 15장
- 대표본: `reports/figures/addverb_class_examples/`, `reports/figures/loco_class_examples/`
- 선정 근거: `reports/addverb_class_examples.csv`, `reports/loco_class_examples.csv`

Addverb `person` 검수에서는 일부 원본 bbox가 사람 대신 팔레트 운반 장비 전체를
포함하는 오라벨로 확인됐다. 대표본은 정상 세로형 사람 bbox로 다시 선정했지만,
오라벨 자체는 학습 전 별도 정제가 필요하다. 클래스 통합안은 아직 변경하지 않았다.
상세 내용은 `reports/class_representative_images.md`에 기록했다.
<!-- CLASS_REPRESENTATIVE_IMAGES_END -->

<!-- AIHUB_CLASS_REPRESENTATIVE_IMAGES_START -->
## AI-Hub 클래스별 대표 이미지 검수

AI-Hub 시퀀스별 실제 COCO JSON을 파일별 `categories`로 해석하고 네 클래스에서
각 5장, 총 20장의 대표 이미지를 생성했다. 같은 연속 프레임의 반복을 피하기 위해
서로 다른 S_I 시퀀스를 우선했다. 원본 이미지·JSON과 동영상 ZIP은 수정하거나
해제하지 않았고 학습도 실행하지 않았다.

- 클래스: `door`, `fixed object`, `moving object`, `person`
- 대표본: `reports/figures/aihub_class_examples/`
- 선정 근거: `reports/aihub_class_examples.csv`

시각적으로 `fixed object`는 여러 종류의 보관 시설과 산업 설비를 함께 포함하고,
`moving object`는 지게차·팔레트 운반 장비·운반 중인 박스를 함께 포함한다. 두
coarse label은 LOCO/Addverb의 단일 클래스에 직접 매핑하지 않고 정제 대상으로
유지한다. 상세 내용은 `reports/class_representative_images.md`에 기록했다.
<!-- AIHUB_CLASS_REPRESENTATIVE_IMAGES_END -->

<!-- E2B_ADDVERB_TRAINING_START -->
## E2B Addverb cart oversampling 결과

> 완료 시각: 2026-09-10T16:11:36+09:00  
> 비교 모델: YOLO11s, E2와 동일 학습 조건  
> 차이: E2B train manifest의 cart 양성 이미지 제한 반복

## 학습 조건

- split: train 16,696 / valid 2,069 / test 1,992
- 완료 epoch / best epoch: 27 / 17
- 입력 크기 / batch: 640 / 16
- optimizer: AdamW, seed 42, E2와 동일 augmentation
- E2 train 15,790개 항목, E2B train 16,696개 항목
- validation/test 이미지와 원본 이미지·label 변경 없음

## 전체 test 비교

| 실험 | Precision | Recall | mAP50 | mAP50-95 |
| --- | ---: | ---: | ---: | ---: |
| E2 | 0.5632 | 0.6228 | 0.5890 | 0.2843 |
| E2B | 0.6835 | 0.6486 | 0.6296 | 0.2927 |

## 클래스별 test 비교

| 클래스 | E2 Recall | E2B Recall | 변화 | E2 AP50-95 | E2B AP50-95 | 변화 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| AMR | 0.5888 | 0.5850 | -0.0037 | 0.1458 | 0.1507 | +0.0049 |
| cart | 0.0161 | 0.0968 | +0.0806 | 0.0022 | 0.0604 | +0.0582 |
| forklift | 0.9256 | 0.9014 | -0.0242 | 0.4972 | 0.4222 | -0.0750 |
| ladder | 0.9231 | 0.9218 | -0.0014 | 0.2593 | 0.1560 | -0.1033 |
| pallet | 0.4465 | 0.6557 | +0.2092 | 0.2522 | 0.3336 | +0.0814 |
| palletjack | 0.7424 | 0.7145 | -0.0280 | 0.6341 | 0.6877 | +0.0537 |
| person | 0.7171 | 0.6652 | -0.0519 | 0.1994 | 0.2380 | +0.0386 |

## 판단

- cart Recall: 0.0161 → 0.0968
- cart AP50-95: 0.0022 → 0.0604
- oversampling은 새로운 cart 장면을 추가하지 않으므로 개선 시에도 동일 장면 암기 가능성을 고려해야 함
- 다른 클래스 성능 하락이 크면 E2B를 채택하지 않고 실제 cart 데이터 추가를 우선함
<!-- E2B_ADDVERB_TRAINING_END -->

<!-- E3A_DATA_PREPARATION_START -->
## E3A LOCO + Addverb 데이터 준비 결과

> 생성 시각: 2026-09-10T17:10:23+09:00  
> 목적: LOCO의 공통 물류 클래스를 추가하되, person 미라벨 영향을 빠르게 차단

## 데이터 구성

- Addverb E2B 학습 항목: 16,696
- LOCO 실제 annotation 연결 이미지: 5,097
- 사람 후보 이미지 제외: 1,566 (YOLO11s, conf 0.1)
- 최종 LOCO 선택 이미지: 2,500
- 희소 공통 클래스 우선 선택: 903
- 촬영 group 순환 추가 선택: 1,597
- 통합 train manifest 항목: 19,196
- validation/test: 기존 Addverb 고정 split 2,069 / 1,992

## 클래스 매핑

- LOCO forklift → forklift
- LOCO pallet → pallet
- LOCO pallet_truck → palletjack
- LOCO stillage → 별도 stillage
- LOCO small_load_carrier → 별도 small_load_carrier
- Addverb AMR, cart, ladder, person → Addverb annotation만 사용

## 통합 train bbox 분포

| 클래스 | Addverb 유효 노출 | LOCO 추가 | 통합 bbox | 비율 |
| --- | ---: | ---: | ---: | ---: |
| AMR | 4,008 | 0 | 4,008 | 3.20% |
| cart | 1,227 | 0 | 1,227 | 0.98% |
| forklift | 8,309 | 276 | 8,585 | 6.85% |
| ladder | 1,674 | 0 | 1,674 | 1.33% |
| pallet | 9,531 | 71,226 | 80,757 | 64.40% |
| palletjack | 7,731 | 1,424 | 9,155 | 7.30% |
| person | 8,413 | 0 | 8,413 | 6.71% |
| stillage | 0 | 3,490 | 3,490 | 2.78% |
| small_load_carrier | 0 | 8,099 | 8,099 | 6.46% |

## 주의사항

- 사람 자동 탐지는 완전한 annotation 보완이 아니므로 E3A는 빠른 비교 실험용
- confidence 0.10 미만의 사람 또는 심하게 가려진 사람은 남아 있을 가능성 존재
- LOCO 두 독립 클래스를 cart로 합치지 않아 cart 개선은 이번 실험의 직접 목표가 아님
- 원본 LOCO·Addverb 파일 변경 없음
<!-- E3A_DATA_PREPARATION_END -->

<!-- E3_DATA_PREPARATION_START -->
## E3 LOCO 활용 비교 데이터 준비 결과

> 생성 시각: 2026-09-11T10:28:13+09:00  
> 목적: LOCO 단독·1,000장 선별 통합·전체 안전 통합의 효과 비교

## 데이터 구성

- LOCO 실제 annotation 연결 이미지: 5,097
- 사람 후보 이미지 제외: 1,566 (YOLO11s, conf 0.1)
- LOCO 단독 split: train 3,561 / valid 771 / test 765
- Addverb E2B 학습 항목: 16,696
- 선별 통합: Addverb 16,696 + LOCO 1,000
- 전체 안전 통합: Addverb 16,696 + LOCO 3,531
- 통합 validation/test: 기존 Addverb 고정 split 2,069 / 1,992
- 선별 이유: forklift 180, pallet_truck 600, 저-pallet 보충 220

## 클래스 매핑

- LOCO forklift → forklift
- LOCO pallet → pallet
- LOCO pallet_truck → palletjack
- LOCO stillage → 별도 stillage
- LOCO small_load_carrier → 별도 small_load_carrier
- Addverb AMR, cart, ladder, person → Addverb annotation만 사용

## 실험별 train bbox 분포

| 실험 | 클래스 | Addverb 유효 노출 | LOCO | 통합 bbox | 비율 |
| --- | --- | ---: | ---: | ---: | ---: |
| e3_loco_only_train | AMR | 0 | 0 | 0 | 0.00% |
| e3_loco_only_train | cart | 0 | 0 | 0 | 0.00% |
| e3_loco_only_train | forklift | 0 | 391 | 391 | 0.38% |
| e3_loco_only_train | ladder | 0 | 0 | 0 | 0.00% |
| e3_loco_only_train | pallet | 0 | 80,859 | 80,859 | 78.44% |
| e3_loco_only_train | palletjack | 0 | 2,004 | 2,004 | 1.94% |
| e3_loco_only_train | person | 0 | 0 | 0 | 0.00% |
| e3_loco_only_train | stillage | 0 | 3,236 | 3,236 | 3.14% |
| e3_loco_only_train | small_load_carrier | 0 | 16,590 | 16,590 | 16.09% |
| e3_selected_1000 | AMR | 4,008 | 0 | 4,008 | 6.25% |
| e3_selected_1000 | cart | 1,227 | 0 | 1,227 | 1.91% |
| e3_selected_1000 | forklift | 8,309 | 240 | 8,549 | 13.32% |
| e3_selected_1000 | ladder | 1,674 | 0 | 1,674 | 2.61% |
| e3_selected_1000 | pallet | 9,531 | 12,931 | 22,462 | 35.01% |
| e3_selected_1000 | palletjack | 7,731 | 1,322 | 9,053 | 14.11% |
| e3_selected_1000 | person | 8,413 | 0 | 8,413 | 13.11% |
| e3_selected_1000 | stillage | 0 | 1,125 | 1,125 | 1.75% |
| e3_selected_1000 | small_load_carrier | 0 | 7,648 | 7,648 | 11.92% |
| e3_full_safe | AMR | 4,008 | 0 | 4,008 | 2.76% |
| e3_full_safe | cart | 1,227 | 0 | 1,227 | 0.84% |
| e3_full_safe | forklift | 8,309 | 276 | 8,585 | 5.90% |
| e3_full_safe | ladder | 1,674 | 0 | 1,674 | 1.15% |
| e3_full_safe | pallet | 9,531 | 84,999 | 94,530 | 64.98% |
| e3_full_safe | palletjack | 7,731 | 1,424 | 9,155 | 6.29% |
| e3_full_safe | person | 8,413 | 0 | 8,413 | 5.78% |
| e3_full_safe | stillage | 0 | 4,128 | 4,128 | 2.84% |
| e3_full_safe | small_load_carrier | 0 | 13,754 | 13,754 | 9.45% |

## 주의사항

- 사람 자동 탐지는 완전한 annotation 보완이 아니므로 두 통합본은 비교 실험용
- confidence 0.10 미만의 사람 또는 심하게 가려진 사람은 남아 있을 가능성 존재
- LOCO 단독 모델은 AMR·cart·ladder·person 양성 label을 학습하지 않음
- LOCO 두 독립 클래스를 cart로 합치지 않아 cart 개선은 이번 실험의 직접 목표가 아님
- 원본 LOCO·Addverb 파일 변경 없음
<!-- E3_DATA_PREPARATION_END -->

<!-- E3_TRAINING_RESULTS_START -->
## E3 LOCO 활용 방식 비교 결과

> 완료 시각: 2026-09-11T13:07:41+09:00  
> 모델: YOLO11s, 세 실험 모두 같은 COCO 사전학습 weight에서 시작

## 학습 조건

- 최대 30 epochs, patience 10, 입력 640, batch 16
- AdamW, seed 42, E2B와 동일 augmentation
- 통합 모델 validation/test는 기존 Addverb 고정 split
- 원본 LOCO·Addverb 데이터 변경 없음

## 주평가 1: Addverb 고정 test

| 실험 | 학습 데이터 | 완료 epoch | Precision | Recall | mAP@50 | E2B 대비 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| E2B | Addverb | 27 | 0.6835 | 0.6486 | 0.6296 | 기준 |
| e3_selected_1000 | Addverb + LOCO 선별 1,000장 | 30 | 0.7144 | 0.6930 | 0.6587 | +0.0291 |
| e3_full_safe | Addverb + LOCO 안전본 전체 | 29 | 0.6228 | 0.6110 | 0.6326 | +0.0030 |

## 주평가 2: LOCO group-held-out test

| 실험 | 학습 데이터 | Precision | Recall | mAP@50 |
| --- | --- | ---: | ---: | ---: |
| e3_loco_only | LOCO만 | 0.6752 | 0.5226 | 0.5507 |
| e3_selected_1000 | Addverb + LOCO 선별 1,000장 | 0.5580 | 0.4083 | 0.4240 |
| e3_full_safe | Addverb + LOCO 안전본 전체 | 0.6823 | 0.5335 | 0.5913 |

## LOCO 클래스별 mAP@50 비교

| 클래스 | LOCO 단독 | 선별 1,000장 | 전체 안전본 |
| --- | ---: | ---: | ---: |
| forklift | 0.7209 | 0.6936 | 0.8005 |
| pallet | 0.6006 | 0.4006 | 0.6473 |
| palletjack | 0.4599 | 0.3690 | 0.4190 |
| stillage | 0.5276 | 0.3772 | 0.6949 |
| small_load_carrier | 0.4445 | 0.2799 | 0.3948 |

## Addverb 클래스별 mAP@50 비교

| 클래스 | E2B | 선별 1,000장 | 증감 | 전체 안전본 | 증감 |
| --- | ---: | ---: | ---: | ---: | ---: |
| AMR | 0.4572 | 0.3851 | -0.0721 | 0.4081 | -0.0490 |
| cart | 0.1901 | 0.4228 | +0.2327 | 0.1125 | -0.0777 |
| forklift | 0.8738 | 0.8521 | -0.0217 | 0.8934 | +0.0195 |
| ladder | 0.8530 | 0.9950 | +0.1420 | 0.9450 | +0.0920 |
| pallet | 0.6294 | 0.5944 | -0.0351 | 0.4922 | -0.1373 |
| palletjack | 0.8338 | 0.8043 | -0.0295 | 0.8695 | +0.0357 |
| person | 0.5695 | 0.5572 | -0.0123 | 0.7075 | +0.1380 |

## Addverb 클래스별 Recall 비교

| 클래스 | E2B | 선별 1,000장 | 전체 안전본 |
| --- | ---: | ---: | ---: |
| AMR | 0.5850 | 0.5813 | 0.5178 |
| cart | 0.0968 | 0.2902 | 0.0000 |
| forklift | 0.9014 | 0.9389 | 0.8870 |
| ladder | 0.9218 | 1.0000 | 0.9558 |
| pallet | 0.6557 | 0.6131 | 0.3515 |
| palletjack | 0.7145 | 0.6927 | 0.8073 |
| person | 0.6652 | 0.7347 | 0.7576 |

## 보조 교차평가: LOCO 단독 모델 → Addverb

- 공통 클래스 3개(forklift·pallet·palletjack) 평균 mAP@50: 0.4411
- Addverb 전체 7-class mAP@50 0.1890은 미학습 클래스 4개의 0점을 포함하므로 직접 비교에서 제외
- LOCO 자체 test와 Addverb 교차 test 차이는 촬영 환경·객체 형태의 도메인 차이 확인용

## 결과 해석

- **선별 1,000장 모델 우세:** Addverb test mAP@50 0.6587로 E2B보다 0.0291, 전체 안전본보다 0.0261 높음
- **전체 안전본의 LOCO 우세:** LOCO test mAP@50 0.5913으로 LOCO 단독 0.5507과 선별본 0.4240보다 높음
- **선별 효과:** cart와 ladder AP50은 크게 개선됐으나 AMR·pallet·palletjack AP50은 E2B보다 하락해 최종 배포 모델로 확정하기에는 부족함
- **전체 투입의 한계:** 전체 안전본은 pallet이 train annotation의 약 65%라 cart Recall 0.0000, pallet Recall 0.3515로 악화됨
- **도메인 차이:** LOCO 단독→Addverb는 전체 평균이 아닌 공통 클래스 3개 평균 mAP@50으로만 참고
- **용도별 기준:** Addverb 현장 성능은 e3_selected_1000, LOCO 장면 일반화는 e3_full_safe가 우세하며 하나의 전체 평균으로 순위를 합치지 않음
- **다음 개발 기준:** 실제 현장과 가까운 Addverb 기준 e3_selected_1000을 유지하고, AMR·pallet·palletjack 보강 및 클래스 균형 조정 후 재검증 권장
<!-- E3_TRAINING_RESULTS_END -->

<!-- E4_CART_EXCLUDED_START -->
## E4 cart 제외 학습 결과

> 완료 시각: 2026-09-11T15:58:20+09:00  
> 기준 모델: E3 selected_1000, 학습·평가에서 cart 제외

## 학습 조건

- 클래스: AMR, forklift, ladder, pallet, palletjack, person, stillage, small_load_carrier
- train/valid/test: 16,790 / 2,069 / 1,992
- YOLO11s, 입력 640, 최대 30 epochs, AdamW, seed 42
- 원본과 기존 E3 데이터는 수정하지 않음

## 전체 비교

| 기준 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| E3 저장 결과에서 cart만 계산 제외 | 0.6756 | 0.7601 | 0.6980 | 0.3295 |
| E4 cart 제외 재학습 | 0.7059 | 0.6814 | 0.6691 | 0.2809 |

## 클래스별 mAP@50

| 클래스 | E3 cart 계산 제외 | E4 재학습 | 증감 | E4 Recall |
| --- | ---: | ---: | ---: | ---: |
| AMR | 0.3851 | 0.4213 | +0.0362 | 0.5411 |
| forklift | 0.8521 | 0.8839 | +0.0318 | 0.8879 |
| ladder | 0.9950 | 0.9950 | +0.0000 | 1.0000 |
| pallet | 0.5944 | 0.4382 | -0.1562 | 0.3919 |
| palletjack | 0.8043 | 0.7888 | -0.0155 | 0.6118 |
| person | 0.5572 | 0.4872 | -0.0700 | 0.6560 |

## 판단

- 동일 6-class 기준 mAP@50 변화: -0.0289
- 동일 6-class 기준 Recall 변화: -0.0787
- AMR·forklift AP50은 개선됐지만 pallet·person 및 전체 Recall이 하락
- 따라서 E4 재학습 weight를 현재 최종 모델로 채택하지 않음
- 당장은 E3 selected_1000 모델에서 cart 예측만 출력 단계에서 거르는 방식이 더 우수

## 해석 기준

- 7-class E3 전체 mAP@50 0.6587과 직접 비교하지 않고 cart를 뺀 동일 6-class 평균과 비교
- cart 제외로 숫자만 상승한 효과와 재학습으로 다른 클래스가 변한 효과를 분리
- 실제 채택 여부는 AMR·person·forklift Recall과 클래스별 하락 여부를 함께 판단
- E4는 cart 반복 manifest 906개도 함께 제거했으므로 하락 원인을 cart class 삭제 하나로 단정하지 않음
<!-- E4_CART_EXCLUDED_END -->

<!-- E4R_CLEAN_DATASET_START -->
## E4R clean cart 제외 데이터 재구성 결과

> 생성 시각: 2026-09-11T16:47:19+09:00  
> 상태: 데이터 준비·감사 및 E4R YOLO11s 재학습·평가 완료

## 재구성 이유

- Addverb 배포본에 같은 원본의 색상·밝기 등 Roboflow 변형본이 대량 포함됨
- 기존 validation/test가 소수의 짧은 시간 block에 의존해 mAP@50 차이가 약 15%p 발생함
- LOCO는 인공 증강 중복은 없지만 연속 촬영 프레임과 pallet 편중이 큼

## Addverb 정제

- 입력 이미지: 21,107장
- source/시각 cluster 대표본: 4,876장
- 확실한 source key 추가 변형 제외: 15,805장
- 숫자·불명 이름에서 시각적으로 확인된 추가 변형 제외: 426장
- 시간 guard 제외 대표본: 992장
- 최종 Addverb: train 2,884 / valid 479 / test 521
- 촬영 block: 60초, split 경계 guard: 20초
- cart bbox 제거, cart-only 이미지는 음성 이미지로 유지

## LOCO 정제

- annotation 연결 이미지: 5,097장
- person 후보 제외: 1,566장
- 시간 대표 간격: 촬영 group별 5초 bin
- 통합 train 선별: 500장
- LOCO 전용 held-out: valid 483 / test 423
- LOCO valid/test는 통합 mAP에 섞지 않고 5개 annotation 클래스만 별도 평가

## 출력 및 검증

- 데이터셋: `C:\Users\RND-001\prj\amr_detection\data\processed\e4r_clean_cart_excluded`
- 통합 설정: `C:\Users\RND-001\prj\amr_detection\data\processed\e4r_clean_cart_excluded\data.yaml`
- LOCO 보조 평가: `C:\Users\RND-001\prj\amr_detection\data\processed\e4r_clean_cart_excluded\loco_eval.yaml`
- Addverb source key 교차 split: 0
- Addverb 촬영 block 교차 split: 0
- Addverb 서로 다른 split의 최소 촬영시간 간격: 20.48초
- LOCO 촬영 group 교차 split: 0
- 출력 이미지-label 1:1 및 모든 YOLO class ID/좌표 범위 검증 완료
- 출력 이미지 5,290장의 SHA-256 정확 중복 0그룹, 교차 split 중복 0그룹
- 입력 이미지 수 재확인: Addverb 21,107장, LOCO 5,593장으로 원본 수량 유지
- 원본과 기존 processed 데이터 수정 없음, 출력 이미지는 독립 복사본
- E4R YOLO11s 재학습 및 Addverb·LOCO 분리 평가 완료

## 통합 train 클래스 분포

| 클래스 | bbox | 비율 |
| --- | ---: | ---: |
| AMR | 423 | 2.69% |
| forklift | 1,754 | 11.14% |
| ladder | 168 | 1.07% |
| pallet | 6,198 | 39.35% |
| palletjack | 2,032 | 12.90% |
| person | 1,607 | 10.20% |
| stillage | 627 | 3.98% |
| small_load_carrier | 2,940 | 18.67% |

## 남은 한계

- Addverb 무증강 원본 표시가 없어 대표본은 시각적 중앙값 기준이며 진짜 원본을 보장하지 않음
- Addverb는 한 장소의 연속 촬영이므로 완전히 새로운 현장에 대한 external test는 별도 필요
- LOCO는 person 이외에도 Addverb 전용 클래스가 미라벨일 가능성이 있어 데이터셋별 평가를 분리함
- AI-Hub는 라벨 품질 검토 결과 이번 재구성에 포함하지 않음
<!-- E4R_CLEAN_DATASET_END -->

<!-- E4R_TRAINING_RESULTS_START -->
## E4R clean 데이터 재학습 결과

> 완료 시각: 2026-09-14T09:11:44+09:00  
> Addverb와 LOCO 평가는 라벨 범위가 달라 각각 별도 계산

## 학습 조건

- YOLO11s, 입력 640, 최대 30 epochs, 실제 27 epochs, best epoch 17, batch 16
- AdamW, seed 42, 기본 HSV/이동/크기/좌우반전/mosaic, mixup·copy-paste 미사용
- 통합 train 3,384장: Addverb 대표본 + LOCO 선별본
- split 사이 경로 중복 0건, SHA-256 정확 중복 0건

## 전체 성능

| 평가셋 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| Addverb Validation | 0.7607 | 0.5480 | 0.6139 | 0.3158 |
| Addverb Test | 0.5750 | 0.6007 | 0.5545 | 0.2691 |
| LOCO Validation | 0.4717 | 0.3151 | 0.3112 | 0.1409 |
| LOCO Test | 0.4244 | 0.2720 | 0.2474 | 0.1067 |

## Addverb 클래스별 Validation-Test 비교

| 클래스 | Valid mAP@50 | Test mAP@50 | 차이 | Test Recall |
| --- | ---: | ---: | ---: | ---: |
| AMR | 0.6965 | 0.5209 | -0.1756 | 0.5699 |
| forklift | 0.8933 | 0.1203 | -0.7729 | 0.3045 |
| ladder | 0.0938 | 0.9950 | +0.9012 | 1.0000 |
| pallet | 0.7068 | 0.3784 | -0.3284 | 0.6313 |
| palletjack | 0.5440 | 0.7785 | +0.2345 | 0.7180 |
| person | 0.7491 | 0.5337 | -0.2154 | 0.3803 |

## LOCO 클래스별 Test 성능

| 클래스 | Precision | Recall | mAP@50 |
| --- | ---: | ---: | ---: |
| forklift | 0.5207 | 0.4583 | 0.4482 |
| pallet | 0.5223 | 0.3033 | 0.3124 |
| palletjack | 0.3068 | 0.3152 | 0.2031 |
| stillage | 0.4828 | 0.1919 | 0.1941 |
| small_load_carrier | 0.2896 | 0.0914 | 0.0789 |

## 판단

- Addverb Validation-Test mAP@50 차이: +0.0594 (5.9%p)
- 기존 E4의 약 15.9%p에서 5.9%p로 약 10.0%p 감소
- 그러나 Addverb 6개 평가 클래스 중 5개에서 Validation-Test mAP@50 차이가 20%p 이상 발생
- 전체 평균 차이 감소는 클래스별 상승·하락이 서로 상쇄된 결과로, 분할 문제의 완전한 해결로 판단하지 않음
- 기존 E4와 E4R은 test 이미지 구성이 다르므로 절대 mAP만으로 모델 우열을 단정하지 않음
- LOCO 결과는 라벨이 존재하는 5개 클래스 평균이며 Addverb 평균과 합산하지 않음
- Addverb Test의 forklift mAP@50 0.1203과 person Recall 0.3803이 주요 취약점
- LOCO Test의 small_load_carrier Recall 0.0914와 stillage Recall 0.1919가 주요 취약점
- Addverb 클래스별 촬영 구간 편중과 LOCO 500장 선별 학습량이 추가 보완 대상
- 현재 E4R 가중치는 데이터 정제 효과 확인용이며 최종 모델로 채택하지 않음
<!-- E4R_TRAINING_RESULTS_END -->

<!-- E5_AIHUB_ONLY_RESULTS_START -->
## E5 AI-Hub 단독 학습 결과

> 완료 시각: 2026-09-14T12:10:10+09:00  
> AI-Hub 원본 4개 클래스의 학습 가능성 확인 실험

## 데이터 구성 및 학습 조건

- 주행 시퀀스 단위 분할: Train 25,158장 / Validation 3,606장 / Test 3,656장
- YOLO11s, 입력 640, batch 16, 최대 30 epochs, 조기 종료 26 epochs, best epoch 16
- 클래스: `door`, `fixed_object`, `moving_object`, `person`
- 원본 이미지와 annotation은 수정하지 않고 별도 YOLO 데이터셋으로 변환

## 전체 성능

| 평가셋 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| Validation | 0.7457 | 0.6012 | 0.6612 | 0.4527 |
| Test | 0.4959 | 0.4694 | 0.4437 | 0.3121 |

## Test 클래스별 성능

| 클래스 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| door | 0.5651 | 0.3994 | 0.4168 | 0.3005 |
| fixed_object | 0.6573 | 0.6013 | 0.6323 | 0.4413 |
| moving_object | 0.0887 | 0.2562 | 0.0532 | 0.0278 |
| person | 0.6725 | 0.6207 | 0.6725 | 0.4789 |

## 판단

- Validation-Test mAP@50 차이 21.7%p로 촬영 시퀀스 변화에 대한 일반화 성능 부족
- `person`과 `fixed_object`는 Test mAP@50 약 0.67, 0.63으로 제한적 활용 가능성 확인
- `moving_object`는 Test mAP@50 0.053, Recall 0.256으로 실사용 불가 수준
- `fixed_object`가 학습 bbox의 약 92%를 차지하는 심한 클래스 불균형 확인
- `moving_object`에 지게차·운반 장비·운반 중인 박스가 함께 포함된 거친 라벨 정의 문제 확인
- AI-Hub 단독 모델은 원본 4개 클래스 기준 실험 모델이며 AMR·지게차·팔레트 통합 모델로 사용 불가
<!-- E5_AIHUB_ONLY_RESULTS_END -->

<!-- RELABEL_CANDIDATE_PILOT_START -->
## Addverb 기준 반자동 재라벨링 파일럿

> 2026-09-14, SAM 미사용, 원본 및 기존 학습 라벨 수정 없음

- Addverb 7-class taxonomy와 LOCO·AI-Hub의 실제 annotation 의미를 비교해 자동 보존 범위 확정
- Addverb YOLO11s와 Grounding DINO tiny를 이용한 검수 후보 생성기 구현
- LOCO 300장과 AI-Hub 300장에 대해 `needs_review` 후보 생성
- 2차 보수 설정 기준 AI-Hub 211개, LOCO 8,714개 후보 생성
- LOCO 후보 중 기존 원본 annotation 8,658개, 새 자동 후보 56개
- AI-Hub 후보 중 기존 person annotation 40개, 새 자동 후보 171개
- AI-Hub 설비·벽·랙 오탐 및 두 모델 간 일치 후보 0건 확인
- 검수 전 pseudo-label의 학습 데이터 오염을 막기 위해 전체 자동 확장은 보류
- AI-Hub 300장과 LOCO 300장을 각각 CVAT 이미지·YOLO 1.1 annotation ZIP으로 패키징
- ZIP 내부 이미지·라벨·train 목록 300건씩 일치 및 CRC 오류 없음 확인
- AI-Hub 50장 사람 검수 완료: 최초 후보 37개 대비 최종 박스 144개
- 후보 37개 중 같은 클래스 승인 10개, 클래스 변경 1개, 삭제 26개, 누락 추가 133개
- strict precision 0.270, strict recall 0.069로 전체 자동 확장 기준 미달
- 출처별 strict precision: Addverb YOLO 0.077, Grounding DINO 0.250, 기존 person 1.000
- 나머지 파일럿에 같은 자동 후보 방식을 확장하지 않고 사람 라벨 seed 활용 방향으로 전환 필요
- 검수 50장을 시퀀스 단위 train 40장·validation 10장으로 분할
- Addverb replay 138장과 AI-Hub train 5회 반복을 포함한 338개 학습 항목 구성
- AI-Hub seed YOLO11s 9 epoch 학습, best epoch 3
- 내부 AI-Hub validation mAP@50: 기존 Addverb E2B 0.000 → seed 적응 0.277
- validation은 cart·pallet 13개 박스만 포함하므로 최종 성능으로 해석하지 않음
- 학습 시퀀스와 겹치지 않는 21개 시퀀스의 다음 100장 선정
- DINO 없이 seed YOLO와 기존 person만으로 후보 312개 생성
- 다음 100장 사람 검수 완료: 최종 241개 박스, 같은 클래스 승인 165개, 삭제 142개, 누락 추가 71개
- 후보 strict precision 0.529, recall 0.685로 기존 0.270·0.069 대비 크게 개선
- seed YOLO 출처만의 strict precision 0.517 확인
- 클래스별 후보 precision: cart 0.215, forklift 0.692, pallet 0.617, palletjack 0.000, person 0.429
- 자동 승인 수준은 아니지만 다음 라벨링 후보 생성기로서 효과 확인
- 상세 결과: `reports/relabel_candidate_pilot_report.md`
- 50장 검수 비교: `reports/aihub_relabel_quickcheck.md`
- seed 학습 결과: `reports/e6_aihub_seed_report.md`
- 다음 100장 검수 비교: `reports/aihub_seed_batch1_review.md`
- 첫 50장과 다음 100장 검수본을 합쳐 AI-Hub 확정 라벨 150장 보존
- 촬영 시퀀스 누수 없이 train/validation/test 90/30/30장, 32/11/11개 시퀀스로 분리
- 현재 확인된 150장 bbox: cart 45, forklift 23, pallet 281, palletjack 10, person 26
- AMR·ladder는 검수 150장에 실제 양성이 없어 AI-Hub 평가 대상에 포함되지 않음
- Seed v2는 첫 Seed v1의 학습 이미지 누수를 피하기 위해 AI-Hub를 보지 않은 Addverb E2B에서 새로 학습
- Seed v2 학습: AI-Hub train 90장 5회 반복 + Addverb replay 138장, 총 588개 train 항목
- 고정 validation mAP@50: 기존 E2B 0.059 → Seed v2 0.384
- 고정 test mAP@50: 기존 E2B 0.014 → Seed v2 0.103
- 고정 test는 30장·60개 bbox의 작은 내부 평가이며 최종 7-class 성능으로 해석하지 않음
- 학습 시퀀스 안에서 기존 150장과 겹치지 않는 다음 후보 300장 선정
- Seed v2 후보 900개 생성: cart 98, forklift 23, pallet 668, palletjack 6, person 105
- Grounding DINO·SAM 미사용, 모든 후보는 계속 `needs_review` 상태로 유지
- 실제 다음 작업은 300장 중 첫 100장만 별도 CVAT 패키지로 구성: 후보 310개, 빈 후보 이미지 25장
- Seed v2 상세 결과: `reports/e6_aihub_seed_v2_report.md`
- 세 번째 검수 묶음 100장 완료: 후보 310개 대비 최종 박스 329개
- 같은 클래스 승인 227개, 박스 수정 16개, 클래스 변경 1개, 삭제 66개, 누락 추가 85개
- strict precision/recall 0.784/0.739로 직전 묶음 0.529/0.685보다 개선
- 검수 확정본 250장 중 train 190장, 고정 validation/test 30/30장을 사용한 Seed v3 구성
- Seed v3 학습: AI-Hub train 190장 3회 반복 + Addverb replay 138장, 총 708개 train 항목
- Seed v3 고정 validation mAP@50 0.407, 고정 test mAP@50 0.145
- Seed v2 고정 test mAP@50 0.103 대비 0.042 상승했으나 test 30장의 작은 내부 평가라는 한계 유지
- YOLOE-26S visual prompt는 train 중복 제거 328장만 참조하고 validation/test overlap 0건으로 평가
- YOLOE visual prompt 고정 test mAP@50 0.199, person mAP@50 0.906 확인
- cart·forklift·pallet에는 개선 효과가 없어 YOLOE는 다음 후보의 person 보완에만 적용
- 다음 100장 CVAT 패키지 생성: 후보 393개, 빈 후보 이미지 29장
- 후보 출처: Seed v3 360개, 기존 AI-Hub person 23개, YOLOE person 10개
- Grounding DINO·SAM 미사용, 후보 라벨은 학습 정답으로 자동 승격하지 않음
- 네 번째 검수 묶음 100장 완료: 후보 393개 대비 최종 박스 379개
- 그대로 승인 317개, 박스 수정 13개, 클래스 변경 1개, 삭제 62개, 누락 추가 48개
- 후보 strict precision/recall 0.840/0.871로 자동 확장 검토 기준(0.8/0.7) 충족
- 검수 확정 클래스: cart 36, forklift 10, pallet 300, palletjack 1, person 32
- 상세 결과: `reports/aihub_seed_batch2a_review.md`, `reports/aihub_seed_batch2b_review.md`, `reports/e6_aihub_seed_v3_report.md`, `reports/e6_yoloe26s_visual_prompt_report.md`
- 검수 완료 100장을 train에 추가해 AI-Hub 확정 라벨 350장(train 290 / validation 30 / test 30)의 Seed v4 구성
- Seed v4 학습: AI-Hub train 290장 3회 반복 + Addverb replay 138장, 총 1,008개 train 항목
- Seed v4 고정 validation mAP@50 0.453, 고정 test mAP@50 0.154
- Seed v3 대비 validation은 0.046, test는 0.008 상승해 라벨 추가 효과는 확인됐으나 고정 test 일반화 개선은 제한적
- 다음 미검수 100장 후보 355개 생성: cart 37, forklift 7, ladder 1, pallet 250, palletjack 2, person 58
- 후보 출처: Seed v4 314개, 기존 AI-Hub person 23개, YOLOE visual person 18개
- 로컬 CVAT Task #2 `AIHub Seed Batch2C Review 100` 생성 및 COCO 후보 annotation 355개 불러오기 완료
- 상세 결과: `reports/e6_aihub_seed_v4_report.md`, 검수 패키지: `data/processed/cvat_aihub_seed_batch2c`
- 다섯 번째 검수 묶음 100장 완료: 후보 355개 대비 최종 박스 319개
- 그대로 승인 284개, 박스 수정 9개, 클래스 변경 1개, 삭제 61개, 누락 추가 25개
- 후보 strict precision/recall 0.825/0.918로 2회 연속 자동 확장 검토 기준 충족
- Seed v4의 pallet 후보 precision 0.896으로 우수하나 cart 0.676, forklift 0.429, palletjack 0.500은 계속 사람 확인 필요
- 검수 확정본 450장 중 train 390장, 고정 validation/test 각 30장을 사용한 Seed v5 구성
- Seed v5 학습: AI-Hub train 390장 3회 반복 + Addverb replay 138장, 총 1,308개 train 항목
- Seed v5 고정 validation mAP@50 0.499, 고정 test mAP@50 0.177
- Seed v4 대비 validation 0.046, test 0.023 상승 및 test Recall 0.193→0.294 개선
- 기존에 선별한 추가 검수 후보 300장은 모두 검수 완료했으며 다음 확장은 새 미검수 풀에서 다시 선별 필요
- 상세 결과: `reports/aihub_seed_batch2c_review.md`, `reports/e6_aihub_seed_v5_report.md`
<!-- RELABEL_CANDIDATE_PILOT_END -->

<!-- FINAL_TAXONOMY_V2_START -->
## 최종 6-class taxonomy 확정

> 2026-09-15 사용자 승인

- 최종 클래스: `AMR`, `cart`, `forklift`, `pallet`, `palletjack`, `person`
- `ladder`는 현장 핵심 탐지 대상에서 제외하고 학습 시 background로 처리
- LOCO `pallet_truck`은 `palletjack`으로 통합
- LOCO `stillage`, `small_load_carrier`는 cart로 합치지 않고 background로 처리
- AI-Hub `fixed_object`, `moving_object`는 의미가 섞인 coarse label이므로 자동 매핑 금지 및 사람 검수본만 사용
- 최종 class ID: AMR 0, cart 1, forklift 2, pallet 3, palletjack 4, person 5
- 기존 7-class 데이터·모델·보고서는 실험 재현을 위해 수정하지 않음
- 새 설정: `configs/taxonomy_addverb_v2_no_ladder.yaml`
- 확정 mapping: `reports/class_mapping_v2.csv`

### 1단계: 최종 6-class 데이터 변환 완료

- Addverb 19,851장: 기존 group split 유지, ladder annotation 2,042개 제외
- AI-Hub 450장: CVAT 사람 검수 확정본만 사용, train/validation/test 390/30/30장
- LOCO 1,406장: person Missing Annotation 후보 제외 대표본만 사용, train/validation/test 500/483/423장
- LOCO 원본 5,593장은 별도 재라벨링 풀에 전부 보존하고 전체를 `needs_review`로 표시
- LOCO JSON 등록 5,097장에는 기존 annotation을 검수 후보로 변환하고, JSON 미등록 496장도 빈 후보로 포함
- LOCO 기존 bbox 151,428개 중 `forklift`·`pallet`·`pallet_truck` 123,870개를 6-class 검수 후보로 보존
- 후보 bbox가 없는 625장은 객체 없음으로 확정하지 않고 처음부터 전체 화면 검수 대상으로 유지
- LOCO `forklift`, `pallet`, `pallet_truck`만 각각 최종 `forklift`, `pallet`, `palletjack`으로 변환
- 전체 LOCO의 `stillage`, `small_load_carrier` annotation 27,558개는 cart로 오통합하지 않고 원본 통계만 보존
- 최종 출력 21,707장 및 label 21,707개, class ID 0~5, 동일 원본 경로의 split 중복 0건 확인
- 전체 annotation: AMR 4,886, cart 560, forklift 10,127, pallet 40,594, palletjack 9,964, person 9,363
- cart 부족과 pallet 편향이 남아 있으므로 후속 통합 학습 시 sampling/weight 조정 필요
- 변환 결과: `reports/final_six_class_preparation.md`
- LOCO 전체 재라벨링 풀: `data/processed/final_six_class/loco_full_relabel_pool`
- LOCO 전체 풀 보고서: `reports/loco_full_relabel_pool.md`
- 통계 CSV: `data/processed/final_six_class/dataset_statistics.csv`, `class_statistics.csv`, `removed_class_statistics.csv`
- 학습은 아직 시작하지 않음
<!-- FINAL_TAXONOMY_V2_END -->

<!-- FINAL_SIX_SEED_V1_START -->
## 최종 6-class Seed v1 학습

> 2026-09-15, AI-Hub 전체 자동 라벨 후보 생성용 모델

- AI-Hub 검수 Train 390장 3회 반복, Addverb replay 138장, LOCO 안전 Train 500장으로 1,808개 학습 항목 구성
- 기존 AI-Hub Seed v5에서 이름 기반으로 6개 class head를 이전하고 ladder head만 제외
- pallet annotation 79.41% 편향에 완만한 역빈도 class weight 적용
- YOLO11s 17 epoch 조기 종료, best epoch 9
- AI-Hub Test mAP@50 0.2344로 기존 Seed v5 0.1767 대비 0.0577 상승
- AI-Hub Test Precision 0.4099로 상승했지만 Recall 0.1665로 기존 0.2936보다 하락
- Addverb Test mAP@50 0.5184, LOCO Test mAP@50 0.2838 확인
- AI-Hub Test 클래스별 mAP@50: cart 0.0838, forklift 0.1650, pallet 0.5768, palletjack 0.1990, person 0.1475
- 평가셋이 AI-Hub 30장으로 작아 최종 성능이 아니며, 다음 미검수 이미지에서 후보 precision/recall을 사람 검수로 재확인해야 함
- 상세 보고서: `reports/final_six_seed_v1_training.md`
- best weight: `runs/final_six_seed/yolo11s_final_six_seed_v1/weights/best.pt`
<!-- FINAL_SIX_SEED_V1_END -->

<!-- AIHUB_FULL_CANDIDATES_V1_START -->
## AI-Hub 전체 6-class 자동 라벨 후보 생성

> 2026-09-15, 사람 검수 전 `needs_review`, 학습 미사용

- AI-Hub 32,420장 중 기존 CVAT 검수 450장을 원본 경로 기준으로 제외
- 나머지 31,970장에 최종 6-class Seed v1 후보 생성 완료
- 고정 Test와 600장 파일럿 비교를 바탕으로 confidence 0.05 적용
- AI-Hub 원본 person 5,592개만 보존하고 coarse `fixed_object`·`moving_object`는 자동 변환하지 않음
- 전체 후보 199,835개: 모델 194,243개, 원본 person 5,592개
- 후보 이미지 25,975장, 빈 후보 이미지 5,995장
- 클래스별 후보: AMR 6, cart 14,047, forklift 3,575, pallet 162,482, palletjack 2,323, person 17,402
- pallet 비중 81.31% 및 AMR 후보 6개로 심한 후보 불균형 확인
- manifest·label 파일 각 31,970개, 고유 이미지 31,970개, class ID 오류 및 누락 경로 0건 확인
- 자동 후보는 정답으로 승격하지 않았으며 새 사람 검수 전 추가 학습 미실행
- 상세 보고서: `reports/aihub_full_candidates_v1.md`
<!-- AIHUB_FULL_CANDIDATES_V1_END -->

<!-- AIHUB_ACTIVE_BATCH1_600_START -->
## AI-Hub Active Learning 600장 검수 묶음

> 2026-09-15, CVAT Task #3 등록 완료, 사람 검수 대기

- 미검수 후보 31,970장 전체를 검수하지 않고 정보량과 클래스 균형 기준으로 600장 선별
- 시퀀스 고정 split 기준 train/validation/test 400/100/100장 구성
- 희소 클래스 300장, person 100장, pallet 제한 100장, 빈 후보 100장 구성
- 54개 시퀀스를 모두 포함하고 시퀀스당 9~13장, 동일 시퀀스 최소 225 frame 간격 위반 0건
- 희소 클래스: AMR 후보 6장 전부, cart 100장, forklift 97장, palletjack 97장
- 패키지 후보 2,723개: AMR 6, cart 239, forklift 138, pallet 1,845, palletjack 120, person 375
- 이미지·source 중복 0건, 이미지당 후보 20개 초과 0건
- 로컬 CVAT Task #3 `AIHub Active Batch1 Review 600` 생성
- Segment size 100으로 Job #3~#8 총 6개 생성 및 COCO 후보 annotation 가져오기 완료
- CVAT 첫 확인 프레임의 표시 Items 14개와 mapping 후보 14개 일치
- 사람 검수 완료 전 학습 데이터에 추가하지 않음
- 상세 보고서: `reports/aihub_active_batch1_600.md`
<!-- AIHUB_ACTIVE_BATCH1_600_END -->

<!-- YOLOE_AIHUB_CV3_START -->
## YOLOE-26S 대규모 Test 재평가

> 2026-09-16, visual prompt 방식·추가 학습 없음

- 기존 AI-Hub Test 30장의 작은 표본 문제를 줄이기 위해 사람 검수 확정본 450장 전체를 3-fold 교차 평가
- 54개 촬영 시퀀스 단위로 분할해 같은 시퀀스가 reference와 Test에 동시에 포함되는 누수 방지
- 각 fold의 나머지 AI-Hub 약 300장과 Addverb 균형 표본 118장을 visual prompt reference로 사용
- 미검수 Active Learning 600장은 정답이 아니므로 Test에서 제외
- fold별 Test 149~151장, mAP@50 0.3194~0.3317로 편차가 작아 기존 30장 결과보다 안정적인 수치 확인
- 3-fold 평균 Precision 0.3802, Recall 0.3685, mAP@50 0.3250, mAP@50-95 0.1814
- 클래스별 mAP@50: cart 0.3386, forklift 0.4223, pallet 0.0948, palletjack 0.0505, person 0.7186
- 기존 30장 Test mAP@50 0.1993보다 0.1257 상승했으나 pallet·palletjack 성능은 여전히 낮아 visual prompt만으로 전체 자동 라벨링을 맡기기 어려움
- AI-Hub 확정 라벨에 AMR 정답이 없어 AMR 성능은 평가 불가
- 상세 보고서: `reports/yoloe_aihub_cv3_report.md`
<!-- YOLOE_AIHUB_CV3_END -->

<!-- YOLOE_HYBRID_AUTOLABEL_START -->
## 다음 자동 라벨링에 YOLOE 혼합 적용

> 2026-09-16, Seed YOLO + YOLOE-26S visual prompt

- 다음 AI-Hub 후보부터 최종 6-class Seed 모델과 YOLOE를 함께 사용하도록 생성기 변경
- YOLOE는 450장 교차 평가에서 효과가 확인된 cart·forklift·person만 보완
- 성능이 낮은 pallet·palletjack과 평가 양성이 없는 AMR은 YOLOE 후보에서 제외
- AI-Hub 검수 450장과 Addverb 균형 표본 118장으로 최종 6-class visual prompt 생성
- 동일 객체 중복 시 원본 person > Seed 모델 > YOLOE 순으로 우선하고 후보 출처를 별도 기록
- 소량 8장 동작 점검에서 Seed 7개와 YOLOE 보완 1개 후보 생성 확인
- 모든 결과는 계속 `needs_review`이며 사람 검수 전 학습 정답으로 사용하지 않음
- 기존 전체 후보 v1과 원본 데이터는 수정하지 않고 다음 출력은 v2 hybrid 경로에 생성
- 상세 정책: `reports/yoloe_hybrid_autolabel_policy.md`
<!-- YOLOE_HYBRID_AUTOLABEL_END -->

<!-- AIHUB_ACTIVE_BATCH1_600_REVIEW_START -->
## AI-Hub Active Learning 600장 검수 완료

> 2026-09-16, CVAT Task #3 Job #3~#8 전체 completed

- 600장 전체 검수본을 Ultralytics YOLO Detection 1.0으로 export하고 후보와 대조
- 최초 후보 2,723개 대비 최종 확정 박스 2,018개
- 그대로 승인 1,624개, 박스 수정 116개, 클래스 변경 21개, 삭제 962개, 누락 추가 257개
- 후보 strict precision 0.639, strict recall 0.862로 누락 탐색은 양호하지만 오탐 제거 부담 확인
- 클래스별 후보 precision: AMR 0.000, cart 0.586, forklift 0.471, pallet 0.690, palletjack 0.333, person 0.592
- 최종 annotation: AMR 0, cart 233, forklift 82, pallet 1,404, palletjack 55, person 244개
- 기존 자동 후보를 정답으로 승격하지 않고 사람 검수본만 후속 데이터에 병합 가능
- 이 묶음은 YOLOE 혼합 적용 전 후보이며, 다음 자동 라벨링부터 Seed+YOLOE 방식 적용
- 상세 결과: `reports/aihub_active_batch1_600_review.md`
<!-- AIHUB_ACTIVE_BATCH1_600_REVIEW_END -->

<!-- FINAL_SIX_SEED_V2_START -->
## AI-Hub 검수 1,050장 기반 Seed v2 갱신

> 2026-09-16, 다음 AI-Hub 자동 라벨 후보 개선 목적

- 기존 검수 450장과 추가 검수 600장을 같은 촬영 시퀀스 split 기준으로 병합
- Train 790장, Validation 130장, Test 130장으로 확대하고 split 간 시퀀스 중복 0건 확인
- Seed v1 checkpoint에서 YOLO11s 30 epoch 미세조정, best epoch 27
- 동일 AI-Hub Test에서 mAP@50 0.5116→0.5828, Recall 0.4414→0.5434 개선
- 클래스별 Test mAP@50: cart 0.3198, forklift 0.8545, pallet 0.7058, palletjack 0.4613, person 0.5726
- Addverb Test mAP@50은 0.5184→0.4460으로 하락하고 LOCO Test는 0.2838→0.3038로 상승
- Seed v2는 다음 AI-Hub 후보 생성용으로 채택하되 현장 배포용 최종 모델로는 미확정
- 다음 후보 생성 설정을 Seed v2 + YOLOE(cart·forklift·person 보완) 조합으로 갱신
- 미검수 8장 혼합 추론 점검 완료: Seed v2 후보 6개, 실행·병합 오류 0건
- 상세 보고서: `reports/final_six_seed_v2_training.md`
- best weight: `runs/final_six_seed/yolo11s_final_six_seed_v2/weights/best.pt`
<!-- FINAL_SIX_SEED_V2_END -->

<!-- AIHUB_ACTIVE_BATCH2_600_START -->
## AI-Hub Active Learning Batch 2 600장 준비

> 2026-09-16, Seed v2 + YOLOE 혼합 후보

- AI-Hub 미검수 31,970장 전체에 Seed v2와 YOLOE 혼합 추론 완료
- 전체 후보 253,927개: Seed v2 241,945개, YOLOE 보완 6,390개, 원본 person 5,592개
- cart·forklift·palletjack·person 및 빈 후보를 우선한 600장 선별
- Train/Validation/Test 400/100/100장과 목적별 rare/person/pallet/empty 300/100/100/100장 구성
- 이전 검수 600장과 이미지 중복 0건, 동일 시퀀스 225 frame 미만 인접 중복 0건
- 검수 전 후보 3,125개: AMR 5, cart 381, forklift 132, pallet 2,053, palletjack 134, person 420
- CVAT용 이미지 ZIP·COCO·YOLO annotation 패키지 생성, 사람 검수 전 학습 사용 금지
- 로컬 CVAT Task #4와 Job #9~#14 생성, 이미지 600장 등록 완료
- COCO 1.0 annotation 3,125개 등록 완료 및 CVAT 데이터베이스 개수 일치 확인
- Job #9 첫 이미지의 예상 cart 후보 1개와 CVAT `Items: 1` 화면 표시 일치 확인
- 상세 보고서: `reports/aihub_active_batch2_600.md`
<!-- AIHUB_ACTIVE_BATCH2_600_END -->

<!-- FINAL_FIVE_NO_PALLET_V1_START -->
## 팔레트 제외 5-class 모델 실험

> 2026-09-16, 검수 완료 데이터만 사용하고 미검수 Batch2 제외

- 최종 클래스: AMR, cart, forklift, palletjack, person
- 기존 2,218개 학습 항목은 유지하고 pallet bbox 9,228개만 제거
- pallet만 있던 고유 이미지 290장은 빈 label의 배경 학습 표본으로 유지
- Seed v2의 같은 이름 5개 class 가중치를 이름 기준으로 재매핑하고 pallet 출력만 제외
- YOLO11s 30 epoch 학습, best epoch 24
- AI-Hub Test: Precision 0.6083, Recall 0.5499, mAP@50 0.5277, mAP@50-95 0.3515
- Addverb Test: mAP@50 0.4773, LOCO Test: mAP@50 0.3901
- 기존 Seed v2의 동일 비팔레트 클래스 평균 대비 AI-Hub -0.0244, Addverb +0.0099, LOCO +0.0425
- pallet 제거가 LOCO 일반화에는 도움을 줬지만 AI-Hub 전체 개선으로 이어지지는 않아 최종 모델 채택은 보류
- 상세 보고서: `reports/final_five_no_pallet_training.md`
- best weight: `runs/final_five_no_pallet/yolo11s_final_five_no_pallet_v1/weights/best.pt`
<!-- FINAL_FIVE_NO_PALLET_V1_END -->

<!-- FINAL_FIVE_ADDVERB_FULL_V1_START -->
## Addverb Train 전체 추가 5-class 실험

> 2026-09-16, 팔레트 제외 상태에서 Addverb 학습 데이터 확대 효과 확인

- 최종 클래스: AMR, cart, forklift, palletjack, person
- Addverb Train 15,790장 전체, AI-Hub 검수 Train 790장 × 2회, LOCO 안전 표본 500장으로 총 17,870개 학습 항목 구성
- Addverb Validation 2,069장과 Test 1,992장은 학습에서 제외해 평가 누수 방지
- YOLO11s 이전 5-class best weight에서 미세조정, 11 epoch 조기 종료, best epoch 7
- AI-Hub Test mAP@50 0.5277→0.5629로 0.0352 상승
- Addverb Test mAP@50 0.4773→0.5646으로 0.0873 상승
- LOCO Test mAP@50 0.3901→0.3433으로 0.0468 하락
- Addverb 클래스별 mAP@50: AMR 0.5262, cart 0.1026, forklift 0.8658, palletjack 0.7674, person 0.5611
- Addverb 전체 추가는 해당 환경의 AMR·forklift·palletjack·person에 효과가 있었으나 cart와 LOCO 일반화에는 불리함
- Addverb 중심 후보로 보관하며 범용 최종 모델 채택은 보류
- 상세 보고서: `reports/final_five_addverb_full_training.md`
- best weight: `runs/final_five_no_pallet/yolo11s_final_five_addverb_full_v1/weights/best.pt`
<!-- FINAL_FIVE_ADDVERB_FULL_V1_END -->

<!-- FINAL_FIVE_ADDVERB_AIHUB400_V1_START -->
## Addverb 전체 + AI-Hub 검수 400장 추가 학습

> 2026-09-16, CVAT Job 9~12 검수본의 추가 학습 효과 확인

- 최종 클래스: AMR, cart, forklift, palletjack, person
- 기존 17,870개 manifest에 신규 AI-Hub Train 264장 × 2회를 추가해 총 18,398개로 학습
- 미검수 Job 13~14는 제외하고 신규 400장을 시퀀스 기준 Train 264 / Validation 71 / Test 65로 분리
- YOLO11s를 이전 Addverb 전체 모델에서 미세조정, 14 epoch 조기 종료, best epoch 9
- 동일 AI-Hub 고정 Test mAP@50 0.5629→0.5686, Addverb 0.5646→0.5788, LOCO 0.3433→0.3535로 소폭 상승
- AI-Hub 고정 Test mAP@50-95는 0.3879→0.3722로 하락해 박스 정밀도 개선은 확인되지 않음
- AI-Hub person mAP@50은 0.5615→0.6640, Addverb cart는 0.1026→0.2084로 개선
- AI-Hub forklift는 0.9008→0.8220, Addverb AMR은 0.5262→0.4786으로 하락
- 확장 AI-Hub Test 195장 mAP@50 0.5565, Validation과 11.6%p 차이로 일반화 문제 잔존
- 다음 자동 라벨링 Seed 후보로 보관하되 최종 모델 채택은 보류
- 상세 보고서: `reports/final_five_addverb_aihub400_training.md`
- best weight: `runs/final_five_no_pallet/yolo11s_final_five_addverb_aihub400_v1/weights/best.pt`
<!-- FINAL_FIVE_ADDVERB_AIHUB400_V1_END -->

<!-- LOCO_PERSON_CART_CVAT_V1_START -->
## LOCO person·cart 반자동 라벨링 검수 시작

> 2026-09-16, 현 모델 + YOLOE visual prompt + Grounding DINO 후보

- LOCO 5,593장 전체에서 person·cart 후보를 생성하고 10초 구간·클래스별 대표 1,295장 선별
- 기존 LOCO forklift·pallet_truck annotation은 각각 forklift·palletjack으로 유지
- pallet·stillage·small_load_carrier는 현재 5-class 검수 대상에서 제외
- 후보 없는 장면 150장과 DINO 단독 후보 34장을 포함해 미탐·오탐 감사 가능하도록 구성
- CVAT Task #5~#7에 이미지 1,295장, 후보 박스 2,868개, Job 13개 자동 등록
- 클래스: AMR, cart, forklift, palletjack, person
- 모든 자동 박스는 `needs_review`이며 검수 전 학습 정답으로 사용하지 않음
- 상세 보고서: `reports/cvat_loco_person_cart_v1.md`
<!-- LOCO_PERSON_CART_CVAT_V1_END -->

<!-- SORDI_FILTERED_V1_START -->
## SORDI 합성 운반장비 통합 실험

> 2026-09-17, 합성 데이터가 기존 실사 모델의 부족 클래스를 보완하는지 확인

- SORDI 46,268장 중 `dolly`, `forklift`, `jack`, `electrical_jack` annotation이 있는 후보 44,374장 확인
- 선언된 `trolley`, `tugger_cart`는 실제 annotation 0건으로 확인
- 합성 도메인 과다 반영을 막기 위해 공통 클래스별 최대 500장, 고유 이미지 673장만 Train에 추가
- cart 1,338개, forklift 617개, palletjack 813개 bbox를 5-class YOLO 형식으로 변환
- 직전 18,398개 학습 manifest와 합쳐 19,071개로 YOLO11s 미세조정, best epoch 5
- AI-Hub 확장 Test mAP@50 0.5565→0.5752, LOCO Test 0.3535→0.3768로 상승
- Addverb Test mAP@50은 0.5788→0.5337로 하락
- AI-Hub palletjack mAP@50은 최대 +0.1736 개선됐지만 Addverb cart는 0.2084→0.0192로 급락
- SORDI `dolly`의 작은 바퀴 받침 라벨과 Addverb cart의 객체 정의가 달라 직접 통합이 부적합한 것으로 판단
- SORDI 모델은 최종 채택하지 않고 직전 Addverb+AI-Hub400 모델을 기준 모델로 유지
- 후속 합성 실험은 `dolly`를 제외하고 `jack`, `electrical_jack`, `forklift`만 사용하는 방향
- 상세 보고서: `reports/final_five_sordi_filtered_training.md`
- best weight: `runs/final_five_no_pallet/yolo11s_final_five_sordi_filtered_v1/weights/best.pt`
<!-- SORDI_FILTERED_V1_END -->

<!-- LOCO_REVIEWED_V1_START -->
## LOCO 수동 검수 정제 및 추가학습

> 2026-09-17, CVAT 검수 1,295장 반영

- CVAT 최종 annotation 3,288개를 원본 LOCO annotation과 좌표 기준으로 전수 대조
- palletjack 836개 중 원본 pallet_truck 일치 833개, 실제 palletjack 추가 확인 2개, 일반 pallet 오라벨 잔존 0개 확인
- 지게차가 palletjack으로 지정된 1개만 원본과 CVAT를 수정하지 않고 정제본에서 forklift로 교정
- LOCO Train/Validation/Test를 촬영 group 기준 858/207/230장으로 구성하고 split 간 group 중복 0건 확인
- 기존 미재검수 LOCO 500장을 학습에서 제거하고 검수 LOCO Train 858장으로 교체해 총 18,756개 항목 학습
- YOLO11s 10 epoch 조기 종료, best epoch 5
- 신규 LOCO Test mAP@50 0.2537→0.3701(+0.1165), cart +0.2553, person +0.1709 개선
- AI-Hub 확장 Test mAP@50 0.5565→0.5859 상승, Addverb Test 0.5788→0.5545 하락
- 마지막 epoch 10 checkpoint 재평가에서 Addverb 0.593, LOCO 검수 Test 0.428, AI-Hub 확장 Test 0.588 확인
- Addverb cart도 best epoch의 0.0617에서 epoch 10의 0.152로 회복되어 추가 학습 가능성 확인
- 단일 AI-Hub Validation 기준 조기 종료가 다른 도메인의 개선을 충분히 반영하지 못한 문제 확인
- 범용 최종 모델은 세 도메인 Validation을 함께 평가한 후 선택 예정
- 정제 보고서: `reports/loco_reviewed_dataset_v1.md`
- 모델 비교: `reports/loco_reviewed_model_comparison.md`
- best weight: `runs/final_five_no_pallet/yolo11s_final_five_addverb_aihub400_loco_reviewed_v1/weights/best.pt`
<!-- LOCO_REVIEWED_V1_END -->

<!-- LOCO_REVIEWED_CONTINUE_V2_START -->
## LOCO 검수 모델 추가학습 및 다중 도메인 선택

> 2026-09-17, 기존 epoch 10 가중치에서 낮은 학습률로 10 epoch 추가

- 추가학습의 각 epoch를 저장하고 AI-Hub·Addverb·LOCO Validation mAP@50 평균으로 비교
- 기존 시작 가중치의 세 도메인 평균 0.6205로 전체 후보 중 최고 성능 확인
- 추가학습 최고 후보 epoch 4는 평균 0.6194로 기존 대비 0.0011 낮아 최종 교체하지 않음
- epoch 5에서 Addverb Validation은 0.6407→0.6548로 상승했지만 AI-Hub와 LOCO 성능이 함께 하락
- 기존 시작 가중치의 고정 Test mAP@50은 AI-Hub 0.5875, Addverb 0.5934, LOCO 0.4280
- 현재 데이터 구성에서는 단순 epoch 연장보다 도메인·클래스 균형 조정이 우선이라는 결과 확인
- 선택 모델: `runs/final_five_no_pallet/yolo11s_final_five_loco_reviewed_continue_v2/weights/multidomain_best.pt`
- 상세 보고서: `reports/final_five_loco_reviewed_multidomain_v2.md`
<!-- LOCO_REVIEWED_CONTINUE_V2_END -->

<!-- LOCO_CART_PERSON_V1_START -->
## LOCO cart·person 전용 모델 및 잔여 후보 생성

> 2026-09-18, 검수 완료 LOCO를 이용한 반복 반자동 라벨링

- 검수 LOCO 1,295장에서 cart·person만 남긴 2-class 파생 데이터셋 생성
- 촬영 그룹 기준 Train 858 / Validation 207 / Test 230장 유지, 원본 수정 없음
- 현재 5-class 최종 가중치에서 YOLO11s 30 epoch 미세조정
- 고정 Test mAP@50 0.6736, Recall 0.6394 확인
- Test person mAP@50 0.8511·Recall 0.7647로 자동 후보 생성에 활용 가능한 수준 확인
- Test cart mAP@50 0.4962·Recall 0.5141로 단독 자동 확정은 불충분해 기존 YOLOE·DINO 후보와 병합
- 남은 LOCO 4,298장 전체 재추론, Train 3,104장 중 수동 후보 1,073장·고신뢰 후보 80장·후보 없음 1,951장 분류
- 수동 후보 전체와 고신뢰 감사 20장, 후보 없음 감사 150장을 합친 CVAT 검수 패키지 1,243장 생성
- CVAT Task #8~#10에 이미지 1,243장, 후보 박스 4,458개, Job 13개 자동 등록 및 수량 검증 완료
- 모델 보고서: `reports/loco_cart_person_training_v1.md`
- 후보 보고서: `reports/loco_cart_person_candidates_v2.md`
- CVAT 패키지 보고서: `reports/cvat_loco_cart_person_v2.md`
- 전용 모델: `runs/loco_cart_person/yolo11s_loco_cart_person_v1/weights/best.pt`
<!-- LOCO_CART_PERSON_V1_END -->

<!-- LOCO_CART_PERSON_V2_START -->
## LOCO cart·person 전체 Train 확장 및 재학습

> 2026-09-18, CVAT Task #8~#10 검수 결과 반영

- 자동 후보 4,458개를 검수해 최종 annotation 3,689개로 정리
- 고신뢰 감사 20장은 Precision·Recall 100%, 후보 없음 감사 150장은 cart/person 미탐 0건 확인
- 기존 수동 검수 Train 858장에 신규 검수 1,243장, 고신뢰 60장, 후보 없음 1,801장을 반영해 Train 3,962장 구성
- Validation 207장과 Test 230장은 기존 수동 검수본으로 고정하고 split 간 촬영 group 중복 0건 확인
- 2-class YOLO11s 재학습 결과 Test mAP@50 0.6736→0.7073, Recall 0.6394→0.6916 개선
- cart mAP@50 0.4962→0.5431, Recall 0.5141→0.6058 개선
- person mAP@50 0.8511→0.8714 개선
- cart Precision은 0.6176→0.5329로 하락해 추가 오탐 분석 필요
- 검수 감사: `reports/loco_cart_person_v2_review_audit.md`
- 데이터셋 보고서: `reports/loco_full_train_v2.md`
- 모델 비교: `reports/loco_cart_person_training_comparison.md`
- 선택 모델: `runs/loco_cart_person/yolo11s_loco_cart_person_v2/weights/best.pt`
<!-- LOCO_CART_PERSON_V2_END -->

<!-- LOCO_BALANCED_EVAL_V3_START -->
## LOCO cart/person 평가 split 재구성 실험

> 2026-09-18, 기존 Test 편중 여부 확인

- 기존 Test 230장의 76.1%가 두 촬영 그룹에 집중되고, 1% 미만 작은 bbox 비중도 Validation보다 높은 문제 확인
- Train 3,962장은 유지하고 수동검수본만 이용해 Validation 133장·Test 105장의 촬영 그룹 균형 평가셋 생성
- Test 상위 두 그룹 비중을 76.1%에서 47.6%로 완화하고 split 간 촬영 그룹 중복 0건 유지
- 동일 시작 가중치·seed로 YOLO11s 재학습, 21 epoch 조기 종료
- 기존 v2 모델의 mAP@50은 기존 Test 0.7073, Balanced Test 0.6831로 균형 Test에서 오히려 하락
- v3 모델도 기존 Test 0.7073, Balanced Test 0.6831로 실질적으로 동일한 성능 확인
- 기존 Test 편중이 낮은 성능의 주원인이라는 가설은 지지되지 않음
- 기존 Test는 Hard Test, Balanced Test는 표본이 작은 보조 평가셋으로 함께 유지
- 최종 전용 모델은 데이터가 더 많은 기존 v2 선택을 유지
- 데이터셋 보고서: `reports/loco_balanced_eval_v3.md`
- 교차 평가: `reports/loco_cart_person_cross_eval_v3.md`
- v3 모델: `runs/loco_cart_person/yolo11s_loco_cart_person_v3_balanced_eval/weights/best.pt`
<!-- LOCO_BALANCED_EVAL_V3_END -->

<!-- FINAL_FIVE_LOCO_FULL_V4_V5_START -->
## LOCO 전체 검수본 기반 5-class 통합 모델 개선

> 2026-09-21, 기존 5-class 전체 모델에 LOCO Train 3,962장 반영

- 기존 통합 Train의 LOCO 858장을 새 전체 검수본 3,962장으로 교체하고, Addverb·AI-Hub 구성은 유지
- 새 Train 21,860개 학습 노출 구성, 원본 수정 없이 LOCO 촬영 group의 split 간 중복 0건 확인
- v4의 고정 Test mAP@50은 AI-Hub 0.5875→0.6027, LOCO Hard 0.4280→0.5115로 개선
- v4 Addverb Test는 0.5934→0.5513으로 하락하고 Addverb cart는 0.1518→0.0193으로 붕괴
- 원인은 LOCO cart annotation 3,017개 대비 Addverb cart 321개로 발생한 도메인·클래스 편향으로 판단
- Addverb cart 양성 장면 321장을 5회 추가 재노출한 v5 균형 학습 진행
- v5 다중 도메인 Validation 평균 0.6118→0.6366, 선택 checkpoint epoch 7
- v5 고정 Test mAP@50은 AI-Hub 0.6023(+0.0147), Addverb 0.5678(-0.0256), LOCO Hard 0.4980(+0.0699), LOCO Balanced 0.5187(+0.0612)
- 세 주 평가셋 평균은 0.5363→0.5560으로 상승했지만 Addverb cart 0.0484와 LOCO forklift Recall 하락이 남아 범용 최종 모델 교체는 보류
- 상세 보고서: `reports/final_five_loco_full_multidomain_v5.md`
- 후보 가중치: `runs/final_five_no_pallet/yolo11s_final_five_loco_full_v5_cart_replay/weights/multidomain_best.pt`
<!-- FINAL_FIVE_LOCO_FULL_V4_V5_END -->

<!-- LOCO_ALL_5593_POOL_V1_START -->
## LOCO 전체 5,593장 통합 라벨 풀

> 2026-09-28, 최근 CVAT 검수 1,194장 반영. 학습·재분할 전 데이터 준비 단계.

- 기존 정제본 4,399장과 최근 CVAT 최종 검수본 1,194장을 원본 경로로 대조해 중복 없이 통합
- LOCO 원본 목록 5,593장과 경로 집합 일치, 이미지·라벨 파일 각 5,593개 확인
- 수동 검수 3,732장과 자동 채택 1,861장을 manifest에 명시적으로 구분
- CVAT 최종 rectangle 1,282개를 5-class YOLO로 변환, 기존 라벨 7,716개는 그대로 보존
- 전체 annotation 8,998개, 빈 라벨 이미지 2,910장
- 원본 데이터 수정 없음; 학습용 data.yaml 미생성, split 재설계와 누수 검사는 다음 단계
- 데이터셋 보고서: `reports/loco_all_5593_pool_v1.md`
- 통합 manifest: `data/processed/final_five_class/loco_all_5593_pool_v1/manifest.csv`
<!-- LOCO_ALL_5593_POOL_V1_END -->

<!-- LOCO_GROUPED_SPLIT_V1_START -->
## LOCO 전체 통합 풀 촬영 세션 재분할

> 2026-09-28, 학습 전 split·누수 검사 완료

- 카메라별 그룹 37개를 같은 날짜·세션의 다중 카메라가 묶이도록 19개 촬영 세션으로 정리
- Train 4,414장, 사람 검수 Validation 449장, 사람 검수 Test 411장 구성
- 평가 세션에 속한 미검수 319장은 Train·평가에 섞지 않고 별도 보류
- Train/Validation/Test 촬영 세션 중복 0건, 전체 이미지 SHA-256 완전 중복 0건
- 평가셋 자동 채택 라벨 0장, 이미지·라벨 목록 누락 0건 확인
- Validation은 한 세션이며 cart 56개로 대표성 한계가 있어 다중 도메인 Validation과 함께 판단 필요
- 기존 모델은 새 Test의 일부를 이전 Validation으로 사용했으므로 과거 모델의 완전 신규 Test로 해석하지 않음
- 학습 미실행. 데이터 설정: `data/processed/final_five_class/loco_grouped_split_v1/data.yaml`
- 상세 보고서: `reports/loco_grouped_split_v1.md`
<!-- LOCO_GROUPED_SPLIT_V1_END -->

<!-- LOCO_GROUPED_SPLIT_V2_START -->
## LOCO Validation 다중 촬영 세션 분할 v2

> 2026-09-28, 한 세션에만 있던 Validation을 재구성. 현재 사용할 LOCO split.

- Validation을 네 subset의 서로 다른 촬영 세션 476장으로 구성하고 Test 411장은 v1과 동일하게 유지
- Train 4,407장, 사람 검수 Validation 476장, 사람 검수 Test 411장, 미검수 보류 299장
- Validation annotation: cart 660, forklift 87, palletjack 263, person 318개
- Train/Validation/Test 촬영 세션 중복 0건, 전체 이미지 SHA-256 완전 중복 0건, 평가셋 미검수 이미지 0장
- 이미지·라벨 목록 5,593개를 독립 대조해 누락·중복 0건 확인
- 같은 창고의 다른 세션 간 시각적 유사성은 남을 수 있으므로 실제 현장 일반화 성능으로 해석하지 않음
- 학습 미실행. 현재 설정: `data/processed/final_five_class/loco_grouped_split_v2/data.yaml`
- 상세 보고서: `reports/loco_grouped_split_v2.md`
<!-- LOCO_GROUPED_SPLIT_V2_END -->

<!-- LOCO_GROUPED_SPLIT_V3_START -->
## LOCO Test 촬영 세션 균형 재분할 v3

> 2026-09-28, 현재 사용할 LOCO split. 학습 미실행.

- Test를 네 촬영 세션·네 subset의 사람 검수 이미지 429장으로 구성
- Test 상위 두 세션 비중을 v2 92.9%에서 v3 69.0%로 완화
- Validation은 세 촬영 세션·세 subset 458장, Train 4,407장은 v2와 동일
- 평가 세션 미검수 이미지 299장은 별도 보류; 원본·통합 라벨 수정 없음
- Train/Validation/Test 촬영 세션 중복 0건, SHA-256 완전 중복 0건, 이미지·라벨 누락 0건
- 과거 모델은 v3 Test 일부 이미지를 학습했으므로 과거 지표와 직접 비교 금지; 이후 동일 split 재학습 모델끼리 비교
- 현재 설정: `data/processed/final_five_class/loco_grouped_split_v3/data.yaml`
- 상세 보고서: `reports/loco_grouped_split_v3.md`
<!-- LOCO_GROUPED_SPLIT_V3_END -->

## 640 기준 모델 오류 중심 Train 검수 후보

> 2026-09-29, 최종 라벨 교정 전 단계. 새 학습은 아직 실행하지 않음.

- 실사 Train 고유 21,251장에 선택된 YOLO11s 640 모델을 적용하고 합성·Validation·Test는 후보 생성에서 제외
- 연속 촬영·Addverb 원본 변형의 중복을 5초 안팎의 그룹으로 제한해 검수 후보 300장 선별
- 대상 AMR 59장, cart 90장, person 90장과 일반/음성 감사 61장 구성
- 미탐 141장, 높은 신뢰도 불일치 34장 등은 라벨 오류 확정이 아닌 수동 검수 후보
- CVAT Task 14에 이미지 300장·기존 annotation 초안 884개·Job 3개 등록
- 검수본 export 및 원본 대응 검증 후에만 별도 processed 학습셋을 만들고 640 재학습 비교 예정
- 상세 보고서: `reports/baseline_error_review_v1.md`

<!-- YOLO26S_COMPARISON_V1_START -->
## YOLO26s 동일 조건 학습 및 속도 비교

- 기존 최고 YOLO11s(seed42) 설정 재사용, YOLO11s 재학습 없이 YOLO26s COCO 가중치에서 신규 학습
- 동일 실사+합성 Train 27,165회 노출(고유 26,111장), 640px·30 epoch·batch32·AdamW·Mosaic0.5
- 원본·기존 가중치 수정 없음; 세 실사 Validation 평균 선택 후 도메인별 Test 평가
- RTX 5070 Ti batch1 FP16 추론 속도 비교 계획, Hailo-10H 실기기 속도와 구분
- YOLO26s Test mAP@50: aihub 0.6784, addverb 0.6118, loco 0.7181
- 동일 PC 전·후처리 포함 FPS: yolo11s 133.9, yolo26s 117.3
- CPU 논리 코어 4개 제한, FP32 전·후처리 포함 FPS: yolo11s 10.5, yolo26s 10.9
- 상세 보고서: `C:\Users\RND-001\prj\amr_detection\reports\yolo26s_comparison_v1.md`
<!-- YOLO26S_COMPARISON_V1_END -->

<!-- HAILO_ENVIRONMENT_V1_START -->
## Hailo-10H 변환 환경 준비

> 2026-10-02. 기본 Linux 환경 준비 완료, 공식 SDK 설치 파일 대기. 양자화·HEF 생성·재학습 미실행.

- 기존 WSL2 Ubuntu-24.04 배포판에서 Ubuntu 24.04.4 x86_64, RTX 5070 Ti 및 NVIDIA 드라이버 591.86 인식 확인
- Windows 학습용 `.venv`, 기존 모델 가중치와 원본 데이터 수정 없음. Docker 시작/초기화 및 시스템 Python 변경 없음
- 전용 환경 `/home/rnd-001/amr-hailo/.venv`에 Python 3.10.22, ONNX 1.17.0, ONNX Runtime 1.20.1, NumPy 1.26.4 및 PyYAML 6.0.2 설치
- 공식 uv 0.12.22 Linux 설치 파일의 SHA-256 검증 후 사용. Python 3.10은 공식 지원 범위 내에서 Model Zoo의 구형 고정 의존성에 대응하기 위해 선택
- 공식 Model Zoo v5.4.0 소스를 `/home/rnd-001/amr-hailo/model_zoo`에 확보하고 commit `49039700f5c1aff9063e028c3bc55ef174371b36` 고정. 소스 확보만 완료했으며 `hailomz` 패키지는 아직 미설치
- ONNX 그래프 검사 및 CPU Runtime 덧셈 연산 `[1]+[2]=[3]` 성공, `pip check` 의존성 충돌 0건
- 선택된 YOLO11s `epoch22.pt` 접근과 데이터 YAML의 클래스 `AMR, cart, forklift, palletjack, person` 확인. 공식 COCO 80-class 모델로 대체하지 않음
- `hailo-dataflow-compiler`, HailoRT, TensorFlow 및 Hailo CLI 미설치. 다운로드 폴더에서 SDK 설치 파일 미발견, 공식 다운로드 페이지는 로그인 요구
- `nvidia-smi` 성공은 드라이버 수준 GPU 인식만 의미함. `nvcc`는 현재 PATH에서 미발견; SDK에 맞는 CUDA/cuDNN 및 Blackwell 실제 GPU 양자화 호환성 미검증
- Hailo-10H 실기기 및 PCIe 연결은 아직 확인하지 않음. HailoRT는 실제 장치 구동 단계에서 설치/검증 예정

### 다시 검사하는 방법

PowerShell에서 다음 명령 실행:

```powershell
wsl -d Ubuntu-24.04 -- /home/rnd-001/amr-hailo/.venv/bin/python /mnt/c/Users/RND-001/prj/amr_detection/scripts/check_hailo_environment.py --gpu-test
```

- 점검 결과: `reports/hailo_environment_v1.json`
- 현재 정상적인 부분 준비 상태는 `base_prepared_sdk_pending`이며, SDK 미설치를 놓치지 않도록 Python 검사기는 종료 코드 2 반환. SDK 전체 준비 성공을 의미하는 종료 코드 0과 구분
- 검사 스크립트의 `--project-root`, `--env-root`, `--dataset`, `--checkpoint`, `--output`으로 경로 변경 가능
- 독립 환경 진입: PowerShell에서 `wsl -d Ubuntu-24.04` 실행 후 Linux에서 `source /home/rnd-001/amr-hailo/.venv/bin/activate`

### 다음에 필요한 파일과 순서

1. [공식 Hailo 다운로드](https://hailo.ai/developer-zone/sw-downloads/)에서 Hailo-10H 대상 Dataflow Compiler 5.4.0 Linux x86_64 패키지 확보. 직접 wheel을 받는 경우 Python 3.10과 호환되는 파일 필요. Software Suite를 받는 경우 같은 릴리스의 설치 안내를 먼저 확인
2. 공식 SDK 파일 검증 후 전용 환경에 설치하고, 그 SDK와 맞는 Model Zoo/의존성 설치. 다른 버전 파일만 제공되는 경우 현재 환경에 섞지 않고 조합을 다시 고정
3. `pip check`, SDK CLI, TensorFlow 실제 GPU 연산 및 DFC 사용자 모델 최적화 검증. RTX 5070 Ti에서 불가한 경우 호환 GPU/다른 빌드 호스트 검토
4. 준비 검증 이후 선택 가중치 ONNX 변환 → 실사 Train calibration 선별 → INT8 정확도 확인 → HEF 생성. 현재는 이 단계들을 수행하지 않음

근거: [공식 Model Zoo v5.4.0](https://github.com/hailo-ai/hailo_model_zoo/tree/v5.4.0), [설치 요구사항](https://github.com/hailo-ai/hailo_model_zoo/blob/v5.4.0/docs/GETTING_STARTED.rst). README는 DFC/HailoRT 5.4.0 조합을 명시하지만 Getting Started에는 5.3.0 표기가 남아 있어 릴리스와 SDK 제공 파일을 기준으로 맞춤. Hailo-8용 Model Zoo v2.x·DFC v3.x 사용 금지.

### SDK 다운로드 후 추가 설치·점검 결과

> 2026-10-02 추가 확인. 위의 SDK 미설치 기록은 최초 준비 시점이며, 현재는 아래 상태.

- 사용자가 받은 `C:\Users\RND-001\Downloads\hailo_dataflow_compiler-5.4.0-py3-none-linux_x86_64.whl`의 실제 METADATA에서 DFC 5.4.0 및 Linux x86_64 확인 후 WSL 전용 환경에 설치
- 다운로드 파일 522,544,314 bytes, 로컬 SHA-256 `d4cdb5419a430e0ca5dc89e73acdd27e6263945268a1a68b72903253e59d0bfc` 기록. 공급자 공개 해시와 대조한 결과는 아님
- DFC 5.4.0 및 Model Zoo 5.4.0 설치 완료. SDK가 요구하는 TensorFlow 2.19.1·Keras 3.5.0·PyTorch 2.9.1+cu128·torchvision 0.24.1 설치, `pip check` 충돌 0건
- ONNX Runtime은 사전 준비 버전 1.20.1에서 SDK가 요구하는 1.18.0으로 변경. protobuf 3.20.3·flatbuffers 24.3.25 등도 wheel의 명시적 의존성에 맞춤. 모두 WSL 전용 환경 내 변경이며 Windows `.venv`에는 설치하지 않음
- `hailo --version`, `hailo --help`, `hailomz --help` 정상. CPU 모드에서는 `ClientRunner(hw_arch='hailo10h')` 초기화 및 `hailomz info yolov11s` 조회 성공
- 조회된 YOLO11s의 COCO 80-class 정보는 공식 구조 참고용일 뿐이며 우리 5-class 모델의 변환 결과가 아님
- PyTorch의 RTX 5070 Ti CUDA·cuDNN 합성곱 성공. TensorFlow의 cuBLAS 행렬곱·cuDNN 합성곱은 성공했지만 자체 Add 커널과 SDK 초기화는 `CUDA_ERROR_INVALID_PTX` / `CUDA_ERROR_INVALID_HANDLE`로 실패
- NVIDIA `nvidia-cuda-nvcc-cu12==12.8.93`의 ptxas를 추가한 뒤에도 같은 GPU 초기화 실패 재현. 컴파일 도구 누락만으로 설명되는 문제가 아니며, TensorFlow 2.19.1의 Blackwell sm_120 커널 호환성 문제로 판단
- 관련 [TensorFlow 공식 저장소의 RTX 5070 Ti 오류 보고](https://github.com/tensorflow/tensorflow/issues/99592)와 동일한 오류 계열. 해당 보고 자체가 현재 DFC 조합의 해결책을 보장하지 않으므로 실제 검사 결과를 우선함
- 현재 WSL RAM 약 15GiB·Swap 4GiB. SDK 시스템 검사 스크립트의 최소 16GB·권장 32GB와 실제 최적화/컴파일 메모리 사용을 다음 단계에서 함께 확인 필요
- SDK 요구 TensorFlow를 임의 업그레이드하거나 내부 소스를 수정하지 않음. 드라이버·Docker·전역 WSL 설정 변경 없음. Windows 학습 환경은 ultralytics 8.4.146·torch 2.12.0+cu130 유지 확인
- 사용자 모델 ONNX export·calibration·양자화·HEF 생성은 미실행. CPU에서 SDK 초기화가 된다는 사실만으로 전체 모델의 최적화/컴파일 성공 또는 양자화 정확도를 보장하지 않음

현재 검사 결과:

- GPU 검사 `reports/hailo_environment_v1.json`: `sdk_installed_runtime_incomplete`
- CPU 검사 `reports/hailo_environment_cpu_v1.json`: `sdk_cli_ready_cpu_only`
- 설치 기록 `reports/hailo_sdk_install_v1.json`, `reports/hailo_model_zoo_install_v1.json`; 상세 패키지 버전은 각 환경 검사 JSON의 `installed_packages` 참고

CPU 모드 재검사 명령:

```powershell
wsl -d Ubuntu-24.04 -- /home/rnd-001/amr-hailo/.venv/bin/python /mnt/c/Users/RND-001/prj/amr_detection/scripts/check_hailo_environment.py --sdk-device cpu --output reports/hailo_environment_cpu_v1.json
```

CPU 검사에서만 `CUDA_VISIBLE_DEVICES=-1`을 설정하며 다른 학습/추론 프로세스에는 영향 없음. 다음은 기존 5-class 가중치의 ONNX 변환·CPU 파싱 검사이며, 품질을 높이는 GPU 양자화 최적화에는 호환 GPU 환경 또는 Hailo가 검증한 Blackwell 지원 조합이 필요. HailoRT·실기기 구동은 별도 단계로 남음.
### RTX 5070 Ti GPU 실행 경로 확보

> 2026-10-02 추가 해결. SDK 원본 TensorFlow GPU 경로는 여전히 비호환이지만, 기존 SDK의 Saitama(PyTorch) CUDA calibration·bias correction으로 시험 그래프 양자화 성공. 실제 YOLO 모델 양자화 및 HEF 생성은 아직 미실행.

- SDK 5.4.0의 설치 소스에서 `CalibrationConfig.use_saitama/device`, `BiasCorrectionConfig.use_saitama/device`와 실제 CUDA 실행 분기를 확인. 외부 LLM 실험의 모델 구조·정확도 결과는 YOLO에 적용하지 않고, 실행 설정만 설치된 SDK에서 대조 후 독립 검증
- TensorFlow는 `tf.config.set_visible_devices([], 'GPU')`로 현재 Python 프로세스에서만 GPU 제외. `CUDA_VISIBLE_DEVICES=-1`은 PyTorch까지 GPU를 숨기므로 사용하지 않음
- DFC 5.4.0·Model Zoo 5.4.0·TensorFlow 2.19.1·protobuf 3.20.3·PyTorch 2.9.1+cu128 그대로 유지. 최종 환경의 `pip check` 충돌 0건, SDK 소스와 패키지 METADATA 수정 없음
- 작은 Conv/ReLU ONNX 시험 그래프를 실제 파싱하고 임의 숫자 calibration 1,024개로 GPU 양자화 수행. 기존 학습 이미지나 모델을 시험 데이터로 사용하지 않음
- 최종 batch1 시험: GPU calibration 1,024개·GPU bias correction 128개, SDK optimize 내부 CUDA Conv 2,816회 관측, `quantized_model` 상태 및 `reports/hailo_gpu_smoke_artifacts_saitama/toy_quantized.har` 생성, 전체 시험 52.32초. 시험용 관찰자 오버헤드를 포함하므로 실제 YOLO 처리 시간 예측치가 아님
- `optimization_level=0`에서 GPU calibration과 bias correction을 명시적으로 활성화. QAT finetune과 AdaRound는 현재 설정에서 비활성화. 모든 최적화가 GPU인 것 또는 기본 level2와 동일한 품질을 보장한다는 의미가 아님
- CPU TensorFlow 보조 계산/파서/컴파일 관리 처리와 PyTorch GPU 계산이 공존하는 경로. TensorFlow GPU 직접 실행 실패를 해결한 것으로 기록하지 않음
- `scripts/run_hailo_gpu.py`에서 같은 Python 프로세스의 TF 장치 설정을 유지한 채 `hailo`·`hailomz` CLI 또는 시험 양자화 실행. 단순 CLI 실행만으로 GPU calibration이 켜지는 것은 아니며 optimize에는 `configs/hailo10h_saitama_gpu_v1.alls` 적용 필요
- 종합 검사 `reports/hailo_environment_saitama_v1.json`: `sdk_saitama_gpu_ptq_verified_on_toy`, `dfc_gpu_optimization_scope=toy_conv_only`. 환경·SDK 버전·설정 SHA-256이 같은 경우에만 별도 실제 양자화 증거를 인정
- 대체 conda-forge TensorFlow 2.19.1 CUDA12.8/sm_120 빌드는 기본 GPU 연산을 통과했으나 protobuf 핀 충돌 및 HSim의 absl 바이너리 심볼 불일치로 SDK 사용 실패. 최종 실행 경로로 채택하지 않음. 라이브러리 혼합 시험도 ABI 오류로 폐기
- 비호환 `gpu-test` 환경과 이번 시험용 `amr-hailo/mamba/pkgs` 캐시만 정리. 조사 결과는 `reports/hailo_gpu_conda_trial_inventory_v1.json`과 각 smoke JSON/로그에 보존하여 필요 시 재설치 가능. 정상 `.venv`는 그대로 유지
- Windows 학습 환경 torch 2.12.0+cu130·ultralytics 8.4.146 및 RTX 5070 Ti CUDA 인식 재확인. 기존 가중치·원본 데이터·드라이버·Docker·전역 WSL 설정 변경 없음

PowerShell에서 GPU 경로 재검사:

```powershell
wsl -d Ubuntu-24.04 -- /home/rnd-001/amr-hailo/.venv/bin/python /mnt/c/Users/RND-001/prj/amr_detection/scripts/check_hailo_environment.py --sdk-device gpu --gpu-test --gpu-engine saitama --output reports/hailo_environment_saitama_v1.json
```

시험 그래프의 실제 GPU 양자화 다시 실행:

```powershell
wsl -d Ubuntu-24.04 -- /home/rnd-001/amr-hailo/.venv/bin/python /mnt/c/Users/RND-001/prj/amr_detection/scripts/run_hailo_gpu.py smoke
```

다음은 선택된 5-class YOLO11s의 ONNX 파싱 → Train 실사 1,024장 calibration 구성 → 해당 YOLO 그래프의 Saitama 지원 여부 및 INT8 정확도 검사 → HEF 컴파일 순서. 아직 YOLO INT8 정확도·Hailo-10H 실기기 속도는 확인되지 않았고, 시험 Conv 성공을 그 결과로 대체하지 않음.

참고: [Saitama CUDA 경로를 실험한 원 저자의 보고](https://community.hailo.ai/t/hailo-10h-dfc-v5-3-0-a16-w16-on-a-transformer-encoder-is-not-a-blanket-allocator-wall-its-a-3-stage-cascade-attention-crash-a16-conv-nan-exponent-needs-super-defuse-what-is-the-intended-16-bit-path/19530/3), [실험 구현](https://github.com/l-nmch/hailo-10h-llm-compiler/blob/main/pipeline/s4_optimize_kvcache.py). Hailo의 Blackwell 전체 공식 지원 선언이 아니라 설치된 DFC 5.4.0에서의 직접 시험 결과를 기준으로 판정.
<!-- HAILO_ENVIRONMENT_V1_END -->

<!-- HAILO_YOLO11S_CONVERSION_V1_BEGIN -->
## YOLO11s Hailo-10H ONNX 변환·파싱 완료

2026-10-02. 위의 사용자 모델 변환 미실행 기록 이후 실제 선택 가중치의 다음 단계 수행. 세부 결과: [변환 보고서](hailo_yolo11s_conversion_v1.md).

- 기존 `runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/weights/epoch22.pt`를 FP32 ONNX로 변환. 입력 640×640·batch1·opset13, 클래스 `AMR, cart, forklift, palletjack, person` 유지
- Train의 검사 입력 9장으로 PyTorch→ONNX 출력 비교 통과. 최대 좌표 차이 0.00341797px, 클래스 점수 차이 0.00000914931. 이는 변환 동등성 검사이며 Test mAP 재평가가 아님
- 공식 설정의 종료 Conv 노드 6개를 실제 ONNX의 64-channel 박스 head 및 5-channel 클래스 head와 대조. `hailo10h` 파싱 성공, 비양자화 `amr_yolo11s_parsed.har` 생성
- 초기 Split 파싱 오류는 SDK 자동 단순화 실행 파일의 venv PATH 수정 후 해결. 단순화 ONNX 전체 출력 차이 0, SDK_NATIVE FP32 head 비교 54/54 통과. 최대 head 절대 차이 0.000295639
- SDK 추론 반환 배열은 head별 배치 구조임을 실제 구현으로 확인하고 검사 코드를 맞춤. 내부 SDK·가중치·허용 오차를 수정해 통과시킨 것이 아님. 실패 시도 보고서도 보존
- 실제 FP32 검증은 CPU 수행. TensorFlow visible GPU 목록 빈 배열 확인. 기존 Saitama CUDA 경로를 실제 YOLO에서 검증했다는 의미가 아님
- 생성 폴더 `data/processed/hailo_yolo11s_v1/`: ONNX, 단순화 ONNX, 파싱 HAR, 실제 HN JSON. 상세 성공 JSON·로그는 `reports/hailo_yolo11s_{export,parse,verify}_v1.*`
- 원본 데이터·annotation·manifest·선택 가중치·Windows 학습 환경 변경 없음. 가중치 SHA-256 실행 전후 동일, 전용 WSL 환경 `pip check` 충돌 0건 및 새 스크립트 문법 검사 통과
- **실제 YOLO INT8 양자화·양자화 Test 성능 비교·HEF 생성·실기기 속도 측정은 아직 미실행**. 다음은 실사 Train calibration 1,024장 구성 → 정규화/5-class 후처리 설정 → 실제 모델 GPU 양자화 → 고정 Test 정확도 확인 → HEF 컴파일
<!-- HAILO_YOLO11S_CONVERSION_V1_END -->

<!-- HAILO_YOLO11S_QUANTIZATION_V1_BEGIN -->
## YOLO11s 실사 calibration 및 실제 모델 양자화

2026-10-02. [calibration·양자화 보고서](hailo_yolo11s_quantization_v1.md).

- 고정 Train에서 실사 1,024장(Addverb512·LOCO256·AI-Hub256) 선별. 합성·replay 중복·확인 가능한 rf 원본 계보 중복 배제
- 별도 도메인 평가셋과 현재 LOCO 세션 분할 v3까지 총 6,019개 배제 목록을 확인. 최종 calibration과 경로·확인 가능한 원본 계보·파일 SHA 중복 0건
- 최종 uint8 RGB 배열 및 선택 근거 JSON 생성. bbox AMR107·cart232·forklift322·palletjack379·person409, 빈 label 이미지333장 포함. label 추가/삭제·데이터 분할 변경 없음
- 실제 YOLO Saitama GPU 양자화는 결합 Conv/Add `with_add=True` translator 미지원으로 calibration 전에 실패. 시험 Conv GPU 성공과 실제 YOLO 지원을 명확히 구분
- 동일 모델·입력으로 SDK 원본 CPU calibration/양자화 경로 진행. level0·compression0·calibration1024·bias correction128, QAT/AdaRound 비활성. GPU 성공으로 기록하지 않음
- FP32 raw decoder의 기존 ONNX 출력 동등성 9장 검사 및 DFL/grid/sigmoid 단위 테스트 통과. 고정 Test 동일 조건 FP32→INT8 비교 코드 준비
- CPU 양자화 완료(2026-10-02 13:43 KST): 1,876.08초, bias correction99/99 및 quantized_model 상태 확인. `amr_yolo11s_quantized.har` 생성, 190,545,920 bytes·SHA-256 재대조 통과. 원본 데이터·가중치·Windows 학습 환경 보존
- 최초 16장 평가 후 NumPy int64 JSON 저장 오류로 중단. 평가 코드의 숫자형 보존·임시 파일 교체 저장 수정, 실제 summary 저장을 포함한 단위 테스트4개 통과. 실패 로그 보존, 양자화 재실행 없음
- 수정 코드로 48장 실행·저장 점검 완료(90.72초), 전체2,616장 평가 시작 확인. 소량 mAP50 FP32→양자화: AI-Hub0.699079→0.700531, Addverb0.857310→0.815594, LOCO0.881833→0.770513. 출처별16장 수치를 전체 성능으로 해석하지 않으며, 양자화 손실은 전체 고정 Test로 확인 예정. HEF·실기기 속도 미확인
<!-- HAILO_YOLO11S_QUANTIZATION_V1_END -->

## 미사용 임시 산출물 정리 (2026-10-02)

- 사용자 요청으로 미사용 Hailo calibration 중간 배열2개 및 프로젝트 코드/보고서 제작 코드의 pyc115개 삭제. 총117개 파일·약2.346 GiB 정리
- 실제 사용한 `calibration_final_uint8.npy`와 `amr_yolo11s_quantized.har`는 기록된 SHA-256과 대조하여 보존. 원본·검수 라벨·가중치·실행환경·Docker 백업·CVAT 전달 ZIP·과거 실험 증거 보존
- 현재 평가 프로세스 중단 없이 Addverb272/1,992장 진행 로그 확인. 삭제한 Python 캐시는 재생성 가능하며 휴지통에 별도 보관하지 않음

## Hailo GPU 환경 추가 점검 (2026-10-02)

- 기존 SDK/드라이버/고정 패키지를 유지한 상태에서 TensorFlow XLA 경로 추가 검사. 작은 GPU Add·Conv·역전파는 성공했지만 실제 양자화 YOLO는 SDK의 `is_jit_compile_supported()`가 False를 반환해 적용 불가 확인
- 실제 모델 GPU 추론 및 GPU 재양자화 성공으로 기록하지 않음. SDK 내부 JIT/bit-exact 플래그 강제 변경, TensorFlow 임의 교체/소스 재빌드 미수행
- 기존 `scripts/check_hailo_gpu_smoke.py`에 XLA 검사 선택지와 공개 SDK HAR 적용 검사 추가. 한국어 설명, CPU 대체를 막는 GPU 연산 검사, 실제 모델과 시험 연산 성공 구분 유지
- `reports/hailo_gpu_xla_actual_yolo_v1.json`에 실제 결과 저장. 시험 후 `pip check` 충돌 0건, 문법 검사 및 CLI 옵션 검사 통과. 기존 CPU 전체 Test PID9450 계속 실행 확인
- 현재 RTX 5070 Ti의 Hailo GPU 환경은 여전히 미확보. 후속 선택지는 지원 조합의 별도 GPU 호스트 사용 또는 기존 CPU 환경과 격리한 TensorFlow 소스 재빌드 실험이며, 재빌드의 SDK 바이너리 호환성·성공·시간은 보장하지 않음
- 상세 결과 및 재현 명령: [Hailo 양자화 보고서](hailo_yolo11s_quantization_v1.md), [TensorFlow 동일 GPU 오류 보고](https://github.com/tensorflow/tensorflow/issues/99592)

<!-- HAILO_YOLO11S_HEF_V1_BEGIN -->
## Hailo-10H HEF 컴파일 (2026-10-07)

- 앞선 전체 Test 평가는 2026-10-02 완료. 실제 결과 JSON은 `full_fixed_test_evaluated`이며, 아래 수치는 FP32 ONNX와 SDK INT8 모사를 동일한 640×640 전처리·후처리로 비교한 결과
- AI-Hub 195장: mAP50 0.67145 → 0.64097; Addverb 1,992장: 0.65669 → 0.67296; LOCO 429장: 0.71174 → 0.69136. 총 2,616장, 실기기 정확도·속도 측정은 아님
- 사용자 요청으로 기존 `amr_yolo11s_quantized.har`에서 `ClientRunner(hw_arch='hailo10h').compile()` 실행. 재학습·재양자화·calibration 재선별 없음
- 실제 모델 클래스 `AMR, cart, forklift, palletjack, person`, 640×640 입력, 3개 stride의 박스 분포·클래스 logit head 6개 유지. DFL/grid 복원·sigmoid·NMS·원본 좌표 복원은 호스트에서 처리해야 함
- 입력 HAR 및 원본 `epoch22.pt` 해시를 기존 성공 기록과 대조. WSL DFC 5.4.0 전용 환경 사용, SDK·드라이버·Windows 학습 환경·원본 데이터 변경 없음
- HEF 생성 완료(2026-10-07 08:55:53 KST). SDK 컴파일 565.10초, 전체 실행 579.79초. 단일 context 자원 한도 초과 후 기본 multi-context 배치로 자동 전환했으며, 최종 5개 context의 할당·kernel compilation·HEF build 성공
- 생성 파일 `data/processed/hailo_yolo11s_v1/amr_yolo11s_hailo10h.hef`, 12,652,544 bytes(약 12.07 MiB). SHA-256 `0eaf48bb966d358c75a3c4a7b9b04dcff1383737509b2f651a15cb373ddd46a5`. Windows에서 별도로 계산한 해시도 동일
- 저장 HEF를 SDK `HefWrapper`로 다시 읽어 형식(version3)·payload xxhash3·protobuf 서명·네트워크 이름·6개 출력 순서 검사 통과. 실제 그룹명은 `network_group_metadata.network_group_name`에 저장됨을 확인해 검사 코드 수정 후 재검사; HEF 재컴파일/수정 없음
- 실행 대상은 실제 `ClientRunner.hw_arch == 'hailo10h'` 및 컴파일 전후 상태로 확인. HEF 헤더의 SDK 공통 architecture enum은 `PROTO__HW_ARCH__HAILO1XH`로 기록. 입력 HAR·원본 가중치 실행 전후 SHA-256 동일
- **HEF 생성 및 오프라인 파일 검증 완료, Hailo-10H 실기기 실행·정확도·FPS는 미검증**. 내부 메타데이터의 bottleneck FPS는 컴파일러 추정치이며 실측 속도로 해석하지 않음. 다음은 대상 장치의 HailoRT로 HEF 로드 → RGB letterbox 입력 및 6-head 디코딩/NMS 연결 → 고정 Test 정확도·실측 지연/FPS 확인
- 재현 코드 `scripts/compile_hailo_yolo.py`, 실행 상태 `reports/hailo_yolo11s_compile_v1.json`, 로그 `reports/hailo_yolo11s_compile_v1.log`. head 계약·COCO 채널 거부·head 중복 거부·JSON 저장 테스트 4개 통과

오프라인 파일 재검사(컴파일·재양자화 미실행):

```powershell
wsl -d Ubuntu-24.04 -- /home/rnd-001/amr-hailo/.venv/bin/python /mnt/c/Users/RND-001/prj/amr_detection/scripts/compile_hailo_yolo.py --verify-only
```

컴파일 재현 시 기존 HEF와 실행 JSON 덮어쓰기를 금지하므로, 새 출력 위치를 `--hef` 및 `--report`로 지정해야 함. 현재 생성된 파일을 지우고 재실행할 필요 없음.
<!-- HAILO_YOLO11S_HEF_V1_END -->

<!-- GEMINI_RGB_DETECTION_V1_BEGIN -->
## Gemini 335L RGB 실시간 객체탐지 프로그램 (2026-10-07)

- 사용자 요청으로 Windows RGB 라이브 객체탐지 프로그램 `scripts/predict_camera.py`와 더블클릭 실행용 `scripts/start_camera_detection.cmd` 작성. 한국어 docstring/주석, 실행법·주의사항을 README에 추가
- 실제 연결 장치 조회 결과: DirectShow 0번은 `Orbbec Gemini 335L Depth Camera`, 1번은 `Orbbec Gemini 335L RGB Camera`. 이름으로 RGB 자동 선택, 목록 없음/이름 중복/잘못된 번호/Depth 또는 IR 입력 거부
- 기본 모델은 현재 HEF의 원본 `coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/weights/epoch22.pt`. 실제 학습 YAML과 클래스 순서 대조: AMR·cart·forklift·palletjack·person. 모델 입력640×640·rect=False·FP32·conf0.25·NMS IoU0.7, 기존 .pt 추론이며 HAR/HEF 실행 아님
- RGB 카메라 영상 수신·기존 GPU 추론·박스/클래스/점수/FPS 표시 구현. Q/Esc/창 닫기/Ctrl+C로 카메라 해제. 영상/사진/annotation 저장 없음. `--report`를 지정한 경우에만 새 실행 JSON 생성, 기존 기록 덮어쓰기 금지
- 기존 가상환경에 pygrabber0.2·comtypes1.4.17 두 패키지만 추가. PyTorch·Ultralytics·OpenCV·SDK·드라이버·학습 데이터·가중치 변경 없음. RGB UVC 입력이므로 Orbbec Depth SDK 설치/펌웨어 수정 없음
- 설치 버전 확인: PyTorch2.12.0+cu130·Ultralytics8.4.146·OpenCV5.0.0.93. 제한된 권한의 최초 `uv pip check`는 기존 메타데이터 읽기 경고를 냈지만, 읽기 권한을 확보해 같은 환경을 재검사한 결과53개 패키지 호환성 통과. 패키지 재설치/추가 수정 없음
- 실제 headless30프레임 성공: 640×480 수신, 장치 보고30.00003FPS, warm-up 제외27프레임 loop30.106FPS·평균 모델 추론6.264ms. `reports/gemini_rgb_smoke_v1.json`에 기록. 프레임별 박스 출현 수는 정답 라벨이나 고유 객체 수가 아님
- 실제 창 표시90프레임 성공: 같은 RGB 장치·GPU0, warm-up 제외87프레임 loop30.044FPS·평균 모델 추론5.524ms. `reports/gemini_rgb_preview_v1.json`. 창 생성·박스 렌더·표시·프레임 제한 자동 종료·카메라 해제 및 모델 해시 보존 확인
- 초기 실행의 Ultralytics `half` 인자 폐기 경고는 현재 설치 버전의 `quantize=32` 설정으로 교체해 해소. 라이브러리 버전을 임의 변경하지 않았으며, 이후90프레임 실행에는 해당 경고 없음
- 장치 선택·클래스 순서·프레임 형식·유한 headless·수신 실패 시 자원 해제·Q 종료·창 닫힘 처리를 검증하는 단위 테스트14개 및 기존 사진 미리보기 회귀 테스트3개 통과. 실제 사용자 Q/창 닫기 입력은 모의 테스트이며, 실물 창 실행은90프레임 제한 종료로 검사
- 처리율은 현재 RTX5070Ti PC의 짧은 검사 결과이며 카메라 주기에 제한됨. 장기 운용·센서부터의 지연·탐지 정확도·Hailo 속도를 검증한 결과가 아님. Depth/거리 계산·Tracking·안전 제어·학습 미실행
<!-- GEMINI_RGB_DETECTION_V1_END -->

## Gemini RGB 표시 임계값 조정 (2026-10-07)

- 사용자 요청으로 `scripts/predict_camera.py` 기본 confidence를 0.25 → 0.20으로 변경. NMS IoU0.70·가중치·모델 입력·FP32 설정·학습/평가 데이터 변경 없음
- 기본값과 CLI 우선순위 테스트 추가 및 실행 안내 갱신. 앞선30/90프레임 기록은 당시 conf0.25 실행 결과로 보존하며, 이번 변경 후 정확도 개선으로 해석하지 않음
- 실행 중인 프로세스에는 코드 변경이 자동 적용되지 않으므로 재실행 필요. `--conf 0.20`으로 명시해 실행해도 동일하게 적용

<!-- AIHUB_S_I_051_VIDEO_V1_BEGIN -->
## AI-Hub S_I_051 녹화 영상 탐지·표본 분석 (2026-10-07)

### 실행 결과와 해석 범위

- 사용자 지정 `S_I_051/video/S_I_051_Video.mp4` 확인: 3840×2160, 10 FPS, 17,969프레임, 약 29분 57초. 전체 프레임 추론 완료, 중도 종료 없음
- 현재 카메라·HEF 원본인 `runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/weights/epoch22.pt` 적용. 클래스 순서 AMR·cart·forklift·palletjack·person. GPU0(RTX5070Ti), FP32, 정사각형 640 letterbox, confidence0.20, NMS IoU0.70
- 박스 표시 영상 1920×1080·10 FPS 저장. 원본/저장본 각각 17,969프레임 및 마지막 프레임 읽기 성공 확인. 축소는 저장본에만 적용하며 JSONL 좌표는 원본 4K 기준. 출력에는 오디오 없음
- 파일 처리 1,180.457초, 평균 15.22프레임/초. 읽기·그리기·인코딩 비용을 포함한 PC 처리율이며 모델 단독 지연, 라이브 카메라 속도, Hailo-10H 속도가 아님
- 원본은 읽기 전용으로 사용하며 가중치 변경·학습·라벨 수정 없음. 실행 후 가중치 SHA-256 `096c462d4309c5ad122b8c77121dacdd9d2be7d0a314ed8bb1b92b859bbd56ec` 동일 확인
- **독립 외부 Test 아님:** 실제 Train 목록에 같은 `S_I_051` 시퀀스 항목 68개 존재. 현재 valid/test 목록에는 해당 시퀀스 0개. 개별 학습 이미지와 영상 프레임의 정확한 대응은 확정하지 않음. AI-Hub 원본 Validation 폴더명만으로 미학습 시퀀스로 판단하지 않음
- 현재 통합 5클래스의 영상 정답 라벨이 없어 mAP·Precision·Recall 및 전체 오탐/미탐 수 미산출. 아래 빈도와 점수는 정확도가 아니며, 표본 분석을 전수검사로 해석하지 않음

### 전체 프레임의 예측 빈도

| 클래스 | 박스 출현 횟수 | 탐지된 프레임 | 전체 프레임 대비 | 점수 0.30 미만 박스 |
|---|---:|---:|---:|---:|
| AMR | 7 | 7 | 0.04% | 5 |
| cart | 3,588 | 2,575 | 14.33% | 436 |
| forklift | 5,196 | 4,291 | 23.88% | 506 |
| palletjack | 158 | 158 | 0.88% | 75 |
| person | 10,968 | 7,640 | 42.52% | 1,198 |

동일 객체가 여러 프레임에서 반복 집계되므로 고유 객체 수가 아님. 탐지되지 않은
객체의 수를 알 수 없으므로 탐지 프레임 비율을 Recall로 해석하지 않음.

### 실제 이미지로 확인한 사례

전체 시간 균등 24장, 클래스별 점수/예측 크기 극단값 및 수동 지정 사례를 합쳐
중복 제거한 비교 이미지 43장 확인. 왼쪽 원본/오른쪽 예측이며 정답 라벨은 아님.

| 영상 시각 | 표본에서 확인한 내용 |
|---|---|
| 00:02.80 | 바닥의 노란 글자를 AMR로 탐지(0.286), 명확한 배경 오탐 |
| 00:51.50 | 실제 팔레트잭(0.808)과 작업자(0.868) 탐지 |
| 01:48.20 | 멀리 있는 작업자 주변 박스는 존재하지만 지게차 옆 별도 작업자는 박스가 없어 미탐 확인 |
| 09:06.80 | 바퀴 달린 작업대를 cart(0.732)로 탐지. 바퀴가 실제 보이므로 고정 테이블 오탐으로 단정하지 않음. 동시에 상단 벽 부위를 person(0.592)으로 잘못 탐지 |
| 11:03.70 | 의자 주변을 cart(0.257)로 잘못 탐지, 작업자 주변 중첩 person 박스 확인 |
| 23:10.00 | 작업자 뒤 대각선 철제 지지대의 일부를 AMR(0.329)로 잘못 탐지 |
| 27:20.50 | 가까운 지게차(0.945)와 뒤쪽 지게차(0.879) 모두 탐지 |
| 29:56.80 | 실제 작업자 2명 탐지와 함께 안전표지판을 person(0.900), 상단 벽 부위를 person(0.737)으로 잘못 탐지 |

**판단:** 사람·운반 장비의 정상 탐지 사례는 있으나, 원거리/주변 작업자의 미탐,
배경 구조물·표지판 오탐, 겹치는 박스가 남아 있음. 특히 person0.900 오탐은
confidence0.20만의 문제가 아니며 단순 임계값 상향으로 해결하기 어려움.
이 영상만으로 AMR의 실제 탐지 성능이나 전체 클래스별 정확도를 판정하지 않음.
현재 표본에서 일반 팔레트가 탐지되지 않은 것은 제외된 클래스이므로 오류로 집계하지 않음.

### 후속 제안과 산출물

1. 학습 시퀀스가 아닌 영상에서 같은 설정으로 비교. 인접 `S_I_052`는 실제 Train0·Test18항목이며 원본 영상도 존재하므로 다음 정성 점검 후보. 같은 산업시설일 가능성까지 배제한 완전한 새 환경 시험이라는 의미는 아님
2. 표지판·벽 지지대·의자 등 확인된 오탐 배경을 학습용 hard negative 후보로 선별. 실제 person/다른 대상이 함께 있으면 모든 대상 라벨을 보존·보완하고, 이미지 전체를 빈 라벨로 만들지 않음. Test 이미지를 임의로 학습에 편입하지 않음
3. 별도의 정답 검수 표본에서 confidence 및 NMS IoU를 비교한 뒤 변경 판단. 인접한 실제 작업자를 지우는 위험이 있어 NMS를 바로 낮추거나 전역 임계값을 높이지 않음. 재학습·임계값 변경·추가 영상 추론은 이번 요청에서 미실행

- [박스 표시 전체 영상](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/annotated/0001_S_I_051_Video_pred.mp4)
- [실행 설정/처리 결과](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/summary.json), [클래스별 빈도](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/review/statistics.json), [43장 비교 목록](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/review/review_manifest.json)
- [전반부 비교](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/review/contact_00.jpg), [중반부 비교](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/review/contact_01.jpg), [후반부 비교](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/review/contact_02.jpg), [마지막 구간 비교](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/review/contact_03.jpg)
- 기존 영상 도구에 저장용 축소·카메라와 동일한 정사각형 FP32 설정 추가, 재추론 없는 영상 검토 도구 `scripts/analyze_video_detections.py` 작성. 한국어 처리 이유·실행 방법 안내 추가, 카메라/영상 회귀 테스트22개 통과
<!-- AIHUB_S_I_051_VIDEO_V1_END -->

## S_I_051 직접 시각 점검 확대 — 5초 간격 361장 (2026-10-07)

사용자의 직접 확인 요청에 따라 원본/예측 비교 이미지를 영상 시작부터 끝까지
5초 간격으로 추출하고 마지막 프레임을 추가한 **361장 모두 직접 시각 확인**.
31개 비교 목록을 확인한 뒤 의심 장면을 개별 확대하고 JSONL 예측 좌표와 대조함.
전체 17,969프레임의 추론은 완료되어 있지만, 모든 원본 프레임을 눈으로 검수한
것은 아님. 기존 43장 검토 결과를 이번 집계에 별도로 더하지 않음.

### 명확히 확인한 오류의 최소 수

| 클래스 | 배경/다른 물체 오탐 | 보이는 실제 객체 미탐 | 중복·과도하게 늘어진 추가 박스 |
|---|---:|---:|---:|
| AMR | 1 | 0 | 0 |
| cart | 1 | 2 | 0 |
| forklift | 0 | 5 | 7 |
| palletjack | 1 | 2 | 0 |
| person | 12 | 8 | 11 |
| 합계 | **15** | **17** | **18** |

- 확정 오류가 기록된 선택 프레임은 36장. 초기 41장·미탐22건 집계에서, 4K 확대 재확인으로 팔레트잭5건을 보류/정정하여 미탐17건으로 수정함. 원래 장면41장은 모두 캡처로 보존함. 수치는 프레임별 객체/추가 박스 출현 건수이며 고유 객체 수나 연속 오류 사건 수가 아님. 같은 물체가 다음 선택 프레임에 나오면 다시 집계함
- 모든 작은 객체를 정답 박스로 완전 라벨링하지 않았으므로 위 수치는 **확정·기록한 최소 수**. 미기록 프레임이 완전히 정확하다는 보장이 아니며, 전체 영상의 정확한 오탐/미탐 수나 Precision·Recall·mAP로 환산하지 않음. 표의 0도 해당 클래스가 완벽하다는 의미가 아님
- 같은 객체에 추가로 생긴 박스는 배경 오탐과 분리함. 정식 일대일 GT 매칭 평가에서는 추가 박스도 FP가 될 수 있지만, 여기서는 GT IoU 평가를 실시하지 않았음
- 일반 팔레트는 제외 클래스이므로 미탐으로 세지 않음. 노란 이동식 차폐판의 cart 해당 여부, 매우 작은 인물 후보, 손만 보이는 극심한 가림은 확정 오류 수에서 제외함
- 바퀴 달린 운반 작업대와 실제 지게차 운전자의 탐지는 정상 사례로 구분. 단순히 테이블 형태이거나 지게차와 박스가 겹친다는 이유만으로 오탐 처리하지 않음

### 핵심 근거와 판단

- 00:00·00:05·00:10·00:20: 멀리 있는 작업자 미탐. 00:05에는 오른쪽 보드 뒤 머리·상체가 보이는 별도 작업자도 미탐
- 00:50·11:40: 손잡이·포크가 보이는 왼쪽 주차 수동 팔레트잭 미탐. 00:55·01:00·01:05·01:10·11:45는 재확인 후 장비의 극히 일부/화면 밖이어서 확정 미탐에서 제외. 같은 장비 반복 출현을 서로 다른 장비로 해석하지 않음
- 09:05: 실제 작업자·바퀴 달린 작업대는 정상 탐지지만, 상단 벽 지지대 person 오탐과 오른쪽 CNC 설비 palletjack 오탐 동시 확인
- 13:00: 상자를 든 가까운 작업자의 머리·손·옷이 보이는데도 person 박스가 없음. 원거리 객체만의 문제가 아님
- 23:10: 대각선 철제 지지대 AMR 오탐
- 29:56.80: 실제 사람 두 명은 정상 탐지하나, 안전표지판을 person 0.900·상단 벽 부위를 person 0.737로 추가 오탐. confidence 상향만으로 해결되지 않는 사례

**결론:** 일반 사람·지게차·빨간 운반 카트의 정상 탐지는 반복 확인되지만,
사람과 벽/표지판의 혼동, 가림·원거리 미탐, 동일 객체의 중복 박스가 실제 남아 있음.
현재 상태를 현장 주행 안전 판단에 충분하다고 판정할 수 없음.
같은 S_I_051 시퀀스 68항목이 Train에 있으므로 독립 미학습 환경 성능도 아님.
이번에는 원본·학습 라벨·모델·임계값을 바꾸지 않고 점검만 진행함.

- [프레임별 직접 판정·집계·불확실 사례](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/review_5sec/manual_findings.json)
- [361장 원본/예측 비교 목록](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/review_5sec/review_manifest.json)
- [가린 작업자 미탐](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/review_5sec/pair_156_frame_007800.jpg), [벽·설비 오탐](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/review_5sec/pair_109_frame_005450.jpg), [안전표지판 오탐](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/review_5sec/pair_360_frame_017968.jpg)
- 기존 검토 스크립트에 일정 시간 간격 표본·별도 출력 폴더 옵션 추가. 샘플 361장/파일 존재/오탐 예측 인덱스/클래스/수량 합계 검증 및 기존 카메라·영상 단위 테스트 23개 통과. 시각 판정 자체는 단위 테스트로 검증한 것이 아님

### 오류 캡처·추가 박스 갤러리 생성 (2026-10-07)

- 사용자 요청으로 앞서 보고한 41개 장면을 모두 캡처. 확정 오류36개 장면 및 최초 판정에서 제외한 5개 장면을 따로 표시
- 확정 오류50건을 추가 박스로 표시: 빨강 오탐15건·파랑 미탐17건·주황 중복18건. 기존 모델 박스는 회색. 오탐/중복 좌표는 실제 추론 JSONL에서 가져오고, 미탐 좌표는 원본을 보고 지정한 대략적인 참고 영역
- 4K 원본에서 직접 추출한 전체 장면·오류별 확대 캡처·유형별 폴더·6개씩 묶은 확대 목록 및 오프라인 HTML 갤러리 생성. 시간·클래스·오류 이유·ID로 확인 가능
- HTML의 유형/클래스 필터 및 전체 펼치기 제공. 이미지를 클릭하면 큰 캡처를 열 수 있음. 인터넷/추가 모델 추론/학습 없이 로컬 파일로 사용
- 최초 집계의 팔레트잭5건은 화면 가장자리 극히 일부 또는 객체가 화면 밖인 사례로 재확인. 잘못 확정했던 초기 수를 그대로 유지하지 않고 수동 판정 JSON과 위 표를 함께 정정. 보류 장면에 존재하지 않는 객체 박스를 만들지 않음
- 검증: HTML 카드41개·확정 참고 영역50개·보류5개 및 모든 이미지 링크/파일/JPEG 읽기 확인. 유형/클래스 필터와 펼치기는 JavaScript DOM 모의 검사 통과, 카메라·영상 단위 테스트24개 통과. 필터의 실제 브라우저 클릭 검수와 정식 GT 정확도 평가는 미실시
- 로컬 전용 `127.0.0.1:8766` 갤러리 미리보기 HTTP200 확인. 서버가 종료되어도 `index.html`을 브라우저에서 열 수 있음. 생성 과정의 중간 갤러리 사본2개만 정리했으며, 최종 캡처와 기존 원본/추론/비교 자료는 보존함
- 이 표시 영역은 검토용일 뿐 정답/학습용 annotation이 아니며 raw 데이터·기존 예측 좌표·가중치·학습 split 수정 없음
- [갤러리 열기](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/error_gallery/index.html), [전체 캡처](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/error_gallery/frames), [오탐](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/error_gallery/false_positive), [미탐](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/error_gallery/false_negative), [중복](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/error_gallery/duplicates), [판정 보류](../artifacts/real_media_test/aihub_S_I_051_conf020_v1/error_gallery/uncertain)

### HAR 객체탐지 실행 프로그램 및 confidence 통일 (2026-10-07)

- 사용자 요청으로 기존 PT 카메라 기본 confidence를 0.20→0.25로 변경. 파일 검사기는 기존 기본값0.25 유지, 새 HAR 프로그램도0.25. NMS IoU0.7 유지. 과거 conf0.20 영상/오류 갤러리/통계는 당시 기록 그대로 보존하며 재추론하거나 새 조건으로 오인시키지 않음
- `scripts/predict_har.py`·`scripts/start_har_detection.cmd`·`configs/har_inference.yaml` 추가. Windows에서 직접 시작할 수 있으며 RGB 카메라/파일 읽기·미리보기는 Windows, HAR 추론은 기존 Ubuntu-24.04 SDK subprocess 파이프. 포트/USB passthrough/프레임 임시 파일 없이 고정 RGB640 입력과 JSON 박스만 전달
- 코드는 WSL 전용이 아니며 Linux SDK 직접 실행도 지원. Windows 네이티브 HAR 엔진이나 일반 Linux 카메라 backend를 구현한 것은 아님. 기본 카메라 클래스 순서는 실제 HAR export 보고서에서 읽고 학습 YAML과 대조
- 기존 CPU 양자화 HAR(SHA-256 `2eef69a48f6204b50a84cde2d3bbdc0987e860964e8e947e8c5bf65c4695303f`)를 읽기 전용으로 로드. 6-head 이름/순서/shape, 성공 export/양자화 기록 및 HAR hash 검사. 검증된 DFL/sigmoid 복원기를 재사용하고 single-label NMS 및 원본 좌표 복원. RGB0..255를 넣으며 HAR 내부 정규화 때문에 추가 /255 적용 없음
- `SDK_QUANTIZED` CPU 에뮬레이션·스레드4 사용. PT CUDA/HEF 장치 실행으로 표시하지 않으며 backend/모델 해시/임계값/출력 결과를 기록. 오류·프로세스 종료·대기 초과를 정상 빈 검출과 구분. 원본 영상·이미지·가중치·학습 라벨/split 및 SDK 패키지 버전 수정 없음
- 실제 실행1: Windows→WSL S_I_051 원본4K 영상 처음2프레임 성공, confidence0.25·1280×720 MP4/JSONL/summary 저장. 처리구간31.44초(파일 처리율 약0.06fps, 초기화/인코딩 포함), 두 프레임의 검출은0건. 이 값은 정상 객체 탐지 정확도나 실시간 가능성 검증이 아님. [실행 기록](../artifacts/real_media_test/aihub_S_I_051_har_conf025_smoke_v1/summary.json)
- 실제 실행2: Linux 직접 SDK 파일 검사 성공. 기존 Addverb 이미지1장에서 palletjack confidence0.8994 박스/에뮬레이션 표시 이미지·원본 좌표 JSONL 저장 및 시각적으로 파일 열기 확인. SDK 호출17.743초·전후처리 포함17.766초(첫 호출이며 정답 판정/속도 벤치마크 아님). [실행 기록](../artifacts/real_media_test/har_direct_conf025_smoke_v1/summary.json), [탐지/시간](../artifacts/real_media_test/har_direct_conf025_smoke_v1/detections.jsonl)
- 실물 카메라 실행은 **미완료**: 실제 RGB 장치명 확인 및 PnP 상태OK/오류코드0에도 DirectShow 열기 실패(처리0프레임). 기존 PT/Orbbec 추론 프로세스 조회에는 해당 프로세스가 없었으나 다른 앱/권한/드라이버 원인을 확정할 수 없음. 다른 앱을 임의로 종료하거나 카메라/권한 설정을 변경하지 않음. [실패 기록](har_camera_conf025_smoke_v1.json)
- SDK infer의 매 호출 준비 비용 때문에 현재 카메라 에뮬레이션은 저속이며 GUI 반응도 다음 응답 이후로 지연 가능. Ctrl+C 종료 지원. Hailo-10H FPS/실기기 bit-exact 결과/정식 AP·Precision·Recall 검사를 의미하지 않음
- 최종 회귀 검증: 카메라/영상/HAR 테스트33개 및 기존 DFL/JSON/지표 복원 테스트4개, 총37개 통과. 색상·범위·padding·4K/세로 좌표·빈 박스·해시 불일치·파이프 오류/시간 초과·HAR 카메라 메타데이터/자원 해제 검증. 카메라 HAR 루프의 성공 테스트는 모의 장치이며 위 실물 카메라 실패와 구분함

### Linux 카메라 지원 및 실제 Gemini WSL 연결 완료 (2026-10-07)

- Windows 전용 카메라 수신 제약을 해소하기 위해 기존 `predict_camera.py` 루프에 Linux V4L2 장치 조회·RGB 선택·수신을 추가. PT와 HAR가 같은 표시/종료/보고 처리를 공유하며 별도 서비스나 복잡한 프로젝트 구조를 만들지 않음. confidence0.25·NMS IoU0.7 유지
- 실제 장치에서 V4L2 card 이름이 잘리고 Depth/IR도 NV12/YV12를 광고하는 차이 확인. `/sys/class/video4linux/videoN/device/interface`의 실제 RGB/Depth 명칭, 노드별 capture capability, 열거된 FourCC를 함께 확인하여 Depth를 RGB로 잘못 선택하는 문제 방지. metadata 노드 제외, 복수 RGB는 명시적 선택 요구, 번호0을 추측하지 않음
- 사용자 승인으로 usbipd-win5.3.0 설치. USB 드라이버·상주 서비스·TCP3240 로컬 서브넷 방화벽 규칙에 대한 추가 승인을 받은 뒤 진행. 실제 Gemini BUSID `1-19`·VID:PID `2bc5:0804`만 관리자 bind 및 Ubuntu-24.04 attach. 다른 USB/방화벽/커널 교체/재부팅 없음. 기존 uvcvideo/vhci-hcd 모듈 로드와 `rnd-001`의 video 그룹 추가로 일반 사용자 수신 허용
- 실제 현재 연결에서 RGB는 `/dev/video6`, YUYV/MJPG 지원. MJPG·640×480·장치 보고30FPS 수신 확인. `/dev/video0`~5는 Depth/IR 또는 metadata이며 `/dev/video7`도 capture 아닌 RGB metadata. 장치 번호는 재연결 시 달라질 수 있으므로 고정하지 않음
- 실제 headless 검사: HAR SDK_QUANTIZED CPU 스레드4로2프레임 추론 및 종료 성공. 루프 시작~완료 약33.16초, 첫3프레임 제외 속도 표본이 없어 FPS/평균 추론 시간을 벤치마크로 산출하지 않음. AMR 박스 출현2건은 정답이 없는 예측이며 정상 탐지라고 판정하지 않음. [실행 기록](har_linux_gemini_conf025_smoke_v1.json)
- 실제 GUI 검사: 새 `start_har_linux_camera.cmd`를 통해 Windows에서 시작하여 **카메라·추론 모두 Linux**, 창은 WSLg 경로로 실행.1프레임 추론·OpenCV 창 표시 호출·정상 종료(exit0) 확인. 검출0건, 루프 약20.62초. 실제 데스크톱 화면을 별도로 캡처/시각 검수한 것은 아님. [실행 기록](har_linux_gemini_conf025_gui_v1.json)
- 일반 Linux 클릭 실행용 `start_har_detection.sh`, `install_linux_har_launcher.py`, 생성된 `HAR_Camera.desktop` 제공. 설치기는 기존 파일을 덮어쓰지 않고 실제 프로젝트 절대 경로를 기록. SDK Python은 HAR_PYTHON·로컬 SDK 가상환경·실제 환경 조사 기록에서 찾음. 새 Linux GUI desktop에서 파일 관리자 더블클릭 자체는 미검증이며 첫 실행 허용/터미널 앱/SDK가 필요할 수 있음. 현재 WSL에서는 실제 검사한 `.cmd` 경로 권장
- 카메라는 현재 WSL에 연결된 상태 유지. Windows PT/카메라 프로그램으로 돌아가려면 `usbipd detach --busid 1-19` 필요. 재연결 후 현재 BUSID 확인 및 attach 필요할 수 있음. 실행기 내부에서 설치·USB 공유·관리자 권한 변경을 자동 수행하지 않음. [공식 WSL USB 연결 안내](https://learn.microsoft.com/en-us/windows/wsl/connect-usb)
- 회귀 검증: Windows 카메라/영상/HAR33개 + 새 Linux 카메라11개 + 기존 복원기4개, 총48개 통과. 새11개는 실제 SDK Python3.10 Linux 환경에서도 통과. bash 문법 확인 완료. 테스트 이름 import 방식은 tests 패키지 미존재로 실패하여 unittest discovery로 올바르게 재실행함
- 이전 항목의 **HAR 실물 카메라 검사 미완료는 이번 Linux 경로에서 완료로 갱신**. Windows DirectShow 실패 원인을 해결했다고 주장하지 않음. SDK/HAR/PT 해시·원본 데이터·학습 라벨·split 수정이나 학습 없음. CPU 에뮬레이션이므로 실시간/Hailo FPS/정식 mAP·Precision·Recall 검증으로 해석하지 않음

### 사용자 요청에 따른 HAR 모사 중단 (2026-10-07)

- 사용자의 "모사하지마" 요청에 따라 `allow_sdk_emulation: false` 설정 및 실행 보호 추가. SDK 로딩·카메라 점유·WSL worker 실행 이전에 중단하며 엔진 직접 생성도 차단. 장치 목록 조회는 추론이 아니므로 유지. PT/HEF로 자동 대체하지 않음
- Windows 프로세스와 WSL 프로세스 확인에서 실행 중인 HAR 모사 추론 프로세스 없음. 따라서 임의 프로세스를 종료하지 않음. Windows PnP 이름 조회와 WSL `/dev/hailo*`/PCI 조회에서 실제 Hailo 장치가 확인되지 않음. 이 조회만으로 다른 컴퓨터/숨겨진 연결의 장치 존재까지 부정하지 않음
- 기존 모델·모사 결과·카메라 연결 상태 보존. 현재 WSL Gemini 연결은 유지하며 장치 반환/새 PT 실행은 추가 요청 없이 수행하지 않음. HAR는 실기기 실행 파일로 간주하지 않으며 실제 Hailo 추론에는 HEF 및 장치 연결 필요

### 사용자 직접 HAR Linux 실행 확인을 위한 재활성화 (2026-10-07)

- 사용자가 직접 확인하려는 요청을 명확히 하여 `allow_sdk_emulation: true`로 복구. Linux CPU SDK가 실제 영상의 HAR 추론을 수행한다는 의미와 Hailo 실기기 실행의 차이 안내. 이전 중단 보호는 false 설정 시 유지되며 PT 모델로 자동 대체하지 않음
- 직접 실행 경로는 `scripts/start_har_linux_camera.cmd`. 카메라 수신·HAR 연산·표시 창 모두 Linux 경로이며 Windows는 WSL 실행 시작만 담당. Gemini BUSID1-19가 여전히 Attached인 것을 확인. 사용자 확인용 프로그램을 자동 종료하는 max-frames 없이 실행할 수 있도록 안내

### HAR 카메라 FPS 0 표시 수정 (2026-10-07)

- 사용자 화면에서 FPS0 문의. 실제 WSL HAR 프로세스(PID6130)가 CPU 연산 중인 것을 확인. 첫3프레임의 속도 표본이 없는데0.0을 표시하는 로직과 소수1자리 반올림 문제 확인. 측정 전은 N/A(warm-up), 측정치는 소수3자리로 변경
- 화면에 완료 프레임 수·초 단위 추론 시간 추가, 느린 HAR에서는 매 완료 프레임을 터미널에 출력. FPS0과 처리0프레임을 혼동하지 않도록 구분. 속도/정확도를 개선했다고 주장하지 않으며 CPU 스레드4·모델·임계값 유지

### HAR 실제 추론 속도 병목 확인 및 호출 재사용 수정 (2026-10-07)

- 표시만 바꾸는 것으로는 해결되지 않는 실제 저속 문제에 따라 기존 카메라 프로세스(PID6130)만 정상 중단 신호로 종료하고 동일 HAR·CPU4스레드·640입력으로 비교. 다른 프로세스/데이터/SDK 설치 변경 없음
- 설치된 SDK5.4 소스 확인: 내부 모델은 재사용하지만 `InferenceModel.run`에서 매 호출 새로운 `tf.function`을 정의. 카메라 단일 프레임 호출마다 tracing 준비 비용 반복. 단순 모델 전체 재생성 때문이라고 오인하지 않음
- 공개 `runner.get_keras_model(SDK_QUANTIZED)`로 모델과 입력을 한 번 build하고, `jit_compile=False`·고정 입력 signature의 추론 함수를 재사용하도록 `predict_har.py` 수정. 가중치/양자화/context/DFL·NMS/임계값0.25 변경 없이 호출 준비 구조만 변경
- 기존 SDK 두 번째 호출12.94초, Keras eager 재사용1.77~1.83초 확인. 이어 고정 함수 첫 tracing12.06초, 이후0.457/0.421초 확인. 비교 SDK 호출15.68/12.04초. 원본/메모리 내 좌우 반전 두 입력에서 각6개 raw head 최대 차이0 및 tracing 횟수1 확인. 입력 두 건 비교는 전체 평가셋 정확도/실기기 동등성 증명이 아님
- 첫 로딩/tracing은 여전히 느리며 결과를 준비 시간0 또는 Hailo 속도로 표시하지 않음. 기존 RTX5070Ti TF/XLA HAR 실패 기록을 무시하고 GPU 실행을 강제하지 않음. 현재 변경은 CPU 추론의 반복 호출 비용 제거
- [실제 비교 기록](har_sdk_reuse_benchmark_v1.json). 카메라 실측은 별도 기록으로 분리
- 수정 후 실물 Gemini RGB GUI6프레임 완료. 첫 추론12.108초, 이후0.430~0.531초. 첫3프레임 제외 실측3프레임 기준 평균 추론450.31ms·표시 포함 loop2.171FPS. 모델 hash 불변, CPU 스레드4·conf0.25 유지. 짧은 기능/속도 확인이지 장시간 운용·정답 정확도/Hailo 실기기 평가 아님. [실행 기록](har_linux_gemini_cached_conf025_gui_v1.json)
- 회귀 검증: 카메라/영상/HAR35개·Linux 카메라11개·기존 복원기4개 총50개 통과. 지속 실행용 창은 새 코드로 다시 시작하며 최초 로딩/tracing 대기는 남음

### CPU 인위적 자원 제한 제거 및 실물 비교 (2026-10-07)

- 사용자의 CPU 제한 해제/하드웨어 제약 금지 요청에 따라 기본 `threads: 0` 적용.0일 때 TF intra/inter-op, PyTorch, OpenCV 스레드 setter를 호출하지 않고 각 런타임 기본값 사용. OpenCV의0은 병렬성 해제가 아니라 단일 스레드 의미이므로 직접 전달하지 않음. 코어 affinity·사용률·메모리·전력 상한을 새로 설정하지 않음
- Windows 실제 CPU는 Core Ultra5 225·10코어/논리 CPU10개. WSL nproc10·허용 CPU0~9로 CPU 전체가 보임. 사용자 `.wslconfig`에 명시적 제한 파일 없음. WSL 자체 기본 메모리 정책과 SDK GPU 호환성은 프로그램 스레드 상한과 구분하며 변경하지 않음
- 기존4스레드 사용자 카메라(PID7051)만 정상 중단 후 같은 HAR·입력640·카메라640×480·conf0.25·GUI로18프레임 검사 성공. 초기3프레임 제외15개 표본 기준 평균 추론247.49ms·loop3.848FPS. 이전4스레드의450.31ms·2.171FPS보다 이번 짧은 검사에서 개선됨. 표본 수/실제 프레임 내용이 달라 엄밀한 반복 벤치마크나 지속 성능 보장은 아님
- 실제 metadata: TF intra/inter0(자동), PyTorch intra/inter10, OpenCV10, available CPU10. cpu_threads0은 실제 스레드가0개라는 뜻이 아니라 프로그램 상한 없음. SDK/HAR/원본/라벨 변경 없음, CPU 연산 유지하며 검증 실패한 GPU 경로를 강제하지 않음
- [제한 없는 실행 기록](har_linux_gemini_cached_unrestricted_gui_v1.json). 사용자 확인용 지속 창도 제한 없는 기본 설정으로 재시작. 회귀 카메라/영상/HAR36개+Linux11개 통과, HAR12개는 실제 Linux Python3.10에서도 통과

### 다른 Linux PC용 프로그램·모델 전달본 구성 (2026-10-07)

- 사용자 요청에 따라 바탕화면 `C:/Users/RND-001/Desktop/AMR_Linux_Test_20261007`에 18개 파일·279,342,325 bytes의 독립 전달 폴더 생성. 원본 코드/모델/학습 데이터와 기존 카메라 프로세스는 변경하지 않음
- 현재 PT·HAR 실행 코드와 직접 import되는 보조 코드 6개, 원본 `epoch22.pt`·양자화 HAR·Hailo-10H HEF, 실행에 필요한 export/양자화 JSON 2개 포함. Windows 가상환경·학습 이미지·캐시·로그·라이선스 재배포 권한을 확인하지 않은 Hailo SDK 설치 파일은 제외
- `run_test.sh`에서 전달 폴더 위치를 기준으로 모델·설정을 명시. 원본 파일 검사기의 과거 기본 epoch24 가중치 대신 HAR/HEF와 같은 epoch22 지정. 클래스 검사용 YAML은 실제 5개 이름/ID만 유지하고 원본 학습 YAML의 Windows 데이터 절대 경로를 전달 설정에서 제외. PT/HAR 기본 가상환경 분리 및 `AMR_PYTHON` 명시적 override 지원
- `사용방법.txt`에 환경 준비·PT/HAR 설치·카메라 목록/RGB 장치 선택·카메라/사진/영상 실행·임계값/결과 저장·오류 대응·속도 해석 안내 작성. 기존 실제 Linux 환경에서 조회한 runtime 버전 고정. 새 수신 PC에서의 클린 설치 및 카메라 테스트는 아직 검증하지 않음
- 기존 Linux SDK 환경에서 전달본 Bash 문법/help, PT/HAR CLI help, 실제 V4L2 목록 조회 통과. 전달본 PT/HAR로 같은 실제 이미지 1장씩 추론하고 각각 palletjack 박스 1개와 결과 파일 저장 확인. 검증 결과는 `artifacts/linux_delivery_validation/`에 보관하되 원본 이미지/검증 결과는 전달 폴더에 포함하지 않음
- `manifest.json` 및 표준 라이브러리 `verify_delivery.py`로 전달 내용 17개 파일 SHA-256 검사 성공. 바탕화면 복사 후 같은 17개 해시 재확인. manifest 자체를 포함한 최종 파일 수는18개. 모델 3개 해시는 이전 변환 기록과 일치
- HEF는 참고/추후 장치 실행용으로 포함했으며 이번 전달 프로그램의 실행 대상은 PT/HAR뿐임. HAR의 CPU SDK 속도를 Hailo-10H 실기기 속도로 표시하지 않음. HEF 카메라 런타임은 별도 구현 및 실제 장치 검증 필요

### 원본 PT 전달본을 두 파일로 단순화 (2026-10-07)

- 사용자가 모델1개·실행 코드1개만 요청하여 바탕화면 `C:/Users/RND-001/Desktop/AMR_PT_Test`에 `epoch22.pt`와 `detect.py` 두 파일만 생성. 기존 PT/HAR/HEF 전달 폴더와 원본 파일은 그대로 보존
- 단일 코드에서 Linux RGB 카메라, 사진, 녹화 영상, CPU/GPU 선택, 박스·FPS 표시, 종료 처리 지원. 가중치 내부 실제 클래스와 확정5클래스 비교. YAML·다른 프로젝트 모듈·HAR·Hailo SDK 불필요. 설치/실행 명령은 코드 상단 한국어 설명에 포함하며 결과 영상 저장은 이번 최소 버전에서 제외
- Linux V4L2 실제 형식/USB 인터페이스로 Depth·IR·metadata 제외. 카메라 번호0을 추측하지 않고 RGB 후보가 여러 개이면 명시적 선택 요구. CPU 스레드/코어 제한 없음, GPU를 명시했는데 사용할 수 없으면 임의 CPU 대체하지 않음
- 입력/장치 선택 관련 단위 테스트11개 통과. 실제 Linux에서 카메라 목록 조회, 동일 실제 사진1장의 CPU 및 GPU0 추론 통과. 각 경우 palletjack1개 검출. 새 코드의 실물 카메라 스트림/GUI 지속 실행과 타PC 클린 설치는 이번에 별도 검증하지 않았으며 이 검사를 정확도/속도 평가로 해석하지 않음
- 바탕화면 복사 후 두 파일 해시가 검증한 사본과 일치. epoch22 PT는 기존 변환 기록의 SHA-256 `096c462d4309c5ad122b8c77121dacdd9d2be7d0a314ed8bb1b92b859bbd56ec` 유지

### HAR GPU 실제 재검사 및 별도 두 파일 전달본 (2026-10-07)

- 사용자 요청에 따라 현재 양자화 HAR의 GPU 실행을 재검사. 이전 XLA 지원 검사 실패만으로 모든 GPU 경로가 불가능하다고 단정하지 않고 설치된 DFC5.4.0 공개 `infer_context(..., experimental_torch_infer=True)` API 확인
- 같은 실제 이미지1장의 기존 TensorFlow CPU SDK_QUANTIZED raw head6개를 확보한 뒤 PyTorch/Saitama CUDA 경로 실행. RTX5070Ti·torch2.9.1+cu128에서 모델 변환 단계 `ConvLikeMuxKey(hw_arch='hailo10h', with_add=True, ...)` 변환기 매칭 실패. GPU 인식/기초 CUDA 성공과 실제 HAR 양자화 추론 성공은 구분. 이번 경로에서는 추론 단계에 도달하지 못했으므로 속도·정확도·CPU 대비 raw parity 결과 없음
- SDK 고정 TensorFlow2.19.1의 일반 GPU 커널도 새 프로세스에서 실제 AddV2 연산 검사. CPU 대체 금지 상태에서 `CUDA_ERROR_INVALID_HANDLE` 재현. 기존 XLA 모델 미지원 기록과 별개의 일반 커널 호환성 실패임. SDK/TF 바이너리·모델 구조·원본 HAR를 패치하거나 다른 PT/ONNX 모델로 바꾸지 않음
- 검사 기록: `artifacts/har_gpu_validation/actual_sdk_torch_gpu_v1.json`, `tensorflow_nonjit_gpu_v1.json`. GPU 추론 지원 완료라고 보고하지 않으며 현재 이 PC·HAR·DFC 조합의 성공한 실행은 CPU 경로뿐임
- 별도 바탕화면 `C:/Users/RND-001/Desktop/AMR_HAR_Test`에 모델 `amr_yolo11s_quantized.har`와 독립 `detect_har.py` 두 파일만 구성. 기존 클래스·raw head 순서·입력/DFL/NMS·양자화 HAR SHA를 실제 export 기록에서 내장하므로 YAML/JSON/프로젝트 보조 스크립트 없이 실행. 일반 Linux x86_64 SDK 환경은 별도 설치 필요
- CPU 기본값 및 GPU 시험 옵션을 분리. GPU 명시 시 실패를 표시하고 CPU로 자동 대체하지 않음. GPU 옵션은 미지원 시험용임을 코드 상단에 명시. Windows 네이티브 HAR 실행이나 GPU 성능 지원으로 오해하지 않도록 안내
- 전처리/복원기 parity 등 단위 테스트7개 통과. 단일 코드 CPU로 실제 사진1장 추론해 palletjack1개 검출. 단일 코드 GPU 옵션은 같은 모델 변환 오류와 종료코드1을 그대로 반환. 실물 카메라 GUI 지속 실행·타PC 신규 설치는 이번에 추가 검증하지 않음
- 바탕화면 두 파일 복사 해시 확인. HAR SHA `2eef69a48f6204b50a84cde2d3bbdc0987e860964e8e947e8c5bf65c4695303f` 유지. 사용자가 수정 중단한 PT 프로그램, USB/WSL 카메라 연결, 기존 SDK 설치 환경은 변경하지 않음

### Gemini 335L RGB-D 거리 융합 PT 복사본 구현 (2026-10-08)

- 사용자 요청으로 기존 바탕화면 `AMR_PT_Test`를 보존하고 `AMR_PT_Depth_Test`에 `detect.py`와 `epoch22.pt` 두 파일로 구성. 작업 사본은 `artifacts/AMR_PT_Depth_Test`. 새 프로그램은 Windows/일반 Linux의 공식 Orbbec SDK를 사용하며 V4L2 컬러 전용 코드를 RGB-D 수신으로 교체. 기존 모델 클래스5종, 입력640, conf0.25, IoU0.7 유지. 새 학습/HAR/HEF 실행/스레드 제한 없음
- 프로젝트 Windows 가상환경에 공식 `pyorbbecsdk2==2.1.2`만 `--no-deps`로 추가 설치. 기존 PyTorch/OpenCV 패키지 교체 없음. 실제 SDK 장치에서 Gemini335L VID:PID2bc5:0804, serial CP28563000F5, FW1.4.60, USB3.2 확인. 실제 지원 RGB MJPG640×480@30·Depth Y16 640×480@30 선택. USB/WSL 공유 상태 및 펌웨어 변경 없음
- 같은 frameset의 장치 타임스탬프 차이15ms 이내 확인 → SDK AlignFilter DepthToColor → PT RGB 탐지 → 원본 RGB 박스 중앙40% ROI의 유효 깊이 중앙값 처리. 실제 frame scale(mm/unit)로 m 변환. 잘못된 shape를 resize로 숨기지 않음. 표본20개/유효40% 미만 또는 IQR>max(0.15m,중앙값10%)이면 거리 N/A. 이 기준은 PoC 휴리스틱이며 객체 표면/거리 정확도 보장 아님. 특히 중앙이 빈 카트는 배경 깊이가 일관돼도 잘못 연결될 수 있음
- RGB/정렬 Depth 나란히 표시, 실제 ROI 및 카메라 전방축 깊이 Z 추정 표시. D 오버레이·S 화면/RGB/Depth(m NPY)/JSON 저장·Q/Esc/창 닫기 종료 지원. 로봇 범퍼 기준/직선거리/충돌 안전 제어는 범위 밖. 원래 프로젝트 계획에서 제외했던 Depth Fusion은 이번 사용자 요청에 한정해 별도 복사본 PoC로 추가
- 단위/색상/깊이 ROI/혼합 보류/동기화/CLI/GPU 선택 회귀 테스트16개 통과(`tests/test_gemini_depth_detect.py`). 실제 GPU0 모델 초기화 및 두 스트림 수신 확인. 하지만 실제 카메라 검사는 장치 타임스탬프가 둘 다0인 것을 검출해 실패 종료. SDK frameset을 받았다는 이유만으로 동기화 성공이라고 처리하지 않음
- Windows UVC 메타데이터 미등록 문제 확인. 설치된 공식 SDK의 연결된 Orbbec만 대상으로 하는 `-op install`을 관리자 UAC 승인 경로로 시도했으나 **승인이 취소되어 실행/등록 미완료**. 시스템 레지스트리 변경 완료로 보고하지 않음. 진단용 스크립트 `artifacts/gemini_depth_validation/register_metadata.ps1`만 작성됨. 영구 PowerShell 실행 정책 변경/전체 과거 장치 등록/다른 장치 재시작/재부팅 없음. 사용자의 관리자 등록 및 USB 재연결 후 최종 실물 거리/GUI 검사가 필요
- 관리자 등록 없이 가능한 센서 진단만 추가 실시: AlignFilter 호출 후 RGB480×640·Depth480×640, 실제 depth scale1.0mm/unit, 0.3~10m 유효 픽셀21.29% 확인. 이 값은 한 프레임의 센서·단위·API 동작 확인일 뿐, 시간 정렬된 객체 거리 정확도/실시간 속도/GUI 성공 검증이 아님. 단위 테스트를 실물 성공으로 간주하지 않음
- 기존 바탕화면 `AMR_PT_Test/detect.py` SHA-256 `D6B59526519DAAD9EBE72C2A7D4775F605F26FF8085A4AEACBEDF65DD2328419` 불변. 원본 및 새 사본 PT SHA-256 `096c462d4309c5ad122b8c77121dacdd9d2be7d0a314ed8bb1b92b859bbd56ec` 불변. 원본 데이터/라벨/가중치 내용 수정 없음

### Gemini RGB-D 관리자 설정 및 실물 GPU·GUI 검사 후속 완료 (2026-10-08)

- 사용자 진행 승인 후 Windows 관리자 등록 재시도. 설치된 공식 SDK 스크립트가 누락된 MetadataBufferSizeInKB 속성 조회에서 중단됨. SDK 파일 자체는 변경하지 않고 `register_metadata.ps1`에 동일한 공식 DWORD5 설정을 등록하는 좁은 보완 처리 구현. 현재 연결된 Gemini335L의 정확한 RGB/Depth UVC 인스턴스만 선택하고, 두 DeviceClasses 분기의 대상8개가 맞는지 검사한 후 등록. 공통 장치 분기의 무관한 SYSTEM 보호 키는 열거에서 제외하되 Gemini 대상 검사는 엄격히 유지
- 변경 전8개 속성 모두 누락 상태였음을 JSON으로 저장한 후, Depth 인터페이스의 버퍼0/1/2와 RGB 인터페이스의 버퍼0을 두 분기에 등록 및 읽기 재확인. 다른 장치/SDK 패키지/펌웨어/영구 실행 정책/USB 공유 상태 수정 없음. 성공 기록 `artifacts/gemini_depth_validation/metadata_registration_20261008_125739_310.log`, 변경 전 기록 `metadata_before_20261008_125739_310.json`. 카메라 재연결/재부팅 없이 새 스트림 실행부터 정상 장치 타임스탬프 수신
- 실제 바탕화면 전달 코드로 GPU0 RGB-D headless12프레임 성공(exit0), RGB·Depth 시각 차이0.019ms, 누락/동기화 거부0회, 마지막 추론10.35ms. 초기3프레임 제외 최근 루프31.17FPS는 짧은 기능 검사 표본이며 장기 속도 벤치마크/성능 보장이 아님. 실제 scale1.0mm/unit, RGB/정렬Depth640×480. 결과 `artifacts/gemini_depth_validation/headless_registered/20261008_125755_303245_info.json`
- 실제 OpenCV GUI30프레임 실행·표시 호출·정상 종료(exit0) 확인. RGB/정렬Depth 나란히 표시된 저장 화면을 열어 확인. 기록/원본 RGB/Depth(m) 및 화면은 `artifacts/gemini_depth_validation/gui_registered/`에 저장. 타 PC/Linux 클린 설치·실물 카메라 검증은 이번 대상 아님
- 현재 카메라가 책상 아래 가까운 면을 비추고 있어 검사 중5클래스 탐지0건, 중앙 유효 깊이 없음으로 Center Z:N/A 표시. 정렬Depth 전체 유효 픽셀 약23%이며 검정은0.3~10m 허용 범위의 유효값 없음. 정상 객체 거리 판정이나 실제 줄자 대비 거리 정확도는 아직 검증하지 않음. 사람/물류 객체를 비춘 후 객체 ROI와 거리값 변화의 실물 확인이 필요
- 이전 항목의 관리자 등록 및 실물 스트림/GUI 미완료 상태는 이번 검사로 갱신. 원본 `AMR_PT_Test` 코드/가중치는 그대로 유지하며 새 프로그램 상단의 현재 설치 상태 설명만 완료로 갱신

### 사용자 요청에 따른 Depth 표시 상한 기본값 변경 (2026-10-08)

- 새 `AMR_PT_Depth_Test/detect.py`의 `--max-depth` 기본값만10m→20m 변경. 작업 사본과 바탕화면 전달본에 동일 반영. 유효 깊이 선택과 Depth 색상 표시 모두 같은 인자를 사용하므로 상한이 함께 적용됨. 하한0.3m/혼합 깊이 보류/동기화/모델/원본 PT 프로그램은 변경 없음
- 기본20m 포함·20m 초과 제외 및 CLI 명시적 상한 재정의 검사를 추가. 20m의 실제 센서 거리 정확도를 새로 검증한 것이 아니며 기존10m 조건의 실물 검사 기록은 그대로 유지. 실행 중 인자가 바뀌는 기능은 없으므로 재실행부터 새 기본값 적용

### Gemini 거리 융합 프로그램에 BoT-SORT 추가 (2026-10-08)

- 사용자 요청으로 새 `AMR_PT_Depth_Test/detect.py`에 공식 Ultralytics8.4.146 BoT-SORT를 연결. 기존 원본 `AMR_PT_Test` 코드와 epoch22 PT 가중치는 SHA-256 불변. 추가 학습/원본 이미지·라벨 변경 없음. 변경 전 새 프로그램 사본은 `artifacts/gemini_depth_validation/before_botsort_detect.py`에 보존. 바탕화면 전달본은 계속 코드1개·모델1개로 유지
- GPU YOLO 추론 후 CPU BoT-SORT Kalman/박스 연결 및 sparseOptFlow 카메라 움직임 보정 적용. ReID 외형 재식별은 비활성화하고 별도 모델/가중치 추가 없음. 실행 환경에는 `lap==0.5.13`만 `--no-deps`로 추가. 임의 CPU 코어/스레드 제한 없음. 표시·새 추적 시작 임계값0.25 유지, 후보0.1~0.25는 기존 ID 연결에 활용하되 화면에는 숨김
- 객체 클래스·ID·현재 깊이Z 및 최대30개 관측 중심점 이력 표시. 공식 추적 반환값의 원본 검출 인덱스로 ID만 연결하고 거리 측정에는 현재 YOLO 박스만 사용. 미탐 객체의 예측 박스/과거 깊이를 현재 관측으로 표시하지 않음. 1초 초과 시각 단절/역전 시 추적 초기화, 표시 ID는 재사용하지 않음. 종료된 추적의 이력 제거. `--no-tracking`으로 기존 탐지·깊이만 비교 가능
- 깊이 및 추적 회귀 테스트30개 통과. 이동 박스의 ID 유지, 낮은 confidence 연결, 미탐 후 복구, 깊이 누락N/A, 원본 검출 좌표 사용, 시각 단절, 이력 상한, 화면 끝의 글자 위치 등을 검사. 이는 추적 정확도 평가가 아님
- 실제 기존 팔레트잭 사진을 GPU 모델로12회 추론하여 ID1 유지 및 깊이 없는 사진의 N/A 확인. `artifacts/gemini_depth_validation/botsort_photo_check/result.json`. 동일 사진 반복 입력이므로 실제 이동/가림에서의 ID switch·MOTA/IDF1 성능 또는 거리 정확도를 검증한 것으로 해석하지 않음
- 실제 Gemini headless30프레임 및 배포 코드 GUI30프레임 정상 종료. RGB/Depth 시각차0.019ms·동기화 제외0회. GUI 마지막 YOLO12.18ms·추적+깊이2.77ms·최근 loop32.19FPS. 짧은 기능 검사이고 탐지0건인 천장/설비 장면이므로 다객체 지속 추적 속도/정확도 보장 아님. GUI 화면 직접 확인. 기록 `artifacts/gemini_depth_validation/botsort_gui/20261008_133105_155499_info.json`
- 현재 실물 검사에 탐지 대상이 없어 이동하는 사람/장비를 비춘 실제 ID 유지 확인은 남음. 깊이0.3~20m·ROI 혼합 보류 유지. ID는 임시 추적 번호이며 영구 신원/완전한 재식별/3D 속도/충돌 안전 판단을 제공하지 않음

### 사용자가 촬영한 사람 미탐3장 진단 (2026-10-08)

- 바탕화면 `AMR_PT_Depth_Test/captures`의 실제 RGB 원본3장과 저장 JSON 확인. 가까운 상반신, 약90도 돌아간 상반신, 모니터 뒤 작은 가림 사람이 각각 존재. 세 캡처 모두 저장 탐지0건, RGB/Depth 시각차0.019~0.020ms·동기화 제외0회·루프 약30FPS. 이 세 기록에서는 센서 동기화/연산 지연으로 사람이 사라졌다는 증거 없음
- 동일 RGB·imgsz640·rectFalse·IoU0.7·quantize32·GPU0 조건에서 현재 epoch22 및 실제 COCO 사전학습 YOLO11s 비교. 각 가중치에서 person ID를 확인해 현재4/COCO0으로 처리. conf0.001부터 전체 클래스 NMS를 유지한 후보 탐색 수행. 전체 모델이나 학습·카메라 코드/임계값/원본 캡처는 변경하지 않음
- 첫 캡처 사람 후보 최대 confidence: 현재0.211825 / COCO0.955169. 현재 최대 박스는 얼굴·일부 상체만 포함하며 넓은 사람 박스는0.147870. 둘째 최대 현재0.001085 / COCO0.934841. 셋째 최대 현재0.001035 / COCO0.729271. conf0.25 기준 현재는3장 모두 표시할 사람 후보 없음, COCO는각1개이며 저장 비교 화면을 직접 열어 실제 사람 위치와 박스 일치 확인
- 둘째 사진을90도씩/180도 회전한 대조 검사에서도 현재 최대0.026705/0.014181/0.003177로0.25 미만. COCO는0.914968/0.819731/0.907784. 카메라 회전만으로 현재 모델 실패가 해결되지 않음을 확인. 회전 이미지를 학습 데이터나 정상 원본으로 덮어쓰지 않음
- 판단: 이번 실패3장은 추적 ID 문제보다 현재 모델의 사람 검출 약화가 핵심. 첫 사진은 임계값도 영향을 주지만 두 번째/세 번째는0.2 또는0.15로 내리는 조정으로 해결되지 않음. 학습 이후 일반적인 사람 모습에 대한 일반화 저하를 의심할 근거는 있으나, 구체적인 학습 원인/라벨 문제/전체 성능 저하는3장만으로 확정하지 않음. 선택된 실패 사진이므로 AP/Recall/정확도100% 등의 지표로 계산하지 않음. confidence는 정답 확률이나 모델 간 보정된 확률로 해석하지 않음
- 진단 실행 코드 `artifacts/gemini_depth_validation/diagnose_person_captures.py`. 실제 결과/박스 비교 이미지 `artifacts/gemini_depth_validation/person_capture_comparison_20261008/results.json` 및 세 `_comparison.png`. 원본 데이터/가중치/전달 프로그램 변경 없음
- 후속 제안: COCO person과 현재 모델의 동일 녹화 영상 비교로 지속 미탐·오탐·속도 확인 → 사람 학습 데이터/라벨 및 초기화 경로 점검 → 근거리/부분 가림 등 사람 일반성을 보존하는 보완 학습 검토. 두 모델 병렬 추론은 임시 대조 테스트 선택지이며 Hailo용 최종 단일 모델 성능 개선/속도와 구분. 새 학습이나 비교용 카메라 프로그램 교체는 아직 진행하지 않음

### 사람 추가 캡처2장 비교 후 진단 보완 (2026-10-08)

- 추가 원본 `20261008_134632_454003_rgb.png`, `20261008_134633_887429_rgb.png`를 이전3장과 분리하여 동일 GPU0·640·rectFalse·IoU0.7·conf0.001 조건으로 현재/COCO YOLO11s 비교. 원본 캡처/모델/실행 프로그램은 보존. 진단 스크립트에 캡처 이름·새 출력 경로 인자만 추가하여 중복 스크립트 생성 및 기존 결과 덮어쓰기 방지
- 첫 추가 사진: 걷는 사람 현재0.822141/COCO0.854246, 앉은 사람 현재0.576762/COCO0.696365. 출입문 오른쪽 가장자리에 일부만 보이는 사람은 현재0.069 수준으로 표시0.25 미만, COCO0.637148로 검출. 현재0.25 기준2개/COCO3개이며 비교 박스와 원본을 직접 열어 실제 사람 위치 확인
- 둘째 추가 사진: 걷는 사람 현재0.774599/COCO0.878105, 앉은 사람 현재0.519998/COCO0.726932. 두 모델 모두0.25 기준2개 탐지. 다만 걷는 사람의 현재 박스는 x359.6~386.9/y188.8~232.0으로 상체만 포함하고, COCO는 x355.5~396.7/y189.7~271.6으로 보이는 다리까지 포함. 높은 confidence가 전체 사람 박스 정확도를 보장하지 않는 실제 사례 확인. COCO 박스 역시 정답 annotation 대신 비교용 관측이며 이를 정답 IoU/AP로 계산하지 않음
- 저장 당시 현재 모델의 탐지 결과와 오프라인 재추론 점수가 일치. 두 캡처 시각차0.019ms·loop29.95/30.01FPS. 사람의 Depth ROI 추정값도 저장됐지만 줄자 정답 대비 거리 정확도는 검증하지 않음. 장면 사이 보행자가 다른 모습으로 나타나므로 표시 ID2→6만으로 ID switch를 단정하지 않음
- 판단 보완: 기존3장에서의 실패를 전체 사람 탐지 불능으로 확대하지 않음. 보이는 몸의 범위·가림·자세 등에 따라 탐지와 박스 품질 차이가 큼. 새2장에서는 주요 두 사람 검출 가능하지만 일부 가림 미탐 및 다리 누락 확인. 총5장의 선별 캡처만으로 전체 정확도/Recall/AP/지속 ID 안정성을 산출하지 않음
- 실제 비교 기록/화면 `artifacts/gemini_depth_validation/person_capture_comparison_20261008_additional/results.json` 및 두 `_comparison.png`. 기존3장 진단 결과는 그대로 유지. 다음 판단은 동일 연속 영상의 현재/COCO 사람 탐지 비교 후 진행하며, 학습/카메라 프로그램 교체는 미실행

### 사람 전용 지식 증류 파일럿 구현 및 GPU 학습 시작 (2026-10-08)

- 사용자 실행 승인 후 COCO YOLO11s를 학습 중에만 사용하는 사람 전용 증류 구현. 위 진단 항목의 “학습 미실행” 상태는 이번 항목으로 갱신하며, 바탕화면 카메라 프로그램/배포 가중치 교체는 여전히 미실행
- 두 조건 모두 현재 `runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/weights/epoch22.pt`에서 독립적으로 시작. 대조군은 일반 추가 학습, 실험군은 같은 지도 학습에 사람 증류 손실 추가. COCO에서 새로 시작하는 학습이 아니라 이미 학습된 현재 모델의 추가5epoch 파일럿이며, 대조군 결과를 실험군에 이어 학습하지 않음
- 기존 혼합 Train 목록 그대로 사용: 27,165회 이미지 노출/26,111장 고유 이미지. Addverb16,570회·AI-Hub1,328회·LOCO4,407회·합성4,860회. 새 COCO 이미지나 사용자가 촬영한 진단5장은 Train에 추가하지 않음. 이미지 존재·라벨 해시·분할 목록/중복·초기 모델/교사 및 구현 코드 해시를 저장하고 각 조건 시작 직전 동일성 재검사
- 공통 조건 GPU0 RTX5070Ti·입력640·batch32·5epoch·seed44·AdamW·lr0=0.0001·warmup1epoch·마지막1epoch mosaic 종료. 기존 증강/지도 손실 설정 재사용. CPU 코어/추론 스레드 같은 하드웨어 제한은 추가하지 않음. 상세 조건 `configs/person_distill_pilot_v1.yaml`, 입력 감사 `runs/person_distill_pilot_v1/preflight.json`
- 실제 클래스 이름에서 교사 person ID0/학생 person ID4 확인. 교사 person 응답0.25 이상이면서 기존 사람 정답 박스 내부인 위치에서만 Bernoulli KL 응답 손실(가중치0.5)과 같은 neck층의 cosine 특징 손실(0.1) 적용. 교사의 나머지79개 클래스는 전달하지 않음. 새 자동 정답/라벨 파일을 만들지 않고, 박스 위치는 기존 정답에 의한 detection loss로 학습. 사람이 없거나 교사가 확신하지 않는 batch는 일반 지도 학습만 적용
- 교사 고정 및 no_grad 처리, 교사 생성 전후 난수 상태 복원, 구조/stride 불일치 거부 구현. 설치된 Ultralytics 파일은 수정하지 않고 해당 학습 프로세스 안에서 공식 DistillationModel을 확장. 한국어 docstring/주석 포함 구현 `scripts/person_distillation.py`, 실행/평가 `scripts/train_person_distill.py`
- 단위/통합 검사14개 통과. 실제 Train 사진32장·640 GPU AMP 역전파에서 교사 gradient 없음·학생 gradient 있음·유한한 손실·사람 위치261개 활성화 확인. 최대 할당 메모리 약7.6GiB. 이 사전 검사는 optimizer step 없이 실행했으며 모델 정확도 개선 증거가 아님
- 학생 단독 PT 추출 및 별도 Python 프로세스 로드/추론 확인: 일반 `ultralytics.nn.tasks.DetectionModel`, 9,429,727개 파라미터, 기존5클래스 유지, 교사/증류 hook 없음. `smoke_student.pt`는 기능 검사 산출물로 배포 대상 아님. 매 epoch 학생만 `plain_weights`에 저장하며 최종 실행에는 교사 모델이 필요하지 않음
- 숨김 백그라운드 실행으로 대조군→사람 증류군→평가 순서 시작. 기록 시점 대조군 첫 epoch 완료 및 학생 PT 저장 확인, 2/5epoch 진행 중. 일반 학습의 첫 epoch AI-Hub Validation mAP@50=0.6763은 중간 지표이며 최종 Test/증류 개선 결과가 아님. 진행 상태 `runs/person_distill_pilot_v1/status.json`, 실행 로그 `driver_20261008_142957_stdout.log`와 대응 stderr 로그
- 각 조건의5개 checkpoint를 AI-Hub·Addverb·LOCO 전체 Validation에서 평가하고 도메인별 mAP@50의 동일 가중 평균으로 선택. 선택 후 고정 Test의 전체/클래스별 AP·Precision·Recall 및 진단5장의 사람 박스/응답 비교. Test와 진단 사진은 checkpoint 선택/손실 튜닝에 사용하지 않음. 완료 시 `runs/person_distill_pilot_v1/comparison.json` 생성 예정
- 한계: seed1개·추가5epoch의 짧은 실험. 기존 Test는 프로젝트에서 반복 사용되어 완전한 신규 외부 검증셋이 아니며 진단5장도 선별된 사진이므로 AP/Recall 계산 대상 아님. GT 밖/미라벨 사람은 증류 mask에서 제외하므로 이 구현만으로 누락 라벨을 수정하지 못함. 현재 데이터에 없는 근거리/가림 모습의 일반화가 반드시 개선된다는 보장 없음. 사람 개선과 다른4개 클래스 성능 유지 여부를 함께 확인한 뒤 채택 판단
- 원본 데이터/라벨/분할/초기 가중치 및 바탕화면 원본·RGB-D 프로그램 모두 보존. 기존 HEF/HAR는 이번 학습으로 자동 갱신되지 않으며 새 모델 채택 시 별도 변환/양자화/평가 필요

### 증류 검증 오류 수정 및 동일 조건 재시작 (2026-10-08)

- 첫 실행 대조군5epoch 완료, 증류군은 첫 epoch의849개 학습 batch 완료 후 검증 첫 batch에서 중단. 원인 `output with shape [] doesn't match the broadcast shape [1]`: 사용자 정의 학습 loss_items의 dis_loss는 scalar였으나 부모 클래스 검증 분기는 길이1 tensor를 반환해 Validator 누적 버퍼와 충돌. 기존 사전 검사가 역전파/학생 추출만 확인하고 실제 학습 중 검증 경로를 검사하지 못한 구현 결함이며, 데이터 품질이나 GPU 부족으로 중단된 것이 아님
- 사람 증류 검증 분기를 직접 구현해 학습과 동일한 scalar 0을 반환하도록 수정. 검증 중 교사 forward/증류 계산은 수행하지 않고 기존 학생 지도 손실/탐지 지표만 평가. 학습 증류 수식·가중치·데이터·초기화·5epoch 조건 변경 없음. 설치된 Ultralytics 파일 수정 없음
- 누적 shape 재현 회귀 검사 추가: train loss_items로 만든 누적 버퍼에 여러 eval batch 손실을 더하고, preds 제공/미제공 두 경로 및 교사 검증 미실행 확인. 전체15개 검사 통과
- 실제 공식 학습기 회귀 검사: 기존 Train32장·GPU0·640·batch32로 한 배치 학습, 전체 AI-Hub Validation201장 평가, EMA checkpoint 저장, 종료 시 best PT 재검증, 학생 단독 추출 및 별도 Python 프로세스 로드 정상 완료. 검사 폴더 `runs/person_distill_pilot_v1/integration_20261008_145448_072065`, 증거 `integration.json`. 이 검사에서 업데이트된 모델은 파일럿 초기화/성능 비교에 사용하지 않음
- 원래 preflight와 현재 실제 파일을 재비교해 코드 해시만 변경됐고 데이터/라벨/분할/초기 가중치/교사/학습 조건은 동일함을 확인. 완료된 대조군5개 plain checkpoint와 실제 args/결과5행 확인 후 그대로 재사용, checkpoint SHA-256을 복구 기록에 저장. 실패한 증류 실행은 `failed_validation_20261008_145535_809714/person`으로 이동해 보존하며 기존 stdout/stderr 로그도 유지. 수정 전 preflight 및 변경 전후 구현 해시는 해당 폴더의 repair.json에 기록
- 사용자 재시작 승인에 따라 증류군을 원래 epoch22에서 독립적으로 다시5epoch 시작. 실패 첫 epoch나 한 배치 검사 모델을 이어받지 않음. 수정 구현의 실제 검증/저장 통과 증거와 코드 해시가 일치해야 학습 시작하도록 실행기에 검사 추가. GPU0 재시작 시각14:56, 이후 같은3개 도메인 Validation 선택 및 고정 Test 비교 자동 실행 연결. 진행 `status.json`, 재시도 로그 `retry_validation_stdout.log`/`retry_validation_stderr.log`. 기록 시점 최종 증류 개선 결과는 아직 없음
- 대조군 완료 AI-Hub Validation 최고 mAP@50=0.69383(추가4epoch), 마지막0.67745. AI-Hub 단일 중간 지표이며 최종 선택은 예정된3개 Validation 평균으로 수행. Test/진단 캡처로 epoch를 선택하거나 이번 오류를 이유로 손실 강도를 조정하지 않음

### 사람 실사 보강용 COCO 1,000장 선별 완료 (2026-10-08)

- 사용자 요청에 따라 사람 보강 사진 약1,000장 수집/선별만 수행. 기존 Train/Validation/Test, 원본 데이터/라벨, 가중치, 바탕화면 PT·RGB-D 프로그램 변경 없음. 기존 학습셋 통합 및 새 학습 미실행
- 목적: 기존 카메라 진단에서 약했던 근거리·상반신·가림·다양한 자세를 학습 데이터로 보강할 후보 확보. 산업시설/AMR 시점 전용 데이터가 아니라 COCO의 일반 실사 사진이며 추가만으로 성능 향상을 보장하지 않음
- 공식 COCO train2017 annotation ZIP과 필요한 JPG만 다운로드. 실제 `instances_train2017.json`/`person_keypoints_train2017.json`의 image ID, category ID, bbox(x,y,w,h), crowd, license, 17개 관절 좌표/가시성을 직접 확인. 전체 원본118,287장 중 person 이미지64,115장 및 비crowd person annotation257,253개 확인. 영상·전체 이미지 ZIP은 다운로드하지 않음
- 다운로드 출처: <https://s3.amazonaws.com/images.cocodataset.org/annotations/annotations_trainval2017.zip> 및 해당 공식 bucket의 train2017 이미지. HTTPS 인증서 검증 유지. raw `data/raw/coco2017_person`에 원본 annotation/JPG 보존, 선별본만 `data/processed/coco_person_1000`에 복사
- 실제 사진별 license 메타데이터가 CC BY인 자료만 후보로 사용. 최종 manifest에 사진별 COCO/Flickr 원문 URL·license 이름/URL·SHA-256 보관. 이것이 모든 저작권/초상권 검토 또는 향후 배포 시 필요한 저작자 표시를 대신하는 것은 아님
- metadata 후보5,059장 중 모델 검사1,304장 수행, 최종1,000장/사람 정답 박스2,200개 확보. 상반신 후보200장/458박스, 굽힌 다리 자세 후보200장/419박스, 가림 후보200장/633박스, 근거리200장/333박스, 일반 장면200장/357박스. 여러 조건에 맞는 사진도 한 그룹에만 할당해 이미지 수 중복 없음
- 자세/가림 구분은 COCO 관절 주석 기반 후보 분류. 미주석(v=0)을 가림으로 간주하지 않고, 명시된 비가시 관절(v=1)만 가림 후보 조건에 사용. 굽힌 무릎에는 앉기 외에도 웅크림·스포츠 동작이 포함되어 '앉은 사람200장'으로 해석 불가. 머리 또는 몸통 관절 확인과 충분한 사람 박스 크기를 요구해 손/발만 있는 사진의 보강 후보 포함을 줄임
- 보수적 자동 검사: 현재5클래스 YOLO11s가 person 외 객체를 confidence0.10 이상으로 검출하면 사진 제외. COCO YOLO11s의 person confidence0.50 이상 검출 중 원본 GT와 IoU0.30 미만인 후보가 있으면 누락 라벨 가능성으로 제외. 적어도 한 검출이 머리/몸통 관절이 확인된 GT와 IoU0.50 이상, GT 면적이 사진의3% 이상이어야 채택. 자동 박스는 검사에만 사용하고 정답으로 저장하지 않음
- 대표 샘플에서 인쇄 인물 사진(image ID156391)과 사람 모양 장난감(ID362131)을 확인해 사진 자체를 제외하고 같은 그룹에서 보충. 자동 제외 사유 집계: 비person 객체 후보119장, person GT 누락 후보63장, 신뢰할 사람 GT 일치 없음88장. 한 후보에 여러 사유가 붙을 수 있으므로 합계는 고유 제외 사진 수가 아님. 모델 검사로 모든 장난감/포스터/오라벨을 제거했다고 보장하지 않음
- 정답은 COCO의 기존 person bbox를 사용. 실제 원본 category ID1을 현행 `AMR, cart, forklift, palletjack, person` 중 person ID4로 변환해 YOLO TXT 생성. 채택된 사진의 모든 원본 person 정답을 보존하므로 작거나 부분적으로 보이는 다른 사람 박스도 임의 삭제하지 않음. 기존 프로젝트의 부분 사람 라벨 정책과 최종 통합 기준은 후속 작업에서 일관되게 확인할 사항
- 기존 학습/검증/시험의 고유 이미지31,455장과 SHA-256 비교해 정확 중복0장 확인. 최종본 내부 정확 중복0장, pHash 거리4 이하의 후보도 제외. pHash 통과가 모든 촬영 장면의 독립성을 증명하는 것은 아님
- 최종 전체1,000장의 JPG 디코딩·실제 크기·원본 바이트 동일성·라벨 파일 연결·class ID·좌표 유한성/범위·정답 박스 수 및 원본 annotation 해시 검사 통과. 좌표 pixel 역변환 최대 오차0.0000032px. 단위 검사6개 통과. 대표100장은 내용/박스를 직접 확인했으나 전체1,000장 수동 전수 검수 완료로 표시하지 않음
- 결과: `data/processed/coco_person_1000/images`, `labels`, `manifest.csv`, `selection.json`, `screening.json`, `audit.json`. 그룹별20장/총100장 박스 표시 모음은 `preview` 폴더. 통계 CSV `reports/coco_person_selection_statistics.csv`. 초기 선별 초안v1/v2/v3은 삭제 없이 `.backup/coco_person_selection_drafts_20261008`로 이동해 최종본과 분리; 초안 JSON의 과거 절대 경로는 당시 실행 기록이며 현행 사용 대상이 아님
- 재현 스크립트 `scripts/select_coco_person.py`, 검사 `tests/test_select_coco_person.py`. 새 출력 폴더에서 `metadata → pool → collect --exclude-image-ids 156391 362131 → audit --visual-samples-reviewed 100` 순서, count1000/seed44/GPU0/batch32. `--visual-samples-reviewed`는 실제 해당 출력본을 확인한 경우에만 지정. 완료 선별본은 collect가 덮어쓰기 거부
- 사용 범위: 향후 학습 보강 후보. COCO 사전학습 모델이 이미 접했을 수 있는 train2017 자료이므로 새 독립 Test 또는 현장 성능 검증 자료로 사용하지 않음. 현재 자동 선별은 COCO 교사가 검출 가능한 사례에 치우칠 수 있으며 실제 근거리 person 개선/기존4클래스 유지 여부는 후속 동일 조건 학습 비교로 판단

### COCO 사람 실사 보강 비교 준비 (2026-10-08)

- 사용자 승인으로 `scripts/train_coco_person_pilot.py`, `configs/coco_person_pilot_v1.yaml` 구현. 현재 최고 기준 `runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/weights/epoch22.pt`에서 두 조건을 독립적으로 추가 학습. 새 COCO 초기 모델 학습이나 증류 결과 이어받기가 아니며, 한 조건 결과를 다른 조건 초기값으로 사용하지 않음
- 대조군: 기존 Train27,165회 노출 전체 유지 + 기존 노출 목록에서 seed44로 복원 추출한1,000회 재노출. 보강군: 동일한 기존 Train 전체 + 선별 COCO1,000장. 원래 사진을 제거하지 않고 길이를 같게 만들어 추가 연산량을 통제. epoch당 양쪽28,165회 노출, batch32 기준881개 미니배치, 5epoch 총4,405개 미니배치 예정. 고유 이미지 대조군26,111장/보강군27,111장. 복원 추출의 출처 비율은 기존 노출 분포에 따른 확률 표본이며 정확 비율 고정이 아님
- YOLO11s·640px·GPU0 RTX5070Ti·5epoch·seed44·AdamW·lr0=0.0001·warmup1epoch·마지막1epoch mosaic 종료. 나머지 증강/지도 손실은 기존 기준 args.yaml 재사용. 증류 모델/새 pseudo-label 미사용. CPU 코어·OS affinity 같은 하드웨어 제한 추가 없음. 두 arm의 실제 미니배치 수·optimizer 시도/성공/AMP 생략 update 수를 별도 기록하며 자동 OOM batch 축소는 비교 조건 변경으로 거부
- 기존 분할/라벨 해시와 COCO1,000장 원본 바이트/정답 변환/클래스 대응 재검사. 기존 학습/평가 고유31,455장 내용 SHA-256과 새 사진 사이 정확 중복0장 확인. 기존 Validation/Test 목록 변경 없음. 새 목록/YAML만 `data/processed/coco_person_pilot_v1/control` 및 `coco`에 생성. 입력 및 코드/가중치/라벨 해시 `runs/coco_person_pilot_v1/preflight.json`
- 부분 사람 대표12장 확인: Addverb에서 머리가 화면 밖인 몸/다리, AI-Hub에서 근거리 상반신/가림, LOCO에서 화면 경계 부분 몸도 person GT로 존재. COCO도 부분 사람을 포함하므로 이번 파일럿은 작은/가림 객체를 일괄 삭제하지 않고 기존/COCO 공식 GT를 고정. 예시 `partial_person_policy_preview.jpg`와 `policy_review.json`. 기존 검수150장 중 작은/가림 person4개 삭제 사례가 있어 전체 정책 일관성은 확정하지 않음; 이번 실험은 라벨 재정의/전수 검수 완료가 아님
- 보강군 epoch당 annotation: AMR5,889·cart6,961·forklift9,633·palletjack10,586·person13,309. 대조군은 기존 사진 재노출 때문에 각각6,141·7,202·10,007·10,952·11,522개. 이는 고유 annotation 수가 아니라 실제 노출 기준이며, 보강군은 기존 person11,109개에 COCO2,200개 추가
- 데이터 노출량 일치/원본 목록 보존/입력 덮어쓰기 거부/빈 음성 라벨 및 오류 라벨 거부의 단위 검사4개 통과
- 첫 실제 통합 검사: 기존 사진16장+COCO16장·GPU32 batch의 학습/전체 AI-Hub Validation201장/EMA 저장 경로 완료. 그러나 optimizer 시도1회에 성공 갱신0회여서 검사 실패로 중단. AMP의 기본 시작 scale65536에서 갱신이 생략된 상태를 성공한 추가 학습으로 처리하지 않음. 실패 검사/변경 전 preflight/로그를 삭제 없이 `failed_integration_default_amp_scale`에 보존, 이 모델은 본 실험에 사용하지 않음
- AMP 시작 scale1024를 검사 및 양쪽 정식 조건에 동일하게 명시하고 재검사 중. Gradient를 역스케일링하므로 lr을 바꾸는 설정은 아니며, 실제 성공 update/생략 횟수와 최종 scale도 기록. 통합 검사에서 성공 update가 있어야 본 학습 허용. 이 항목 작성 시점 본 학습 미시작
- 완료 시 각 조건5개 checkpoint를 AI-Hub/Addverb/LOCO 전체 Validation mAP@50의 동일 가중 평균으로 선택하고 고정3개 Test를 평가. 기존 epoch22도 같은 평가 설정으로 함께 비교. 사용자 진단 캡처5장은 박스 누락/중복/신뢰도 확인에만 사용하며 학습/epoch 선택에는 미사용. 결과 예정 `runs/coco_person_pilot_v1/comparison.json`, `reports/coco_person_pilot_v1_metrics.csv`. 실제 AMP 성공 update 수까지 같지 않으면 엄밀한 동일 update 비교가 아님을 결과에 표시
- 1seed·짧은 추가5epoch 파일럿 및 반복 사용 Test의 한계 유지. 사람 AP/재현율 개선과 다른4클래스 유지가 함께 확인돼야 채택 검토. 원본 데이터/기존 모델/배포 프로그램/HEF/HAR 변경 없음

#### 통합 검사 통과 및 본 학습 시작

- AMP 시작 scale1024의 실제 검사 통과: 기존16장+COCO16장·batch32·640 GPU에서 optimizer 시도1회/성공1회/생략0회, 전체 AI-Hub Validation201장 평가, EMA 저장 및 별도 YOLO 인스턴스 재로드/COCO 사진 추론 정상. `integration.json`에 구현 해시·실제 batch/update/scale 기록. 검사 가중치는 본 학습 초기화에 사용하지 않음
- 2026-10-08 16:32:03 숨김 백그라운드 비교 실행 시작(실행기 PID11120). 대조군5epoch → 보강군5epoch → 원래 모델 포함3개 조건의 Validation 선택/Test/진단 캡처 비교 자동 연결. 16:32경 실제 대조군1/5epoch·113/881 batch 및 RTX5070Ti GPU 사용83% 확인. 중간 loss는 최종 정확도 개선 결과가 아님
- 실행 `python scripts/train_coco_person_pilot.py run`; 기록 `runs/coco_person_pilot_v1/status.json`, `run_stdout.log`, `run_stderr.log`. 각 epoch checkpoint와 `step_audit.json` 저장. 초기 모델·라벨·목록이 준비 기록과 달라지면 학습 중단, 이미 있는 arm/로그를 덮어쓰는 재시작은 하지 않음
- 평가 CSV의 Precision/Recall은 공식 Validator가 선택하는 곡선의 동작점이며 고정 confidence0.25 값으로 해석하지 않음. 캡처의 박스 표시/검출 수만0.25 기준이며 낮은 응답(.001 이상)은 별도 JSON에 유지. 캡처5장으로 AP/재현율을 계산하거나 채택 checkpoint를 고르지 않음
- 현재 상태는 본 학습 진행 중. 정확도 개선 여부·실제 양쪽 성공 update 수 동일성·기존4클래스 유지 여부 및 모델 채택은 아직 미확정

#### COCO 사람 보강 파일럿 최종 결과 (2026-10-08 17:04 완료)

- 대조군/보강군 각각5epoch 완료. 실제 양쪽4,405개 미니배치, optimizer 시도2,423회/성공2,422회/AMP 생략1회, batch32·초기/최종 scale1024로 동일함 확인. 학습량 차이를 성공 update 수까지 확인한 비교이며 일반 DetectionModel만 사용
- 각 조건의 checkpoint는 세 도메인 Validation mAP@50의 동일 가중 평균으로 선택: 대조군 추가5epoch(`control/plain_weights/epoch4.pt`), COCO 보강군 추가3epoch(`coco/plain_weights/epoch2.pt`). 고정 Test 및 진단 캡처는 checkpoint 선택에 사용하지 않음. 원래 모델은 기존 epoch22를 동일 평가 설정으로 재평가

| 고정 Test 전체 mAP@50 | 기존 epoch22 | 대조군 추가 학습 | COCO 1,000장 보강 |
| --- | ---: | ---: | ---: |
| AI-Hub | 0.6818 | 0.6735 | 0.6555 |
| Addverb | 0.6645 | 0.6006 | 0.6158 |
| LOCO | 0.7099 | 0.7190 | 0.6960 |

| 고정 Test person AP@50 | 기존 epoch22 | 대조군 추가 학습 | COCO 1,000장 보강 |
| --- | ---: | ---: | ---: |
| AI-Hub | 0.6942 | 0.6481 | 0.6828 |
| Addverb | 0.5635 | 0.5265 | 0.5610 |
| LOCO | 0.8312 | 0.8243 | 0.8368 |

- COCO 보강은 대조군 대비 세 Test 모두 person AP가 높지만, 기존 epoch22 대비 AI-Hub는 소폭 하락·Addverb는 거의 동일·LOCO는 소폭 상승. AI-Hub person Recall0.5849→0.6563이나 Precision0.8618→0.7257로 감소. Addverb person Recall0.7110→0.6303, LOCO0.7384→0.7168. Precision/Recall은 Validator의 곡선 동작점 지표이며 동일 confidence0.25 재현율 비교로 해석하지 않음
- Addverb cart AP 기존0.5494→대조군0.2751/보강군0.2757로 양쪽 모두 크게 하락. COCO 보강만의 원인으로 단정 불가. 기존 가중치에서 추가 학습한 공통 조건(optimizer 재시작/짧은 스케줄/재노출 등)의 영향도 구분해야 함. 원인 규명이나 새 재학습은 이번 결과 조회 단계에서 수행하지 않음
- 다른 클래스 예시: Addverb 보강군 AMR0.4770→0.5004, forklift0.8887→0.8979, palletjack0.8439→0.8440. AI-Hub palletjack0.6588→0.5836, LOCO forklift0.7064→0.6899·palletjack0.6151→0.6118. 일부 개선만으로 전체 모델 교체를 정당화하지 않음
- 진단 캡처3장 원본 사진/보강군 표시 박스를 직접 확인: 근거리 상반신은 기존 최대 응답0.2118의 좁은 얼굴 주변 박스→보강군0.7159의 상반신 포함 박스. 옆으로 기울어진 사진은 기존 임계값0.25 이상 검출 없음→보강군0.6620 검출이나 머리를 일부 제외한 박스로 위치 범위는 아직 불완전. 모니터 뒤 가림 사진은 보강군에서도0.25 이상 검출 없고 최고 person 후보 응답0.0444로 실제 대상 미탐 잔존. 이는 선별 진단 사례이며 현장 정확도/AP 추정이 아님
- 대조군도 근거리 사진에서0.7110 검출했지만 좁은 얼굴 주변 박스이며, 기울어진 사진은0.25 이상 검출 없음. 근거리 점수 상승 자체를 COCO만의 효과로 보지 않고 박스 범위 변화와 동일 학습량 대조 결과를 함께 해석
- 결론: 일반 사람 사진 보강이 일부 근거리 자세 문제에는 도움이 될 가능성 확인. 그러나 이번 짧은 추가 학습 결과는 기존 전체 모델을 대체할 개선이 아님. 기존 epoch22 배포 모델 유지; COCO 사진은 향후 새 초기화/동일 스케줄의 데이터 보강 비교 후보로 보존. 보강 모델/기존 HEF/HAR/바탕화면 카메라 모델 자동 교체 없음
- 완료 증거 `runs/coco_person_pilot_v1/comparison.json`, 조건별 `summary.json`/`validation_selection.json`/`step_audit.json`, 카메라 박스 사진 `coco/capture_predictions`, 클래스별 통계 `reports/coco_person_pilot_v1_metrics.csv`. 1seed·추가5epoch·반복 사용 Test·라벨 정책 잔존 문제의 한계 유지

### 객체·전방 깊이·BoT-SORT ROS2 이식 및 WSL 시험 준비 (2026-10-12)

- 사용자 요청으로 AMR PC=IPC 한 대의 Ubuntu24.04/ROS2 환경용 별도 버전 작성. 최초 계획의 Depth/Tracking 제외 범위는 이후 사용자의 명시적 기능 추가/ROS2 이식 요청으로 확장된 작업이며 학습·데이터셋 변경은 수행하지 않음. 원본 `Desktop/AMR_PT_Depth_Test/detect.py`와 `epoch22.pt` 보존
- 원본 소스 SHA-256 `71CBD190CAE1BCF2673AD8C027F364494E573FC262039B7A21106979CC8A2717`, 원본/복사 가중치 `096C462D4309C5AD122B8C77121DACDD9D2BE7D0A314ED8BB1B92B859BBD56EC` 전후 동일. COCO 사람 보강 파일럿 결과가 아니라 기존5클래스 YOLO11s epoch22 사용. Hailo HEF/HAR/배포 원본 프로그램 변경 없음
- ROS 프로젝트 `C:/Users/RND-001/prj/ros/src/amr_vision`에 처리 노드, `amr_vision_msgs`에 결과 메시지2종 추가. 원본에서 resolve_device/create_tracker/new_tracking_state/collect_detections/estimate_depth 및 실제 클래스/추적 설정을 내용 변경 없이 추출해 legacy_core.py에 복사. SDK 장치 열기/화면 창은 ROS 토픽 구독/발행으로 대체하고 기존 거리 휴리스틱·추적 ID 연결 방식 유지
- 입력4개: `/camera/color/image_raw`, `/camera/depth/image_raw`(sensor_msgs/Image), 각 color/depth의 camera_info(sensor_msgs/CameraInfo). 공식 Orbbec ROS 드라이버에서 D2C=SW/COLOR 설정 필요. RGB/Depth 촬영 시각 차이15ms 이하·해상도·optical frame·유효 카메라 보정값 일치 검사. 영상 크기만 같다고 정렬을 인정하거나 임의 resize하지 않음
- 공식 ROS wrapper 실제 source에서 SDK getValueScale을 원시 Y16에 곱해 mm로 발행하는 동작 확인. ROS16UC1은 설정 scale0.001로 m 변환,32FC1은 m 그대로 사용. SDK frame.get_depth_scale을 다시 적용하는 이중 scale 변환이나 컬러화/mono8 Depth 사용은 거부
- 주 출력 `/amr/vision/objects`는 amr_vision_msgs/TrackedObjectArray: RGB 촬영 header, depth_stamp, session_id, frame_sequence, 원본영상 크기, 동기화 차이/처리시간/원본 영상 나이, 객체의 class ID/name/confidence/원본 픽셀 xyxy/track ID·상태/전방 Z 추정·유효 여부/깊이 실패 사유 포함. pending ID=-1, 실행별 session UUID로 재시작 ID 혼동 방지. ROI 측정 실패는 distance_valid=false/NaN으로 전달하고0m나 과거 측정값으로 채우지 않음
- 보조 출력 `/amr/vision/status`(DiagnosticArray)1Hz, `/amr/vision/image_annotated`(Image) 구독자 있을 때만 생성. 입력 SensorData 계열 BestEffort 큐5, 결과 Reliable/Volatile 큐1. 단일 추론 worker와 최신 대기쌍 한 개를 사용해 동시 추적 상태 변경·과거 프레임 누적 방지. 원본RGB시각 기준500ms 초과 프레임은 추론 전후 발행 보류,1초 이상 결과 단절은 heartbeat로 표시. 정상 빈 객체 배열과 입력/추론 오류를 구분
- 기존 입력640·confidence0.25·후보0.1·IoU0.7·BoT-SORT sparseOptFlow/ReID OFF·깊이0.3~20m·중앙ROI40%·최소20픽셀/유효40%·IQR 혼합 깊이 거부 유지. 확인용 영상에30관측의2D 이동 궤적 표시. OS affinity/CPU 코어/하드웨어 제한 추가 없음. 실행 중 설정 변경은 readonly로 거부해 실제 동작과 ROS parameter 값이 달라지는 상황 방지
- 별도 Linux 워크스페이스 ~/amr_vision_ws용 build_vision.sh/run_vision.sh 추가. 기존 ~/amr_ws 및 Gazebo/Nav2/SLAM/주행·정지 명령 변경 없음. 메시지 생성 패키지와 Python노드 두 패키지만 빌드하도록 구성, ROS apt 패키지와 system-site-packages venv 사용. IPC 결과 구독 확인 도구 check_results는 실제 수신한 메시지만 기록
- Python 문법 검사 및 단위 검사6개 통과(깊이 단위, 컬러화 거부, 정렬/보정/시각 오류 거부, 무효 깊이·혼합 깊이, 추적 초기 상태). 실제 저장된 RGB/Depth 캡처3장으로 Windows GPU의 복사 core 실행 확인: 근거리 첫 사진은 기존 모델이0.25 이상 사람 미검출, 이후 두 사진에서는 사람2개씩 검출/ID 연결/현재ROI Z 추정 수행. 긴 촬영 간격에서 원본과 동일하게 ID 초기화. 증거 ROS프로젝트 tmp/vision_core_capture_check.json. 이 검사를 ROS2 통신·WSL·실시간 카메라 시험 성공으로 보고하지 않음
- 환경 확인: Windows에 usbipd 설치·Gemini335L BUSID1-19 공유 상태, Ubuntu/Ubuntu-24.04/docker-desktop의 WSL2 등록 확인. 기존 ROS README는 Ubuntu24.04/Jazzy 설치 이력을 기록하나, 현재 실제 Linux 명령 미실행으로 설치/드라이버/GPU 상태를 새로 확인하지 못함. 카메라를 WSL에 attach하지 않았으며 펌웨어 업데이트/드라이버 재설치 미수행
- WSL 목록 조회와 Ubuntu 실행이 멈춰 사용자에게 WSL/Docker 중단 승인받고 관리자 서비스 복구 수행. 일반 서비스 중지 지연 후 정확한 WSL 서비스 PID 재확인 경로 사용. 목록 조회는 일시 복구됐으나 Ubuntu 실행 재차 지연. 정상 wsl --shutdown도 응답 없어 관리자 hcsdiag로 확인한 WSL VM ID8CBD89A2-6235-4B53-9F68-3A75F55B9079만 종료. 다른 VM을 임의 종료하지 않음
- 추가 사용자 승인을 받아 Windows vmcompute 서비스 재시작 완료(log의 VMCOMPUTE_RESTARTED 확인). 이후 새 WSL VM/서비스는 생성됐지만 Ubuntu의 /bin/echo 및 시스템 배포판 /bin/echo도 응답하지 않음. ROS 프로그램 문제가 아니라 Linux 실행 이전 단계에서 관측된 환경 장애이며 근본 원인은 아직 미확정. 배포판 삭제·재설치·VHD/레지스트리 변경·Windows 재부팅은 하지 않음. 로그 ROS프로젝트 tmp/wsl_vision_* 및 복구 도구 scripts/restore_wsl_for_vision.ps1
- 현재 완료 범위: 소스 이식/메시지 설계/원본 보존/문법·단위·Windows 실캡처 core 회귀 검사/실행 문서. 미완료: Linux colcon 빌드·ROS 메시지 실제 직렬화·실물 카메라ROS 수신·WSL GPU 추론·결과 토픽 및 IPC 구독 end-to-end 검증. WSL 복구 후 이 항목들을 먼저 실행해야 하며 현재 소스를 실물 검증 완료 모델/프로그램으로 전달하지 않음
- 남은 환경 복구는 사용자 방향 확인 필요. Windows 작업 저장 후 재부팅을 다음 선택지로 제안할 수 있지만 재부팅이 반드시 해결한다고 단정하거나 자동 실행하지 않음. WSL에서 기능 시험을 완료하더라도 실제 IPC FPS/지연/장시간 안정성 및 안전 제어 사용 적합성은 별도 검증 필요

#### WSL 복구 후 실물 ROS2 연결 시험 완료 (2026-10-12)

- 사용자 WSL 재실행 확인 후 Ubuntu-24.04의 실제 echo/ROS Python/GPU 연산 정상 확인. WSL 서비스/가상화 서비스 복구를 다시 수행하지 않음. Ubuntu24.04.4/Jazzy, RTX5070Ti/Windows NVIDIA591.86 환경. 별도 `~/amr_vision_ws`에 Torch2.9.1+cu128·torchvision0.24.1+cu128·Ultralytics8.4.146·lap0.5.13·OpenCV4.11.0.86 설치, NumPy1.26.4 유지. CPU affinity/코어/추론 스레드 제한 추가 없음. 원래 amr_ws·Hailo 환경을 재사용하거나 덮어쓰지 않음
- ROS 공식 apt 저장소의 Orbbec Jazzy2.9.3 드라이버/설명/메시지 설치 및 공식 udev 규칙 적용. USB BUSID1-19의 Gemini335L(2bc5:0804)을 WSL에 attach, 실제 serial CP28563000F5/USB3.2/FW1.4.60 장치 열기 확인. 펌웨어 변경 없음. Windows에서는 attach 동안 동일 카메라 사용 불가
- 두 ROS 패키지 Linux colcon 빌드 통과. 실물 RGB/Depth → ROS 구독 → PT CUDA 추론/BoT-SORT/ROI Z → 커스텀 ROS 메시지 직렬화/발행 → 별도 소비자 수신 및 확인 영상 발행까지 실제 실행. 초기 객체가 없는 천장 영상에서 빈 결과60프레임 정상 수신; 사용자 카메라 방향 변경 후 실제 사람 검출/ID/거리 출력 확인. 모의 카메라/녹화 재생/HAR 모사는 사용하지 않음
- 실물 CameraInfo 점검에서 초기 RGB의 비영 왜곡 계수와 SW D2C Depth의0 계수 차이 발견. 공식 SDK Align은 기본 TargetDistortion=false이므로 K/크기/좌표계 일치만으로 같은 픽셀 격자를 보장하지 않음([SDK Align 소스](https://github.com/orbbec/OrbbecSDK_v2/blob/main/src/filter/publicfilters/Align.cpp)). 새 ROS launch에서 enable_color_undistortion=true 적용, 입력 검사에 왜곡 모델/계수 불일치 거부 추가. 최종 실제640×480/color optical frame/K 및 양쪽 D=0 확인. 원본 Desktop SDK 프로그램은 이번 수정 대상이 아니며 변경 전 측정은 최종 거리 검증으로 사용하지 않음
- 최종 보정 설정의60프레임: 관측 출력24.33fps(2.425초 구간), 추론+추적/거리 처리 평균11.67ms(8.57~21.18), RGB 촬영→발행 평균47.73ms(44.18~57.08), RGB/Depth 시각 차이 평균0.553ms(최대0.680). 22프레임에 person1개/동일ID2/유효 ROI Z0.574~0.582m 출력. 나머지38프레임 검출 없음. 정답 라벨/실측 거리 없는 짧은 시험이므로22/60을 Recall로 계산하거나 거리 정확도를 입증했다고 해석하지 않음
- 실제 사진에서 사람 박스가 좁거나 배경을 포함하고 중복되는 현상 관측. 기존 모델을 이식한 것이며 탐지 품질 향상 실험은 아님. 초기 CUDA 초기화 및 일시 지연으로 촬영500ms 초과 프레임 발행 보류, 이후 processing 상태로 회복 확인. ROS 검색 캐시에서 status 타입 자동 확인이 일시 실패했지만 타입 명시 구독으로 실제 정상 heartbeat 수신
- 입력 단절 시험: 이번 카메라 launch만 정상 종료한 뒤3초 동안 결과0프레임, status WARN/result_stale 수신. 카메라 오류를 빈 객체 배열/0m/과거 거리로 발행하지 않는 동작 확인. 이후 카메라·처리 노드 동시 launch로 재실행 성공. 실제 mixed_depth는 distance_valid=false/NaN으로 ROS 소비자 수신 확인. JSON 기록 도구에서 고정 float 배열의 NumPy float32 직렬화 오류 발견/명시적 Python float 변환 수정 후 재기록 성공
- Linux 입력/깊이 단위 검사7개 통과. `start_camera:=true`로 기존 launch 안에서 공식 카메라와 처리 노드를 한 명령으로 시작하도록 정리(이미 카메라 실행 중이면 해당 옵션 생략). 새 불필요한 실행 프로그램을 추가하지 않음. 원본 데이터·학습 가중치·HEF/HAR·원본 Desktop 코드 변경 없음
- 증거 ROS 프로젝트 `tmp/vision_ros_aligned_check.json`, `vision_ros_aligned.png`, `vision_ros_aligned_metadata.txt`, `vision_ros_aligned_live.log`, `vision_linux_packages.txt`; 입력 단절 `vision_ros_camera_stopped_check.json`/`vision_ros_camera_stopped_status.txt`. 변경 전 사람/빈 프레임 시험 기록도 별도 보존. README 실행법/검증 상태 갱신
- 남은 검증: 실제 IPC 환경의 FPS/지연·장시간 안정성, 객체 박스 품질 및 가림/거리별 탐지, 실측 거리 오차, 최단거리/안전 제어 적합성. 이번 기능 연결 시험을 Hailo HEF 실행/현장 인식 정확도 검증/안전 시스템 완성으로 보고하지 않음

#### 원본 형태의 로컬 RGB·Depth 출력 추가 (2026-10-12)

- 사용자 프레임 드랍/Depth 미표시 질의에 실제 토픽을 읽기 전용 진단. 당시 누적8620쌍 중 worker 대기 폐기35/오류5 약0.46%. 개별 토픽 측정 중 표시 영상 수신2.23fps·최대 끊김1462ms인 구간에서도 인식 노드 발행116프레임/7초(16.6fps), worker 폐기/오류0 확인. 모델 추론만의 병목으로 단정하지 않고 표시 영상 DDS 전달/수신 구간의 추가 손실을 확인. Fast DDS의 작은 공유 메모리 구간이 후보이나 설정 변경 대조를 하지 않아 근본 원인 미확정. 초기 평균24fps를 모든 구간의 화면 FPS로 해석하지 않음
- 사용자 요청으로 ROS 버전에도 원본과 같은 로컬 RGB+컬러 Depth 창 구현. 원본 detect.py의 depth_colormap/draw_frame/save_snapshot을 legacy_core에 내용 변경 없이 복사, AST 동일성 확인. 원본 소스 SHA-256 및 epoch22.pt 가중치 전후 동일. 기존 결과 메시지/토픽/라벨/모델/Depth 계산 규칙 변경 없음
- show_window=true일 때 추론 worker가 실제 동기화·보정 검사 통과 묶음(RGB/Depth/검출/측정/ROS header) 하나를 주 스레드로 전달. GUI는 주 스레드에서 표시하고 최신 묶음 하나만 유지. 외부 rqt에서 큰 표시 영상 토픽을 다시 받는 구간을 우회하며 SDK로 카메라를 중복 개방하지 않음. 카메라→노드 ROS 수신은 그대로이므로 전체 입력 드랍 해결과 구별
- 좌측 RGB 탐지/우측 정렬 컬러 Depth, 양쪽에 객체 박스·흰 측정 ROI·class/confidence/BoT-SORT ID/현재 Z/이동 궤적 표시. 원본과 같은0.3~20m 고정 컬러맵, 무효 깊이는 검정/N/A. 가운데 깊이는 Center/not object로 구분. D 중첩 전환/S 현재 프레임 캡처/Q·Esc·창닫기 종료. 오래된 화면은 STALE 표시, 오류/오래된 상태의 캡처는 거부하도록 구현
- 캡처 기록에는 원본 SDK device timestamp를 흉내 내지 않고 실제 color/depth ROS 촬영 시각과 color optical frame/session ID/미터 Depth를 기록. 실제 S 저장 로그 및 사용자 화면/RGB/Depth/JSON 생성 확인. 확인용 캡처만 ROS 프로젝트 tmp/vision_ros_local_preview.png에 복사, 원본 데이터나 기존 캡처 덮어쓰기 없음
- Linux 빌드·문법 검사 통과, 입력/거리/새 화면 단위 검사9개 통과. 실제 로컬 창 열림 로그, RGB+컬러 Depth 캡처 직접 확인. 객체 결과60프레임 별도 구독 완료; 이 구간 처리 평균12.99ms·촬영→결과 발행56.76ms. 서로25초 떨어진 heartbeat에서 결과 발행/로컬 창 표시 모두477→1081(604프레임, 약24.16fps), 표시 sequence와 결과 count 일치. 이 수치는 해당 구간의 노드 표시 호출/갱신 카운터이며 WSLg 실제 모니터 주사율 측정은 아님
- 실행은 기존 run_vision.sh에 device:=0 start_camera:=true show_window:=true 옵션 추가. Q/노드 종료 시 같은 launch에서 시작한 카메라도 종료하는 이벤트 연결, 외부 카메라 서비스에는 영향 없음. 화면 없는 IPC는 show_window=false 유지. 실제 카메라/GPU/ROS 결과를 사용하며 HAR/모의 카메라 아님. 임계값/해상도/하드웨어 제한 변경 없음
- 증거 tmp/vision_ros_local_preview.log, vision_ros_local_preview_check.json, vision_ros_local_preview.png 및 ~/amr_vision_ws/captures/20261012_104325_978854_*; ROS README 실행법 갱신. 기존 사람 박스 누락/중복·ROI 배경 혼합 문제는 남아 있으며 이번 변경은 표시 기능 개선이지 모델 정확도 개선이 아님

#### 가상환경 없이 ROS2 표준 실행 방식으로 전환 (2026-10-12)

- 사용자 요청으로 ROS 전용 빌드/실행 스크립트의 venv 생성·activate 의존 제거. `/usr/bin/python3`로 colcon 재빌드하고 생성된 vision_node/check_results의 시스템 Python 실행 방식 적용. ROS 환경 setup과 워크스페이스 setup만 source한 뒤 일반 `ros2 launch amr_vision vision.launch.py` 사용
- ROS Python은 기존 apt Jazzy 패키지 유지, 추론 패키지는 일반 실행 계정의 표준 사용자 site-packages 경로에 pip --target 설치. 별도 인터프리터/PYTHONPATH/activate 없음. Ubuntu /usr/lib 패키지 덮어쓰기·EXTERNALLY-MANAGED 표시 제거·pip break-system-packages·sudo pip 사용 없음. 사용자 경로 패키지는 다른 Python 프로그램에도 보이므로 환경 격리는 포기한 방식이며 버전 충돌 가능성은 명시
- NumPy1.26.4/OpenCV4.11.0.86/setuptools68.1.2/Ultralytics8.4.146/lap0.5.13/Torch2.9.1·torchvision0.24.1 고정. 현재 NVIDIA PC는 --install-python --cuda로 cu128 wheel 설치, 새 GPU 없는 x86_64 IPC는 --install-python 기본 CPU wheel 설치 경로 안내. ARM/Jetson 전용 Torch·Hailo HEF 자동 가속·다른 GPU 호환은 검증 범위 밖
- 실제 시스템 Python import에서 sys.executable=/usr/bin/python3, sys.prefix=sys.base_prefix=/usr 확인. Torch는 ~/.local/lib/python3.12/site-packages, cv_bridge는 /opt/ros/jazzy에서 로드. 실제 CUDA 텐서 연산 정상, 입력/거리/화면 단위 검사9개 통과. CMake Python3_EXECUTABLE를 시스템 Python으로 강제 재설정하고 두 패키지 빌드 통과
- 새 WSL 셸에서 가상환경 활성화 없이 일반 ros2 launch 실행, 실물 Gemini RGB/Depth 수신·GPU 추론·로컬 RGB+Depth 창 열림 및 결과60프레임 구독 성공. 해당 구간 객체 검출0건으로 빈 메시지 수신이며 새 비어 있지 않은 객체의 거리 정확도 검사로 보고하지 않음. 처리 평균10.94ms(8.20~16.64), 촬영→발행54.61ms(50.62~61.95). 시작 CUDA 초기화의 stale1건 거부 후 processing 상태 확인
- heartbeat python_executable=/usr/bin/python3, virtual_environment=False; 실행 /proc/exe=/usr/bin/python3.12 및 메모리 맵의 이전 amr_vision_ws/.venv 참조0건 확인. 결과/로컬 창 갱신 카운터317 동일. 모델 설정/토픽/거리·추적 방식 변경 없음. IPC에서는 실행할 일반 사용자로 최초 패키지 설치/빌드하고 동일 사용자로 실행, 카메라 udev 규칙 최초 적용 및 기본 device=auto 안내
- 기존 ROS용 .venv는 삭제하지 않고 복구용 보존하되 새 빌드/실행에서는 사용하지 않음. amr_detection 등 다른 프로젝트 가상환경·Desktop 원본 프로그램/epoch22·데이터·HEF/HAR 보존, 원본 SHA-256 동일. 사용자 데이터/코드의 불필요한 삭제 없음
- 증거 ROS프로젝트 tmp/vision_system_python_build.log, vision_system_python_live.log, vision_system_python_live_check.json, vision_system_python_status.txt, vision_system_python_packages.txt; README 최초 설치/일반 ros2 launch 실행법 갱신. 실제 IPC 장비·CPU-only wheel 설치/IPC 실시간 성능·장시간 안정성은 별도 확인 필요
- 마지막 지속 실행 점검에서 camera component_container가 Color filter process failed 뒤 SIGSEGV(exit11) 종료1회 관측. 크래시 스택은 libOrbbecSDK/liborbbec_camera의 onNewFrameSetCallback 경로, 인식 노드 자체는 살아 있고 result_stale 및 창 STALE 표시. Python 가상환경 전환과 무관하다고 단정할 만큼 원인은 규명되지 않았으며 입력 복구를 별도 기록
- 이번 launch만 정상 종료/설정 변경 없는1회 재시작 시 camera input_wait 지속. 이미 승인된 Gemini1-19만 USB WSL detach/attach, Windows 재인식 순간의 BUSID 조회 실패 후 실제 목록에서 같은 장치를 다시 확인하고 attach 수행. 실제 결과30프레임·로컬 창 갱신·processing 복구 확인(tmp/vision_system_python_reconnect_check.json, vision_system_python_usb_reconnect.log). 드라이버/펌웨어 변경·HW 제한·무한 자동 재시작은 수행하지 않음. 장시간 안정성/현장 운용 준비 완료로 보고하지 않음

#### IPC 전달용 최소 폴더 구성 (2026-10-12)

- 사용자 요청으로 바탕화면 C:/Users/RND-001/Desktop/AMR_IPC_Test 생성. amr_vision/메시지 패키지의 런타임17파일(모델 epoch22.pt 포함), 기존 build_vision.sh, 최초 설치용 install.sh, 간단 사용방법.txt만 포함. 총20파일·약76MB. 가상환경/데이터셋/학습 결과/테스트 스크립트/로그/캐시/다른 ROS 패키지는 제외. 원본 런타임 파일17개의 복사본 해시 불일치0건, 원본 수정/삭제 없음
- Ubuntu24.04 x86_64·ROS2 Jazzy 사전 설치를 조건으로 bash install.sh(CPU) 또는 --cuda(NVIDIA) → 일반 ros2 launch 실행 안내. ROS/카메라/Python 빌드 의존성은 최초 설치, 추론 패키지는 일반 사용자 경로에 설치하며 가상환경 불필요. 설치한 사용자로 실행, 소스 참조 symlink 때문에 전달 폴더의 설치 후 이동/삭제 금지 안내. Hailo 미사용 결정 반영, PT CPU/NVIDIA 방식만 포함
- 전달본만 별도 /tmp/amr_ipc_bundle_check_20261012에서 시스템 Python 독립 빌드 통과. ROS launch 인자 로딩·커스텀 메시지/인식 노드 import·설치 share의 모델/설정 포함·실행 shebang /usr/bin/python3 확인. 설치 스크립트 bash 문법 검사 통과. 검사로 전달 폴더에 생성된 __pycache__만 제거. 기존 ROS 워크스페이스/실행 중 카메라 변경 없음
- 전체 apt/pip 최초 설치를 새 IPC에서 실행한 것은 아니며 CPU-only wheel/실제 IPC 성능/장시간 안정성은 미검증. WSL에서 관측된 카메라 드라이버 종료 및 CPU 실시간 속도 비보장/ROI 깊이 추정의 한계는 사용방법.txt에도 표시. 학습/원본 데이터/가중치 변경 없음

### 실행 경로를 유지한 프로젝트 폴더 정리 (2026-10-13)

- 사용자 선택에 따라 실행 경로 유지 범위로 수행. 루트 파일13개를 PROJECT_PLAN.md/README.md/requirements.txt 3개로 축소. 스크립트151개와 tests/원본 데이터(loco,Warehouse_v1i,data)/weights/runs/reports 및 기존 환경·캐시·도구·백업 경로 유지. 학습/추론/카메라 작업을 시작하거나 종료하지 않음. Windows Python 작업이 실행되지 않는 상태 및 오래된 로그 수정 시각 확인 후 이동
- 추가 설치 목록5개를 configs/requirements에 모음. requirements-e0의 기본 목록 포함 경로만 ../../requirements.txt로 수정, relabel/yoloe의 같은 폴더 e0 포함 관계 유지. 패키지명/버전/설치된 환경 변경 없음. README 설치 명령과 predict_camera의 누락 패키지 안내 문자열만 현재 경로로 갱신; 처리 알고리즘/스크립트 실행 경로 변경 없음
- 합성 계획서는 docs/plans/SYNTHETIC_DATASET_PLAN.md, 기존 HAR 실행 아이콘은 artifacts/legacy_har/HAR_Camera.desktop로 이동. 루트 로그3개 및 Log 폴더의 Orbbec 로그는 logs/archive_20261013에 원문 보관. 원본 데이터나 가중치 이동·삭제 없음. 루트 Ultralytics는 여러 실행 스크립트가 설정 경로로 참조하여 그대로 유지. SDK/이전 Hailo 도구 재실행 시 작업 디렉터리에 로그가 재생성될 수 있음
- 총11파일 이동 내역과 이동 전 SHA-256을 reports/project_folder_moves_20261013.json에 저장. 상대 포함 경로를 수정한 e0 목록을 제외한10파일의 이동 전후 SHA-256 일치, 기존 경로 미존재/새 경로 존재 확인. 데이터 파일 삭제/원본 수정 없이 이동한 작업으로, 필요 시 이동 기록을 기준으로 되돌릴 수 있음
- Python스크립트129개 AST 문법 검사, 설치 목록5개의 로컬 -r 참조 재귀 검사 통과. 기존 카메라 단위 검사15개/Linux 카메라·런처 단위 검사11개 총26개 통과. 이는 하드웨어 없는 기존 단위 검사이며 실제 카메라 재시험이나 패키지 설치 검증으로 해석하지 않음. 첫 직접 tests.* 실행은 테스트 모듈 검색 경로 때문에 실패해 unittest discover로 재검사; .venv에 pip가 없어서 설치 목록은 표준 라이브러리로 포함 파일 경로만 검사, 추가 pip 설치/네트워크 의존성 해결은 수행하지 않음
- README의 현재 폴더 구조/찾아볼 위치/설치·문서 경로 갱신. 과거 실험 보고서의 당시 경로/수치/모델 기록은 변경하지 않고 이동 내역 안내 추가. 형제 ROS 프로젝트와 바탕화면 IPC 전달본에는 변경 없음

### WSL 카메라 미연결로 화면이 열리지 않는 문제 확인·복구 (2026-10-14)

- 사용자 로그의 USB backend unavailable/Usb pal is not exist와 인식 노드 show_window=True를 확인. 실제 usbipd에서 Gemini335L1-19는 Shared이지만 Attached가 아니었고 WSL /dev/bus/usb 노출 없음. ROS GUI 옵션이나 모델 가중치 문제로 단정하지 않고 실제 USB 연결 누락 확인
- 이미 승인된 동일 Gemini를 usbipd attach로 Ubuntu-24.04에 다시 연결. vhci_hcd 로드 후 공식 list_devices_node에서 실제 serial CP28563000F5/USB3.2/FW1.4.60 확인. 앞서 경고했던 것과 동일한 SDK/드라이버2.9.3에서 USB 장치가 정상 인식되어, BUILD_USB_PAL 비활성 빌드라고 해석해 드라이버를 재설치하지 않음
- 기존 카메라/인식 프로세스가 없는 것을 확인한 뒤 원래 ROS2 launch(device0/start_camera/show_window) 실행. 실제 RGB640×480/DepthY16 영상 시작, RGB+Depth 로컬 창 열림 로그 및 preview 갱신229프레임 확인. 별도 결과 구독10프레임 성공(해당 구간 객체 없음), status processing/Python/usr/bin/python3/venvFalse 확인. 초기 GPU 준비의 stale1건 거부 후 회복. 시작 구간의 평균 FPS는 성능 비교 결과로 사용하지 않음
- 카메라 펌웨어/드라이버 버전/인식 코드/모델/원본 데이터 변경 없음. USB 공유·드라이버 신규 설치나 재부팅 없음. WSL 재시작/USB 재연결 후 Shared와Attached를 구분해 다시 연결한 뒤 launch 실행하도록 안내. 일반 Ubuntu IPC는 WSL용 usbipd 절차가 필요하지 않음. SDK의 이전 장시간 종료 문제 해결 완료로 해석하지 않음

### 객체 인식 실행 녹화 자료 정리 (2026-10-15)

- 사용자 Videos/화면 녹화의 화면 녹화 중 2026-10-15 092621.mp4를 reports/vision_demo_20261015/video/vision_demo_20261015.mp4로 복사. 원본 보존, 전후 SHA-256 B1AEAFD528FD90C59C583F975626C102B42489126D223D686405F02987FE5197 일치. 영상 725프레임/30fps/24.17초/1142×928이며 녹화 fps를 추론 fps로 해석하지 않음
- 영상의 4/12/16/18/20/22초 주요 화면 6장을 captures에 저장. 사람 탐지 및 ROS 결과 수신, ID 6 유지 구간, pending 전환, 근접 중복 후보와 mixed_depth 무효 거리, 대상 이탈 후 빈 결과를 한국어로 설명. 일부 캡처는 가독성을 위해 상단 프로그램 창만 잘랐으며 화면의 값/박스는 변경하지 않음
- AMR_객체인식_실행영상_정리.docx 4쪽 생성. 같은 폴더 video 하위 파일을 여는 상대 링크 포함, 동영상 자체를 DOCX 내부에 삽입한 것은 아님. Z는 ROI 기반 카메라 앞 방향 깊이이고 실측 거리 오차/탐지 정확도 검증이 아님을 구분. GUI와 터미널은 서로 다른 갱신 프레임일 수 있다는 주의 포함
- 문서 스킬의 기본 render_docx 실행은 번들 LibreOffice 없는 Windows에서 실패. 사용자 설치 LibreOffice로 대체하지 않고 Microsoft Word의 읽기 전용 렌더링/PDF 내보내기와 번들 Poppler PNG 변환으로 4쪽 전체 시각 검수. 초기 빈 페이지/설명 분리와 기본 제목 테두리를 수정한 뒤 최종 렌더 재검수. QA/작성 코드는 tmp/vision_demo_20261015에만 보관, 사용자 자료 폴더에는 문서/영상/캡처만 배치. 모델/인식 코드/카메라 설정 변경이나 재학습 없음
- 사용자 피드백에 따라 장면별 분석이 아닌 산출물 설명 방식으로 재작성. 최종 문서는 AMR_객체인식_프로그램_설명서.docx 3쪽이며 프로그램 목적/패키지·모델 구성/5종 탐지 대상/화면 표시/거리 추정/BoT-SORT 추적/ROS2 입출력/간단 실행법을 설명. 기존 장면별 문서는 tmp/vision_demo_20261015/previous_scene_report.docx로 보관. 녹화와 캡처 6장 보존, 기능 설명용으로 이미지 4개 사용. Word로 재렌더 후 3쪽 전체 시각 검수, 코드·가중치 변경 없음

### Intel IPC용 OpenVINO 실행 및 변환 비교 (2026-10-15)

#### 대상 장비와 변경 범위

- 사용자가 제공한 Main IPC 사양은 PIESIA TOP800B/Core Ultra5 225H(14코어·14스레드)/RAM16GB DDR5/Intel Arc130T/Intel AI Boost13TOPS/SSD512GB. Ubuntu24.04·ROS2 Jazzy, Hailo 미사용. 실제 IPC 장비 접근/재부팅 직전 로그는 확보하지 못했으며 전원·열·드라이버·Watchdog 원인은 미확정. 개발 PC의 Core Ultra5 225(10코어) 및 Intel Graphics iGPU와 구분
- 기존 바탕화면 AMR_IPC_Test/AMR_PT_Depth_Test와 epoch22.pt 원본 보존. 원본/전달 복사본 SHA-256은 096c462d4309c5ad122b8c77121dacdd9d2be7d0a314ed8bb1b92b859bbd56ec. 재학습/라벨·분할 변경/INT8 보정 없음. 클래스 AMR/cart/forklift/palletjack/person 및 기존 ROI 깊이·BoT-SORT·ROS 메시지 규격 유지
- 원본 임시 복사본에서 Ultralytics8.4.146/OpenVINO2026.2.1로 정적 batch1·3×640×640·NMS 미내장 IR 생성. artifacts/openvino_v1에 FP32 XML/BIN/metadata와 FP16 가중치 압축 IR, 파일별 해시 manifest 보관. FP16은 모든 연산의 FP16 보장이 아니며 실제 플러그인 계산 정밀도는 별도 기록. 초기 Windows 저장 오류는 내보내기 폴더를 미리 생성하여 해결, 라이브러리 코드 수정 없음
- ROS의 inference.py에서 PT/OpenVINO 분기를 선택. 기존 vision.launch.py는 기본 PT, 새 openvino.launch.py는 기본 FP16 IR/Intel GPU.0. ov_precision:=f32는 FP32 IR과 FP32 계산 모드를 함께 선택. 장치 존재/Intel GPU 여부/클래스 순서/정적 크기 검사, 실제 EXECUTION_DEVICES 재확인. GPU 실패 시 CPU로 자동 대체하지 않음. 상태 토픽에 backend/실제 장치/계산 정밀도/LATENCY 모드 기록. NPU/AUTO 혼합 실행은 검증 범위 밖
- 기존 Python/ROS 구조는 유지하며 OpenVINO만 추가. 개발 Windows 환경의 NumPy는 OpenVINO 의존성에 의해 2.5.3에서2.4.6으로 변경, Torch2.12.0+cu130 유지. Linux는 기존 시스템 Python/사용자 패키지 NumPy1.26.4·Torch2.9.1+cu128 유지하고 OpenVINO2026.2.1/telemetry2025.2.0 두 패키지만 추가. IPC용 새 설치 경로도 가상환경을 만들지 않지만 사용자 site-packages는 기존 PT 환경과 공유됨

#### 탐지 단독 속도와 출력 회귀 검사

- 개발 Windows PC Core Ultra5 225에서 기존 고정 실사 150장(3도메인 각50장), 3회 반복/회차별15장 워밍업, batch1·640·conf0.25·iou0.7·rect=False. 파일 읽기/초기 컴파일/워밍업 제외, 전처리·NMS 포함. CPU 코어·스레드·전력 제한을 새로 걸지 않음. 초기 빌드 병행 1차 측정은 tmp/openvino_benchmark_first_pass.json에 보관하고 별도 재측정 결과를 최종 reports/openvino_benchmark_v1.json에 사용

| 실행 경로 | 평균 ms | P95 ms | FPS |
|---|---:|---:|---:|
| PT CPU FP32 | 47.70 | 49.25 | 20.96 |
| OpenVINO FP32 IR CPU | 39.87 | 42.39 | 25.08 |
| OpenVINO FP16 IR CPU 실제 FP32 계산 | 44.46 | 63.35 | 22.49 |
| OpenVINO FP16 IR Intel GPU 실제 FP16 계산 | 25.64 | 26.49 | 39.00 |
| OpenVINO FP32 IR Intel GPU FP32 계산 | 47.40 | 48.56 | 21.10 |

- GPU는 개발 PC에 실제 노출된 GPU.0 Intel Graphics iGPU로 실행했으며 NVIDIA GPU.1이나 IPC Arc130T 실측이 아님. FP16 GPU는 PT CPU 대비 약1.86배 처리율. ROS/카메라/Depth/추적/화면 출력 포함 FPS나 촬영→수신 지연과 구분. FP32 GPU 항목은 같은 목록·설정·반복 횟수의 추가 측정이며 모든 항목이 교차 순서 실험은 아님
- 150장 PT 검출236개 기준 FP32 CPU는 미대응0/추가0, FP16 CPU도0/0. FP16 GPU는 임계값 주변 미대응1/추가1, 대응 박스 최대 변화23.56px/신뢰도 차이0.03036. FP32 GPU는236개 모두 대응하며 미대응0/추가0, 최대 박스 차이0.00126px/신뢰도 차이0.00000531. 이는 PT 출력 회귀 검사이며 정답 기준 mAP 평가는 아래에 별도 기록

#### 고정 Test 정확도 비교

- AI-Hub195장/Addverb1992장/LOCO429장 총2616장을 원래 고정 Test 목록으로 평가. PT CPU와 두 GPU 모드를 새로 평가했으며 입력640·batch1·rect=False·conf0.001·iou0.7 조건 통일. P/R은 라이브러리 F1 최대 지점 값으로 실제 프로그램 conf0.25의 P/R로 해석하지 않음. 이전 보고서와 입력 패딩/배치 조건이 다르므로 변환 전후 이번 측정끼리 비교

| 도메인 | PT CPU mAP50 | OpenVINO FP16 GPU | OpenVINO FP32 GPU |
|---|---:|---:|---:|
| AI-Hub | 0.67145 | 0.67100 | 0.67145 |
| Addverb | 0.65669 | 0.65361 | 0.65669 |
| LOCO | 0.71174 | 0.71013 | 0.71174 |

- FP16 GPU의 전체 mAP50 변화는 -0.045/-0.308/-0.161%p. Addverb cart AP50은0.39319→0.37788(약-1.53%p)로 내려가므로 모든 클래스 성능이 동일하다고 하지 않음. LOCO 평균 Recall0.67167→0.65405로 변화했으나 위의 F1 지점 조건을 함께 명시
- FP32 GPU는 AI-Hub/Addverb mAP50 동일, LOCO 차이 약-0.00000066로 측정 오차 수준. 같은 장면의 결과 일치를 우선하면 ov_precision:=f32, 속도를 우선하면 기본 FP16을 선택할 수 있게 둘 다 제공. Test로 재학습하거나 새 모델 가중치를 고르지 않음. 기존 Test의 라벨/촬영 환경 일반화 한계는 여전히 남음
- 클래스별 P/R/AP50/AP50-95와 실행 조건은 reports/openvino_validation_v1/summary.json, 각 평가 디렉터리에 보관. 속도 원시450회 측정과 회귀 결과는 reports/openvino_benchmark_v1.json

#### Linux ROS 검증 및 전달

- WSL Ubuntu24.04 시스템 Python에서 ROS2 두 패키지 빌드, OpenVINO 모델 설치/노드 기동 확인. WSL에는 OpenVINO CPU만 노출되어 Intel GPU.0 요청 시 명시적 실패하는 것을 확인. 가상환경 사용 없음. 실물 Gemini335L RGB/Depth로 OpenVINO CPU 결과20프레임 구독 완료(객체0인 빈 메시지); 처리 평균47.24ms, 촬영→발행 평균91.96ms. 이 짧은 구간을 객체 거리 정확도나 장시간 안정성 검증으로 보고하지 않음. 증거 ros/tmp/openvino_live_check.json
- 입력/깊이/화면/장치 선택 단위 검사15개 통과, 전달본 Python AST와 bash 문법 검사 통과. Ctrl+C와 노드 종료 이벤트 중복으로 발생하던 launch 종료 오류 및 정리 중 재차 SIGINT의 KeyboardInterrupt를 보완, 재시험에서 process finished cleanly 확인. 이 종료 처리 보완은 IPC OS 재부팅의 원인 해결과 구별
- 새 artifacts/AMR_IPC_OpenVINO_Test만 참조하는 별도 /tmp/amr_ipc_openvino_bundle_check_20261015에서 독립 빌드·기동 확인. FP32 옵션 한 개로 올바른 IR 폴더/실제 FP32 계산을 선택하고 정상 종료하는 것까지 재시험. 새 IPC에서 apt/pip 최초 설치 전체 또는 Arc130T 드라이버 검증을 한 것은 아님
- 최종 바탕화면 AMR_IPC_OpenVINO_Test에 코드/설정/두 IR/PT 복사본/간단 사용방법 총29파일 복사, 파일별 SHA-256 일치. 빌드로 생성된 __pycache__는 전달에서 제외. 기본 설치 워크스페이스 ~/amr_vision_ov_ws로 기존 PT 소스 참조를 덮어쓰지 않으며 설치 후 폴더 이동 금지 안내. 원본 AMR_IPC_Test는 수정하지 않음
- 실제 IPC의 GPU 인식/속도/주행 소프트웨어 동시 부하/전원·발열·장시간 안정성은 별도 확인 필요. 설치기는 Intel GPU 드라이버/커널/BIOS/Watchdog/전원 설정을 자동 변경하지 않는다. 재부팅이 발생한 IPC는 주행을 멈춘 시험 상태에서 로그를 확보하고 CPU·카메라·화면·GPU를 분리 확인하도록 안내

### OpenVINO INT8 변환 및 원본 모델 비교 (2026-10-15)

#### 변경 범위와 보정 데이터

- 사용자 요청으로 기존 epoch22.pt와 FP32 IR을 보존하고 별도 INT8 IR 생성. 재학습·라벨 수정·분할 변경 없음. 최종 클래스는 AMR/cart/forklift/palletjack/person 그대로 유지. 원본 PT SHA-256 096c462d4309c5ad122b8c77121dacdd9d2be7d0a314ed8bb1b92b859bbd56ec 및 FP32 XML/BIN/metadata 해시 전후 일치 확인
- 보정 원본은 모델이 실제 학습한 final_five_coco_synthetic_mixed_v1/data.yaml의 Train 목록 27,165장. 그중 1,000장을 고정 seed20261015로 출처별 선별. 평가용 Addverb YAML의 train이 test를 가리키므로 그것을 보정 목록으로 사용하지 않음. 실제 학습 YAML의 train만 읽음
- 실제 저장 출처별 보정 구성: final_five_no_pallet_addverb_full/seed_v1 622장, final_five_class/LOCO 155장, final_five_addverb_aihub400 50장, isaac_sdg_v1_5000 173장. 첫 번째 풀에도 이전에 통합된 AI-Hub 등이 섞여 있으므로 622장을 순수 Addverb라고 해석하지 않음
- 보정 이미지의 기존 annotation: AMR240/cart256/forklift338/palletjack411/person429개. 라벨은 표본의 클래스 포함 여부 확인에만 사용하고 NNCF 보정에는 이미지 텐서만 사용. 라벨이 없는 파일을 임의 background로 간주하지 않음
- 세 평가 YAML의 val/test 고유 경로 3,275장과 보정 이미지의 경로/SHA-256 중복 0건. 보정 목록 내부의 동일 내용 중복 0건. 이는 정확 중복 검사이며 밝기 파생본·인접 프레임까지 배제한 새로운 split 감사는 아님. 기존 데이터셋의 촬영 환경/라벨 품질 한계는 유지
- NNCF3.2.0/OpenVINO2026.2.1 대응 조합 사용([NNCF 대응 버전 안내](https://github.com/openvinotoolkit/nncf/blob/develop/docs/Installation.md)). 프로젝트 Windows 가상환경에 NNCF 및 의존 패키지 추가, networkx3.6.1→3.4.2 변경. Torch2.12.0+cu130/OpenVINO2026.2.1/NumPy2.4.6은 유지. IPC/시스템 Python에는 NNCF를 설치하지 않음
- NNCF PTQ MIXED: 대칭 가중치/비대칭 activation, batch1·정적640·학습 증강 없음. 기존 infer와 같은 LetterBox auto=False/BGR→RGB/NCHW/float32÷255. 설치된 Ultralytics 공식 exporter와 동일하게 Sigmoid·좌표 decode·DFL은 부동소수점 유지. 예측용 합성곱까지 모두 float로 남기는 방식은 아니며 실제 해당 합성곱의 INT8 실행 확인
- 보정 통계 1,000/1,000 및 fast bias correction 80/80 완료, NNCF 처리 약98.85초. 추가 accuracy-aware 튜닝이나 Test 결과를 보고 보정 목록을 바꾸는 과정은 수행하지 않음

#### 생성 모델 및 실제 정수 연산 확인

- 모델 폴더: artifacts/openvino_int8_v1/epoch22_int8_openvino_model. XML/BIN/metadata.yaml 3개를 한 쌍으로 사용. NNCF는 변환에만 필요하며 실행은 OpenVINO로 가능
- 가중치 BIN 크기: FP32 37,760,048bytes → INT8 9,625,800bytes(약74.5% 감소). INT8 XML668,628bytes/metadata707bytes 포함 폴더 약10.30MB. PT 체크포인트는 optimizer 등 부가 정보를 포함할 수 있으므로 PT 파일 크기와 순수 가중치 크기를 동일 의미로 비교하지 않음
- 저장 IR의 FakeQuantize101개 확인. CPU/GPU 실제 컴파일 그래프에서 각각133/134개 정수 정밀도 처리 레이어 확인(합성곱 외 concat/reshape 등 포함). 개별 레이어 이름·종류·정밀도는 속도 JSON의 integer_compute_layers에 보관. 단순 INT8 파일명이나 정수 Constant 유무만으로 실행 성공을 주장하지 않음
- CPU의 float 정밀도 힌트는 f32, GPU는 f16이지만 양쪽 모두 정수 합성곱 사용. 남아 있는 float 연산과 INT8 연산이 함께 있는 모델이다. NPU/Hailo/HAR/HEF 실행은 하지 않음

#### 동일 조건 탐지 단독 속도 재측정

- 개발 Windows PC Core Ultra5 225/10코어·10스레드와 실제 Intel Graphics GPU.0 사용. IPC Core Ultra5 225H/Arc130T 실측이 아님. 앞선 결과의 동일 실사150장(세 도메인 각50장) 목록 자체를 재사용
- 각 모델 3회 반복, 매 회차15장 워밍업, 측정450회. batch1·640·conf0.25·iou0.7·max_det300·rect=False 통일. 파일 읽기·초기 컴파일·워밍업 제외, 전처리와 NMS 포함. CPU 코어/스레드/전력 제한 추가 없음. 다른 보정·평가 작업과 병행하지 않고 속도 측정 완료 후 정확도 평가 시작

| 실행 방식 | 평균 ms | P95 ms | FPS |
|---|---:|---:|---:|
| 원본 PT CPU | 48.88 | 51.59 | 20.46 |
| OpenVINO FP32 CPU | 40.96 | 44.63 | 24.42 |
| OpenVINO FP16 Intel GPU | 26.22 | 27.07 | 38.13 |
| OpenVINO INT8 CPU | 16.94 | 19.71 | 59.04 |
| OpenVINO INT8 Intel GPU | 17.20 | 18.15 | 58.12 |

- CPU INT8은 PT CPU 대비 처리율 약2.89배, OpenVINO FP32 CPU 대비 약2.42배. GPU INT8은 GPU FP16 대비 약1.52배. CPU/GPU INT8 차이는 약1.6%로 이 한 번의 순차 벤치마크만으로 CPU가 본질적으로 더 빠르다고 결론 내리지 않음
- ROS/Depth/BoT-SORT/화면/카메라 FPS는 포함하지 않았다. 카메라 입력이30fps라면 이 표의59fps가 프로그램 화면59fps를 뜻하지 않음. 실제 IPC 온도·전력·메모리·장시간 안정성과 재부팅 문제 해결도 입증하지 않음
- conf0.25의150장 원본 출력236개 대비 INT8 CPU/GPU는 각232개 출력. IoU0.9 대응 기준 CPU 미대응23/추가19, GPU26/22. 이 차이는 박스 이동과 점수 변화도 포함하는 회귀 검사이며 정답 기준 미탐/오탐 개수로 해석하지 않음. 정답 기준 평가는 아래 별도 실시

#### 동일 고정 Test 정확도

- AI-Hub195/Addverb1,992/LOCO429장 총2,616장. 원본 PT CPU와 INT8 CPU/Intel GPU를 같은 split/640/batch1/rect=False/conf0.001/iou0.7/max_det300으로 새로 평가. 이번 PT의 mAP50 및 mAP50-95는 직전 FP32/FP16 비교의 PT 기준과 모두 동일
- 아래 Precision/Recall은 Ultralytics가 고르는 평균 F1 최대 지점의 값이다. 실제 애플리케이션 conf0.25의 P/R과 같지 않으며, 다른 F1 지점 간 변화를 고정 임계값 오탐·미탐 증가로 단정하지 않음

| 데이터 | 실행 | Precision | Recall | mAP50 | mAP50-95 |
|---|---|---:|---:|---:|---:|
| AI-Hub | PT CPU | 0.87914 | 0.61214 | 0.67145 | 0.40045 |
| AI-Hub | INT8 CPU | 0.80463 | 0.62916 | 0.66557 | 0.40055 |
| AI-Hub | INT8 GPU | 0.85400 | 0.61639 | 0.67078 | 0.40778 |
| Addverb | PT CPU | 0.71885 | 0.65962 | 0.65669 | 0.31175 |
| Addverb | INT8 CPU | 0.70604 | 0.66604 | 0.65849 | 0.31587 |
| Addverb | INT8 GPU | 0.70483 | 0.67540 | 0.66166 | 0.31667 |
| LOCO | PT CPU | 0.72886 | 0.67167 | 0.71174 | 0.40792 |
| LOCO | INT8 CPU | 0.71553 | 0.67349 | 0.70768 | 0.40258 |
| LOCO | INT8 GPU | 0.72677 | 0.66323 | 0.70690 | 0.40413 |

- mAP50 변화(%p): CPU AI-Hub-0.588/Addverb+0.180/LOCO-0.406; GPU AI-Hub-0.067/Addverb+0.497/LOCO-0.484. 평균 AP는 거의 유지되지만 클래스별 동일성은 아님. 데이터셋마다 실제 GT가 있는 클래스 수가 다르므로 이 세 도메인의 평균을 통합 mAP처럼 계산하지 않음

| 데이터 | 클래스 | PT AP50 | INT8 CPU AP50 | INT8 GPU AP50 |
|---|---|---:|---:|---:|
| AI-Hub | cart | 0.52287 | 0.51204 | 0.51424 |
| AI-Hub | forklift | 0.81851 | 0.82137 | 0.82373 |
| AI-Hub | palletjack | 0.63911 | 0.62779 | 0.63877 |
| AI-Hub | person | 0.70532 | 0.70107 | 0.70640 |
| Addverb | AMR | 0.53711 | 0.51935 | 0.51440 |
| Addverb | cart | 0.39319 | 0.38719 | 0.40537 |
| Addverb | forklift | 0.87309 | 0.86937 | 0.87000 |
| Addverb | palletjack | 0.87204 | 0.87557 | 0.87502 |
| Addverb | person | 0.60801 | 0.64095 | 0.64351 |
| LOCO | cart | 0.69569 | 0.69254 | 0.68941 |
| LOCO | forklift | 0.70641 | 0.69909 | 0.70028 |
| LOCO | palletjack | 0.61279 | 0.60411 | 0.60365 |
| LOCO | person | 0.83209 | 0.83498 | 0.83426 |

- Addverb AMR AP50은 CPU 약1.78%p/GPU 약2.27%p 하락. 반면 person은 약3.29/3.55%p 상승. 재학습 없이 수치 근사·점수·NMS 결과가 변한 것이므로 양자화가 본질적인 객체 인식 능력 향상을 보장한다는 뜻은 아님. AI-Hub·LOCO에 없는 AMR GT의 AP를 임의0으로 채우지 않음
- 모든 클래스의 P/R/AP50/AP50-95 원본 수치는 reports/openvino_int8_validation_v1/summary.json. 속도 원시450회와 출력 회귀는 reports/openvino_int8_benchmark_v1.json

#### 실행 확인·파일과 판단

- scripts/quantize_openvino.py 추가: 실제 Train 선별/평가 경로·내용 배제/클래스 확인/전처리/NNCF/해시 manifest. 기존 benchmark_openvino.py와 validate_openvino.py에 INT8 비교 옵션 추가. ROS inference.py에 INT8 그래프 및 실제 정수 레이어 검사 추가. 기존 PT/FP16 기본 실행 방식·바탕화면 전달본은 자동 교체하지 않음
- 보정 누출/중복·결정성/라벨 누락 검사2개 및 ROS 입력·거리·화면·장치 선택 검사15개 통과. 주요 스크립트 문법 검사 통과. 생성 모델과 원본 파일의 manifest 해시 재검사 통과. source/metadata의 설명을 명확히 정정한 뒤 최종 metadata 해시도 갱신
- Ubuntu WSL의 /usr/bin/python3, venv=False에서 동일 INT8 IR을 읽고 실제 실사 이미지1장 추론 성공. CPU 정수 처리133레이어 확인. 해당 이미지의 탐지0개이며 이 시험을 사람/거리 정확도나 ROS 전체 end-to-end 검증으로 보고하지 않음. 증거 tmp/openvino_int8_linux.log
- 모델·보정 표본·해시·환경: artifacts/openvino_int8_v1/quantization_manifest.json. 변환 로그 tmp/openvino_int8_quantization.log, 속도 tmp/openvino_int8_benchmark.log, 평가 tmp/openvino_int8_validation.log. 현재 전달본의 모델 폴더와 최신 loader를 함께 갱신해야 INT8을 실행할 수 있으며 기존 FP16 전달본에 INT8 폴더만 넣으면 loader가 거부함
- 판단: 현 결과에서는 INT8을 IPC 시험 후보로 올릴 근거가 충분함. 평균 mAP50 약-0.59~+0.50%p, PT CPU 대비 약2.9배 탐지 속도, 모델 크기 감소. 개발 PC에서 GPU 대비 속도가 비슷한 CPU INT8부터 실제 IPC에 검증하는 순서 권장. 다만 AMR 클래스 하락, 고정conf0.25 운영 품질, 실제 IPC Arc130T/225H의 속도·전력·장시간 안정성을 확인하기 전 최종 배포 모델로 확정하지 않음

#### INT8 CPU 전용 IPC 전달본 정리 (2026-10-15)

- 사용자 요청으로 artifacts/AMR_IPC_INT8_Test 및 바탕화면 AMR_IPC_INT8_Test를 새로 생성. 총22파일·약10.4MB. 기존 AMR_IPC_Test/AMR_IPC_OpenVINO_Test와 원본 PT/IR은 보존. INT8 XML/BIN/metadata 1세트와 필요한 ROS 런타임/메시지/설치기/사용방법만 포함. PT/FP16/FP32 모델·NNCF·학습 데이터·테스트 코드·캐시·로그는 전달본에 넣지 않음
- 전달본의 vision.launch.py 기본 모델을 설치 share의 INT8 폴더, backend=openvino, device=intel:cpu로 지정. launch 명령에 별도 모델 경로/GPU/CUDA 옵션 불필요. ROS 카메라 구독·객체 결과 메시지·ROI 거리·BoT-SORT·RGB/Depth 화면·conf0.25 유지. 캡처는 별도 ~/amr_vision_int8_ws/captures. 상태에는 긴 정수 레이어 목록 대신 integer_compute_layer_count=133으로 요약, 모델의 정수 연산 검증은 유지
- 최상위 install.sh와 사용방법.txt, src 두 패키지로 구성. Ubuntu24.04 x86_64/ROS2 Jazzy 사전 설치 조건. 일반 사용자 bash install.sh로 apt 의존성/공식 카메라 udev 규칙(기존 보존)/고정 CPU Torch·OpenVINO 사용자 패키지/별도 ~/amr_vision_int8_ws 빌드. sudo pip/venv/EXTERNALLY-MANAGED 삭제/기존 다른 패키지 덮어쓰기/그래픽 드라이버 변경 없음. Python 사용자 패키지는 공유되므로 기존 버전 충돌 시 중단. 소스 symlink 설치이므로 설치 후 전달 폴더 이동 금지
- CPU Torch2.9.1+cpu/torchvision0.24.1+cpu/OpenVINO2026.2.1/NumPy1.26.4 조합의 Linux x86_64/Python3.12 의존성 해결 확인. NNCF와 CUDA 런타임은 필요 없음. Ultralytics 모니터링 의존성 nvidia-ml-py는 포함되지만 NVIDIA 드라이버/CUDA 실행을 요구한다는 의미는 아님
- 전달 폴더만 /tmp/amr_int8_bundle_dbCZrV/bundle에 복사해 별도 ROS 워크스페이스 독립 빌드 성공. bash 설치기 문법/8개 Python AST 통과. 가상환경 없이 /usr/bin/python3로 기본 launch 실행, 실제 상태 토픽의 backend=openvino/execution_device=CPU/model_quantization=8/정수 레이어133개 확인. 카메라는 열지 않고 별도 ROS_DOMAIN_ID74에서 시험, 기존 사용자 ROS 노드에 간섭하지 않음
- 설치된 전달본 코드/모델로 기존 고정 실사 이미지1장 추론하여 person1개/conf0.66206 확인. 새 정확도/FPS/깊이 검증으로 해석하지 않음. 기존 WSL Torch2.9.1+cu128은 변경하지 않았으며 해당 이미지도 OpenVINO CPU로 실행. 완전히 새로운 IPC의 apt/pip 최초 설치 및 카메라 포함 end-to-end·실제 IPC 속도·장시간 안정성은 미검증
- 검증 도구에서 ROS echo의 끝 YAML 구분자 처리 및 비대화형 background SIGINT 무시로 인한 종료 대기를 보완. 실행 프로그램의 검출 로직 오류가 아니며 최종 검증 exit0, 시험 노드 잔류 없음. 증거 tmp/openvino_int8_bundle_check_final.log, /tmp/amr_int8_bundle_dbCZrV/{build.log,status.txt,real_image.txt}, 의존성 tmp/openvino_int8_bundle_dependencies.txt
- 바탕화면 전달본22파일 모두 staging과 SHA-256 일치. 간단 사용법은 bash install.sh → ROS/별도 워크스페이스 source 두 줄 → ros2 launch amr_vision vision.launch.py start_camera:=true show_window:=true. 이미 카메라가 실행 중이거나 화면 없는 경우 각 옵션 생략. 기존 전달본과 동시에 실행하지 않으며 재부팅 발생 이력이 있는 IPC는 주행을 멈춘 상태에서 먼저 확인

### PT CPU 대 OpenVINO INT8 CPU 재측정 및 성능 기록 (2026-10-15)

- 사용자 요청으로 바탕화면 PT 전달본 epoch22.pt와 INT8 전달본의 모델을 같은 개발 PC CPU에서 새로 비교. Windows/Core Ultra5 225/10코어·10스레드, 실제 IPC 225H가 아님. 기존 모델·데이터·전달 프로그램·보정 목록 변경/재학습 없음. 측정 전 다른 Python 학습/추론 및 WSL 카메라·인식 노드가 없는 상태 확인
- 속도는 기존 고정 실사150장(도메인별50장), 각3회/450회, 회차별15장 워밍업. 입력640/batch1/conf0.25/IoU0.7/rect=False/max_det300 통일. 전처리·NMS 포함, 파일 읽기/컴파일/워밍업 제외, ROS/Depth/추적/화면 제외. CPU 코어·스레드 제한 추가 없음. 속도 완료 후 정확도 평가 시작하여 두 작업은 병행하지 않음

| 실행 | 평균 ms | P95 ms | FPS |
|---|---:|---:|---:|
| 원본 PT CPU | 49.57 | 52.40 | 20.17 |
| OpenVINO INT8 CPU | 16.50 | 17.81 | 60.60 |

- 처리율 약3.004배, 평균 지연 약66.71% 감소. PT 회차별 평균49.621/49.563/49.520ms, INT8 16.563/16.472/16.467ms. 초기5모드 비교의20.46/59.04fps와 작은 시간 차이는 있지만 이번 반복에서도 약3배 차이가 재현됨. 실제 IPC FPS나 카메라 포함 전체 FPS로 해석하지 않음
- 정확도는 기존 고정 Test2,616장/GT4,576개: AI-Hub195장/167개, Addverb1,992장/3,469개, LOCO429장/940개. 입력640/batch1/conf0.001/IoU0.7/rect=False/max_det300 통일. 아래 P/R은 Ultralytics 평균 F1 최대 지점 값이며 애플리케이션 conf0.25의 고정 임계값 P/R이 아님

| 데이터 | 모델 | Precision | Recall | mAP50 | mAP50-95 |
|---|---|---:|---:|---:|---:|
| AI-Hub | PT CPU | 0.87914 | 0.61214 | 0.67145 | 0.40045 |
| AI-Hub | INT8 CPU | 0.80463 | 0.62916 | 0.66557 | 0.40055 |
| Addverb | PT CPU | 0.71885 | 0.65962 | 0.65669 | 0.31175 |
| Addverb | INT8 CPU | 0.70604 | 0.66604 | 0.65849 | 0.31587 |
| LOCO | PT CPU | 0.72886 | 0.67167 | 0.71174 | 0.40792 |
| LOCO | INT8 CPU | 0.71553 | 0.67349 | 0.70768 | 0.40258 |

- 전체 mAP50 변화 AI-Hub-0.588/Addverb+0.180/LOCO-0.406%p. Addverb AMR AP50 0.53711→0.51935(약-1.78%p), person0.60801→0.64095(약+3.29%p)로 클래스별 차이 존재. 앞선 같은 모델의 CPU 평가 수치와 재현됨. 세 도메인의 GT 클래스 수가 달라 단순 평균을 통합 mAP로 보고하지 않음
- 기존 평가 스크립트에 CPU 두 경로만 선택하는 옵션 추가. validate_openvino.py의 CPUValidator는 시작 loader뿐 아니라 val 내부에서 새로 열린 실제 모델의 실행 장치도 검사. 모든 평가에서 CPU, INT8은 실제 정수 합성곱87개 확인. 모델 경로/파일별 SHA-256 및 이미지·GT 개수를 결과에 함께 기록. CPU 기본 float 정밀도 힌트가 f32여도 INT8 합성곱을 사용한다는 점을 구분
- 기록은 reports/pt_openvino_int8_cpu_v2/결과.txt(조건·속도·P/R·클래스별 AP50 요약), speed.json(모델별450회 원시 지연 및 출력 회귀), accuracy/summary.json(전체 클래스 P/R/AP50/AP50-95·해시·실제 장치). 로그 tmp/pt_openvino_int8_cpu_v2_speed.log 및 tmp/pt_openvino_int8_cpu_v2_accuracy.log. 주요 스크립트 문법 검사 및 실제6개 도메인 평가 완료
- 판단은 앞선 결과와 동일: INT8 CPU가 실제 IPC 시험의 유력 후보이나 새 현장 인식 능력 향상이나 IPC 배포 검증을 완료한 것은 아님. 실제 IPC의 Ubuntu/CPU 환경에서 속도·전력·발열·장시간 안정성 및 운영 conf0.25의 인식 품질은 별도 확인 필요

<!-- YOLO11M_COMPARISON_V1_START -->
## YOLO11m 동일 조건 PT 비교 (INT8 보류)

- 기존11s 보존. COCO YOLO11m에서 동일 Train/640/30epoch/batch32/AdamW/seed42로 신규 학습.
- 세 Validation 평균으로 선택 후 고정 Test·PT CPU 속도 비교. 사용자 요청으로 INT8 변환 보류.
- 현재 단계: pt_comparison_complete, 완료 epoch 30/30.
- 실제 IPC가 아닌 개발 PC 측정. 과거 전체 환경의 bitwise 동일성/단일seed/Test 재사용 한계.
- 상세 결과: `C:\Users\RND-001\prj\amr_detection\reports\yolo11m_comparison_v1\결과.txt`, 진행 상태: `C:\Users\RND-001\prj\amr_detection\runs\yolo11m_comparison_v1\status.json`.
<!-- YOLO11M_COMPARISON_V1_END -->

### YOLO11m 학습 실행 환경 확인 및 초기 시도 보관

- 원본11s args.yaml과 새11m의 실제 저장 args.yaml을 대조하여 model/project/name/save_dir 4개 경로·이름 외 모든 설정 동일 확인. COCO11m 초기20,114,688 parameters, 5클래스 학습 모델20,056,863 parameters. RTX5070Ti AMP 검사 통과, batch32 유지
- 첫 신규11m 시도에서 PyTorch 예약 메모리 약15.2GiB, Windows GPU 프로세스 공유 메모리 약1.94GB 사용과 iteration 지연 관측. 같은 batch32를 유지하기 위해 첫 epoch 완료 전 해당 신규 학습 프로세스만 종료. 초기 시도는 runs/yolo11m_comparison_v1_initial_batch32, 로그 tmp/yolo11m_comparison_v1_initial_batch32.log로 보관. 기존11s 및 배포 모델 삭제/교체 없음
- 재시작 시 학습 수식·gradient 누적·배치·학습률·증강·seed를 바꾸지 않고 batch 종료 후 미사용 CUDA 캐시만 반환. 살아 있는 모델/gradient/optimizer 텐서와 메모리 상한/코어/전력 설정은 변경하지 않음. 이 실행 정책 차이는 preflight.json runtime_memory_policy 및 결과.txt에 명시
- 재시작 학습의 실제100/300 batch에서 PyTorch 예약 메모리15,800MiB→724MiB 반환 확인(모델 텐서 약674MiB 유지, CUDA 외부 메모리 포함 총GPU 사용량이라는 뜻은 아님). 현재 첫 epoch 학습 중이며 새 모델의 최종 성능 개선을 확인한 단계는 아님
- 기준 설정 보존2개/보정 누출·중복2개 단위 검사 및 주요 스크립트 문법 검사 통과. 전용 보정1000장과 모든heldout5344개 경로의 이미지 SHA 내용 중복0건 추가 확인. 기존모델/전달본/입력80파일의 보호 해시 일치 재확인
- 학습 뒤 자동 수행하도록 구성한 단계: 세Validation 선택 → FP32 IR → 같은1000장 NNCF INT8 → 고정 Test2616장 CPU 평가 → 동일150장 CPU 속도 재측정. 새11m을 기존IPC 전달본에 자동 교체하지 않음. 자동절전 방지는 해당 pipeline 프로세스 동안만 적용, 전원 계획/모니터 설정/자동종료는 변경하지 않음

### YOLO11m 첫 epoch 완료 후 콜백 오류 수정 및 체크포인트 재개

- 2026-10-15 17:23 첫 epoch의 학습·AI-Hub Validation·체크포인트 저장 후 자체 진행 콜백에서 중단. 현재 Ultralytics의 손실값은 dict인데 torch.isfinite에 dict 자체를 전달한 코드 오류이며 GPU OOM이 원인은 아님. 첫 epoch Validation mAP50 0.16186, mAP50-95 0.08497, Precision 0.47937, Recall 0.20556으로 초기 수치이며 최종 Test 결과가 아님
- 손실 dict의 각 값을 검사하도록 수정하고 기존 Tensor 형식도 지원. NaN/Inf와 빈 손실은 여전히 오류 처리. 완료 epoch 표시는 콜백 호출 횟수가 아닌 실제 results.csv를 사용해 0/30 오표시와 최종 재평가의 31/30 오표시 방지
- last.pt에 epoch=0(첫 epoch 완료), optimizer 3개 그룹, EMA 849회 갱신, AMP scaler 상태 존재 확인. 같은 내용의 epoch0.pt를 보존한 상태에서 공식 resume 옵션으로 재개하도록 구현. 기존 30 epoch 스케줄과 batch32/640/seed42/학습률/증강을 유지하며 새로 30 epoch를 추가하는 학습이 아님
- 재개 전 데이터·라벨·기존 모델 해시, 저장 설정 및 CSV epoch 일치를 재검사. 실제 train 시작 콜백에서도 시작 epoch·optimizer·EMA·AMP·학습 설정을 대조. 재개 근거와 체크포인트 SHA-256은 실험 폴더의 resume_*.json에 기록. RNG/loader 상태까지 중단 없는 실행과 bitwise 동일하다는 보장은 하지 않음
- 설정 보존 및 손실 형식/NaN/Inf/체크포인트 누락/학습 조건 변경/CSV 완료 수 회귀 테스트 총 7개 통과. 재개 로그는 tmp/yolo11m_comparison_v1_resume_20261015.log에 별도 보존. 기존 11s 모델과 IPC 전달본 변경 없음

### 2026-10-16 YOLO11m 22 epoch 체크포인트에서 재개

- 현재 학습 프로세스 부재 및 전일 로그의 23번째 epoch 중단 확인 후 사용자 요청으로 재개. 중단 원인은 확정하지 않았으며 하이퍼파라미터 변경 없이 저장 완료된 22 epoch 상태 사용
- last.pt와 epoch21.pt의 SHA-256 일치 확인: 4aa9028bfc82110305d06aef5898ec0268beb8d9cbdcf3591c71e1d85f2b8731. CSV 완료 수 22, optimizer 3개 그룹, EMA 업데이트 9976, AMP scaler 상태 확인. epoch21.pt는 중단 전 복구본으로 보존
- 데이터·라벨·보호 파일 무결성 검사 및 7개 회귀 테스트 통과. 실제 시작 로그에서 start_epoch=23/30, batch32 및 optimizer/EMA/AMP 복원 확인. 중간 batch 상태는 저장되지 않아 23번째 epoch 처음부터 수행하며 총 30 epoch 조건 유지
- 재개 로그 tmp/yolo11m_comparison_v1_resume_20261016.log, 재개 근거 runs/yolo11m_comparison_v1/resume_*.json에 기록. 학습 완료 후 기존 세 Validation 기반 선택·고정 Test·동일 보정 1000장 INT8·CPU 속도 비교 단계 연결. 기존 11s 및 IPC 전달 모델 교체 없음

### 2026-10-16 YOLO11m 27 epoch 체크포인트에서 재개

- 09:41 마지막 로그가 28번째 epoch 474/849 batch에서 멈춘 뒤 실제 Python 프로세스 부재 확인. 학습 예외 기록이 없어 원인을 확정하지 않음. 사용자의 재개 요청에 따라 저장 완료된 27 epoch부터 복원
- last.pt와 epoch26.pt의 SHA-256 일치 확인: 7a78d0dd77fb570f9e423f79f1fed1c65cd9d0fd38bc3cfed964dac07d98ff95. CSV 완료 수 27, optimizer 3개 그룹, EMA 업데이트 12099, AMP 상태 확인. 기존 epoch26.pt 보존 및 동일 30 epoch/batch32/640 조건 유지
- 데이터·라벨·기존 모델 무결성 검사 후 공식 resume 사용. 이번에는 Win32_Process.Create로 숨김 실행 래퍼를 시작해 WmiPrvSE 하위 프로세스로 대화 도구 실행 세션과 분리. 이전 중단 원인이 세션 종료였다는 뜻은 아니며 Windows 종료/강제 종료까지 방지하는 구성도 아님. 서비스/예약 작업/자동 재시작 정책 등록 없음
- 실행 래퍼 runs/yolo11m_comparison_v1/resume_epoch28.ps1, 로그 tmp/yolo11m_resume_epoch28_20261016_095046.log. 종료 시 launcher_exit_*.json에 종료 코드와 로그 경로 기록. 재개 상태 검증 및 후속 Validation 선택·Test·INT8·CPU 속도 비교는 기존 pipeline 재사용, 원본 11s 및 IPC 전달 모델 교체 없음

### 2026-10-16 INT8 보류 및 YOLO11s/11m 원본 PT 비교 완료

- 사용자 요청으로 configs/yolo11m_comparison_v1.yaml에 defer_int8=true 적용. 기존 자동 pipeline은 전체 30개 체크포인트의 fair_validation.csv 저장 직후 해당 실험 프로세스만 종료해 변환 진입 차단. 완료된 검증 근거와 모든 가중치 보존. 신규 11m export/INT8 산출물 폴더 미생성 확인
- 저장된 전체 Validation 결과를 학습 CSV 및 가중치 경로와 대조한 뒤 재사용. 11m은 세 실사 Validation mAP50 평균 0.675981로 24 epoch(epoch23.pt) 선택. 비교 기준 11s는 기존 규칙으로 선택된 23 epoch(epoch22.pt, Validation 평균 0.665885). Test를 이용한 재선택 없음
- 고정 Test는 AI-Hub 195장, Addverb 1992장, LOCO 429장으로 동일. 두 PT 모두 같은 score 함수, NVIDIA GPU0, 입력640, batch32의 Detection Validation 설정 사용. 11s도 현재 환경에서 재평가하여 기존 GPU 평가 결과 재현 확인. 앞선 CPU batch1/rect=False 평가와 숫자를 혼용하지 않음
- Test P/R/mAP50: AI-Hub 11s 0.86742/0.60504/0.68179 → 11m 0.75670/0.62921/0.67728(-0.451%p). Addverb 0.70760/0.66809/0.66449 → 0.66120/0.67196/0.62907(-3.541%p). LOCO 0.76769/0.64998/0.70989 → 0.71810/0.69832/0.70284(-0.705%p). P/R은 F1 최대 지점이며 운영 conf0.25의 지표가 아님
- 클래스별 변화도 존재: Addverb person AP50 0.56346→0.70498(+14.152%p), cart 0.54941→0.28950(-25.991%p), AMR 0.47695→0.40913(-6.782%p), forklift 0.88873→0.91280(+2.407%p). 모든 클래스가 나빠졌다는 뜻은 아니며 cart/AMR 손해가 큰 결과. mAP50-95는 AI-Hub 0.40410→0.43497, Addverb 0.31468→0.34958, LOCO 0.40706→0.41204로 개선되어 AP50 결과와 구분
- 원본 PT CPU 속도는 개발 PC에서 동일 실사150장×3회, 각 회차 워밍업15장, batch1/640/rect=False/conf0.25/IoU0.7로 재측정. 11s 평균50.495ms/P95 56.205ms/19.804FPS, 11m 평균134.740ms/P95 140.744ms/7.422FPS. 11m 처리시간 약2.668배. 전처리/NMS 포함, 파일 읽기/워밍업/카메라/거리/추적/ROS 제외. 실제 IPC 측정이나 INT8 속도가 아님
- 최종 검사: 두 속도 결과의 이미지 순서·450회 측정·정밀도 설정·스레드/코어 수·실행 환경 일치, 기존 모델/입력/전달본 보호 해시 일치. INT8 차단 포함 회귀 테스트8개 및 PT-only 소수 이미지 실행 검사 통과. 최종 status=pt_comparison_complete, int8_deferred=true, baseline_unchanged=true
- 판단: 요청 지표 mAP50 및 개발 CPU 처리시간 기준으로 현재는 11s 유지가 유리. 11m person 개선은 확인되지만 전체 모델 교체 이점은 확인되지 않음. 단일 seed 및 기존 Test 반복 사용 한계 유지. reports/yolo11m_comparison_v1/결과.txt, pt_comparison.json, yolo11s_pt_speed.json, yolo11m_pt_speed.json에 상세 결과/해시/클래스별 P/R/AP50/AP50-95/원시 측정 기록. 기존 IPC 전달 모델 자동 교체 없음

<!-- YOLO11M_WARMUP0_V1_START -->
## YOLO11m bias warmup 단일 옵션 실험 (0.1 → 0.0, INT8 보류)

- 기존11s 보존. COCO YOLO11m에서 동일 Train/640/30epoch/batch32/AdamW/seed42로 신규 학습.
- 세 Validation 평균으로 선택 후 고정 Test·PT CPU 속도 비교. 사용자 요청으로 INT8 변환 보류.
- 현재 단계: pt_comparison_complete, 완료 epoch 30/30.
- 실제 IPC가 아닌 개발 PC 측정. 과거 전체 환경의 bitwise 동일성/단일seed/Test 재사용 한계.
- 상세 결과: `C:\Users\RND-001\prj\amr_detection\reports\yolo11m_warmup0_v1\결과.txt`, 진행 상태: `C:\Users\RND-001\prj\amr_detection\runs\yolo11m_warmup0_v1\status.json`.
- 기존11m 대비 warmup_bias_lr만 0.1→0.0. 기존11m/11s 및 전달본 보존.
<!-- YOLO11M_WARMUP0_V1_END -->

### 2026-10-16 bias warmup 단일 옵션 실험 시작 및 검증

- 사용자 승인에 따라 기존 11m 대조군의 warmup_bias_lr=0.1을 0.0으로 변경. lr0=0.0005, AdamW, 640px, batch32, 30 epoch, seed42, Mosaic0.5, close_mosaic5 및 데이터 목록/라벨 유지. 초기 3 epoch 동안 bias 학습률을 0에서 올리도록 바꾸며 나머지 파라미터를 함께 튜닝하지 않음
- weights/pretrained/yolo11m.pt의 동일 COCO 가중치에서 새로 시작. 완료된 11s/11m 가중치의 누적 학습 아님. 실제 저장 args.yaml을 기존 11m과 대조해 경로/이름/resume 메타데이터 외 유일한 차이가 warmup_bias_lr 0.1→0.0임을 확인. 실제 시작 로그 start_epoch=1/30 및 resume=False 확인
- Train 27,165회 노출/고유 파일26,111개와 전체 라벨 해시 11027e9fa1d7d929ac8ccee49988ca0ad34c73693dccc4676897879016db1756 일치. 기존 11m의 모든 epoch 가중치·비교 근거 및 기존11s/전달본/입력 등 121개 파일 SHA-256 보호. 원본 데이터 수정 없음
- configs/yolo11m_warmup0_v1.yaml 및 runs/yolo11m_warmup0_v1/yolo11m_coco_mixed_warmup0_30으로 격리. 문서 전용 마커도 분리해 기존 완료 보고서 보존. 대화 도구 세션과 분리된 숨김 프로세스에서 RTX5070Ti GPU 학습 시작, AMP 검사 통과. 하드웨어/배치/전력 제한 추가 없음, 이전과 동일하게 미사용 CUDA 캐시만 반환
- 회귀 테스트12개 및 문법 검사 통과. 승인되지 않은 학습률/epoch 동시 변경, 잘못된 COCO 초기값, 기존 출력 덮어쓰기를 차단. 새 실험에서도 INT8 보류 유지. 로그 tmp/yolo11m_warmup0_20261016_105141.log, 진행 상태 runs/yolo11m_warmup0_v1/status.json, 결과 reports/yolo11m_warmup0_v1/결과.txt에 기록
- 완료 후 같은 세 Validation 평균으로 체크포인트 선택 및 고정 Test 평가. 새 모델뿐 아니라 기존11m(warmup0.1)과 기존11s도 같은 평가 함수·CPU 속도 조건으로 비교. 단일seed, 기존11m의 중간재개 이력 및 반복 사용된 Test라는 한계가 있어 단일 결과로 warmup 효과를 확정하지 않음. 현재는 첫 epoch 학습 중이며 성능 개선 확인 전

<!-- PERSON_HYBRID_V1_START -->
## COCO 사람 + 파인튜닝11s 물류 객체 통합 비교

- single: 기존 파인튜닝11s 전체 5종. hybrid: 기존11s 사람 제외 + COCO11s person.
- 동일 Test 전체/640/rect=False/batch1/FP32. 사람 없는 이미지도 포함.
- P/R: conf0.25, IoU0.5 일대일 매칭. AP50: conf0.001부터 공식 Ultralytics AP 계산.
- 이전 다중 클래스 F1최대 지점 P/R 및 batch32/rect 평가와 직접 혼용하지 않음.
- aihub single: P 0.69355 / R 0.67188 / person AP50 0.70536; TP/FP/FN 43/19/21
- aihub hybrid: P 0.56338 / R 0.62500 / person AP50 0.59586; TP/FP/FN 40/31/24
- addverb single: P 0.64566 / R 0.64767 / person AP50 0.61018; TP/FP/FN 625/343/340
- addverb hybrid: P 0.55600 / R 0.86943 / person AP50 0.77864; TP/FP/FN 839/670/126
- loco single: P 0.79336 / R 0.77061 / person AP50 0.83390; TP/FP/FN 215/56/64
- loco hybrid: P 0.75636 / R 0.74552 / person AP50 0.81184; TP/FP/FN 208/67/71
- CPU 단독 속도(개발PC, IPC 전체 FPS 아님):
- single: 52.48ms / P95 58.20ms / 19.05FPS
- hybrid: 102.15ms / P95 112.24ms / 9.79FPS
- 추가 학습/INT8/IPC 전달본 교체 없음. 사람 외4종 예측이 동일한지 모든 Test 이미지에서 검사.
- 속도는 전처리/두 모델 실제 실행/NMS/통합 포함, 파일읽기/로딩/워밍업/ROS/거리/추적/화면 제외.
- 기존 Test 반복 사용 및 미라벨/품질 한계는 유지. 해당 고정 Test 밖의 현장 성능을 보장하지 않음.
<!-- PERSON_HYBRID_V1_END -->

### 두 모델 사람 분담 구현 및 비교 검증

- scripts/compare_person_hybrid.py의 PersonHybridDetector로 두 원본 PT를 실제 실행. 모델 names에서 확인한 COCO person=0을 기존 모델의 person=4로 재매핑. 기존 모델의 AMR=0 등 나머지4종은 좌표/점수/클래스를 그대로 유지하고 기존 person은 제거. 두 모델 점수를 섞은 전역 class-agnostic NMS나 top300 재절단은 하지 않음
- 기존 고정 Test 전체2616장/사람 정답1308개 평가. 사람이 없는 이미지도 포함. 동일 batch1/640/rect=False/FP32 입력의 두 경로를 새로 비교. 공식 Ultralytics IoU 매칭/AP 계산 재사용, conf0.25의 P/R은 필터 후 재매칭하여 낮은 점수 박스의 GT 선점 오류 방지. 이전 batch32 최소 패딩 및 다중클래스 F1최대 P/R와 혼용하지 않음
- 결과 해석: Addverb 사람 AP50 0.61018→0.77864 및 Recall0.64767→0.86943으로 개선되지만, 라벨 기준 FP343→670으로 증가하고 Precision0.64566→0.55600으로 하락. FN340→126으로214개 감소. AI-Hub와 LOCO에서는 사람 AP50/P/R 모두 하락하여 COCO 사람을 항상 채택하는 방식의 일관된 우위는 확인되지 않음
- 개발 PC CPU 실제 직렬 실행: 기존11s 평균52.482ms/19.054FPS, 두 모델102.146ms/9.790FPS로 약1.946배 처리시간. 같은150장, 모델별450회, 회차별15장 워밍업, 순서 교대. 라이브러리 기본 실제Torch8스레드/OpenCV1스레드/논리CPU10 기록, 별도 코어/스레드/전력 제한 추가 없음. 두 모델 로딩·워밍업·영상 읽기·ROS·거리·추적·화면 제외
- 클래스 충돌/중복 사람 제거/빈 예측/음성 이미지FP/고정 임계값 재매칭/라벨 누락 회귀 테스트7개 통과. 실제 두 PT 및 영상 추론 검사 통과. 모든 Test 이미지에서 사람 외4종 결과 동일, 모델파일 SHA-256 및 평가 전후 목록/라벨 해시 일치 확인. 재학습·INT8·원본 수정·IPC 실행 프로그램 교체 없음
- 산출물 reports/person_hybrid_v1/summary.json, person_metrics.csv, 결과.txt, 데이터셋별 예측jsonl. 로그 tmp/person_hybrid_v1.log, launcher 종료코드0 및 최종 status=complete 확인. 사람 미탐 감소의 장점과 오탐/속도 비용을 함께 판단해야 하며 실제 카메라 환경은 별도 검증 필요

### Gemini 두 모델 실카메라 테스트 프로그램 분리 (2026-10-16)

- 사용자 요청에 따라 기존 Desktop AMR_PT_Depth_Test/detect.py와 epoch22.pt를 보존하고 artifacts/AMR_PT_Depth_Hybrid_Test에 독립 복사본 작성. 바탕화면 AMR_PT_Depth_Hybrid_Test에 코드·기존PT·COCO11s PT·실행.cmd·간단 사용법의5파일 전달. 기존 ROS/IPC/INT8 전달본 교체 및 재학습 없음
- 동일 RGB를 두 실제 모델에 실행하고 COCO person만 기존 person ID로 변환, 기존4종 좌표/점수 보존. 통합 현재 박스만 기존 BoT-SORT/정렬 Depth ROI에 연결. 화면과 캡처 JSON에 Hybrid/Single 및 각 검출 출처 표시. --baseline으로 COCO 로드 없이 기존5종 비교 가능. conf0.25/입력640/깊이0.3~20m/기존 추적 유지, 사용 가능한 CUDA 자동 선택. 하드웨어 제한 추가 없음
- 새 병합/출처 검사7개 및 새 복사본에 적용한 기존 깊이/추적 검사30개, 총37개 통과. 실제 과거 Gemini RGB/Depth5쌍 재추론에서 사람 검출 수 기존0/0/0/2/2→통합1/1/1/3/2 재현. 사람 외4종 박스/점수 동일 확인. 실제 저장 Depth 및 추적 ID 연결 확인, 무효 깊이는 N/A 유지. 선별 캡처이므로 정식 AP/Recall/거리 정확도나 연속 추적 성능으로 해석하지 않음
- 실물 Gemini 335L 640x480@30 RGB MJPG/Depth Y16, GPU0 두 모델, headless15프레임 정상 처리. 동기화/누락 제외0, 마지막 장치시각 차0.019ms. 바탕화면 최종 복사본도 GUI30프레임 실행 후 정상 종료코드0/제외0 확인. 현재 시야에 사람이 없어 실물에서 움직이는 사람의 지속 검출은 아직 미검증. 짧은 수신 검사의 FPS를 성능 벤치마크로 사용하지 않음
- 기존 Desktop 코드/가중치 SHA256은 각각71cbd190.../096c462d...로 기존과 일치, 전달본5파일의 원본/복사본 해시 일치 확인. 검증 내용 reports/gemini_hybrid_camera_v1/검증.txt 및 live_check 캡처에 보관. 사용자는 실행.cmd를 열어 사람을 카메라에 배치하고 S로 실패 장면 저장 가능. 최종 선택에는 동일 연속 영상의 오탐/미탐/박스 끊김/속도 대조가 필요함

<!-- YOLO26M_COMPARISON_V1_START -->
## YOLO26m 동일 조건 PT 비교 (INT8 보류)

- 기존11s 보존. COCO YOLO26m에서 동일 Train/640/30epoch/batch32/AdamW/seed42로 신규 학습.
- 세 Validation 평균으로 선택 후 고정 Test·PT CPU 속도 비교. 사용자 요청으로 INT8 변환 보류.
- 현재 단계: training, 완료 epoch 19/30.
- 실제 IPC가 아닌 개발 PC 측정. 과거 전체 환경의 bitwise 동일성/단일seed/Test 재사용 한계.
- 상세 결과: `C:\Users\RND-001\prj\amr_detection\reports\yolo26m_comparison_v1\결과.txt`, 진행 상태: `C:\Users\RND-001\prj\amr_detection\runs\yolo26m_comparison_v1\status.json`.
<!-- YOLO26M_COMPARISON_V1_END -->

### YOLO26m 신규 학습 준비 및 시작 근거 (2026-10-16)

- 사용자 요청에 따라 11s 최고 혼합 모델과 같은 데이터/학습 옵션으로 YOLO26m 신규 실험 구성. configs/yolo26m_comparison_v1.yaml에서 기존 실행기의 검증/복구/평가 절차 재사용. 기존11s/11m/warmup 실험 및 Gemini 통합/IPC 전달본을 교체하지 않음
- [공식 YOLO26 문서](https://docs.ultralytics.com/models/yolo26/)와 설치된 Ultralytics 다운로드 구현을 확인한 뒤 공식 assets/v8.4.0/yolo26m.pt 확보. SHA256 401cea9ab23ad19246ff7744859816bc599f350e93c9dd30367b6f0a0745d0b7. 실제 yaml_file=yolo26m.yaml, scale=m, COCO80클래스 확인. 공식 가중치 내부 선행학습 출처 yolo26m-objv1-150.pt도 preflight에 기록. 이 프로젝트에서 학습한11s/11m의 가중치를 이어받는 방식은 아님
- 기존 Train27,165회 노출/고유26,111장(Addverb16,570회, AI-Hub1,328회, LOCO4,407장, 합성4,860장), 목록/전체 라벨 해시 일치. 기존11s의 실제 저장 args와 새 실제 args를 대조해 모델·출력 메타데이터 외 옵션 차이0건 확인. 640/batch32/30epoch/AdamW lr0=0.0005/warmup_bias_lr0.1/seed42/Mosaic0.5 유지.5종 AMR/cart/forklift/palletjack/person의 단일 탐지 모델이며 COCO 사람+기존4종 실시간 통합 프로그램과는 별개
- 첫 시도는 on_train_start의 자체 검사에서 YAML end2end(두 학습 헤드 생성)와 Detect.end2end(추론 헤드 선택)를 동일시해 중단. epoch/checkpoint 생성 전이며 라이브러리 학습 손실은 one2one 헤드 존재로 dual-head loss를 선택함을 실제 설치 소스에서 확인. 검사만 수정, 학습 옵션/패키지/원본 PT 변경 없음. 초기 실패 폴더 attempt0_before_training 및 tmp/yolo26m_comparison_v1_attempt0.log/attempt0_exit.json 보존. 기존12개+새6개 회귀 검사18개 통과
- 수정 후 별도 숨김 WMI 프로세스에서 GPU RTX5070Ti 학습 시작. 실제 nc5/scale m/dual_head=True/reg_max1 및 start_epoch1/30, resume=False, AMP 통과, batch32 확인. 설치 버전의 기본 추론 선택 inference_end2end=False는 임의 변경하지 않았으며 YAML end2end=True와 별개로 상태에 기록. 실제 학습 모델21,780,598개 파라미터. 별도 CPU/코어/스레드/전력 제한 없음, 이전m 실험처럼 batch 종료 시 미사용 CUDA 캐시만 반환
- 완료 후 기존 세 실사 Validation mAP50 평균으로 checkpoint 선택→고정 Test2616장 도메인별/클래스별 P/R/AP 평가→동일150장×3회 원본 PT CPU 속도 비교 예정. INT8 변환 보류. 진행 runs/yolo26m_comparison_v1/status.json, 로그 tmp/yolo26m_comparison_v1.log, 보고서 reports/yolo26m_comparison_v1/결과.txt. 현재 첫 epoch 시작 단계로 새 성능 수치는 아직 없음. 단일seed/반복 사용 Test/다른 구조·사전학습 이력/실제 IPC 미측정 한계 유지
- 재시작 후 실제1/30 epoch의15/849배치까지 손실값과 진행 로그 확인. nvidia-smi에서 RTX5070Ti 사용률100%, 전용 메모리15,809/16,303MiB. 초기Torch peak allocated16,484MiB로 전용 VRAM 여유가 작고 WDDM 공유메모리 사용/속도 저하 가능성 있음. OOM 또는 NaN은 현재 관측되지 않았으며 batch32를 임의 축소하지 않음. 초기 짧은 구간의 불안정한 진행률로 전체 소요시간을 확정하지 않음

### YOLO26m 일시정지 후 이어 학습 (2026-10-20)

- 사용자의 재개 요청으로 기존 last.pt를 복원. 저장된 완료1/30 epoch와 CSV 일치, last.pt와 별도 epoch0.pt의 SHA256 149b63117a2fe0a9518f8e3a4c0ef18ebca664e66fb05002d6989eb4003d075c 일치 및 optimizer/EMA/AMP 상태 확인. 새 COCO 초기화나 추가30epoch fine-tuning이 아니라 기존 총30epoch 일정의2epoch부터 재개
- start.ps1에 -Resume 경로 추가. 재개 시 기존 데이터/라벨·환경·보호 파일 해시 검사 후 공식 resume 실행, 기존 로그는 append로 보존. 학습 성공 후 기존 Validation 선택/Test/PT 비교 순서 유지, INT8 변환 보류. 기존12개 및 새26m6개 회귀 검사18개 통과. 데이터/학습 옵션 변경 없음
- 분리된 숨김 프로세스에서 RTX5070Ti 실행. 2026-10-20 09:27 KST경 실제 로그 Resuming training from epoch2 to30 및 TRAIN_STATE_VERIFIED start_epoch=2/30, batch32, optimizer/EMA/AMP restored=True 확인. 실제2/30 epoch의배치 처리/유한 손실값 확인. pause_requested_by_user=False로 갱신, 기존epoch0 및 원본 모델/전달 프로그램 보존. 재개 시 RNG/loader가 중단 없는 실행과 bitwise 동일하다는 보장은 없으며, 중지 당시2epoch 미저장 배치는 다시 계산

### YOLO26m 학습 중단 확인 (2026-10-22)

- 2026-10-21 14시 무렵 20/30 epoch의 24%(212/849 batch)에서 로그가 끊기고 프로세스 종료. 학습 로그에 예외/OOM 기록 없음. 시스템 부팅 시각이 10-21 14:13으로 기록되어 있으나 종료 원인은 확정하지 않음
- 저장 완료는 19 epoch(epoch18.pt, last.pt 10-21 13:52). 기존 resume 경로로 20 epoch부터 재개 가능. 사용자 판단으로 재개는 보류(추후 진행)
- 학습 중 AI-Hub Validation 수치만 있으며 세 Validation 평균 선택·Test·CPU 속도 비교는 미실행

<!-- PERSON_WBF_INT8_V1_START -->
## 사람 WBF 결합 (기존 11s + COCO 11s, OpenVINO INT8)

> 2026-10-21~22. 재학습 없음. 기존 epoch22와 COCO yolo11s를 그대로 쓰고 사람 박스만 결합.

### 배경과 방법

- 10-16 사람 하이브리드(사람은 COCO만 사용)는 Addverb 사람 미탐을 줄였지만 오탐이 약 2배로 늘고 AI-Hub/LOCO에서 하락. 두 모델의 사람 박스를 함께 쓰는 결합 방식을 검토
- 결합 알고리즘은 Weighted Boxes Fusion(Solovyev et al., arXiv:1910.13302) 그대로 구현: 점수 순 정렬, 합쳐진 박스와 IoU가 기준 초과 시 같은 물체, 좌표는 점수 가중 평균, 점수는 묶음 평균×min(박스 수, 모델 수)/가중치 합. 각 모델 NMS 이후에 적용(논문 7절 권고와 같음)
- 사람 클래스에만 적용. AMR/cart/forklift/palletjack은 기존 모델 결과 그대로(COCO에 해당 클래스 없음). 결합 입력은 원점수 0.05 이상 박스, 배포 실행과 평가에 같은 값 사용
- 설정은 세 실사 Validation(AI-Hub 201, Addverb 2,069, LOCO 458장)에서 선택: 가중치 기존2:COCO1, IoU 0.55, 최종 conf 0.25. 고정 Test 2,616장은 선택 후 1회만 확인
- 관련 사례: Tseng & Huang(Technologies 2026, 14, 530)은 같은 데이터로 학습한 8개 세대 YOLO를 전 클래스 WBF로 결합(재현율 0.91, 정밀도 0.37). 이번 방식은 현장 특화 모델과 범용 COCO 모델을 사람 클래스에만 결합한 점이 다름

### 결과 (사람, conf0.25, IoU0.5 일대일 매칭, 세 도메인 합계)

| 평가 | 모델 형식 | 단독 오탐/미탐 | WBF 오탐/미탐 |
|---|---|---:|---:|
| Validation | PT FP32 | 321 / 182 | 298 / 125 |
| Validation | OpenVINO INT8 | 335 / 176 | 306 / 124 |
| Test | PT FP32 | 420 / 427 | 374 / 265 |
| Test | OpenVINO INT8 | 415 / 390 | 379 / 256 |

- Test(INT8) 도메인별 P/R, 단독→WBF: AI-Hub 0.672/0.672→0.759/0.688, Addverb 0.657/0.680→0.704/0.822, LOCO 0.808/0.785→0.874/0.771. LOCO 재현율은 사람 약 4명 감소, 대신 LOCO 오탐 감소
- Test(PT) 사람 AP50: AI-Hub 0.705→0.726, Addverb 0.609→0.776, LOCO 0.834→0.877
- 이전 하이브리드(사람 COCO만) Test(INT8)는 오탐 865/미탐 219로, WBF는 미탐 감소 폭이 비슷하면서 오탐이 절반 이하
- 단독 모델의 사람 임계값만 낮추는 방법(Validation 0.25→0.15)은 미탐 −24, 오탐 +93으로 채택하지 않음
- 사람 외 4종 결과는 모든 방식에서 동일함을 확인

### INT8 변환과 속도

- COCO yolo11s를 FP32 IR→NNCF INT8로 변환. 기존 epoch22 INT8과 같은 보정 1,000장·같은 순서, 평가용 5,344장과 경로/내용 중복 0건, FakeQuantize 101개. 산출물 artifacts/openvino_int8_coco_person_v1
- 개발 PC CPU, 고정 실사 150장×3회: 단독 INT8 25.13ms(39.8FPS), 사람 COCO 대체 52.64ms(19.0FPS), WBF 52.82ms(18.9FPS). WBF 계산 자체는 약 0.2ms이며 증가분은 모델 1개 추가 비용
- 같은 단독 INT8이 10-15 측정(16.5ms)보다 느림. 측정 중 다른 python 프로세스는 없었으나 도구 실행용 PowerShell 1개가 CPU 1코어를 사용 중이었음. 절대값보다 두 방식의 비율(약 2.1배)로 해석. 실제 IPC 속도는 미측정

### 실행 프로그램과 검증

- Windows 단독 테스트: artifacts/AMR_INT8_WBF_Hybrid_Test(바탕화면 복사본). --baseline/--coco-only 비교, 화면에 person[FT+COCO]/[FT]/[COCO] 출처 표시. Test 이미지 60장에서 평가 결과와 박스 좌표까지 동일(차이 0)
- IPC용 ROS2 전달본: artifacts/AMR_IPC_INT8_WBF_Test. person_fusion:=wbf(기본)/off, 결과 메시지 규격 변경 없음, 화면/캡처에만 출처 표시. 별도 워크스페이스 ~/amr_vision_int8_wbf_ws
- WSL 검증: colcon 빌드 통과, Linux에서 WBF 결과가 Windows 평가와 동일(30장, 차이 0). 실물 Gemini 결과 60프레임 수신, 처리 평균 84ms(최대 233ms, 26m 학습과 CPU 공유 상태)
- VLM과 카메라 공유: 카메라는 VLM의 vlm_bridge camera.launch.py 하나만 열고 amr은 /camera/* 구독. ROS domain 61. WSL 동시 실측 카메라 30Hz, /amr/vision/objects 17Hz. 카메라 설정 변경은 VLM launch/vlm.launch.py의 CAMERA_ARGS에서만
- WSL 시험 중 확인된 문제: Orbbec 드라이버 종료 시 SIGSEGV(exit 139) 후 /dev/shm/orbbec_device_lock 잔존 시 다음 실행 정지, WSL 재시작 시 usbipd 연결 해제, "오래되거나 미래 시각의 RGB 프레임" 약 32초 간격 발생(WSL 시계 보정 추정). IPC에서 재확인 필요

### 판단

- 2026-10-22 사용자가 실시간 프로그램 확인 후 사람 WBF 통합 모델을 사용해도 된다고 판단
- 남은 확인: 실제 IPC에서 FPS·발열·장시간 안정성, 카메라 재시작 동작, 시계 경고 여부. 고정 Test 반복 사용 한계와 현장 정답 데이터 부재는 유지
- 상세: reports/person_fusion_v1(_test, _int8, _int8_test)/결과.txt, reports/person_hybrid_int8_speed_v1/speed.json, reports/ipc_int8_wbf_wsl_check_v1
<!-- PERSON_WBF_INT8_V1_END -->
