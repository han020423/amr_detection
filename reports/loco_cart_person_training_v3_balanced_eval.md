# LOCO cart·person 전용 YOLO11s 학습

> 완료: 2026-09-18T16:56:25+09:00

## 데이터 구성

| split | 이미지 | 빈 라벨 | cart | person |
| --- | ---: | ---: | ---: | ---: |
| train | 3,962 | 2,521 | 3,017 | 1,221 |
| valid | 133 | 45 | 109 | 102 |
| test | 105 | 43 | 71 | 96 |

- 기존 LOCO 촬영 그룹 split 유지, split 간 이미지 중복 0건
- forklift·palletjack만 있는 이미지는 cart/person 오탐 억제용 배경으로 유지
- 원본 이미지 및 기존 annotation 수정 없음

## 평가 결과

| 평가 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| Validation | 0.7417 | 0.7321 | 0.7687 | 0.4902 |
| Test | 0.6914 | 0.7188 | 0.6831 | 0.4321 |

### Test 클래스별 결과

| 클래스 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| cart | 0.4831 | 0.6901 | 0.5296 | 0.3237 |
| person | 0.8997 | 0.7474 | 0.8367 | 0.5406 |

## 활용 제한

- 이 모델의 출력은 남은 LOCO의 검수 후보이며 사람 검수 전 정답이 아님
- 수동 검수 Test 105장은 학습 및 checkpoint 선택에서 제외
- best weight: `C:\Users\RND-001\prj\amr_detection\runs\loco_cart_person\yolo11s_loco_cart_person_v3_balanced_eval\weights\best.pt`
