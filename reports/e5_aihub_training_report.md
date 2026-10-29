# E5 AI-Hub 단독 학습 결과

## 학습 조건

- 모델: YOLO11s, 입력 640, batch 16
- Train/Validation/Test: 25,158 / 3,606 / 3,656장
- 최대 epoch: 30, 최고 epoch: 16
- 클래스: door, fixed_object, moving_object, person
- 분할: 이미지 랜덤이 아닌 주행 시퀀스 단위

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

## 해석 시 주의사항

- Validation-Test mAP@50 차이: +0.2175
- fixed_object가 전체 bbox의 약 92%이므로 전체 평균만으로 데이터 품질을 판단하면 안 됨
- moving_object는 지게차·운반 장비·박스가 섞인 coarse class임
- 이 결과는 AI-Hub 원본 taxonomy의 학습 가능성 평가이며 프로젝트 통합 클래스 성능이 아님
