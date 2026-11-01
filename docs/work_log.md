# 작업 기록 (2026-09 ~ 10, 구 README)

> 2026-11-02까지 README였던 문서를 그대로 옮겼다. 실험별 실행 명령과 당시 판단 기록용이다.
> 폴더 위치·전달본 이름·Hailo/HAR 내용 등은 당시 기준이라 지금과 다를 수 있다. 현재 기준은 루트 README.md를 본다.

# 산업용 AMR 객체탐지 PoC

RGB 영상에서 산업·물류 현장의 사람, 운반 장비, 적재물과 장애물을 탐지하기 위한 프로젝트다. 현재는 `PROJECT_PLAN.md`의 Dataset Audit부터 데이터 정제·재분할, 데이터셋별 학습·평가, Addverb 7-class 기준 반자동 재라벨링 파일럿까지 진행했다. 재라벨링 후보는 사람 검수 전에는 학습 정답으로 사용하지 않는다.

## 현재 구조

2026-10-13 정리: **스크립트 실행 경로, 원본 데이터, 모델·실험 결과 위치는 유지**했다.
루트에는 작업 기준·안내·기본 설치 목록만 남기고 추가 설치 목록/계획서/이전 로그를 분리했다.
학습을 다시 시작하거나 파일을 삭제한 작업은 아니다.

```text
amr_detection/
├─ PROJECT_PLAN.md
├─ README.md                 # 실행법과 폴더 안내
├─ requirements.txt          # 기본 Dataset Audit 설치 목록
├─ docs/plans/               # 합성 데이터 등 추가 계획서
├─ configs/
│  ├─ requirements/          # E0 / YOLOE / 재라벨링 / 카메라 / 이전 Hailo 설치 목록
│  └─ taxonomy.yaml          # 최초 9-class 초안; 실험별 taxonomy는 별도 파일
├─ loco/                     # 현재 내려받은 LOCO 원본
├─ Warehouse_v1i/            # 현재 내려받은 Addverb 원본
├─ data/processed/addverb_v1/ # 원본과 분리된 정확 중복 제거 정제본
├─ data/processed/addverb_v2_grouped/ # v1을 가리키는 누출 방지 split manifest
├─ scripts/
│  ├─ audit_datasets.py
│  ├─ prepare_addverb.py
│  ├─ analyze_class_distribution.py
│  ├─ audit_addverb_splits.py
│  └─ prepare_addverb_grouped_split.py
├─ weights/                  # 사전학습/모델 가중치; 위치 유지
├─ runs/                     # 학습·평가 실행 결과; 위치 유지
├─ artifacts/                # 전달용 프로그램/캡처/검증 산출물
│  └─ legacy_har/            # 기존 HAR 런처 보관; 현재 IPC 사용 대상 아님
├─ logs/archive_20261013/    # 이전 SDK/Hailo 로그 원문 보관
└─ reports/
   ├─ project_report.md
   ├─ dataset_statistics.csv
   ├─ class_statistics.csv
   ├─ class_mapping.csv
   ├─ missing_label_report.csv
   ├─ audit_issues.csv
   ├─ sample_manifest.csv
   └─ figures/bbox_samples/
```

원본은 현재 프로젝트 바로 아래에 있지만, Audit 스크립트는 향후 계획서의 표준 배치인 `data/raw/loco`, `data/raw/addverb`, `data/raw/aihub`도 우선 탐색한다. 원본을 표준 경로로 옮길 필요는 없으며 이 스크립트는 원본을 수정하지 않는다.

### 어디부터 보면 되는가

- 데이터: `data/`, `loco/`, `Warehouse_v1i/`
- 모델과 성능 결과: `weights/`, `runs/`, `reports/`
- 실행 코드: `scripts/` (기존 명령 그대로 사용), 검사: `tests/`
- 추가 설치 목록: `configs/requirements/`, 추가 계획서: `docs/plans/`
- 이전 로그: `logs/archive_20261013/`; 이동 내역: `reports/project_folder_moves_20261013.json`

과거 실험 보고서의 당시 경로 표현은 이력 보존을 위해 그대로 두었다. 이동한 문서/설치
목록을 찾을 때는 위 현재 경로와 이동 내역을 사용한다.

`.venv`, `.cache`, `.tools`, `.backup`은 기존 실행 환경/캐시/도구/백업으로 보존한다.
루트 `Ultralytics/`는 실행 스크립트들이 설정 경로로 참조하므로 이동하지 않았다.
ROS2 개발 코드는 이 폴더가 아니라 형제 프로젝트 `../ros/`에 있으며,
현재 IPC 전달본은 바탕화면 `AMR_IPC_Test`이다. 원본 SDK나 Hailo 도구를 다시 실행하면
일부 로그가 작업 디렉터리에 재생성될 수 있으며 보관 로그 이동으로 출력 설정을 바꾼 것은 아니다.

## 실제 확인한 annotation 형식

- LOCO: `loco/loco-all-v1.json`의 COCO JSON. `images[].path`, `annotations[].image_id`, `category_id`, `[x, y, width, height]` bbox를 사용한다.
- Addverb: `Warehouse_v1i/data.yaml`의 class 순서와 `train|valid|test/images`, `labels/*.txt`의 YOLO 정규화 bbox를 사용한다.
- AI-Hub: 다운로드 폴더의 산업시설 S_I_001~054를 확인했다. 시퀀스별 COCO JSON이며 실제 클래스는 `door`, `fixed object`, `moving object`, `person`이다. category ID 순서가 JSON마다 달라 이름 기준으로 처리한다.

## 실행 환경과 Audit 실행

Python 3.10 이상과 Pillow가 필요하다.

```powershell
python -m pip install -r requirements.txt
python scripts/audit_datasets.py
```

현재와 다른 위치의 원본을 검사하려면 경로를 명시한다.

```powershell
python scripts/audit_datasets.py `
  --loco-root D:\datasets\loco `
  --addverb-root D:\datasets\Warehouse_v1i `
  --aihub-root D:\datasets\aihub
```

Audit은 실제 이미지 수와 크기, 클래스별 bbox/이미지 수, 이미지-annotation 연결, bbox 유효성, 정확 중복 SHA-256, class mapping 초안, Missing Annotation 위험을 계산한다. 각 사용 가능 데이터셋의 bbox 샘플 20장도 `reports/figures/bbox_samples`에 만든다. 매우 큰 데이터에서 해시 시간을 줄여야 할 때만 `--skip-duplicate-check`를 사용할 수 있다.

## Addverb 정제본

다음 명령은 원본을 수정하지 않고 byte가 같은 정확 중복을 제외한 독립 복사본을 만든다.

```powershell
python scripts/prepare_addverb.py
```

현재 생성된 `data/processed/addverb_v1`은 원본 21,392장 중 train 내부 중복 285장을 제외한 21,107장이다. 정제본의 `data.yaml`은 실제 정제 경로와 `train/valid/test` 폴더를 가리킨다. 제거한 파일과 보존 파일의 SHA-256 대응은 `reports/addverb_duplicate_report.csv`, 전후 split/class 통계는 `reports/addverb_processed_statistics.csv`에서 확인한다.

정제 스크립트는 이미 출력 폴더가 있을 때 덮어쓰지 않는다. 다시 생성하려면 기존 정제본을 먼저 검토한 다음 다른 `--output-root`를 지정한다.

## 클래스 분포 분석

LOCO 원본, Addverb 원본, Addverb 정제본의 전체 및 split/subset별 bbox·포함 이미지 분포는 다음 명령으로 다시 생성한다.

```powershell
python scripts/analyze_class_distribution.py
```

결과는 `reports/class_distribution.csv`, `reports/class_distribution_summary.csv`, `reports/class_distribution_report.md`와 `reports/figures/class_distribution`에 저장된다. 이 기존 분포 스크립트는 LOCO와 Addverb를 대상으로 하며, 새로 받은 AI-Hub 통계는 Dataset Audit의 `reports/aihub_audit_report.md`와 `reports/aihub_sequence_statistics.csv`에서 확인한다.

## AI-Hub 이미지·라벨 Audit

AI-Hub 원본은 기본 탐색 경로 밖의 다운로드 폴더에 있으므로 다음처럼 실제 경로를 지정한다. 동영상 ZIP은 열거나 해제하지 않고 이미지와 JSON만 검사한다.

```powershell
python scripts/audit_datasets.py `
  --aihub-root "C:\Users\RND-001\Downloads\121.로봇 관점 주행 영상 데이터" `
  --skip-duplicate-check
```

결과는 `reports/aihub_audit_report.md`, `reports/aihub_sequence_statistics.csv`, `reports/aihub_unannotated_images.csv`에 저장된다. 권장 split 후보는 S_I_001~042 train, S_I_043~048 valid, S_I_049~054 test이며 아직 실제 변환이나 학습에는 적용하지 않았다.

## Addverb split 품질 검사

정확 중복을 제거한 뒤에도 같은 원본 프레임의 augmentation 또는 연속 프레임이 train/valid/test에 나뉠 수 있다. 다음 명령은 source key, pHash, timestamp/frame 번호로 교차 split 후보를 찾는다. 순수 숫자 파일명은 여러 촬영본의 번호가 충돌하므로 동일 사진으로 확정하지 않는다.

```powershell
python scripts/audit_addverb_splits.py
```

결과는 `reports/addverb_split_audit.md`, `reports/addverb_split_source_leakage.csv`, `reports/addverb_near_duplicate_pairs.csv`, `reports/addverb_sequence_proximity.csv`와 `reports/figures/addverb_split_leakage`에 저장된다. 이 검사는 후보만 기록하며 split을 자동 변경하지 않는다.

## Addverb 촬영 그룹 기반 split

다음 명령은 확실히 복원 가능한 timestamp와 frame 번호를 묶어 80/10/10 split manifest를 만든다. 원본과 `addverb_v1` 파일은 이동하거나 수정하지 않으며, 순수 숫자 파일은 출처 오판을 피하려고 train 전용으로 둔다.

```powershell
python scripts/prepare_addverb_grouped_split.py
```

`data/processed/addverb_v2_grouped/data.yaml`은 이미지 복사본 대신 `train.txt`, `valid.txt`, `test.txt`의 절대 경로 목록을 사용한다. 시간 block 사이 2초, frame block 사이 5 frame은 guard band로 제외했다. 전체 배치와 제외 사유는 `reports/addverb_grouped_split_manifest.csv`, group 통계는 `reports/addverb_grouped_split_groups.csv`, 요약은 `reports/addverb_grouped_split_report.md`에서 확인한다.

## Taxonomy와 주의사항

`configs/taxonomy.yaml`의 9개 클래스는 `person`, `forklift`, `pallet_truck`, `cart`, `amr`, `pallet`, `small_load_carrier`, `stillage`, `ladder`다. 현재 파일의 상태는 `draft_pending_user_approval`이며 최종 학습 taxonomy가 아니다.

- 서로 다른 데이터셋의 원본 class ID를 직접 합치지 않는다.
- AI-Hub의 coarse label을 세부 클래스로 임의 변환하지 않는다.
- annotation이 없는 이미지를 학습 데이터로 사용하지 않는다.
- pseudo-label은 사람 검수 없이 Ground Truth로 사용하지 않는다.
- 변환 결과가 필요해지면 원본이 아니라 `data/processed`에 저장한다.

## E0 COCO 사전학습 기준선

E0는 학습 단계가 아니다. 누출 방지된 Addverb test split의 클래스 균형 표본
60장에 COCO 사전학습 YOLO11n/YOLO11s를 그대로 적용하여 GPU 환경, 추론
파이프라인, 범용 모델의 물류 현장 검출 양상을 확인한다.

RTX 5070 Ti용 CUDA 환경은 별도 requirements로 설치한다. Dataset Audit만
사용하는 환경에 대용량 PyTorch를 강제하지 않기 위해 기본 requirements와
분리했다.

```powershell
uv venv .venv --python 3.12
uv pip install --python .venv\Scripts\python.exe -r configs/requirements/requirements-e0.txt
.venv\Scripts\python.exe scripts\run_e0_baseline.py
```

기본 조건은 이미지 640px, confidence 0.25, NMS IoU 0.7, batch 1,
seed 42다. 다른 표본 수나 장치를 사용하려면 CLI 옵션을 지정한다.

```powershell
.venv\Scripts\python.exe scripts\run_e0_baseline.py `
  --sample-count 60 `
  --device 0
```

결과는 `reports/e0_pretrained_baseline.md`, `reports/experiment_results.csv`,
`reports/e0_image_results.csv`, `reports/e0_predictions.csv`와
`reports/e0_pretrained_baseline/<model>`의 시각화 이미지에서 확인한다.

COCO 모델과 Addverb에서 의미가 직접 일치하는 클래스는 `person`뿐이다.
AMR, cart, forklift, ladder, pallet, palletjack을 COCO 예측 클래스에 임의로
매핑하지 않으므로 E0의 전체 bbox 수는 프로젝트 7-class 정확도가 아니다.

## E2 Addverb fine-tuning

누출 방지된 Addverb group split으로 YOLO11n과 YOLO11s를 동일 조건에서
fine-tuning한다. 완료된 run의 `e2_summary.json`이 있으면 재학습하지 않고
보고서만 다시 생성하며, 중단된 run은 `--resume`으로 이어갈 수 있다.

```powershell
.venv\Scripts\python.exe scripts\train_e2_addverb.py
```

기본 학습 조건은 640px, batch 16, 최대 30 epochs, patience 10, AdamW,
seed 42다. best weight는 validation mAP50-95 기준으로 저장하고, 학습에 쓰지
않은 test split은 best weight가 결정된 뒤 한 번만 평가한다.

```powershell
.venv\Scripts\python.exe scripts\train_e2_addverb.py --resume
```

결과는 `reports/e2_addverb_report.md`, `reports/e2_class_results.csv`,
`reports/experiment_results.csv`, `reports/confusion_matrix` 및
`runs/e2_addverb/<model>/weights/best.pt`에서 확인한다.

## E2B Addverb 불균형 보정 준비

E2의 best YOLO11s를 validation split에만 적용해 클래스별 TP/FP/FN과 bbox
크기·영상 밝기·화면 가장자리 조건별 FN을 분석한다. `cart` 양성 train 이미지의
노출 빈도만 제한적으로 높인 별도 manifest를 만들며, 이 명령은 학습을 실행하지
않고 기존 train/valid/test 및 원본 이미지·label을 수정하지 않는다.

```powershell
.venv\Scripts\python.exe scripts\prepare_e2b_addverb.py
```

결과는 `reports/e2b_preparation_report.md`, `reports/e2b_validation_*.csv`,
`reports/prediction_samples/e2b_validation`과
`data/processed/addverb_v2_balanced/data.yaml`에서 확인한다. PROJECT_PLAN의
E3는 LOCO+Addverb 통합 실험이므로 이번 Addverb 내부 보정은 E2B로 구분한다.

준비된 E2B manifest로 YOLO11s를 학습하려면 다음 명령을 사용한다. E2의
`best.pt`에서 이어 학습하지 않고 동일한 COCO 사전학습 weight에서 새로 시작해
oversampling 효과만 비교한다. 중단된 run은 `--resume`으로 재개할 수 있다.

```powershell
.venv\Scripts\python.exe scripts\train_e2b_addverb.py
```

결과는 `reports/e2b_addverb_report.md`, `reports/e2b_class_results.csv`,
`reports/experiment_results.csv`와
`runs/e2b_addverb/yolo11s_e2b_addverb/weights/best.pt`에서 확인한다.

## YOLOE text-prompt zero-shot 평가

Addverb로 추가 학습하지 않은 YOLOE-11S에 7개 클래스의 영어 설명을 입력하고,
누출 방지된 test split 전체 1,992장을 평가한다. YOLOE 공식 checkpoint는
segmentation 모델이지만 Addverb에는 bbox 라벨만 있으므로, mask 지표를 만들지
않고 공통 bbox 평가기로 YOLOE와 fine-tuned YOLO11s를 함께 비교한다.

```powershell
uv pip install --python .venv\Scripts\python.exe -r configs/requirements/requirements-yoloe.txt
.venv\Scripts\python.exe scripts\evaluate_yoloe_addverb.py
```

YOLOE-26S도 같은 evaluator로 비교하려면 가중치만 지정한다. 모델별 결과는
서로 덮어쓰지 않고 별도 파일로 저장된다.

```powershell
.venv\Scripts\python.exe scripts\evaluate_yoloe_addverb.py `
  --yoloe-weight weights\pretrained\yoloe-26s-seg.pt
```

YOLOE prompt는 `data/processed/addverb_v2_grouped/yoloe_prompts.yaml`에서
확인할 수 있다. 기본 평가는 AP 계산용 confidence 0.001, 결과 해석용
confidence 0.25, IoU 0.5를 사용한다. 결과는
`reports/yoloe_addverb_report.md`, `reports/yoloe_addverb_class_results.csv`,
`reports/yoloe_addverb_error_images.csv`, `reports/confusion_matrix` 및
`reports/prediction_samples/yoloe_addverb`에 저장한다.

## Addverb 기준 반자동 재라벨링 후보 생성

LOCO와 AI-Hub 이미지를 Addverb Warehouse의 7개 클래스(`AMR`, `cart`,
`forklift`, `ladder`, `pallet`, `palletjack`, `person`)로 다시 검토하기 위한
후보를 생성한다. Addverb 학습 YOLO11s와 Grounding DINO를 사용하며 SAM은
사용하지 않는다.

```powershell
uv pip install --python .venv\Scripts\python.exe -r configs/requirements/requirements-relabel.txt
.venv\Scripts\python.exe scripts\generate_relabel_candidates.py `
  --datasets loco aihub `
  --limit 300 `
  --output data\processed\addverb_relabel_candidates_pilot_v2
```

LOCO의 `forklift`, `pallet`, `pallet_truck`과 AI-Hub의 `person`처럼 의미가
정확히 같은 원본 박스만 보존한다. AI-Hub의 `fixed_object`와
`moving_object`는 여러 물체가 섞인 거친 클래스이므로 세부 클래스로 자동
변환하지 않는다. `stillage`와 `small_load_carrier`도 `cart`로 억지 통합하지
않는다.

출력은 의도적으로 일반 `labels`가 아닌 `candidate_labels`에 저장되며, 모든
metadata는 `review_status=needs_review`, `is_ground_truth=false`다. 따라서
사람이 박스와 클래스를 확정하기 전에는 학습에 사용할 수 없다. 600장 파일럿의
수치와 시각 검수 결과는 `reports/relabel_candidate_pilot_report.md`에서 확인한다.

600장을 CVAT에서 검수할 이미지 ZIP과 YOLO 1.1 annotation ZIP으로 묶으려면
다음 명령을 실행한다. 데이터셋별 300장 Task로 나누며, 원본 파일명과 CVAT
프레임명의 대응표도 함께 만든다.

```powershell
.venv\Scripts\python.exe scripts\package_cvat_relabel_review.py
```

생성물은 `data/processed/cvat_relabel_pilot_v2`에 저장된다. CVAT에서 해야 할
구체적인 순서는 같은 폴더의 `CVAT_REVIEW_GUIDE.md`를 따른다.

CVAT 검수 완료 ZIP을 `data/processed/cvat_exports`에 저장한 뒤 후보 품질을
비교하려면 다음 명령을 실행한다. 후보 출처별 승인·삭제, 클래스 변경, 새로 추가한
누락 객체를 IoU 0.5 기준으로 집계한다.

```powershell
.venv\Scripts\python.exe scripts\analyze_cvat_relabel_review.py
```

첫 50장 검수 결과로 AI-Hub 라벨링 보조 seed 모델을 만들고 다음 100장 후보를
준비하는 명령은 다음과 같다. 다음 100장은 seed 50장과 촬영 시퀀스가 겹치지
않으며 Grounding DINO를 사용하지 않는다.

```powershell
.venv\Scripts\python.exe scripts\prepare_aihub_seed_dataset.py
.venv\Scripts\python.exe scripts\train_aihub_seed_adaptation.py
.venv\Scripts\python.exe scripts\generate_aihub_seed_candidates.py
.venv\Scripts\python.exe scripts\package_cvat_relabel_review.py `
  --input data\processed\aihub_seed_candidates_batch1 `
  --output data\processed\cvat_aihub_seed_batch1 `
  --datasets aihub
```

CVAT 입력 파일은 `data/processed/cvat_aihub_seed_batch1`에 생성된다. 이 seed
모델은 최종 모델이 아니라 다음 사람 검수량을 줄이는 active-learning 용도다.

첫 50장과 다음 100장 검수를 완료한 뒤에는 두 export를 합친 Seed v2를 만든다.
AI-Hub의 유사한 연속 프레임이 평가를 부풀리지 않도록 `S_I_###` 촬영 시퀀스
단위로 train/validation/test를 분리한다. Seed v1은 첫 50장 일부를 이미 봤기
때문에 재사용하지 않고, AI-Hub를 보지 않은 Addverb E2B에서 새로 학습한다.

```powershell
.venv\Scripts\python.exe scripts\prepare_aihub_seed_v2.py
.venv\Scripts\python.exe scripts\train_aihub_seed_adaptation.py `
  --data data\processed\aihub_seed_v2\data.yaml `
  --weight runs\e2b_addverb\yolo11s_e2b_addverb\weights\best.pt `
  --run-name yolo11s_aihub_seed_v2 `
  --report reports\e6_aihub_seed_v2_report.md `
  --epochs 25 --patience 8
```

Seed v2로 다음 300장 후보를 생성하되 실제 CVAT 검수는 100장씩 진행한다.
아래 첫 작업용 패키지는 `data/processed/cvat_aihub_seed_batch2a`에 이미 생성돼
있다. COCO 후보 JSON을 가져오고 모든 프레임을 확인한 뒤에만 export한다.

```powershell
.venv\Scripts\python.exe scripts\generate_aihub_seed_candidates.py `
  --manifest data\processed\aihub_seed_v2\next_batch_manifest.csv `
  --weight runs\e6_aihub_seed\yolo11s_aihub_seed_v2\weights\best.pt `
  --output data\processed\aihub_seed_candidates_batch2 `
  --minimum-confidence 0.15
.venv\Scripts\python.exe scripts\package_cvat_relabel_review.py `
  --input data\processed\aihub_seed_candidates_batch2 `
  --output data\processed\cvat_aihub_seed_batch2a `
  --datasets aihub --limit-per-dataset 100
```

첫 100장 검수가 끝난 뒤 같은 후보에서 겹치지 않는 두 번째·세 번째 100장을
만들 때는 각각 `--offset-per-dataset 100`, `--offset-per-dataset 200`을 사용한다.
검수되지 않은 묶음은 export하거나 학습 데이터에 포함하지 않는다.

현재 150장에는 AMR·ladder 양성이 없지만 두 클래스를 taxonomy에서 삭제한 것은
아니다. Addverb replay로 7개 출력 클래스를 유지하고, AI-Hub에서 실제 양성이
확인될 때만 사람 검수 라벨을 추가한다. 후보 라벨은 검수 전 학습에 사용하지 않는다.

## 아직 남은 단계

반자동 후보 사람 검수, 승인 라벨만 모은 통합 데이터셋 생성, 재학습 및 데이터셋별
고정 test 평가, 현장 외부 데이터 평가, ROS2 연결이 남아 있다. 현재 단계의 전체
수치와 한계는 `reports/project_report.md`를 기준으로 확인한다.

## Isaac Sim 합성 데이터 준비

합성 데이터는 실사 Train을 보완하는 별도 실험으로 관리한다. 전체 계획과 채택
기준은 `docs/plans/SYNTHETIC_DATASET_PLAN.md`, 자산·카메라·랜덤화 설정은
`configs/isaac_sdg_v1.yaml`에 있다.

Isaac Sim을 설치하기 전에도 설정과 승인된 자산을 확인할 수 있다.

```powershell
.venv\Scripts\python.exe scripts\generate_isaac_sdg.py --validate-config
```

전용 Python 3.12 환경 `C:\Users\RND-001\i61`에 Isaac Sim 6.1 전체 번들이
설치되어 있다. 현재 설정은 Gemini 335L 전면 중앙 RGB 카메라
(`1280x800`, 약 `fx=596.81`, `fy=593.02`, 높이 `0.30m`)와 도면 기반
`29x12.122m` 시험장을 사용한다. `AMR`, `cart`, `forklift`, `palletjack`,
`person` 5개 클래스의 bbox는 Replicator가 자동 생성한다. 배경은 공식
`Simple_Warehouse/warehouse_multiple_shelves.usd`를 90도 회전해 사용한다. 현재 검증본에는
실재 USD가 확인되지 않은 충전 스테이션, AMR lift, 가드레일과 추가 컨베이어를
임의 형상으로 만들지 않았다. 따라서 배경과 탐지 대상에 placeholder cube나
절차 생성 구조물이 없다.
창고 자체 semantic은 변환 단계에서 제외하되, 공식 환경에 포함된 `cart`는
검증된 배경 객체로 허용해 YOLO 라벨에 포함한다. 생성 대상의 semantic은 항상
활성화하고, 숨길 대상은 화면 밖으로 이동한다. 실제 annotator bbox가 심하게
겹치거나 bbox 수가 비정상적인 프레임은 객체만 누락시키지 않고 프레임 전체를
제외한다.

아래 smoke test는 AMR 2종과 나머지 클래스 각 1종만 로드한다. 전체 승인
자산은 메모리와 USD 초기화 시간을 줄이기 위해 4개 shard로 나눠 로드한다.
40장 검증 preview는 shard당 10장씩 생성한다.
프로필 기본 장수는 shard 전체 합계이며 자동 분배된다(예: dry run 100장은
4개 shard에 25장씩). `--frames`를 직접 지정하면 해당 shard의 장수다.

```powershell
$env:OMNI_KIT_ACCEPT_EULA='YES'
C:\Users\RND-001\i61\Scripts\python.exe scripts\generate_isaac_sdg.py `
  --profile preview --scenario mixed --frames 2 `
  --camera-profile robot_front --smoke-test-assets --run-name smoke_2 --headless

foreach ($idx in 0..3) {
  C:\Users\RND-001\i61\Scripts\python.exe scripts\generate_isaac_sdg.py `
    --profile preview --scenario mixed --camera-profile robot_front `
    --frames 10 --run-name dense_real_preview_40_v4 --asset-shards 4 `
    --asset-shard-index $idx --headless
}
```

Replicator BasicWriter 출력을 YOLO로 변환하고 검사한다.

```powershell
foreach ($idx in 0..3) {
  $id = $idx.ToString('00')
  .venv\Scripts\python.exe scripts\convert_isaac_replicator_to_yolo.py `
    --input "data\raw\isaac_sdg_v1\preview\mixed\robot_front\preview_20\shard_${id}_of_04" `
    --output "data\processed\isaac_sdg_v1_preview_shard${idx}" `
    --config configs\isaac_sdg_v1.yaml
}

.venv\Scripts\python.exe scripts\merge_isaac_yolo_shards.py `
  --inputs data\processed\isaac_sdg_v1_preview_shard0 `
           data\processed\isaac_sdg_v1_preview_shard1 `
           data\processed\isaac_sdg_v1_preview_shard2 `
           data\processed\isaac_sdg_v1_preview_shard3 `
  --output data\processed\isaac_sdg_v1_preview_20

.venv\Scripts\python.exe scripts\audit_isaac_sdg.py `
  --dataset data\processed\isaac_sdg_v1_preview_20 `
  --report reports\isaac_sdg_v1_preview_20_audit.md `
  --figures reports\isaac_sdg_v1_preview_20_figures
```

단색 검증용 shell을 사용한 과거 preview는 객체 크기와 라벨 파이프라인
검증용일 뿐 배경 품질 기준에는 사용하지 않는다. 현재 기준 검증본은
`data/processed/isaac_sdg_v1_dense_real_preview_40_v4`이다. 이전 sparse preview와
semantic visibility 수정 전 v2/v3 결과는 학습에 사용하지 않는다.

2026-09-22 실제 자산 전용 검증 preview는 4개 shard, 40장, 84개 객체다.
클래스별 bbox는 AMR 12, cart 37, forklift 7, palletjack 11, person 17이며
빈 장면 1장도 포함한다. YOLO 좌표, 이미지-라벨 연결, 검은 렌더, 정확 중복
검사를 통과했고 거부 bbox는 0개다. 객체 중심 간 안전 반경을 적용해 동일 평면에서
실제 차체가 서로 관통하는 배치는 렌더 전에 억제한다.
DigitalTwin 카트와 Reallusion Worker의 센티미터 단위에는 `0.01` scale을
적용하고, USD 실제 외형과 FOV로 배치 가능 거리를 계산한다. 자산별 instance
의미를 함께 기록해 복합 USD의 차체·바퀴 박스를 객체 하나로 합친다. 과거
640x640 Dolly/forklift 100장과 단위·외형 보정 전 preview는 학습에 사용하지 않는다.

복잡도 검증본 `data/processed/isaac_sdg_v1_complex_clutter_preview_20_v1`은
공식 팔레트 3종, 카드보드 박스 4종, KLT 빈을 랙 가장자리와 작업 구역에
추가한 `stress` 장면이다. 20장 중 초소형 target bbox가 생긴 1장은 객체만
누락시키지 않고 프레임 전체를 제외했다. 최종 19장, 53 bbox이며 AMR 10,
cart 20, forklift 6, palletjack 5, person 12다. 빈 렌더와 거부 bbox는 0건이다.

추가 복잡도 검증본 `data/processed/isaac_sdg_v1_complex_v2_preview_24`는 위
clutter에 공식 컨베이어, 포장 작업대, 소화기 스탠드, 폐유통, 분리수거함,
이동식 사다리, 철제 비계를 더한 `complex` 장면이다. 24장 중 초소형·과가림
기준을 통과하지 못한 2장을 프레임 전체로 제외해 최종 22장, 58 bbox를
보존했다. 클래스별 bbox는 AMR 13, cart 21, forklift 7, palletjack 6,
person 11이며 빈 렌더, 정확 중복, 변환 중 거부 bbox는 모두 0건이다.

카트 수동 검토 결과 구동형 하부 또는 불완전 렌더가 확인된
`cart_tools_trolley`, `cart_trash_trolley`, `cart_steel_box_truck`,
`cart_picking_trolley`, `cart_wire_tilt` 5종은 2026-09-22 승인 목록에서
제외했다. 이후 생성은 남은 독립 카트 14종과 Simple Warehouse 내장
pushcart만 사용한다. 제외 전 preview는 구조 검증 기록으로만 보존한다.
`cart_luggage_platform`과 `cart_storage_bin`은 NVIDIA 공식 썸네일에서 각각
비자율 4륜 평판 카트와 3단 수납 카트임을 재확인하여 최종 포함한다.

100장 dry run `dry_run_100_v1`은 `mixed` 25장, `stress` 25장,
`complex` 50장으로 생성했다. 자동 품질 gate에서 초소형·과가림 target이
있는 8장을 프레임 단위로 제외하여 최종 92장(train 59/audit 33), 213 bbox를
보존했다. 클래스별 bbox는 AMR 43, cart 72, forklift 26, palletjack 28,
person 44다. 빈 hard-negative 5장, 정확 중복 0건, YOLO 좌표 오류 0건,
변환 중 거부 bbox 0건이다. contact sheet 육안검사에서도 공중 객체,
구조물 전체를 잡는 bbox, 객체의 심한 바닥 침투는 발견되지 않았다. 16px 미만
bbox는 AMR 8개와 cart 27개로, 저시점 원거리 탐지 난이도를 반영한 사례이므로
이번 pilot에서는 유지하되 실제 성능 비교 시 크기 구간별 AP를 따로 본다.
랜덤 표본에서 노출되지 않은 `cart_storage_bin`과
`cart_stainless_security`은 별도 4장 one-target coverage run으로 다시
렌더해 외형과 자동 bbox를 확인했으며, 이 확인본은 위 92장 통계에는 합치지 않았다.

500장 pilot `pilot_500_v1`은 `mixed` 100장, `stress` 150장,
`complex` 250장으로 생성했다. 각 난이도에서 2개 자산 shard와 서로 다른 seed를
사용했다. 생성 target AMR·cart는 카메라 9m 안쪽으로 제한하고, 공식 창고에
고정된 배경 pushcart는 16px 이상일 때만 라벨로 사용한다. 40장 사전 검증에서
16px 미만 비율은 AMR 0/18, cart 1/19로 감소했다.

500장 중 과도한 bbox 겹침 24장과 초소형·과가림 target 5장을 제외해 최종
471장(train 394/audit 77), 1,092 bbox를 보존했다. 클래스별 bbox는 AMR 177,
cart 369, forklift 118, palletjack 232, person 196이다. 16px 미만은 AMR
24개(13.6%), cart 0개, palletjack 1개, person 3개다. 빈 hard-negative
19장, 정확 중복 0건이며 이미지-라벨 연결과 YOLO 좌표 범위를 통과했다.
승인 카트 14종은 모두 실제 프레임에 등장했고 제외 카트 5종은 0건이다.

## 사람 WBF 결합 INT8 (현재 IPC 전달 후보)

기존 5종 모델(epoch22)과 COCO YOLO11s를 함께 실행하고, **사람 박스만** Weighted Boxes
Fusion으로 합친다. 나머지 4종은 기존 모델 결과 그대로다. 재학습은 없다. 설정(가중치
기존2:COCO1, IoU0.55, conf0.25, 결합 입력 원점수 0.05 이상)은 세 실사 Validation에서
고르고 고정 Test에서 한 번 확인했다. 수치와 한계는 `reports/project_report.md`의
"사람 WBF 결합" 절을 기준으로 한다.

```powershell
# Validation 비교(PT 또는 INT8). Test 확인은 --split test와 별도 --output 사용
.venv\Scripts\python.exe scripts\compare_person_fusion.py all --backend int8 --output reports\person_fusion_v1_int8
# COCO YOLO11s INT8 변환(기존 epoch22 INT8과 같은 보정 1,000장)
.venv\Scripts\python.exe scripts\quantize_coco_person_openvino.py
# CPU 속도 비교(다른 python 실행 중이면 측정 거부)
.venv\Scripts\python.exe scripts\benchmark_person_hybrid_int8.py --wbf 2,1,0.55,0.25 --output reports\새_결과.json
```

- Windows 카메라 단독 시험: `artifacts/AMR_INT8_WBF_Hybrid_Test`(바탕화면 복사본)의 `실행.cmd`
- IPC용 ROS2 전달본: `artifacts/AMR_IPC_INT8_WBF_Test` (설치·실행은 폴더 안 `사용방법.txt`)
- VLM과 함께 쓸 때 카메라는 VLM의 `ros2 launch vlm_bridge camera.launch.py` 하나만 연다.
  순서는 카메라 → `ros2 launch amr_vision vision.launch.py`(start_camera 없이) → VLM이다.
  카메라 해상도·정렬 설정은 VLM `launch/vlm.launch.py`의 `CAMERA_ARGS`에서만 바꾼다.
- 같이 쓸 때 `detect.py`, `predict_camera.py`, `start_camera:=true`처럼 카메라를 직접 여는 실행은 하지 않는다.

## 실제 사진·영상으로 COCO→실사 모델 시험

`scripts/predict_real_media.py`는 새 LOCO 촬영 세션 분할(v3)에서 검증셋으로
선택한 `COCO → 실사 30 epoch` 모델(`direct_real30/weights/epoch24.pt`)을
기본으로 사용한다. 단일 사진, 영상 또는 같은 폴더의 사진·영상을 입력할 수 있다.

```powershell
.venv\Scripts\python.exe scripts\predict_real_media.py --input "C:\path\to\photo.jpg" --show
.venv\Scripts\python.exe scripts\predict_real_media.py --input "C:\path\to\video.mp4" --max-frames 300
.venv\Scripts\python.exe scripts\predict_real_media.py --input "artifacts\real_media_test\test.mp4" --show --max-frames 300
.venv\Scripts\python.exe scripts\predict_real_media.py --input "C:\path\to\media_folder" --conf 0.15 --device cpu
```

기본 추론 입력은 640, confidence는 0.25, NMS IoU는 0.7이다. 결과는
`artifacts/real_media_test/<실행시각>/`에 생성되며 `annotated/`의 박스 표시
이미지·MP4, 프레임별 클래스·점수·원본 픽셀 좌표가 담긴 `detections.jsonl`,
파일별 개수와 설정을 기록한 `summary.json`을 포함한다. `--output`으로 새
결과 폴더를 지정할 수도 있다. 기존 결과 폴더가 비어 있지 않으면 덮어쓰지 않는다.

영상은 기본적으로 원본 해상도·FPS로 새 MP4를 만들지만 오디오는 보존하지 않는다.
`--output-max-width 1920`을 지정하면 저장 영상만 비율을 유지해 축소한다.
모델 입력은 정사각형 letterbox·FP32이며, JSONL의 박스 좌표는 원본 픽셀 기준이다. 긴 영상은
`--max-frames`로 먼저 짧게 확인할 수 있다. `--show`를 주면 탐지 박스를 적용한
사진 또는 영상 프레임을 창에 표시한다. 사진은 키를 누를 때까지 창에 남고,
폴더 입력에서는 아무 키나 누르면 다음 사진으로 넘어간다. `Q`, `Esc` 또는 사진
창 닫기로 중단하면 그때까지 처리된 결과와 기록은 저장된다. 영상 미리보기는 모델 처리 속도로
보여주는 미리보기로, 원본 FPS나 실시간 카메라 처리 성능을 보장하지 않는다.
폴더 입력은 바로 아래 파일만
처리한다. 이 도구는 정답 라벨이 없는 영상의 **정성 검사**용이며 출력 박스나
처리 FPS가 실제 현장 mAP 또는 J4012 실시간 성능을 뜻하지 않는다.

## Gemini 335L RGB 실시간 객체탐지 (Windows)

`scripts/predict_camera.py`는 연결된 카메라의 RGB 영상을 기존 `.pt` 모델에
입력해 박스·클래스명·confidence·PC 처리 FPS를 표시한다. 기본 가중치는
현재 Hailo 변환의 원본인 `coco_synthetic_mixed_v1/yolo11s_coco_real_synthetic30/weights/epoch22.pt`이다.
가중치의 클래스는 실제 학습 YAML과 대조하며, 과거 taxonomy의 ID를 복사하지 않는다.
현재 클래스는 `AMR, cart, forklift, palletjack, person`이다.

가장 간단한 실행 방법은 탐색기에서 `scripts/start_camera_detection.cmd`를
더블클릭하는 것이다. PowerShell에서 프로젝트 폴더를 열었다면:

```powershell
.\scripts\start_camera_detection.cmd
```

RGB 장치를 이름으로 자동 선택한다. 2026-10-07 이 PC의 실제 DirectShow 목록은
`[0] Orbbec Gemini 335L Depth Camera`, `[1] Orbbec Gemini 335L RGB Camera`였다.
다른 PC 또는 USB 재연결 후 번호는 달라질 수 있으므로 **0번을 가정하지 않는다**.
Depth/IR 장치를 번호로 지정해도 RGB 모델에 입력하지 않도록 거부한다.

- **Q / Esc / 창의 X 버튼 / Ctrl+C:** 실행 종료 및 카메라 해제
- 기본 입력 영상: 640×480·30 FPS 요청, 실제 수신 해상도·장치 보고 FPS도 출력
- 모델 입력: 비율 유지 letterbox로 640×640, FP32 추론, confidence 0.25·NMS IoU 0.7
- 추론 장치: CUDA가 가능하면 GPU0, 그렇지 않으면 CPU. 실제 선택 장치를 출력하며 `--device`로 지정 가능
- 사진·영상·annotation 저장 및 학습 없음. Depth·거리 계산·Tracking·HAR/HEF 실행·안전 제어 없음

장치 목록 확인과 설정 변경:

```powershell
.\scripts\start_camera_detection.cmd --list-cameras
.\scripts\start_camera_detection.cmd --conf 0.15
.\scripts\start_camera_detection.cmd --device cpu
.\scripts\start_camera_detection.cmd --width 1280 --height 800
```

다른 가중치는 `--weight`, 그 가중치의 학습 YAML은 `--data`로 함께 지정한다.
컬러 카메라가 여러 대이면 `--camera-index` 또는 `--camera-name`으로 지정한다.
카메라가 요청한 해상도/FPS를 지원하지 않으면 실제 수신 설정으로 진행하며 경고를 출력한다.
confidence를 낮추면 미탐이 줄 수도 있지만 오탐도 증가한다. 이 프로그램은 정답
라벨 없는 현장 정성 검사이며, 표시 confidence를 정확도나 안전 판단으로 사용하지 않는다.
2026-10-07 처음에는 사용자 요청으로 confidence를 0.20으로 낮췄지만, 이후 요청으로
PT와 HAR 프로그램 모두 기본값을 **0.25**로 맞췄다. 기존 0.20 실행 기록과
오류 갤러리는 당시 조건 그대로 보존한다. 실행 중인 프로그램은 재실행해야 한다.
명시적으로 `--conf`를 지정했다면 해당 인자가 기본값보다 우선한다.

창 없는 짧은 점검과 선택적인 실행 JSON 저장:

```powershell
.\scripts\start_camera_detection.cmd --headless --max-frames 90 --report reports\gemini_check_new.json
```

`--report`는 기존 파일을 덮어쓰지 않는다. 장치/모델 해시/설정/처리량만 기록하고
이미지나 영상은 저장하지 않는다. 박스 출현 횟수는 여러 프레임에서 같은 객체를
반복 집계한 값이며 고유 객체 수가 아니다. 첫 3프레임을 제외한 loop FPS는 카메라
대기·전후처리·추론·그리기 및 GUI 이벤트 처리의 PC 처리율이며, 센서 노출부터의
지연이나 Hailo-10H 속도가 아니다. headless에서는 창 표시 비용이 빠진다.

현재 `.venv`에는 실제 실행에 필요한 `pygrabber==0.2`, `comtypes==1.4.17`을
추가했다. 기존 PyTorch·Ultralytics·OpenCV 버전은 바꾸지 않았다. 같은 모델 실행
환경에 이름 조회 패키지만 추가하려면:

```powershell
uv pip install --python .venv\Scripts\python.exe --no-deps -r configs/requirements/requirements-camera.txt
```

RGB UVC 입력만 사용하므로 Orbbec SDK/Viewer 설치는 필수가 아니다. 카메라를
열지 못하면 Viewer·Windows 카메라·화상회의 앱 등 장치를 점유한 프로그램을 닫고,
Windows의 카메라/데스크톱 앱 접근 허용 및 USB 연결을 확인한다. 위 `.cmd`는
Windows DirectShow 입력용이다. 같은 Python 카메라 루프는 Linux V4L2도 지원하며
Linux의 실제 `/dev/video*` RGB 노드를 사용한다. WSL은 아래 USB 연결이 필요하다.

연결된 Gemini 335L에서 headless 30프레임 및 실제 창 표시 90프레임 검사를 통과했다.
90프레임 표시 검사에서는 GPU0·640×480 수신·640 모델 입력으로 warm-up 후
약 30.04 loop FPS, 평균 모델 추론 5.52ms를 기록했다. 짧은 사무실 점검 결과이며
지속 운용 성능·탐지 정확도·Hailo 성능을 보장하지 않는다.

## 녹화 영상으로 현재 카메라 모델 점검

`predict_real_media.py`의 기본 가중치는 이전 직접 실사 모델이다. 현재 카메라·HEF 원본
모델을 검사하려면 가중치와 confidence를 명시한다. 원본 영상은 수정하지 않는다.

```powershell
& .\.venv\Scripts\python.exe -X utf8 scripts\predict_real_media.py --input "영상의 절대 경로.mp4" --weight runs\coco_synthetic_mixed_v1\yolo11s_coco_real_synthetic30\weights\epoch22.pt --conf 0.25 --iou 0.7 --imgsz 640 --device 0 --output-max-width 1920 --output artifacts\real_media_test\새_실행명
```

추론 완료 후 `scripts/analyze_video_detections.py`로 전체 시간 균등 표본 및 클래스별
점수·예측 크기 극단값의 원본/예측 비교 이미지를 만들 수 있다. 모델 재추론은 하지 않는다.

```powershell
& .\.venv\Scripts\python.exe -X utf8 scripts\analyze_video_detections.py --result artifacts\real_media_test\새_실행명 --sequence S_I_051
```

`review/statistics.json`은 프레임별 탐지 빈도이고, `review/review_manifest.json`은
표본 선택 이유·시각·박스 목록이다. `pair_*.jpg`는 왼쪽 원본/오른쪽 예측,
`contact_*.jpg`는 비교 목록이다. 기존 `review` 폴더는 덮어쓰지 않는다.
전체 구간을 일정 시간 간격으로 직접 확인하려면 별도의 새 폴더를 지정한다.
마지막 프레임도 포함하지만, 간격 사이의 모든 프레임을 검수하는 것은 아니다.

```powershell
& .\.venv\Scripts\python.exe -X utf8 scripts\analyze_video_detections.py --result artifacts\real_media_test\새_실행명 --sequence S_I_051 --interval-seconds 5 --review-output artifacts\real_media_test\새_실행명\review_5sec
```

시각 검수 결과는 예측 빈도와 구분하고, 판단이 모호한 객체와 중복 박스를 별도로
기록한다. 일정 간격에서 발견한 오류를 전체 영상 오류 수로 확대 추정하지 않는다.

직접 판정한 오류에 추가 박스를 표시하려면 같은 스크립트에 `--findings`(수동 판정 JSON),
`--regions`(미탐 참고 영역·중복 예측 인덱스), `--font`(한글 TTF)를 지정한다.
오탐/중복은 실제 모델 좌표를 사용하지만 미탐은 사람이 확인한 참고 영역이므로
정답·학습 라벨로 사용하지 않는다. `--review-output`은 기존에 없는 새 폴더여야 한다.
결과의 `index.html`을 브라우저로 열면 유형/클래스 필터·확대 캡처를 볼 수 있다.
`false_positive`·`false_negative`·`duplicates` 폴더에는 유형별 캡처와 확대 목록,
`uncertain`에는 확정 집계에서 제외한 원본 장면이 들어간다.

`--sequence`는 실제 촬영 시퀀스 식별자이며 `--train-manifest`로 해당 모델의 실제
학습 목록을 지정한다. 기본값은 위 epoch22 모델의 학습 목록이다.

이 자료는 정답 annotation이 아니므로 mAP·Precision·Recall 또는 자동 오탐/미탐 수를
계산하지 않는다. 같은 객체의 여러 프레임 박스가 중복 집계되며 고유 객체 수가 아니다.
원본이 Validation 폴더에 있어도 같은 촬영 시퀀스가 학습에 포함됐다면 독립 외부 시험으로
해석하지 않는다. `.pt` GPU 검사이며 Hailo 실기기 검증도 아니다.

## HAR 객체탐지 실행 (Windows 시작 / 일반 Linux 직접 실행)

**현재 상태(2026-10-07): 사용자가 직접 확인하도록 HAR SDK 실행을 다시 활성화했다.**
`configs/har_inference.yaml`의 `allow_sdk_emulation: true`로 아래 실행기/아이콘이
동작한다. 실제 입력 영상으로 Linux CPU SDK가 HAR 양자화 연산을 수행하며,
가짜 예측이나 PT 모델로의 대체가 아니다. Hailo 칩 실행과는 구분한다.
실제 Hailo 실행에는 HEF와 연결된 Hailo 장치가 필요하다.

`scripts/predict_har.py`는 현재 `amr_yolo11s_quantized.har`를 Hailo SDK의
`SDK_QUANTIZED` context로 실행한다. 기본 임계값은 기존 PT 카메라·영상 프로그램과
동일한 **0.25**, NMS IoU는 0.7이다. 모델/원본/학습 라벨은 수정하지 않는다.
HAR 안의 실제 raw head 순서·shape와 양자화 보고서의 SHA-256을 대조한다.

가장 간단한 방법: `scripts/start_har_detection.cmd` 더블클릭.
현재 PC의 Windows PowerShell에서 실행하려면:

```powershell
C:\Users\RND-001\prj\amr_detection\scripts\start_har_detection.cmd
```

Windows가 카메라를 받고 박스 창을 띄우며, 기존 Ubuntu-24.04 SDK에 추론만 요청한다.
Hailo 장치/USB passthrough/네트워크 서버/프레임 임시 파일은 필요 없다.
현재 PC 설정은 `configs/har_inference.yaml`에서 관리하며 `--wsl-distro`,
`--wsl-python`, `--threads`, `--timeout`으로 바꿀 수 있다.
입력은 비율 유지 640×640 RGB 0..255이며 HAR 내부에서 정규화하므로 /255를 중복 적용하지 않는다.
카메라의 **Q/Esc/창 닫기/Ctrl+C** 종료·Depth 장치 거부 등 기존 보호를 재사용한다.

짧은 창 없는 카메라 점검:

```powershell
& C:\Users\RND-001\prj\amr_detection\.venv\Scripts\python.exe -X utf8 C:\Users\RND-001\prj\amr_detection\scripts\predict_har.py --headless --max-frames 4 --report C:\Users\RND-001\prj\amr_detection\reports\har_camera_new.json
```

사진·영상·폴더는 같은 프로그램에 `--input`을 지정한다. `--show`는 선택적 창 표시,
`--max-frames`는 영상당 처리 제한이다. 결과는 기본 `artifacts/real_media_test/날짜시각` 또는
`--output` 폴더의 박스 이미지/영상·원본 좌표 `detections.jsonl`·`summary.json`이다.
HAR 표시본에는 에뮬레이션 문구를 넣고 JSON에는 모델 해시/CPU 스레드/실행 위치와
프레임별 SDK 추론 시간·전후처리 및 왕복 포함 시간을 분리해 기록한다. 비어 있지 않은
결과 폴더/기존 카메라 보고서는 덮어쓰지 않는다. SDK 오류를 빈 검출로 처리하지 않는다.

```powershell
& C:\Users\RND-001\prj\amr_detection\.venv\Scripts\python.exe -X utf8 C:\Users\RND-001\prj\amr_detection\scripts\predict_har.py --input "C:\path\to\video.mp4" --max-frames 20 --show
```

이 코드는 **WSL 전용이 아니다**. SDK가 설치된 일반 Linux에서는 직접 실행한다.
프로젝트를 다른 곳으로 옮긴 경우 모델/보고서 경로는 `--har`, `--export-report`,
`--quantization-report`로 지정한다. 현재 파일 검사는 기존 5-class/6-head HAR 구조용이며,
임의의 다른 HAR가 같은 모델이라고 가정하지 않는다.

```bash
/home/rnd-001/amr-hailo/.venv/bin/python /mnt/c/Users/RND-001/prj/amr_detection/scripts/predict_har.py --transport direct --input /path/to/image.jpg
```

Windows 네이티브 Python에 HAR를 바로 올리는 방식은 지원하지 않는다. Windows 시작
프로그램도 **추론 엔진은 Linux SDK**이다. `start_har_detection.cmd`는 Windows
DirectShow 입력이며, 아래 `start_har_linux_camera.cmd`는 Linux V4L2 입력이다.
CPU 에뮬레이션은 PT CUDA보다 느리며 모델 로딩/첫 추론에 초기화 시간이 필요하다.
표시 FPS/SDK 시간은 Hailo-10H 실기기 속도·정확도·bit-exact 동등성을 의미하지 않는다.
HAR 실행과 HEF 실기기 추론은 서로 다른 검사이다.

이번 기능 검사는 Windows→WSL 영상 2프레임 및 Linux SDK 직접 이미지 1장 저장까지
통과했다. 단일 이미지 첫 추론은 약 17.74초로, 이 값은 warm-up 이후 처리량이 아니며
실시간 카메라에 충분한 속도가 아니다. 당시 구현은 매 프레임 SDK infer를 호출하여
준비 비용도 포함됐다. 아래 후속 수정에서 추론 함수를 재사용하도록 변경했다.
카메라 창은 해당 프레임 응답 뒤 갱신되므로 Q/창 닫기 반응도
늦을 수 있으며, 대기 중에는 터미널 Ctrl+C로 종료할 수 있다.
당초 Gemini RGB의 DirectShow 열기가 실패했으나, 후속 Linux V4L2 검사에서는
실물 RGB 수신·HAR 추론·WSLg 창 표시까지 완료했다. Windows 열기 실패의 원인이
같은 것이라고 단정하지 않는다. 아래 별도 실행 기록을 참고한다.
예측 성공은 정답 성능 검증이 아니며 사람이 포함된 전체 평가를 새로 한 것도 아니다.

### Linux 카메라 클릭 실행 / 현재 PC에서 WSL 카메라 실행

현재 PC에서는 **`scripts/start_har_linux_camera.cmd`를 더블클릭**한다.
카메라 수신과 HAR 추론 모두 Ubuntu-24.04에서 실행하고, 창은 WSLg로 표시한다.
confidence 기본값0.25이며 USB가 이미 WSL에 연결되어 있어야 한다.
현재 CPU 스레드는 `threads: 0`으로 프로그램의 제한 없이 런타임 기본값을 사용한다.
TF/PyTorch/OpenCV의 스레드 수·CPU affinity·사용률·메모리 상한을 임의로 지정하지 않는다.
현재 PC의 CPU10개가 WSL에도 모두 보인다. GPU 실행을 뜻하지는 않으며 현재 HAR
TF 경로는 호환성 확인이 완료된 CPU 연산이다. 이전4스레드 측정 기록은 그대로 보존한다.
이 실행 파일은 설치·USB 공유·관리자 권한 변경을 자동 수행하지 않는다.

```powershell
C:\Users\RND-001\prj\amr_detection\scripts\start_har_linux_camera.cmd
```

SDK와 GUI가 설치된 일반 Linux에서는 보관된 `artifacts/legacy_har/HAR_Camera.desktop`을 파일 관리자에서
실행한다. 처음에는 파일 관리자의 '실행 허용'이 필요할 수 있다. 현재 생성된
아이콘의 경로는 이 PC의 `/mnt/c/...`이므로 프로젝트를 다른 Linux로 옮기면
새 위치에서 아래 설치기를 실행해 아이콘을 다시 만든다. 기존 아이콘은 덮어쓰지
않으며 `--output`으로 새 위치를 지정할 수 있다.

```bash
python3 scripts/install_linux_har_launcher.py --output "$HOME/Desktop/HAR_Camera.desktop"
```

Linux SDK Python은 `HAR_PYTHON` 환경변수, 프로젝트 `.venv-hailo/bin/python`, 실제
환경 조사 JSON의 실행 경로 순으로 찾는다. 다른 Linux 환경이라면 SDK Python을
명시한다. 별도 패키지/드라이버를 임의로 설치하거나 Windows 가상환경을 사용하지 않는다.

```bash
HAR_PYTHON=/path/to/hailo-sdk/bin/python bash scripts/start_har_detection.sh
bash scripts/start_har_detection.sh --list-cameras
bash scripts/start_har_detection.sh --camera-device /dev/video6
```

장치 번호를 0 또는6으로 고정하지 않는다. 실제 USB interface 이름·V4L2 capture
capability·픽셀 형식을 대조하고 RGB 후보가 하나일 때만 자동 선택한다. Gemini의
Depth/IR 노드도 NV12/YV12를 광고하고 card 이름이 잘리는 것을 실물에서 확인했으므로,
컬러 FourCC만으로 RGB라고 판정하지 않는다. 위 video6은 **이번 연결에서의 번호**이다.

WSL은 사용자 승인으로 usbipd-win5.3.0(드라이버·서비스·TCP3240 로컬 서브넷 방화벽
규칙 포함)을 설치하고 Gemini `2bc5:0804`, BUSID `1-19`만 공유·연결했다. 기존 커널의
uvcvideo/vhci-hcd 모듈을 로드하고 `rnd-001`을 `video` 그룹에 추가했다. 재부팅/커널
교체는 하지 않았다. 일반 Linux에서는 USB를 직접 연결하므로 usbipd-win이 불필요하다.
연결 방식의 공식 설명: [Microsoft WSL USB 안내](https://learn.microsoft.com/en-us/windows/wsl/connect-usb).

현재 카메라는 WSL에 연결되어 있어 Windows 카메라 앱에서 사용할 수 없다.
Windows로 돌리려면 PowerShell에서 다음 명령을 실행한다.

```powershell
& 'C:\Program Files\usbipd-win\usbipd.exe' detach --busid 1-19
```

USB 재연결/재부팅 후 WSL에 장치가 없다면 `usbipd list`로 **현재 Gemini BUSID**를
확인하고 `usbipd attach --wsl Ubuntu-24.04 --busid 현재번호`로 다시 연결한다.
새 장치의 bind는 관리자 승인이 필요할 수 있다. 다른 USB 장치를 임의 공유하지 않는다.

실물 확인: RGB `/dev/video6`·MJPG·640×480 수신, headless2프레임 및 `.cmd` 시작
WSLg GUI1프레임 추론/정상 종료 성공. [headless 기록](reports/har_linux_gemini_conf025_smoke_v1.json),
[GUI 기록](reports/har_linux_gemini_conf025_gui_v1.json). 30FPS는 카메라 보고값일 뿐
HAR 처리 속도가 아니다. CPU 에뮬레이션이므로 프레임 갱신은 수십 초 걸릴 수 있다.
이번 검사는 연결/실행 확인이며 정답 정확도·지속 운용·Hailo-10H 실기기 검증이 아니다.

후속 속도 수정: SDK5.4의 단일 프레임 `runner.infer`는 모델은 재사용하지만
추론 함수를 매번 새로 정의하여 tracing 비용이 반복됐다. 현재 프로그램은 공개
`get_keras_model(SDK_QUANTIZED)` API로 같은 HAR를 한 번 준비하고 고정 입력의
추론 함수도 재사용한다. SDK 패치·새 모델·GPU 우회·재학습은 없다.
동일 이미지 검사에서 기존 반복 호출 약12.04~12.94초, 함수 재사용은 약0.42~0.46초.
원본/메모리 내 좌우 반전 두 입력의6개 raw head 차이0 확인. 첫 tracing 약12초는
여전히 필요하며, 이 짧은 비교를 전체 정확도 또는 카메라/Hailo FPS로 해석하지 않는다.
[속도 및 출력 비교 기록](reports/har_sdk_reuse_benchmark_v1.json).
수정 후 실물 카메라 GUI6프레임 검사에서 warm-up 제외3프레임 평균 추론450ms,
표시 포함 약2.17FPS 확인. 첫 추론은 여전히12.11초. 원활한30FPS 영상은 아니며
지속 운용 성능을 보장하지 않는다. [카메라 실측](reports/har_linux_gemini_cached_conf025_gui_v1.json).
후속 CPU 제한 해제 실측: 기본 `threads: 0`으로18프레임 GUI 검사에서 warm-up
제외15표본 평균 추론247ms·loop3.85FPS 확인. CPU10개 모두 사용 가능한 상태이며
라이브러리 스레드 setter를 호출하지 않는다. 이전4스레드 기록을 덮어쓰지 않는다.
[제한 해제 실측](reports/har_linux_gemini_cached_unrestricted_gui_v1.json).
