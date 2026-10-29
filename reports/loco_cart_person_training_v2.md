# LOCO cart·person 전용 YOLO11s 학습

> 완료: 2026-09-18T16:36:39+09:00

## 데이터 구성

| split | 이미지 | 빈 라벨 | cart | person |
| --- | ---: | ---: | ---: | ---: |
| train | 3,962 | 2,521 | 3,017 | 1,221 |
| valid | 207 | 60 | 223 | 168 |
| test | 230 | 80 | 177 | 221 |

- 기존 LOCO 촬영 그룹 split 유지, split 간 이미지 중복 0건
- forklift·palletjack만 있는 이미지는 cart/person 오탐 억제용 배경으로 유지
- 원본 이미지 및 기존 annotation 수정 없음

## 평가 결과

| 평가 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| Validation | 0.7757 | 0.7272 | 0.7815 | 0.4814 |
| Test | 0.7214 | 0.6916 | 0.7073 | 0.4389 |

### Test 클래스별 결과

| 클래스 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| cart | 0.5329 | 0.6058 | 0.5431 | 0.3229 |
| person | 0.9100 | 0.7774 | 0.8714 | 0.5549 |

## 활용 제한

- 이 모델의 출력은 남은 LOCO의 검수 후보이며 사람 검수 전 정답이 아님
- 기존 수동 검수 Test 230장은 학습 및 checkpoint 선택에서 제외
- best weight: `C:\Users\RND-001\prj\amr_detection\runs\loco_cart_person\yolo11s_loco_cart_person_v2\weights\best.pt`
