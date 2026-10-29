# YOLO11s Hailo-10H 실사 calibration·양자화

2026-10-02. 대상은 기존 선택 가중치 `epoch22.pt`에서 변환한 5-class YOLO11s 파싱 HAR이다. 원본 데이터·annotation·가중치·기존 Train/Validation/Test 분할은 변경하지 않는다. COCO 모델로 바꾸거나 재학습하는 작업이 아니다.

## 완료: calibration 구성

- 기존 혼합 Train의 고유 경로 26,111개에서 합성 4,860장을 제외하고 실사만 사용
- 최종 1,024장: Addverb 512장·LOCO 256장·AI-Hub 256장, seed 42
- Addverb 변환 때 붙였던 전역 순번 6자리와 경로 hash 접두사, rf 파생 suffix를 분리해 신뢰 가능한 원본명 계보 중복 11,607개를 후보 목록에서 제외
- 숫자 이름만 있는 Addverb 파일은 다른 촬영본의 이름 충돌이 가능하므로 같은 원본으로 단정하지 않고 SHA-256으로만 정확 중복 확인
- LOCO는 파일 번호만 비교하지 않고 실제 manifest의 `source_image_path`로 pool/기존 검수본/평가본 간 원본 연결
- 통합 YAML뿐 아니라 별도 Addverb Validation/Test, LOCO 기존 Hard/Balanced 및 현재 세션 분할 v3의 평가 목록도 확인. 최종 배제 목록 6,019개에서 calibration과의 경로·확인 가능한 원본 계보·파일 SHA-256 중복 0건
- 첫 선별에서는 오래된 LOCO 평가 원본과 겹치는 후보 212개를 추가 배제. 이는 기존 모델의 현재 분할을 바꾸는 작업이 아니라 calibration을 보수적으로 선별한 결과
- 모든 후보가 기존 Train의 부분집합이며, Validation/Test label 수정이나 점수에 따른 유리한 입력 선별 없음
- AI-Hub 32개 시퀀스·LOCO 18개 촬영 묶음 포함. Letterbox 입력 RGB 평균 범위 18.221~220.659, 전체 평균 117.534. Addverb는 camera1~4와 파일명상 카메라가 식별되지 않는 입력 포함
- 원본명과 파일 hash 검사는 모든 연속 장면·시각적 유사성의 완전 분리를 보장하지 않음

최종 calibration의 실제 annotation 분포:

| 클래스 | bbox | 양성 이미지 |
|---|---:|---:|
| AMR | 107 | 45 |
| cart | 232 | 122 |
| forklift | 322 | 200 |
| palletjack | 379 | 307 |
| person | 409 | 299 |

대상 클래스가 없는 빈 label 이미지 333장도 배경 밝기·장면 범위를 측정하는 calibration 입력으로 유지했다. 이 입력으로 label을 추가하거나 삭제하지 않았다.

## 입력 형식과 보존

- `data/processed/hailo_yolo11s_v1/calibration_final_uint8.npy`: 1,258,291,328 bytes, `[1024,640,640,3]` NHWC RGB uint8 0..255
- 최종 배열 SHA-256: `49cc256c7ac81f49f47881896b94ca88f3b4936f76750ee03bea0730e0b4102c`
- `calibration_selection.json`: 이미지 경로·원본 계보·촬영 묶음·파일 hash·원본 크기·RGB 평균·등장 클래스 기록
- 선택 목록 SHA-256: `7a545e909c479812400d1e402fad3b726479738ad49e1d93c11d676ce6b60593`
- SDK에는 TF Dataset으로 float32 RGB 0..255를 한 장씩 제공. 모델 스크립트 내부 `/255` normalization을 추가하므로 입력에서 다시 `/255`를 적용하지 않음
- 개발 중 첫 두 배열 `calibration_uint8.npy`, `calibration_dedup_uint8.npy`는 최종 양자화 입력으로 사용하지 않음. 2026-10-02 사용자 요청으로 이 미사용 배열 2개를 삭제. 시도 기록 `hailo_yolo11s_calibration_attempt{1,2}_v1.*` 및 선택 근거 JSON은 보존

## GPU 시도 결과와 CPU 전환

GPU 양자화는 실제 YOLO 그래프에서 실패했다. 작은 Conv 시험의 성공을 YOLO 성공으로 대체하지 않는다.

### GPU 추가 점검: TensorFlow XLA (2026-10-02)

- 기존 DFC 5.4.0·TensorFlow 2.19.1·protobuf 3.20.3 및 CUDA 12.8 ptxas를 그대로 사용. 새 패키지 설치/교체, SDK 내부 소스 수정, 드라이버/전역 WSL 설정 변경 없음
- XLA `jit_compile=True`로 작은 Add·Conv·ReLU·곱셈·평균·역전파 실행 성공. 모든 시험 출력과 gradient의 GPU 장치 배치 및 유한값 확인. 기존 eager GPU 커널 실패와 구분
- 실제 `amr_yolo11s_quantized.har`를 SDK 공개 `get_keras_model` API의 `SDK_QUANTIZED` 모드로 로드하고 Train calibration 한 장으로 CPU 그래프 준비. HAR SHA-256은 기존 `2eef69a48f6204b50a84cde2d3bbdc0987e860964e8e947e8c5bf65c4695303f`와 동일
- 실제 모델의 `is_jit_compile_supported()`가 `False` 반환. 이 모델의 GPU XLA 추론·CPU/GPU 출력 동등성 검사는 통과하지 못했으며, 작은 연산 성공을 전체 GPU 환경 확보로 기록하지 않음
- 설치된 SDK의 JIT 검사 구현은 HWSim 기반 bit-exact 연산 또는 JIT 미지원 layer가 있으면 지원 불가로 판정. 해당 플래그를 강제로 변경하지 않음. 이 점검만으로 개별 실패 layer를 확정하지 않음
- 첫 실행은 시험 코드가 SDK의 Dataset 기반 `build` 형식을 따르지 않아 TypeError 발생. 시험 코드를 수정한 두 번째 실행에서 실제 SDK JIT 지원 불가 확인. SDK/모델 오류와 시험 코드 오류를 구분
- 결과: `reports/hailo_gpu_xla_actual_yolo_v1.json`. `gpu_operations_passed=true`, `sdk_client_passed=true`, `sdk_model_jit_supported=false`, `production_model_gpu_inference_passed=false`, `production_model_quantized=false`
- 시험 후 `pip check`: `No broken requirements found`. 기존 CPU 전체 Test 프로세스 PID 9450 계속 실행 확인. 이번 요청으로 평가를 재시작하거나 GPU로 전환하지 않음
- 결론: 현재 RTX 5070 Ti에서 실제 모델의 Hailo GPU 양자화/INT8 평가 환경은 여전히 미확보. SDK 요구 버전의 임의 업그레이드 및 TensorFlow 소스 재빌드는 검증되지 않은 별도 실험이며 이번 점검에서 수행하지 않음

재현 명령(PowerShell):

```powershell
wsl -d Ubuntu-24.04 -- /home/rnd-001/amr-hailo/.venv/bin/python /mnt/c/Users/RND-001/prj/amr_detection/scripts/check_hailo_gpu_smoke.py --engine tensorflow-xla --cuda-data-dir /home/rnd-001/amr-hailo/.venv/lib/python3.10/site-packages/nvidia/cuda_nvcc --har /mnt/c/Users/RND-001/prj/amr_detection/data/processed/hailo_yolo11s_v1/amr_yolo11s_quantized.har --calibration /mnt/c/Users/RND-001/prj/amr_detection/data/processed/hailo_yolo11s_v1/calibration_final_uint8.npy --output /mnt/c/Users/RND-001/prj/amr_detection/reports/hailo_gpu_xla_actual_yolo_v1.json
```

근거: 실제 SDK 5.4.0 소스와 위 실행 결과를 우선하며, [TensorFlow 공식 저장소의 RTX 5070 Ti 오류 보고](https://github.com/tensorflow/tensorflow/issues/99592)는 eager 커널 비호환 참고 자료로만 사용. 이 이슈에서 현재 Hailo 모델의 해결 방법이나 XLA 전체 지원이 보장되지는 않음.

- 환경: DFC 5.4.0·RTX 5070 Ti·Saitama(PyTorch) CUDA calibration/bias correction, TF GPU 숨김
- 실패 위치: Statistics Collector의 Hailo→Saitama 그래프 변환, calibration 본 계산 시작 전
- 오류: `No translator found ... ConvLikeMuxKey(hw_arch='hailo15h', with_add=True, ...)`
- `with_add=True`는 파서가 결합한 Conv/Add의 지원 조합 문제이다. 표시된 `hailo15h`는 SDK 내부 mux 키이고 runner 대상은 `hailo10h` 유지. 다른 하드웨어용 결과를 만든 것으로 해석하지 않음
- 설치 SDK 소스와 지원 설정을 읽기 전용으로 확인했으나 Conv/Add 결합 해제를 위한 검증된 공식 옵션을 확보하지 못함. SDK 내부 패치나 다른 장치로 강제 변환하지 않음
- 실패 기록: `reports/hailo_yolo11s_optimize_v1.json/.log`, CUDA Conv 실행 증거는 0건
- 동일 HAR·동일 calibration으로 SDK 원본 TensorFlow CPU 경로 실행. `configs/hailo10h_cpu_ptq_v1.alls`의 level0, compression0, calibration1024·bias correction128, QAT/AdaRound 비활성 설정 사용
- level0는 배포 최종 최적화 품질을 보장하지 않는다. 양자화 후 실제 고정 Test 비교를 통과해야 채택 여부 판단 가능

CPU 양자화는 2026-10-02 13:43 KST에 완료. 총 1,876.08초(약31분16초), bias correction 99/99 완료 및 `quantized_model` 상태 확인. 성공 기록은 `reports/hailo_yolo11s_optimize_cpu_v1.json/.log`에 보존.

- 양자화 결과: `data/processed/hailo_yolo11s_v1/amr_yolo11s_quantized.har`, 190,545,920 bytes
- SHA-256: `2eef69a48f6204b50a84cde2d3bbdc0987e860964e8e947e8c5bf65c4695303f`, 평가 재시작 전 실파일과 재대조 통과
- 완료 HAR 생성은 정확도 통과나 HEF 생성 완료를 의미하지 않음
- 실제 양자화 HN의 precision mode는 149개 레이어 모두 `a8_w8_a8`로 확인. 이 기록은 SDK 그래프 수치 모드이며 HEF 컴파일/실기기 실행 확인과는 구분

## 정확도 비교 준비

- `scripts/evaluate_hailo_yolo.py`: 실제 export 보고서의 6개 head·reg_max16·5개 클래스를 읽어 DFL·grid·sigmoid 복원, 동일 NMS와 Ultralytics 매칭/AP 계산으로 FP32와 SDK_QUANTIZED 비교
- 입력 640×640 square letterbox, confidence 0.001, NMS IoU 0.7, multi-label, max_det300, 클래스별 AP/Recall 기록
- 평가 대상은 선택 모델의 기존 고정 AI-Hub Test, Addverb Test, LOCO 세션 분할 v3 Test. 새 분할이나 신규 학습 없음
- 실제 전체 평가 수량: AI-Hub 195장·Addverb 1,992장·LOCO 429장, 총 2,616장
- raw decoder는 기존 전체 ONNX와 검사 입력 9장에서 동등성 통과. 로그/JSON `reports/hailo_yolo11s_decoder_v1.*`
- 3개 stride의 균등 DFL·sigmoid, 빈 장면/완전 일치 bbox의 매칭·AP, 실제 클래스별 summary 저장, NumPy 숫자·배열 보존 및 비정상 NaN 보고서 거부 단위 테스트 4개 통과: `tests/test_hailo_decoder.py`
- 기존 batch32 rect 평가와 입력 모양이 다를 수 있어 과거 mAP와 이번 FP32 mAP를 동일한 수치로 단정하지 않음. 이번 동일 전처리·후처리 FP32 대비 INT8 차이가 양자화 손실 비교 기준
- SDK_QUANTIZED는 PC 수치 에뮬레이션이며 실기기 bit-exact 또는 실제 Hailo-10H FPS 검증이 아님

현재 실행 연결:

1. CPU 양자화 완료: `hailo_yolo11s_optimize_cpu_v1.log/.json`
2. 최초 소량 평가에서 AI-Hub 16장 추론 후 NumPy int64의 JSON 저장 오류 발생. 이는 평가 코드 문제이며 양자화 실패로 해석하지 않음. 실패 로그 `hailo_yolo11s_int8_smoke_v1.log` 보존
3. `evaluate_hailo_yolo.py`에 NumPy 수치를 JSON 정수/실수로 보존하는 변환 및 임시 파일 교체 저장 적용. 미지원 객체/NaN을 숨기지 않음. 실제 지표 저장 회귀 테스트 통과
4. 세 Test 출처별 16장, 총48장 재점검 완료: `hailo_yolo11s_int8_smoke_retry_v1.log`, 결과 `hailo_yolo11s_int8_smoke_v1.json`, 상태 `test_subset_evaluated`, 90.72초. 실제 클래스별 결과 저장까지 통과
5. 이전 코드로 기다리던 평가 프로세스만 종료하고 수정 코드로 재등록한 전체2,616장 평가 시작 확인: `hailo_yolo11s_int8_accuracy_retry_v1.log`, 결과 `hailo_yolo11s_int8_accuracy_v1.json`

소량 실행 점검 결과(각 출처16장, 전체 성능으로 해석 금지):

| 출처 | FP32 mAP50 | 양자화 mAP50 | 차이(%p) |
|---|---:|---:|---:|
| AI-Hub | 0.699079 | 0.700531 | +0.145 |
| Addverb | 0.857310 | 0.815594 | -4.172 |
| LOCO | 0.881833 | 0.770513 | -11.132 |

소량 점검에서 일부 출처의 양자화 손실 관측. 특히 객체 수가 적어 표본 변동이 크므로 성공 상태는 코드 실행·저장의 통과만 의미하며 정확도 채택 통과가 아니다. 전체 고정 Test 결과로 출처/클래스별 AP와 Recall 차이를 확인한다.

각 선행 단계가 실패하면 다음 평가를 강행하지 않는다. JSON·로그에는 부분 점검과 전체 평가 상태를 구분해 기록한다. 현재는 정확도 수치가 아직 없는 대기/실행 상태이며, 단순히 프로세스를 시작한 것을 전체 평가 완료로 보고하지 않는다. 정확도 확인 전 HEF 컴파일은 시작하지 않았다.

## 실행 명령

PowerShell에서 CPU 양자화(완료 HAR가 있으면 덮어쓰기 거부):

```powershell
wsl -d Ubuntu-24.04 -- /home/rnd-001/amr-hailo/.venv/bin/python /mnt/c/Users/RND-001/prj/amr_detection/scripts/quantize_hailo_yolo.py optimize --engine cpu
```

전체 정확도 비교(양자화 성공 이후):

```powershell
wsl -d Ubuntu-24.04 -- /home/rnd-001/amr-hailo/.venv/bin/python /mnt/c/Users/RND-001/prj/amr_detection/scripts/evaluate_hailo_yolo.py
```

출처별 소량 점검은 `--limit 16 --report <별도 JSON>`을 사용한다. `--wait-for-quantization`은 진행 중 양자화 완료를 기다리고, `--wait-for-smoke`는 48장 실행 점검 완료를 기다린 뒤 평가한다. 부분 점검 수치를 전체 Test 성능으로 보고하지 않는다. 아직 HEF 생성·실기기 속도 측정은 수행하지 않았다.

## 안전한 임시 산출물 정리

2026-10-02 사용자 요청에 따라 미사용 calibration 배열2개와 `scripts/__pycache__`, `tests/__pycache__`, `reports/docx_build_260930/__pycache__`의 자동 재생성 가능한 pyc115개만 삭제. 파일117개·2,519,131,525 bytes(약2.346 GiB) 정리. 모든 삭제 경로가 작업폴더 안에 있고 심볼릭 링크/접합점이 아닌지 먼저 확인.

최종 calibration과 양자화 HAR는 위 SHA-256과 대조 후 보존. 원본·검수본·가중치·Docker 백업·CVAT ZIP·역대 시험 결과·Python 실행환경은 삭제하지 않음. 삭제 직후 진행 중 평가의 Addverb272/1,992장 로그 확인. 휴지통 이동이 아닌 삭제이며 캐시는 다음 실행 때 재생성 가능. 삭제한 중간 배열은 배포/평가에 필요하지 않고 필요시 과거 선별 기록을 참고해 다시 생성해야 함.
