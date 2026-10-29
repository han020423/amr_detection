# E5 AI-Hub 단독 학습 결과

## 학습 조건

- 모델: YOLO11s, 입력 640, batch 32
- Train/Validation/Test: 25,158 / 3,606 / 3,656장
- 최대 epoch: 30, 최고 epoch: 17
- 클래스: door, fixed_object, moving_object, person
- 분할: 이미지 랜덤이 아닌 주행 시퀀스 단위

## 전체 성능

| 평가셋 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| Validation | 0.7010 | 0.5898 | 0.6265 | 0.4455 |
| Test | 0.5126 | 0.4663 | 0.4455 | 0.3143 |

## Test 클래스별 성능

| 클래스 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| door | 0.6034 | 0.3711 | 0.4146 | 0.2939 |
| fixed_object | 0.6579 | 0.5995 | 0.6277 | 0.4398 |
| moving_object | 0.1039 | 0.2623 | 0.0648 | 0.0351 |
| person | 0.6851 | 0.6324 | 0.6751 | 0.4884 |

## 해석 시 주의사항

- Validation-Test mAP@50 차이: +0.1809
- fixed_object가 전체 bbox의 약 92%이므로 전체 평균만으로 데이터 품질을 판단하면 안 됨
- moving_object는 지게차·운반 장비·박스가 섞인 coarse class임
- 이 결과는 AI-Hub 원본 taxonomy의 학습 가능성 평가이며 프로젝트 통합 클래스 성능이 아님
