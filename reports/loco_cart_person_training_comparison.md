# LOCO cart·person 전용 모델 비교

동일한 수동 검수 Validation 207장과 Test 230장으로 비교했다.

## Test 전체 성능

| 모델 | Train 이미지 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| v1 | 858 | 0.7529 | 0.6394 | 0.6736 | 0.4277 |
| v2 | 3,962 | 0.7214 | 0.6916 | 0.7073 | 0.4389 |
| 증감 | +3,104 | -0.0315 | +0.0522 | +0.0336 | +0.0112 |

## Test 클래스별 변화

| 클래스 | 지표 | v1 | v2 | 증감 |
| --- | --- | ---: | ---: | ---: |
| cart | Precision | 0.6176 | 0.5329 | -0.0847 |
| cart | Recall | 0.5141 | 0.6058 | +0.0917 |
| cart | mAP@50 | 0.4962 | 0.5431 | +0.0469 |
| person | Precision | 0.8883 | 0.9100 | +0.0217 |
| person | Recall | 0.7647 | 0.7774 | +0.0127 |
| person | mAP@50 | 0.8511 | 0.8714 | +0.0204 |

## 판단

- 전체 mAP@50과 Recall이 상승해 확장 데이터의 효과가 확인됨
- cart는 놓치는 객체가 감소했지만 오탐이 늘어 Precision이 하락함
- person은 Precision·Recall·mAP@50이 모두 개선됨
- v2를 다음 LOCO cart/person 자동 후보 생성 모델로 사용함
- 범용 5-class 최종 모델과는 별도인 LOCO 전용 2-class 모델임

- v1: `runs/loco_cart_person/yolo11s_loco_cart_person_v1/weights/best.pt`
- v2: `runs/loco_cart_person/yolo11s_loco_cart_person_v2/weights/best.pt`
