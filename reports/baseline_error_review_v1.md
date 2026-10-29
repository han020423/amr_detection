# 640 기준 모델 오류 중심 Train 검수 후보

- 기준 모델: `C:\Users\RND-001\prj\amr_detection\runs\coco_synthetic_mixed_v1\yolo11s_coco_real_synthetic30\weights\epoch22.pt`
- 실사 Train 고유 이미지 21,251장만 추론; 합성/Validation/Test는 미사용
- 목표 300장: AMR/cart/person 각 90장 + 모델·정답 모두 비어 있는 음성 감사 30장
- 실제 선별: AMR 59장, cart 90장, person 90장, 기타 장면 감사 61장
- 실제 후보 유형: 미탐 141장, 높은 신뢰도 불일치 34장, 낮은 신뢰도 양성 49장, 불확실한 예측 15장, 음성 감사 30장, 다양한 장면 감사 31장
- 불일치 후보가 부족한 클래스는 낮은 신뢰도 양성·불확실한 예측·다양한 장면 감사로 보충
- AMR은 서로 다른 촬영 묶음이 부족해 90장을 강제하지 않고 나머지를 장면 감사로 보충
- 같은 Addverb 원본 변형 및 5초 안팎의 연속 촬영 장면은 클래스마다 최대 1장
- 모델과 기존 라벨의 불일치는 오류 *후보*이며 자동으로 정답을 변경하지 않음
- CVAT에서는 기존 박스를 검수 초안으로 불러와 맞는 것 유지, 오탐 삭제, 클래스·위치 수정, 누락 추가
- 검수본 export 전까지 학습 데이터·모델 재학습 금지
- 로컬 CVAT Task 14 `Baseline 640 Error Review V1 (300)` 등록 완료: 이미지 300장, 기존 박스 초안 884개, Job 3개

## 검수 후보 분포

| 출처 | 대상 | 구분 | 이미지 |
| --- | --- | --- | ---: |
| addverb | AMR | false_positive | 10 |
| addverb | AMR | hard_positive | 35 |
| addverb | AMR | miss | 2 |
| addverb | AMR | uncertain_prediction | 6 |
| addverb | cart | false_positive | 2 |
| addverb | cart | hard_positive | 14 |
| addverb | cart | miss | 2 |
| addverb | cart | uncertain_prediction | 4 |
| addverb | negative_audit | coverage_audit | 22 |
| addverb | negative_audit | negative_audit | 10 |
| addverb | person | false_positive | 21 |
| addverb | person | miss | 14 |
| aihub | AMR | uncertain_prediction | 1 |
| aihub | cart | miss | 15 |
| aihub | negative_audit | coverage_audit | 3 |
| aihub | negative_audit | negative_audit | 10 |
| aihub | person | miss | 20 |
| loco | AMR | false_positive | 1 |
| loco | AMR | uncertain_prediction | 4 |
| loco | cart | miss | 53 |
| loco | negative_audit | coverage_audit | 6 |
| loco | negative_audit | negative_audit | 10 |
| loco | person | miss | 35 |

## 산출물

- 이미지 ZIP: `C:\Users\RND-001\prj\amr_detection\data\processed\cvat_baseline_error_review_v1\images.zip`
- CVAT COCO 1.0 기존 라벨 초안: `C:\Users\RND-001\prj\amr_detection\data\processed\cvat_baseline_error_review_v1\annotations_coco.json`
- 원본 대응표: `C:\Users\RND-001\prj\amr_detection\data\processed\cvat_baseline_error_review_v1\mapping.csv`
- 빠른 시각 감사: `C:\Users\RND-001\prj\amr_detection\data\processed\cvat_baseline_error_review_v1\preview_AMR.jpg`, `preview_cart.jpg`, `preview_person.jpg`

## 해석 주의

- 학습 이미지에 대해 같은 모델을 추론했으므로 여기서 계산한 오류 개수는 독립 성능 지표가 아님
- 원본 라벨 누락과 실제 모델 오탐을 자동으로 구별하지 못함
- Addverb 원본 변형·LOCO 연속 프레임의 독립성은 5초 근사값이며 실제 장면 차이는 사람이 확인해야 함
