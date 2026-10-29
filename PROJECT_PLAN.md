# 산업용 AMR 다종 장애물 객체탐지 모델 개발 계획

## 1. 프로젝트 목적
산업용 AMR이 주행 중 마주칠 수 있는 사람, 지게차, 팔레트, 운반장비 등 다양한 객체를 RGB 영상에서 실시간 탐지하는 객체탐지 모델 PoC를 구축한다.

현재 실제 AMR과 장착 카메라는 없으므로 1차 단계는 공개 데이터셋 기반으로 진행한다. 추후 실제 AMR 카메라가 확보되면 현장 데이터로 fine-tuning하고 ROS2 시스템에 연결할 수 있게 설계한다.

이번 단계의 범위는 Detection만이다.

### 제외 범위
- Instance/Semantic Segmentation
- VLM/VLA
- SLAM/Nav2 변경
- Depth Fusion
- Tracking
- Safety LiDAR 대체

---

## 2. 현재 확보 데이터셋
1. LOCO
2. Addverb Warehouse Dataset
3. AI-Hub 로봇 관점 주행 영상

추후 부족한 클래스가 명확해질 때만 Open Images 등에서 필요한 클래스 subset을 추가한다.

---

## 3. 가장 먼저 할 일: Dataset Audit
세 데이터셋을 바로 합쳐 학습하지 않는다.

데이터셋마다 라벨링 대상 클래스가 다르기 때문에, 이미지에 객체가 있어도 라벨이 없는 Missing Annotation이 발생할 수 있다.

예:
- LOCO 이미지: person + pallet
- LOCO annotation: pallet만 존재

이 상태에서 최종 모델에 person 클래스를 포함해 그대로 학습하면 라벨이 없는 person이 background로 취급될 수 있다.

따라서 학습 전에 반드시 Dataset Audit을 수행한다.

### Dataset Audit 항목
각 데이터셋에 대해 자동으로 조사한다.
- 전체 이미지 수
- annotation 형식
- 전체 클래스 이름과 ID
- 클래스별 bbox 개수
- 클래스별 이미지 수
- train/validation/test 구조
- annotation이 없는 이미지 수
- 이미지 크기 분포
- 중복 이미지 여부(가능하면)
- 라벨 누락 가능성이 있는 클래스
- 샘플 bbox visualization

---

## 4. 데이터셋별 처리

### 4.1 LOCO
- 이미지: `dataset/subset-*`
- annotation: 공식 `loco-all-v1.json`
- COCO JSON 형식
- 실제 JSON의 `categories`를 기준으로 클래스 확인
- COCO bbox를 YOLO bbox로 변환하는 기능 구현

예상 클래스:
- forklift
- pallet truck
- pallet
- small load carrier
- stillage

### 4.2 Addverb Warehouse
실제 다운로드 구조를 먼저 확인한다.

YOLO 형식이면:
- `data.yaml`에서 클래스명 확인
- `labels/*.txt`에서 클래스별 bbox 개수 계산
- train/valid/test 구조 확인

예상 클래스:
- forklift
- person
- pallet
- cart
- ladder
- AMR
- palletjack

실제 `data.yaml`을 최종 기준으로 사용한다.

### 4.3 AI-Hub 로봇 관점 주행 영상
웹 정보로 annotation 구조를 추측하지 않는다. 실제 다운로드한 JSON을 읽고 분석한다.

확인 항목:
- JSON schema
- class/category field
- bbox field
- 이미지 경로 연결 방식
- 전체 클래스
- 클래스별 annotation 수
- coarse label 여부
- 샘플 이미지에서 각 클래스가 실제 무엇을 의미하는지

`fixed_object`, `moving_object` 같은 coarse label이 있다면 LOCO/Addverb의 세부 클래스로 자동 변환하지 않는다.

---

## 5. 클래스 설계 원칙
클래스 수를 무조건 늘리는 것이 목적이 아니다.

각 클래스는 아래 기준으로 유지/통합/제외한다.
1. AMR가 해당 객체를 다른 객체와 구분할 필요가 있는가?
2. 실제 산업/물류 현장에서 자주 등장하는가?
3. 충분한 학습 데이터를 확보할 수 있는가?
4. 시각적으로 구분 가능한가?
5. 추후 AMR/ACS 동작에서 의미가 있는가?

---

## 6. 초기 Taxonomy 후보
상위 Category는 시스템/보고서 관리용이고, YOLO는 세부 클래스 단위로 학습한다.

### Human
- person

### Mobile Equipment
- forklift
- pallet_truck
- cart
- amr

### Logistics Object
- pallet
- small_load_carrier
- stillage

### Other Important Obstacle
- ladder

초기 후보는 9개 클래스다.

단, Dataset Audit 전에는 최종 확정하지 않는다.

---

## 7. 클래스 매핑 초안

### LOCO
| 원본 클래스 | 공통 클래스 |
|---|---|
| forklift | forklift |
| pallet truck | pallet_truck |
| pallet | pallet |
| small load carrier | small_load_carrier |
| stillage | stillage |

### Addverb
| 원본 클래스 | 공통 클래스 |
|---|---|
| forklift | forklift |
| person | person |
| pallet | pallet |
| cart | cart |
| ladder | ladder |
| AMR | amr |
| palletjack | pallet_truck |

### AI-Hub
실제 annotation 분석 후 결정한다.

다음과 같은 임의 변환은 하지 않는다.
- `moving_object -> forklift`
- `moving_object -> cart`
- `fixed_object -> pallet`

coarse label은 세부 semantic class와 동일하지 않다.

---

## 8. Missing Annotation 처리
최종 taxonomy 기준으로 각 데이터셋의 라벨 누락 가능성을 조사한다.

예시 표:

| 클래스 | LOCO | Addverb | AI-Hub |
|---|---|---|---|
| person | X | O | ? |
| forklift | O | O | ? |
| pallet_truck | O | O | ? |
| cart | X | O | ? |
| amr | X | O | ? |
| pallet | O | O | ? |
| small_load_carrier | O | X | ? |
| stillage | O | X | ? |
| ladder | X | O | ? |

`X`인 데이터셋에 실제 해당 객체가 등장하는지 샘플과 자동 탐지로 확인한다.

### 보완 방식
1. 기존 annotation 유지
2. pretrained detector로 누락 객체 후보 탐지
3. 후보를 별도 저장
4. bbox visualization 생성
5. 사람 검수
6. 검수된 annotation만 병합

Pseudo-label을 검수 없이 Ground Truth로 사용하지 않는다.

---

## 9. 학습 실험 계획

### E0. COCO pretrained baseline
모델:
- YOLO11n
- YOLO11s

학습 없이 inference만 수행한다.

목적:
- 개발환경 확인
- inference pipeline 확인
- 범용 pretrained 모델이 산업 환경에서 무엇을 잡고 놓치는지 확인

### E1. LOCO fine-tuning
COCO pretrained weight -> LOCO

목적:
- 물류 객체 특화 효과 확인

### E2. Addverb fine-tuning
COCO pretrained weight -> Addverb

목적:
- person / AMR / cart / ladder 등 추가 클래스 효과 확인

### E3. LOCO + Addverb Unified Dataset
Dataset Audit과 Missing Annotation 검토 후 공통 taxonomy로 변환하여 Model v1을 만든다.

### E4. AI-Hub 활용
AI-Hub를 바로 통합하지 않는다.

Model v1을 AI-Hub 영상에 inference하고, 기존 AI-Hub annotation 및 자동 탐지 결과를 참고해 공통 taxonomy 기준으로 필요한 이미지만 재라벨링/검수한다.

### E5. Unified Dataset v2
- LOCO
- Addverb
- AI-Hub 검수 annotation

을 통합해 최종 데이터셋을 만든다.

---

## 10. 모델 비교
기본 후보:
- YOLO11n
- YOLO11s

주력 후보:
- YOLO11s

추가 비교:
- YOLO26n
- YOLO26s

동일 데이터셋과 동일 split에서 비교한다.

---

## 11. 평가 지표
- Precision
- Recall
- mAP50
- mAP50-95
- 클래스별 Precision/Recall/AP
- Confusion Matrix
- False Positive
- False Negative
- 작은 객체 성능
- 가려진 객체 성능
- inference latency
- FPS

이번 프로젝트에서는 특히 Recall과 False Negative를 중요하게 본다.

---

## 12. Dataset Split
가능하면 동일 영상의 연속 프레임이 train과 test에 동시에 들어가지 않게 한다.

우선 분리 기준:
- 촬영 장소
- sequence
- dataset source

학습에 사용하지 않은 환경을 External Test Set으로 따로 유지한다.

---

## 13. 권장 프로젝트 구조
```text
amr_detection/
├─ PROJECT_PLAN.md
├─ README.md
├─ configs/
│  └─ taxonomy.yaml
├─ data/
│  ├─ raw/
│  │  ├─ loco/
│  │  ├─ addverb/
│  │  └─ aihub/
│  └─ processed/
├─ scripts/
│  ├─ audit_datasets.py
│  ├─ convert_loco.py
│  ├─ convert_addverb.py
│  ├─ inspect_aihub.py
│  ├─ build_dataset.py
│  └─ check_labels.py
├─ train.py
├─ evaluate.py
├─ predict.py
└─ reports/
   ├─ project_report.md
   ├─ dataset_statistics.csv
   ├─ class_statistics.csv
   ├─ class_mapping.csv
   ├─ missing_label_report.csv
   ├─ experiment_results.csv
   ├─ confusion_matrix/
   ├─ prediction_samples/
   └─ figures/
```

프로젝트 구조는 필요 이상으로 복잡하게 만들지 않는다.

---

## 14. taxonomy.yaml 예시
```yaml
categories:
  human:
    - person
  mobile_equipment:
    - forklift
    - pallet_truck
    - cart
    - amr
  logistics_object:
    - pallet
    - small_load_carrier
    - stillage
  other_obstacle:
    - ladder

classes:
  0: person
  1: forklift
  2: pallet_truck
  3: cart
  4: amr
  5: pallet
  6: small_load_carrier
  7: stillage
  8: ladder
```

---

## 15. 코드 작성 규칙

### 기본 규칙
- Python 사용
- 함수명/변수명은 영어
- 코드 주석/설명/README/보고서는 한국어
- 경로 하드코딩 금지
- config 또는 CLI argument 사용
- 원본 데이터 수정 금지
- 변환 결과는 `data/processed`에 저장
- 클래스 ID/이름은 `taxonomy.yaml` 한 곳에서만 관리
- annotation 변환 전/후 검증 기능 필수
- 불필요한 추상화/패키지/클래스 계층 금지

### 주석 규칙
코드를 처음 보는 사람도 파일을 열어 전체 흐름과 이유를 이해할 수 있게 작성한다.

주석은 단순 번역이 아니라 다음을 설명한다.
- 무엇을 하는 코드인지
- 왜 필요한지
- 입력/출력이 무엇인지
- 데이터셋별 차이가 무엇인지
- 클래스 매핑 시 주의점
- annotation 변환 방식
- 예외 상황 처리

좋은 예:
```python
# LOCO는 COCO JSON 형식이므로 image_id를 기준으로
# 이미지와 bounding box annotation을 연결한다.

# 데이터셋별 원본 class_id는 의미가 서로 다를 수 있으므로
# taxonomy.yaml의 공통 class_id로 변환한 뒤 저장한다.
```

나쁜 예:
```python
i += 1  # i에 1 더함
```

### Docstring
주요 함수는 한국어 docstring을 작성한다.

### 파일 상단 설명
각 주요 Python 파일 맨 위에 해당 파일의 목적과 주요 기능을 한국어로 적는다.

---

## 16. README 작성
`README.md`는 처음 프로젝트를 받은 개발자가 별도 설명 없이 실행할 수 있는 수준으로 작성한다.

포함 내용:
1. 프로젝트 목적
2. 프로젝트 구조
3. 데이터셋 설명
4. 데이터셋 배치 방법
5. annotation 형식
6. taxonomy
7. Dataset Audit 실행법
8. annotation 변환법
9. 학습 방법
10. 평가 방법
11. inference 방법
12. 결과 파일 위치
13. 주요 설정
14. 주의사항
15. 향후 AMR 적용 방법

실제 명령어 예시를 반드시 포함한다.

---

## 17. 프로젝트 보고서
`reports/project_report.md`를 작성한다.

보고서는 마지막에 한 번에 만들지 말고, Dataset Audit / 변환 / 학습 / 평가가 끝날 때마다 실제 결과를 누적해 갱신한다.

### 보고서 필수 목차
1. 프로젝트 개요
2. 시스템 적용 목표
3. 사용 데이터셋
4. 데이터셋 분석 결과
5. 데이터셋 간 라벨 문제
6. Taxonomy 설계
7. Class Mapping
8. Missing Annotation 보완
9. 모델 학습 조건
10. 모델 비교 결과
11. 오류 분석
12. 최종 모델 선정
13. 한계
14. 향후 계획

각 데이터셋에 대해 아래를 기록한다.
- 목적
- 이미지 수
- annotation 형식
- 원본 클래스
- 클래스별 annotation 수
- 장점
- 한계
- 프로젝트에서 사용하는 이유

학습 실험마다 아래를 기록한다.
- 모델
- pretrained weight
- image size
- epochs
- batch size
- augmentation
- split
- dataset version
- 평가 결과

오류 분석은 실제 실패 이미지와 함께 기록한다.

---

## 18. 보고서 자료 자동 생성
가능하면 아래 결과를 코드에서 자동 생성한다.

```text
reports/
├─ project_report.md
├─ dataset_statistics.csv
├─ class_statistics.csv
├─ class_mapping.csv
├─ missing_label_report.csv
├─ experiment_results.csv
├─ confusion_matrix/
├─ prediction_samples/
└─ figures/
```

---

## 19. Codex 작업 방식
각 단계가 끝날 때 아래를 요약한다.
- 구현한 기능
- 생성/수정 파일
- 실행 방법
- 실제 확인된 데이터 구조
- 발견된 문제
- 다음 단계

`project_report.md`도 같은 시점에 갱신한다.

실제 파일과 실행 결과를 기준으로 작성하고 추측으로 결과를 채우지 않는다.

---

## 20. 현재 첫 번째 구현 목표
지금은 YOLO 학습을 시작하지 않는다.

먼저:
1. LOCO 실제 폴더/annotation 확인
2. Addverb 실제 폴더/annotation 확인
3. AI-Hub JSON 구조 확인
4. 각 데이터셋 parser 작성
5. 전체 클래스 목록 출력
6. 클래스별 bbox 수 출력
7. 클래스별 이미지 수 출력
8. `dataset_statistics.csv` 생성
9. `class_statistics.csv` 생성
10. `class_mapping.csv` 초안 생성
11. `missing_label_report.csv` 생성
12. 데이터셋별 bbox 샘플 visualization 최소 20장 생성
13. Dataset Audit 결과를 `project_report.md`에 기록

### 완료 조건
아래 파일이 생성되고 샘플 bbox가 정상임을 확인해야 한다.

```text
reports/dataset_statistics.csv
reports/class_statistics.csv
reports/class_mapping.csv
reports/missing_label_report.csv
reports/project_report.md
```

---

## 21. Codex가 지금 수행할 순서
### STEP 1
현재 프로젝트 폴더와 `data/raw/loco`, `data/raw/addverb`, `data/raw/aihub`의 실제 파일 구조를 확인한다.

### STEP 2
실제 파일 구조를 기반으로 각 데이터셋 annotation parser를 작성한다.

### STEP 3
Dataset Audit을 실행한다.

### STEP 4
실제 클래스 목록과 클래스별 통계를 생성한다.

### STEP 5
초기 9-class taxonomy와 비교해 각 클래스를 다음 중 하나로 분류한다.
- 유지
- 통합
- 제외
- 재라벨링 필요
- Missing Annotation 검토 필요

### STEP 6
결과를 사용자에게 먼저 보여준다.

### STEP 7
사용자가 taxonomy를 승인한 뒤에만 YOLO 변환/통합/학습으로 넘어간다.

---

## 22. 중요 금지사항
- 실제 파일을 보기 전에 annotation 구조나 클래스명을 가정하지 않는다.
- 원본 데이터 수정 금지
- 서로 다른 데이터셋의 원본 class ID를 그대로 합치지 않는다.
- coarse label을 임의로 세부 클래스에 매핑하지 않는다.
- pseudo-label을 검수 없이 Ground Truth로 사용하지 않는다.
- Dataset Audit 완료 전 통합 학습을 시작하지 않는다.
- 프로젝트 구조를 필요 이상으로 장황하게 만들지 않는다.
