# YOLO11s Hailo-10H 변환·파싱 결과

2026-10-02. 선택된 기존 5-class 가중치의 **ONNX 변환 → Hailo-10H 파싱 → FP32 출력 동등성 확인 완료**. 실제 YOLO INT8 양자화·전체 Test mAP 재평가·HEF 생성은 아직 미실행.

## 대상과 보존 범위

- 가중치: `runs/coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/weights/epoch22.pt`
- 실제 데이터 설정: `data/processed/final_five_coco_synthetic_mixed_v1/data.yaml`
- 가중치와 YAML의 클래스 순서 일치 확인: `0 AMR, 1 cart, 2 forklift, 3 palletjack, 4 person`
- COCO용 공식 80-class 가중치로 대체하거나 재학습하지 않음. 입력 크기 640×640, batch 1, FP32, opset 13, 고정 입력, ONNX 내부 NMS 없음.
- 원본 이미지·annotation·manifest·가중치 수정 없음. 가중치 SHA-256은 실행 전후 동일: `096c462d4309c5ad122b8c77121dacdd9d2be7d0a314ed8bb1b92b859bbd56ec`
- WSL `/home/rnd-001/amr-hailo/.venv`에서 실행. Windows 학습 환경은 사용하거나 변경하지 않음.

## 검증 결과

| 확인 항목 | 실제 결과 | 범위 |
|---|---|---|
| PyTorch → 원본 ONNX | 9/9 통과, 최대 좌표 차이 0.00341797px, 최대 클래스 점수 차이 0.00000914931 | 동일 전처리의 FP32 전체 출력 |
| 원본 → 단순화 ONNX | 9/9 통과, 해당 입력의 전체 출력 차이 0 | SDK 자동 단순화 결과 |
| 단순화 ONNX → 파싱 HAR | 9/9 및 54/54 head 비교 통과, 최대 절대 차이 0.000295639 | SDK_NATIVE FP32 head, CPU 실행 |
| 원본 가중치·파싱 HAR 보존 | 검증 전후 해시 일치 | 읽기 전용 검증 |
| 전용 환경 의존성·코드 문법 | `pip check` 충돌 0건, `py_compile` 성공 | 변환 도구 추가 이후 확인 |

검사 입력은 기존 Train manifest의 고유 경로에 일정 간격을 두고 선택한 Addverb 6장·LOCO 1장·합성 2장이다. LetterBox 640×640, RGB, float32/255 전처리를 동일하게 적용했다. 이 9장은 **변환 동등성 검사 입력**이며, 클래스별 성능을 검증하는 Test 또는 양자화 calibration 데이터가 아니다. AI-Hub를 포함한 전체 Test 성능과 INT8 정확도는 별도 확인해야 한다.

좌표 오차 허용 기준은 0.05px, 클래스 점수는 0.0002이다. HAR raw head 비교는 `rtol=0.001, atol=0.001`이다. 최대 raw head 차이는 확률이나 픽셀 오차가 아니라 DFL 분포·클래스 logit 값의 차이이다.

각 성공 실행 내부 시간: export 5.76초, parse 14.03초, verify 18.57초. 환경 설치·원인 조사·재시도 시간은 포함하지 않으며 실기기 추론 속도도 아니다.

## 실제 파싱 구조

공식 [Model Zoo v5.4.0 YOLO11s 설정](https://github.com/hailo-ai/hailo_model_zoo/blob/v5.4.0/hailo_model_zoo/cfg/networks/yolov11s.yaml)의 종료 노드 6개를 실제 사용자 ONNX의 Conv 노드와 대조한 뒤 사용했다. 공식 COCO 클래스 수를 복사하지 않고, 실제 클래스 head의 채널 5개와 `reg_max=16`을 확인했다.

| stride / 공간 크기 | Hailo 박스 출력 | Hailo 클래스 출력 | NHWC 채널 수 |
|---|---|---|---|
| 8 / 80×80 | `amr_yolo11s/conv51` | `amr_yolo11s/conv54` | 박스 64, 클래스 5 |
| 16 / 40×40 | `amr_yolo11s/conv62` | `amr_yolo11s/conv65` | 박스 64, 클래스 5 |
| 32 / 20×20 | `amr_yolo11s/conv77` | `amr_yolo11s/conv80` | 박스 64, 클래스 5 |

전체 ONNX 출력은 `[1,9,8400]`이지만 파싱 HAR 출력은 위 raw head 6개이다. 현재 HAR에는 DFL·박스 계산·sigmoid·NMS 후처리를 추가하지 않았다. 따라서 이 HAR를 최종 탐지 결과나 배포 가능한 HEF로 해석하면 안 된다. 입력 정규화도 현재는 검증 코드에서 수행하며, 이후 calibration용 모델 스크립트와 배포 전처리에 일관되게 정의해야 한다.

## 발생 문제와 처리

- 첫 파싱에서 Split 형식 오류 발생. SDK의 자동 ONNX 단순화 실행 파일이 WSL PATH에서 발견되지 않아 재시도도 실패했다. 현재 Python venv의 `bin` 경로를 자식 프로세스 PATH에 추가한 뒤 SDK 자체 단순화·재파싱 성공. SDK 내부 소스 수정 없음.
- 파싱에 사용된 `amr_yolo11s.sim.onnx`도 실제 입력으로 원본과 비교하여 동등성 확인.
- 첫 HAR 검증은 SDK 추론 후 검사 코드가 반환 형식을 이미지별로 해석하여 실패. 설치된 DFC 5.4의 `InferenceModel.run`은 head별 배치 배열을 반환하므로, 실제 shape를 확인하고 이미지별 비교용으로 재배열하여 통과. 모델이나 기준 허용 오차는 변경하지 않음.
- TensorFlow GPU는 이 프로세스에서만 제외하고 CPU 장치를 명시. 실제 visible GPU 목록은 빈 배열이다. SDK의 물리 GPU 탐지 로그만으로 GPU 추론 성공을 주장하지 않음. 기존 Saitama CUDA 양자화 경로는 유지되지만 실제 YOLO에는 아직 적용하지 않음.
- export 도구는 WSL 전용 환경에 ultralytics 8.4.146 및 필요한 추가 패키지만 설치. 기존 SDK·TF·protobuf 핀 유지, 최종 의존성 충돌 없음.
- 최초 실패 JSON/로그는 `hailo_yolo11s_parse_attempt1_v1.*`, `hailo_yolo11s_verify_attempt1_v1.*`에 보존.

## 생성 파일

`data/processed/hailo_yolo11s_v1/`:

- `amr_yolo11s.onnx`: 37,894,766 bytes, 원본 전체 출력 그래프
- `amr_yolo11s.sim.onnx`: 37,846,084 bytes, SDK 단순화 그래프
- `amr_yolo11s_parsed.har`: 38,451,200 bytes, `hailo10h` 대상 비양자화 모델
- `amr_yolo11s_hn.json`: 154,696 bytes, 실제 layer·입출력 구조

해시:

- ONNX: `4f21ef588b8e35bc889236d87d46585b1f22e94aaeb96401b6f4ea9e42f6a0f3`
- 단순화 ONNX: `4edafac1e0ffd4c29f8a8d24d0c4c52b4ea16a4bddfa276f02d7ba805975fddf`
- 파싱 HAR: `f3ac046eb24d458a6f5520daecd83bc5b5bbc3514b9e365234c1abe10060a81a`

상세 증거는 `reports/hailo_yolo11s_export_v1.json`, `hailo_yolo11s_parse_v1.json`, `hailo_yolo11s_verify_v1.json` 및 같은 이름의 `.log`에 기록했다. export 의존성 설치 계획과 설치 결과는 `reports/hailo_yolo_export_dependencies_v1.json`, `reports/hailo_yolo_export_dependencies_installed_v1.json` 참고.

## 재실행과 다음 단계

PowerShell에서 읽기 전용 출력 비교 재실행:

```powershell
wsl -d Ubuntu-24.04 -- /home/rnd-001/amr-hailo/.venv/bin/python /mnt/c/Users/RND-001/prj/amr_detection/scripts/prepare_hailo_yolo.py verify
```

스크립트는 `export`, `parse`, `verify` 단계로 분리되어 있다. 기존 ONNX·HAR가 있으면 export·parse는 덮어쓰지 않는다. 새 변환은 별도 `--output` 및 `--reports` 경로로 각 단계를 실행하여 기존 성공 보고서도 보존해야 한다.

남은 순서:

1. 기존 Train에서 실사 1,024장 calibration 구성. 동일 파일·파생 중복과 Val/Test 유입 방지, Addverb·LOCO·AI-Hub 출처 및 크기·명암 다양성 확인. 합성 이미지 2장을 포함한 이번 9장 검증 입력을 calibration으로 사용하지 않음.
2. 실제 5-class head 구조에 맞는 정규화·후처리 설정 작성 및 FP32 기준 평가 확인.
3. Saitama CUDA calibration·bias correction을 실제 YOLO에 적용해 INT8 HAR 생성. 시험 Conv 성공을 YOLO 성공으로 대체하지 않음.
4. 고정 실사 Test에서 FP32와 INT8의 mAP@50·Recall 및 클래스별 하락 비교. 평가 기준·threshold·NMS 고정.
5. 허용 정확도이면 Hailo-10H HEF 컴파일. 실패 시 메모리·지원 layer·최적화 로그를 먼저 확인.
6. 보드 확보 후 실제 HailoRT 추론·후처리 동등성·FPS/지연 확인. PC 에뮬레이션으로 실기기 속도를 추정했다고 기록하지 않음.
