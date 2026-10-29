# AI-Hub Active Learning Batch 1 선별 및 CVAT 등록

> 완료: 2026-09-15  
> 상태: CVAT 사람 검수 대기, 학습 미사용

## 선별 방법

- 전체 미검수 후보 31,970장에서 600장만 선별
- 기존 Seed v5의 시퀀스 split을 유지해 train 400장, validation 100장, test 100장 구성
- 54개 시퀀스를 모두 포함하고 시퀀스당 9~13장으로 장소 편중 제한
- 같은 시퀀스에서 최소 225 frame(약 5초) 간격 적용, 간격 위반 0건
- confidence high 40%, medium 30%, low 30%를 목표로 쉬운 후보와 경계 후보를 함께 포함
- 이미지당 후보 박스가 20개를 초과하는 과밀 장면 제외
- 기존 검수 450장 및 선별 이미지 사이 중복 0건

## 이미지 구성

| 분할 | 희소 클래스 | person | pallet 제한 | 빈 후보 | 합계 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Train | 200 | 67 | 66 | 67 | 400 |
| Validation | 50 | 16 | 17 | 17 | 100 |
| Test | 50 | 17 | 17 | 16 | 100 |
| 합계 | 300 | 100 | 100 | 100 | 600 |

희소 클래스 300장은 AMR 후보 6장 전부, cart 중심 100장, forklift 중심 97장,
palletjack 중심 97장이다. person은 원본 AI-Hub person 포함 49장과 모델만 찾은
person 51장을 섞었다. 빈 후보 100장은 모델의 Missing Annotation을 찾기 위해
전체 화면을 확인한다.

## 패키지 후보 분포

| 클래스 | 후보 박스 |
| --- | ---: |
| AMR | 6 |
| cart | 239 |
| forklift | 138 |
| pallet | 1,845 |
| palletjack | 120 |
| person | 375 |
| 전체 | 2,723 |

이미지 기준으로 pallet 전용 묶음을 100장으로 제한했지만 다른 물류장비와 함께
나온 pallet도 있어 박스 수에서는 여전히 67.8%를 차지한다. 검수 완료 후 학습
sampling과 class weight에서 추가 조정해야 한다.

## CVAT 등록 결과

- 로컬 CVAT Task #3: `AIHub Active Batch1 Review 600`
- 이미지 600장 등록
- Segment size 100으로 Job #3~#8, 총 6개 Job 생성
- COCO 1.0 후보 annotation 2,723개 가져오기 완료
- 첫 Job의 3번째 프레임에서 CVAT Items 14개와 mapping 후보 14개 일치 확인
- 클래스: `AMR`, `cart`, `forklift`, `pallet`, `palletjack`, `person`
- 모든 후보는 사람 검수 전이며 Ground Truth가 아님

## 결과 위치

- 패키지: `data/processed/cvat_aihub_active_batch1_600`
- 선별 목록: `data/processed/cvat_aihub_active_batch1_600/selection_manifest.csv`
- CVAT 대응표: `data/processed/cvat_aihub_active_batch1_600/aihub_active_batch1_mapping.csv`
- 이미지 ZIP: `data/processed/cvat_aihub_active_batch1_600/aihub_active_batch1_images_600.zip`
- 후보 COCO: `data/processed/cvat_aihub_active_batch1_600/aihub_active_batch1_annotations_coco.json`

## 사용자 검수 후

6개 Job을 모두 검수하고 Task 전체를 `Ultralytics YOLO Detection 1.0`으로
export한다. Export 결과를 기존 후보나 원본 폴더에 덮어쓰지 않고 같은 패키지
폴더에 별도 파일로 저장한 뒤, 후보 승인·삭제·누락 추가 통계를 계산한다.

## 검수 완료 결과

> 2026-09-16, Task #3 Job #3~#8 전체 completed 확인

- 검수 이미지: 600장
- 최초 후보: 2,723개
- 최종 확정 박스: 2,018개
- 그대로 승인 1,624개, 박스 수정 116개, 클래스 변경 21개
- 후보 삭제 962개, 사람이 누락 추가 257개
- 후보 strict precision 0.639, strict recall 0.862
- 최종 클래스: AMR 0, cart 233, forklift 82, pallet 1,404,
  palletjack 55, person 244개
- 이 묶음은 YOLOE 혼합 적용 전에 생성됐으며, YOLOE 보완은 다음 자동 라벨
  후보부터 사용
- 검수 export: `data/processed/cvat_exports/aihub_active_batch1_reviewed_600.zip`
- 상세 비교: `reports/aihub_active_batch1_600_review.md`
