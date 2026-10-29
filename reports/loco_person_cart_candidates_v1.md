# LOCO person·cart 혼합 자동 라벨 후보

> 사람 검수 전 `needs_review`, 원본 데이터 수정 없음

## 처리 결과

- 처리 이미지: 5,593장
- person/cart 후보가 있는 이미지: 1,543장
- person/cart 후보가 없는 이미지: 4,050장
- cart 후보: 552개
- person 후보: 1,784개
- 보존한 원본 forklift: 595개
- 보존한 원본 palletjack: 2,827개

## 모델 사용 원칙

- 현재 5-class YOLO11s, YOLOE-26S visual prompt, Grounding DINO의 합집합 사용
- 같은 클래스의 중복 박스만 제거하고 person과 forklift의 실제 겹침은 보존
- LOCO pallet은 최종 클래스에서 제외
- stillage와 small_load_carrier는 cart로 자동 변환하지 않음
- 모든 person·cart 후보는 CVAT에서 사람이 삭제·수정·추가해야 학습 가능
