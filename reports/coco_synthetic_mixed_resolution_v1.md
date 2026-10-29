# 실사+합성 혼합 YOLO11s: 입력 640 vs 960

## 조건

- 같은 27,165회 Train 노출, COCO 초기 가중치, 30 epoch, seed42, 증강, 실사 Validation/Test 분할 사용
- 960 학습은 GPU 메모리 때문에 batch16, 기존 640 학습은 batch32. Ultralytics nbs64 축적으로 정상 구간 유효 배치는 둘 다 약 64
- 물리 배치와 워밍업 세부 동작은 같지 않으므로 해상도만 단독 변경한 완전한 통제 실험은 아님
- 640 모델: 앞선 세 실사 Validation에서 선택한 epoch23 유지. 960 모델: 이번 960 Validation 평균으로 epoch 선택
- 960 선택 epoch: 18
- Addverb 원본은 640x640이므로 960 입력은 확대 보간. LOCO 1920x1080, AI-Hub 3840x2160, 합성 1280x800은 원본 세부정보 활용 가능

## 고정 실사 Test

| 데이터셋 | 640 학습/640 추론 mAP@50 | 640 학습/960 추론 | 960 학습/960 추론 | 960 학습/960 추론 mAP@50-95 |
| --- | ---: | ---: | ---: | ---: |
| aihub | 0.6818 | 0.6576 | 0.6846 | 0.4207 |
| addverb | 0.6645 | 0.6981 | 0.6324 | 0.3016 |
| loco | 0.7099 | 0.7093 | 0.7130 | 0.4104 |

## 클래스별 Test mAP@50

| 데이터셋 | 클래스 | 640/640 | 640/960 | 960/960 |
| --- | --- | ---: | ---: | ---: |
| aihub | cart | 0.5194 | 0.5659 | 0.5466 |
| aihub | forklift | 0.8548 | 0.7950 | 0.8402 |
| aihub | palletjack | 0.6588 | 0.6529 | 0.6390 |
| aihub | person | 0.6942 | 0.6164 | 0.7125 |
| addverb | AMR | 0.4770 | 0.3842 | 0.2553 |
| addverb | cart | 0.5494 | 0.7440 | 0.5432 |
| addverb | forklift | 0.8887 | 0.8846 | 0.8501 |
| addverb | palletjack | 0.8439 | 0.8502 | 0.8210 |
| addverb | person | 0.5635 | 0.6278 | 0.6923 |
| loco | cart | 0.6868 | 0.7019 | 0.6905 |
| loco | forklift | 0.7064 | 0.6746 | 0.7044 |
| loco | palletjack | 0.6151 | 0.6202 | 0.5939 |
| loco | person | 0.8312 | 0.8403 | 0.8632 |

## 해석 제한

- 이미 반복 확인한 고정 Test이므로 작은 점수 차이를 일반화 개선으로 단정하지 않는다. Test로 모델/임계값을 다시 선택하지 않는다.
- Addverb Test의 person 정답은 한 60초 촬영 구간에 편중돼 있다. 작은 person 성능은 촬영 묶음 단위로 별도 해석한다.
- 큰 입력은 추론 속도·GPU 메모리 비용도 늘린다. 현장 AMR 배포 가능 여부는 목표 장치에서 별도 측정해야 한다.

- 960 학습 run: `C:\Users\RND-001\prj\amr_detection\runs\coco_synthetic_mixed_resolution_v1\yolo11s_coco_mixed960_30`
- 선택/평가 JSON: `C:\Users\RND-001\prj\amr_detection\runs\coco_synthetic_mixed_resolution_v1\yolo11s_coco_mixed960_30\fair_summary.json`
