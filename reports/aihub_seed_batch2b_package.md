# AI-Hub 다음 100장 검수 패키지

> 생성: 2026-09-15  
> 상태: 2026-09-15 사람 검수 및 YOLO 결과 회수 완료

## 후보 생성 방식

- 주 후보: 검수 확정본 250장으로 적응한 Seed v3 YOLO11s
- 자동 보존: 의미가 같은 AI-Hub 원본 `person` annotation
- 보조 후보: train-only visual prompt로 평가한 YOLOE-26S의 `person`만 사용
- Grounding DINO·SAM 미사용
- YOLOE의 cart·forklift·pallet·palletjack 예측은 고정 test 결과가 낮아 제외

## 패키지 통계

- 이미지/라벨: 100/100장
- 전체 후보: 393개
- 후보 없는 이미지: 29장
- 클래스별: cart 22, forklift 8, pallet 319, palletjack 3, person 41
- 출처별: Seed v3 360, 기존 AI-Hub person 23, YOLOE person 10
- 이미지 ZIP과 YOLO annotation ZIP CRC 검사 통과

모든 박스는 CVAT에서 유지·삭제·클래스 변경·위치 수정·누락 추가를 거쳐야 하며,
검수 전에는 학습 정답으로 사용하지 않는다.

## 검수 완료 결과

- 최종 박스: 379개
- 그대로 승인 317개, 박스 수정 13개, 클래스 변경 1개
- 후보 삭제 62개, 누락 추가 48개
- strict precision/recall: 0.840/0.871
- 클래스별: cart 36, forklift 10, pallet 300, palletjack 1, person 32
- AMR·ladder 양성 객체 없음
- 확정본: `data/processed/cvat_aihub_seed_batch2b/aihub_seed_batch2b_reviewed_100.zip`
- 상세 비교: `reports/aihub_seed_batch2b_review.md`
