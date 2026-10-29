# LOCO 전체 재라벨링 대기 풀

> 학습 데이터가 아닌 사람 검수용 풀, 원본 수정 없음

## 구성 결과

- 실제 LOCO 이미지: 5,593장 전부 포함
- COCO JSON 등록 이미지: 5,097장
- JSON 미등록 이미지: 496장
- 검수 상태: 전체 5,593장 `needs_review`
- 이미지 연결: hardlink 5,593장, copy 0장
- 최종 6-class로 보존한 기존 후보 bbox: 123,870개
- 의미 불일치로 후보에서 제외한 bbox: 27,558개
- 후보 bbox가 없는 이미지: 625장(미등록 496장 포함)

## LOCO 원본 클래스별 처리

| 원본 클래스 | 원본 bbox | 6-class 후보 처리 |
| --- | ---: | --- |
| small_load_carrier | 22,151 | 자동 매핑 안 함 |
| forklift | 598 | forklift |
| pallet | 120,445 | pallet |
| stillage | 5,407 | 자동 매핑 안 함 |
| pallet_truck | 2,827 | palletjack |

## 사용 주의

- 이 폴더를 YOLO 학습 data.yaml에 직접 연결하지 않음
- candidate label은 기존 LOCO annotation을 옮긴 검수 시작점이며 확정 정답이 아님
- 특히 person, AMR, cart 누락 여부를 모든 이미지에서 사람 검수해야 함
- JSON 미등록 496장은 빈 후보에서 시작하므로 처음부터 전체 객체를 확인해야 함
- 검수 완료 후 촬영 시퀀스 단위로 train/validation/test를 나누어야 함
