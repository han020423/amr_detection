# AMR 객체탐지

물류 현장 AMR에 다는 카메라(Orbbec Gemini 335L)로 사람과 운반 장비를 찾는 프로젝트.
IPC CPU에서 OpenVINO INT8로 돌리고, 결과는 ROS2 토픽으로 낸다.

## 지금 쓰는 것

| 항목 | 내용 |
|---|---|
| 탐지 모델 | YOLO11s `epoch22` (COCO 사전학습 → 실사 3종 + Isaac 합성 4,860장 혼합 학습) |
| 클래스 | `person`, `AMR`, `cart`, `forklift`, `palletjack` |
| 사람 보강 | COCO YOLO11s 결과와 사람 박스만 WBF로 합침 |
| 실행 형식 | OpenVINO INT8, CPU |
| 추가 기능 | 깊이 장애물 박스, 등록 물체 검색(RAG, DINOv2) |
| 대상 환경 | Ubuntu 24.04, ROS2 Jazzy, IPC(Core Ultra 5 225H) |

Hailo는 쓰지 않기로 했다. 관련 기록은 [docs/work_log.md](docs/work_log.md)에만 남아 있다.

## 성능 요약

5종 전체, 고정 실사 Test mAP@50 (PT 기준):

| AI-Hub | Addverb | LOCO |
|---:|---:|---:|
| 0.682 | 0.665 | 0.710 |

사람만, 고정 Test 2,616장(세 데이터셋 합계), INT8, conf 0.25:

| | 오탐 | 미탐 |
|---|---:|---:|
| epoch22 단독 | 415 | 390 |
| + COCO WBF | 379 | 256 |

- 사람 외 4종은 WBF 전후 결과가 같다.
- 테스트 PC(i5-10400) 실측: WBF 켬 8.6Hz, 끔 12.3Hz.
- 자세한 수치와 한계: [reports/project_report.md](reports/project_report.md)의 "사람 WBF 결합" 절

## 폴더

```text
ros_ws/        IPC에 설치하는 ROS2 패키지 (amr_vision, amr_vision_msgs)
models/        직접 학습한 가중치 원본 (epoch22.pt)
rag/           등록 물체 갤러리와 DINOv2 임베딩 모델
scripts/       데이터 준비·학습·평가·변환 스크립트 (개발 PC용)
configs/       데이터셋·실험 설정
tests/         시험 코드
reports/       실험 결과와 보고서
docs/          모델 기록, 작업 기록, 계획서
```

Git에 없는 것: `data/`(데이터셋), `runs/`(학습 결과), `artifacts/`(예전 전달본), `weights/`(공개 사전학습 모델), `.venv/`.
`data/`는 따로 백업해야 한다.

가중치 파일 목록과 출처는 [docs/models.md](docs/models.md)에 적는다.

## IPC에 설치하고 실행

처음 한 번:

```bash
git clone https://github.com/han020423/amr_detection.git
cd amr_detection/ros_ws
bash install.sh        # sudo 비밀번호 필요
echo 'source ~/amr_vision_int8_wbf_rag_ws/install/setup.bash' >> ~/.bashrc
```

RAG 갤러리와 임베딩 모델은 `~/rag_test`에서 읽는다.

```bash
ln -s ~/amr_detection/rag ~/rag_test   # clone한 위치에 맞게
```

실행은 터미널 3개에서 순서대로:

```bash
ros2 launch amr_vision camera.launch.py
ros2 launch amr_vision vision.launch.py detections_enable:=true show_window:=true
ros2 launch vlm_bridge ipc.launch.py camera_source:=ros detections_enable:=true   # VLM이 있는 PC만
```

- 카메라는 위 첫 번째 명령으로 한 번만 연다. amr에 `start_camera:=true`를 붙이지 않는다.
- 카메라는 180° 뒤집어 달고, 드라이버에서 돌린다. 컬러 형식은 반드시 RGB(MJPG면 회전이 안 먹는다).
- 결과 토픽: `/amr/vision/objects`, `/amr/vision/detections`, `/amr/vision/floor_plane`, `/amr/vision/status`

토픽 형식, 실행 인자, 물체 등록 방법은 [ros_ws/사용방법.txt](ros_ws/사용방법.txt)에 있다.

## 코드 갱신

```bash
cd ~/amr_detection && git pull
```

`.py`와 `vision.yaml`은 pull만 하면 반영된다(symlink 설치). 파일을 새로 추가했거나 `amr_vision_msgs`를 바꿨으면 다시 빌드한다.

갤러리에 물체를 등록하거나 지웠으면 `rag/`를 커밋해 둔다.

## 개발 PC (Windows)

```powershell
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -r requirements-lock.txt
```

`requirements-lock.txt`는 실제로 쓰는 환경을 그대로 고정한 목록이다(torch 2.12 CUDA, ultralytics 8.4.146, openvino 2026.2.1).

자주 쓰는 스크립트:

| 할 일 | 스크립트 |
|---|---|
| 웹캠/Gemini로 바로 보기 | `scripts/start_camera_detection.cmd` |
| 사진·영상에 돌려보기 | `scripts/predict_real_media.py --input <파일> --weight models/epoch22.pt` |
| 사람 WBF 평가 | `scripts/compare_person_fusion.py all --backend int8` |
| COCO 모델 INT8 변환 | `scripts/quantize_coco_person_openvino.py` |
| CPU 속도 측정 | `scripts/benchmark_person_hybrid_int8.py` |

데이터 준비, 학습, Isaac 합성 데이터 생성 등 실험별 명령은 [docs/work_log.md](docs/work_log.md)에 있다.

## 데이터 원칙

- 데이터셋마다 클래스 ID가 다르다. 이름 기준으로만 합친다.
- 자동 생성 라벨은 사람이 검수하기 전에는 정답으로 쓰지 않는다.
- Test는 설정을 다 고른 뒤 한 번만 본다.
- 원본은 고치지 않는다. 변환 결과는 `data/processed/`에 둔다.

## 남은 일

- 실제 IPC에서 장시간 FPS·발열·안정성 확인
- 현장에서 찍은 정답 데이터로 평가
- 깊이 장애물은 안전 판정용으로 검증하지 않았다
