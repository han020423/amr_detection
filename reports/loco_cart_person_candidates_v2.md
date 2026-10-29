# LOCO cart·person 전용 모델 후보 v2

- 기존 수동 검수 1,295장은 제외
- 재추론 이미지: 4,298장
- cart/person 후보가 있어 검수가 필요한 이미지: 1,543장
- split별 전체: Train 3,104 / Validation 626 / Test 568
- split별 후보: Train 1,153 / Validation 214 / Test 176
- 기존 후보 cart/person: 81 / 470
- 전용 모델 추가 후보 cart/person: 3,179 / 1,139
- 병합 후 후보 cart/person: 3,226 / 1,239
- 고신뢰 자동 채택 후보 이미지: 98장(Train 80장)
- 수동 검수 필요 이미지: 1,445장(Train 1,073장)
- 자동 후보는 정답이 아니며 CVAT 사람 검수 전 학습에 사용하지 않음
- 원본 LOCO 및 기존 후보·검수본 수정 없음
