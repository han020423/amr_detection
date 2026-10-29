# LOCO cart·person 전용 YOLO11s 학습

> 완료: 2026-09-18T09:38:16+09:00

## 데이터 구성

| split | 이미지 | 빈 라벨 | cart | person |
| --- | ---: | ---: | ---: | ---: |
| train | 858 | 270 | 834 | 635 |
| valid | 207 | 60 | 223 | 168 |
| test | 230 | 80 | 177 | 221 |

- 기존 LOCO 촬영 그룹 split 유지, split 간 이미지 중복 0건
- forklift·palletjack만 있는 이미지는 cart/person 오탐 억제용 배경으로 유지
- 원본 이미지 및 기존 annotation 수정 없음

## 평가 결과

| 평가 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| Validation | 0.7179 | 0.6979 | 0.7356 | 0.4568 |
| Test | 0.7529 | 0.6394 | 0.6736 | 0.4277 |

### Test 클래스별 결과

| 클래스 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| cart | 0.6176 | 0.5141 | 0.4962 | 0.2825 |
| person | 0.8883 | 0.7647 | 0.8511 | 0.5729 |

## 활용 제한

- 이 모델의 출력은 남은 LOCO의 검수 후보이며 사람 검수 전 정답이 아님
- 기존 수동 검수 Test 230장은 학습 및 checkpoint 선택에서 제외
- best weight: `C:\Users\RND-001\prj\amr_detection\runs\loco_cart_person\yolo11s_loco_cart_person_v1\weights\best.pt`
