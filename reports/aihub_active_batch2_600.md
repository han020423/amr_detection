# AI-Hub Active Learning Batch 2 600장 준비 결과

> 2026-09-16, Seed v2 + YOLOE 혼합 후보, 사람 검수 전

## 전체 후보 생성

- 대상: 기존 Seed 검수 450장을 제외한 AI-Hub 31,970장
- 후보 박스: 253,927개
- Seed v2 후보: 241,945개
- YOLOE 단독 보완 후보: 6,390개
- 보존한 AI-Hub 원본 person: 5,592개
- YOLOE 사용 클래스: cart, forklift, person
- 모든 후보는 `needs_review`이며 검수 전 학습 정답으로 사용하지 않음

## Batch 2 선별

- 최종 선별: 600장, 후보 박스 3,125개
- split: Train 400장, Validation 100장, Test 100장
- 목적별: 희소 클래스 300장, person 100장, pallet 제한 표본 100장, 빈 후보 100장
- 이전 Batch 1 검수 이미지 600장 제외
- 이전 Batch 1과 정확한 원본 이미지 중복 0건
- 같은 시퀀스 225 frame 미만 인접 장면 중복 0건
- 새 묶음 내부 고유 원본 이미지 600장

## 클래스별 검수 전 후보

| 클래스 | 후보 수 |
| --- | ---: |
| AMR | 5 |
| cart | 381 |
| forklift | 132 |
| pallet | 2,053 |
| palletjack | 134 |
| person | 420 |

AMR 후보는 모델 신뢰도가 낮아 실제 AMR 정답을 의미하지 않는다. 검수에서는
후보가 없는 이미지도 화면 전체를 확인하고, 오탐 삭제·누락 추가·클래스 및 박스
수정을 수행해야 한다.

## CVAT 패키지

- 경로: `data/processed/cvat_aihub_active_batch2_600`
- 이미지: `aihub_active_batch2_images_600.zip`
- 권장 annotation: `aihub_active_batch2_annotations_coco.json`
- Task 이름: `AIHub Active Batch2 Review 600`
- 권장 segment size: 100장, 총 6개 Job
- 로컬 CVAT Task #4 생성 및 이미지 600장 등록 완료
- Job #9~#14 생성 완료, 각 100장
- COCO 1.0 annotation 3,125개 등록 완료
- CVAT 데이터베이스 shape 수 3,125개와 패키지 후보 수 일치
- Job #9 첫 이미지에서 예상 cart 후보 1개와 화면 `Items: 1` 일치 확인
