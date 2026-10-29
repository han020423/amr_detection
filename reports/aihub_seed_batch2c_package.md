# AI-Hub Seed Batch2C 검수 완료

## 검수 데이터

- CVAT Task #2 `AIHub Seed Batch2C Review 100`
- 검수 이미지: 100장
- 후보 박스: 355개
- 최종 확정 박스: 319개
- 확정 클래스: cart 34, forklift 6, pallet 234, palletjack 4, person 41
- AMR·ladder 확정 객체 없음

## 후보 품질

- 그대로 승인 284개, 박스 수정 9개, 클래스 변경 1개
- 후보 삭제 61개, 누락 추가 25개
- strict precision/recall: 0.825/0.918
- pallet 후보 precision 0.896
- cart·forklift·palletjack 후보는 클래스별 precision이 낮아 계속 사람 확인 필요

## 저장 위치

- 검수 원본 COCO ZIP: `data/processed/cvat_aihub_seed_batch2c/aihub_seed_batch2c_reviewed_100.zip`
- 검수 원본 YOLO 1.1 ZIP: `data/processed/cvat_aihub_seed_batch2c/aihub_seed_batch2c_reviewed_yolo11.zip`
- 상세 비교: `reports/aihub_seed_batch2c_review.md`
- Seed v5 데이터: `data/processed/aihub_seed_v5`
- Seed v5 학습 결과: `reports/e6_aihub_seed_v5_report.md`

> CVAT의 `YOLO 1.1`은 Darknet 구조이지만 분석·학습 준비 코드가 실제 ZIP
> 구조를 확인해 처리하도록 보완했다. 두 원본 export ZIP은 수정하지 않았다.
