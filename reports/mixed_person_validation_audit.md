# Addverb Validation person 짝지은 예측 감사

- 이미지 2,069장, person 정답 856박스, person 포함 원본 촬영 키 292개
- 비교 모델: 실사 단독 25 epoch / 실사+합성 동시혼합 23 epoch
- 원본 이미지·라벨·가중치는 읽기 전용. 아래 TP/FP/FN은 IoU 0.5·고정 confidence 진단값

## 공식 Validation person 점수

| 모델 | Precision | Recall | mAP@50 | mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| direct | 0.7820 | 0.9346 | 0.9029 | 0.6004 |
| mixed | 0.8111 | 0.8827 | 0.8966 | 0.6245 |

## 고정 confidence 진단

| confidence | 모델 | TP | FP | FN | Precision | Recall |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 0.001 | direct | 816 | 2838 | 40 | 0.223 | 0.953 |
| 0.001 | mixed | 815 | 2748 | 41 | 0.229 | 0.952 |
| 0.01 | direct | 815 | 775 | 41 | 0.513 | 0.952 |
| 0.01 | mixed | 807 | 847 | 49 | 0.488 | 0.943 |
| 0.05 | direct | 813 | 431 | 43 | 0.654 | 0.950 |
| 0.05 | mixed | 800 | 471 | 56 | 0.629 | 0.935 |
| 0.1 | direct | 811 | 370 | 45 | 0.687 | 0.947 |
| 0.1 | mixed | 783 | 369 | 73 | 0.680 | 0.915 |
| 0.25 | direct | 809 | 294 | 47 | 0.733 | 0.945 |
| 0.25 | mixed | 768 | 280 | 88 | 0.733 | 0.897 |
| 0.5 | direct | 788 | 208 | 68 | 0.791 | 0.921 |
| 0.5 | mixed | 755 | 167 | 101 | 0.819 | 0.882 |

## confidence 0.25에서 같은 정답 박스의 결과

| 구분 | 정답 박스 | 서로 다른 원본 촬영 키 |
| --- | ---: | ---: |
| both_tp | 765 | 279 |
| direct_only_tp | 44 | 11 |
| mixed_only_tp | 3 | 3 |
| both_miss | 44 | 8 |

실사 단독만 검출한 person 정답의 혼합 모델 후보 상태:

- same_class_low_confidence: 28박스 / 원본 촬영 키 10개
- other_class_confusion: 0박스 / 원본 촬영 키 0개
- person_localization: 15박스 / 원본 촬영 키 4개
- no_useful_prediction: 1박스 / 원본 촬영 키 1개

## 객체 크기

| 구분 | 면적 <1% | 1–5% | ≥5% |
| --- | ---: | ---: | ---: |
| both_tp | 7 | 424 | 334 |
| direct_only_tp | 0 | 44 | 0 |
| mixed_only_tp | 0 | 3 | 0 |
| both_miss | 30 | 14 | 0 |

## 해석 제한

- Addverb 색상·밝기 변형 때문에 박스 수는 독립 장면 수보다 클 수 있다. 원본 촬영 키 수도 함께 본다.
- 기존 라벨에 빠진 사람이 있으면 FP는 실제 오탐보다 크게 집계된다. 예시 이미지를 사람 눈으로 확인해야 한다.
- 후보 상태 분류는 왜 놓쳤는지의 단서이며 합성 데이터가 원인이라는 인과 결론은 아니다.
- confidence를 낮춰 TP가 늘어도 FP가 함께 늘 수 있으므로 운영 임계값은 Validation에서 별도로 선택한다.

박스별 상세: `C:\Users\RND-001\prj\amr_detection\reports\mixed_person_validation_audit\gt_comparison.csv`
