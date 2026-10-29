# LOCO person·cart CVAT 검수 패키지

> 자동 후보는 정답이 아니며 모든 이미지는 CVAT 사람 검수 필요

## 선별 결과

- 전체 후보 이미지: 5,593장
- person/cart 양성 후보 이미지: 1,543장
- 10초 구간·클래스별 대표 + 음성 감사 표본: 1,295장
- 후보 없는 장면 감사 표본: 150장
- DINO 단독 후보 포함: 34장
- 기존 split 유지: Train 858 / Validation 207 / Test 230
- CVAT 패키지: 3개, 패키지당 최대 500장

## 검수 기준

- person: 서 있거나 걷는 사람뿐 아니라 지게차 탑승자도 별도 person 박스로 표시
- cart: 바퀴가 달린 카트·롤 케이지·이동식 선반만 표시
- cart 제외: 고정 선반, 바퀴 없는 stillage, 플라스틱 상자, palletjack
- 기존 forklift·palletjack 박스도 누락·위치 오류가 있으면 수정
- 틀린 자동 박스 삭제, 누락된 person/cart 직접 추가

## CVAT 자동 등록 결과

- Task #5 `LOCO Person Cart Review Batch 01 (500)`: 이미지 500장, 후보 박스 1,082개, Job 5개
- Task #6 `LOCO Person Cart Review Batch 02 (500)`: 이미지 500장, 후보 박스 1,058개, Job 5개
- Task #7 `LOCO Person Cart Review Batch 03 (295)`: 이미지 295장, 후보 박스 728개, Job 3개
- 전체: 이미지 1,295장, 후보 박스 2,868개, 100장 단위 Job 13개
- 클래스: `AMR`, `cart`, `forklift`, `palletjack`, `person`
- 기존 Task #1~#4의 이름과 이미지 수가 그대로 유지됨을 확인
- 브라우저 업로드 없이 로컬 CVAT 내부 API와 공유 데이터 경로로 등록
- 재실행 시 같은 이름의 Task를 중복 생성하지 않는 등록 스크립트 사용

검수 완료 후 각 Task를 Ultralytics YOLO Detection 1.0으로 export한다. 제공된 YOLO 1.1 ZIP을
추가로 import하면 박스가 중복되므로 사용하지 않는다.
