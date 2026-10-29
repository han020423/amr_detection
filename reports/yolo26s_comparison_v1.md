# YOLO11s–YOLO26s 동일 조건 비교

- 최고 YOLO11s(seed42)를 재사용하고 YOLO26s만 자신의 COCO 가중치에서 새 학습.
- 실사+합성 Train 고유 26,111장, 27,165회 노출. 원본 이미지/라벨 수정 없음.
- 5클래스 AMR/cart/forklift/palletjack/person. 기존 데이터 YAML의 ID 순서 유지.
- 640px, 30 epoch, batch32, seed42, AdamW lr0=0.0005, Mosaic0.5, 마지막 5 epoch Mosaic 해제.
- 실제 기준 args.yaml을 재사용하며 모델/출력 경로만 변경. 내부 dual-head 손실은 구조 차이로 남음.
- 세 실사 Validation mAP@50 동일 가중 평균으로 각 checkpoint 선택 후 고정 Test 평가.
- 기존 YOLO11s는 다시 학습하지 않으며 Test 반복 사용/한 seed 비교의 한계가 있음.
- 기준 args: `C:\Users\RND-001\prj\amr_detection\runs\coco_synthetic_mixed_v1\yolo11s_coco_real_synthetic30\args.yaml`
- 신규 run: `C:\Users\RND-001\prj\amr_detection\runs\yolo26s_comparison_v1\yolo26s_coco_real_synthetic30`

## 고정 실사 Test

| 도메인 | 11s mAP50 | 26s mAP50 | 차이 | 11s Recall | 26s Recall |
| --- | ---: | ---: | ---: | ---: | ---: |
| aihub | 0.6818 | 0.6784 | -0.0034 | 0.6050 | 0.6567 |
| addverb | 0.6645 | 0.6118 | -0.0527 | 0.6681 | 0.6412 |
| loco | 0.7099 | 0.7181 | +0.0082 | 0.6500 | 0.6525 |

| 도메인 | 클래스 | 11s AP50 | 26s AP50 |
| --- | --- | ---: | ---: |
| aihub | cart | 0.5194 | 0.5535 |
| aihub | forklift | 0.8548 | 0.8733 |
| aihub | palletjack | 0.6588 | 0.6169 |
| aihub | person | 0.6942 | 0.6698 |
| addverb | AMR | 0.4770 | 0.2738 |
| addverb | cart | 0.5494 | 0.4677 |
| addverb | forklift | 0.8887 | 0.8873 |
| addverb | palletjack | 0.8439 | 0.8430 |
| addverb | person | 0.5635 | 0.5870 |
| loco | cart | 0.6868 | 0.6639 |
| loco | forklift | 0.7064 | 0.7224 |
| loco | palletjack | 0.6151 | 0.6316 |
| loco | person | 0.8312 | 0.8544 |

- 11s 선택 epoch 23, 26s 선택 epoch 20.
- 26s 선택 가중치: `C:\Users\RND-001\prj\amr_detection\runs\yolo26s_comparison_v1\yolo26s_coco_real_synthetic30\weights\epoch19.pt`

## 동일 PC 추론 속도

- NVIDIA GeForce RTX 5070 Ti, PyTorch FP16, batch1, 640×640, rect=False, conf0.25, iou0.7.
- NMS 기본 추론 경로 사용. 파일 읽기/화면 출력 제외, 전처리/전송/후처리 포함.
- 세 실사 도메인에서 각 50장, 3회 반복. 회차별 30장 워밍업 제외, CUDA 동기화 적용.

| 모델 | GPU forward ms | 전체 평균 ms | 중앙값 ms | P95 ms | 처리율 FPS |
| --- | ---: | ---: | ---: | ---: | ---: |
| yolo11s | 5.433 | 7.468 | 6.831 | 9.666 | 133.9 |
| yolo26s | 6.476 | 8.523 | 7.804 | 10.297 | 117.3 |

- Hailo-10H 실측이 아니며 컴파일·INT8 양자화·실기기 성능은 별도 확인 필요.
- 정확도는 기존 FP32 평가 조건, 속도는 FP16 추론 조건. INT8/FP16 정확도 비교 실험은 아님.

## CPU 자원 제한 추론 속도

- Intel(R) Core(TM) Ultra 5 225, 논리 코어 [0, 1, 2, 3], intra-op 4 / inter-op 1 / OpenCV 1스레드.
- 같은 150장, 3회 반복, 회차별 30장 워밍업. batch1·640×640·FP32·기본 NMS.
- 파일 읽기/화면 출력 제외, 전·후처리 포함. 총 107.3초, 프레임 사이 300초 제한 확인.

| 모델 | CPU forward ms | 전체 평균 ms | P95 ms | FPS |
| --- | ---: | ---: | ---: | ---: |
| yolo11s | 92.734 | 95.300 | 114.340 | 10.5 |
| yolo26s | 89.298 | 91.842 | 105.013 | 10.9 |

- CPU 종류·실행 엔진·스레드 수에 따라 속도는 달라진다. ONNX/OpenVINO 최적화 또는 Hailo-10H 실측 결과가 아니다.
