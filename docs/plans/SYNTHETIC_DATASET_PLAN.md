# Isaac Sim 합성 객체탐지 데이터셋 구축 계획

## 1. 목적과 적용 범위

Isaac Sim과 Replicator로 RGB 이미지와 2D bounding box를 함께 생성해 현재
5-class 모델(`AMR`, `cart`, `forklift`, `palletjack`, `person`)의 부족한
장면을 보강한다. 합성 데이터는 실사 데이터를 대체하지 않고 Train에만 추가한다.
모델 선택과 최종 성능 판단에는 기존 AI-Hub, Addverb, LOCO 실사
Validation/Test만 사용한다.

현재 SORDI 실험에서 `palletjack`은 개선됐지만 의미 범위가 다른 `dolly`를
`cart`로 통합하면서 Addverb cart 성능이 크게 하락했다. 따라서 이미지 수보다
자산과 클래스 정의의 일치를 우선한다.

## 2. 단계와 중단 기준

| 단계 | 이미지 | 목적 | 다음 단계 조건 |
| --- | ---: | --- | --- |
| preview | 20 | 자산 로딩, 시야, 클래스 의미의 빠른 확인 | 치명적 장면·라벨 오류 0건 |
| dry run | 100 | 설치, 장면, 자동 bbox 출력 확인 | 잘못된 클래스·부품 bbox 0건 |
| pilot | 500 | 자산·카메라·랜덤화 시각 감사 | 명백한 렌더/물리 오류 1% 미만 |
| v1 | 5,000 | 합성 데이터 비율별 학습 비교 | 실사 Test 개선 확인 |

다음 조건이면 대량 생성을 중단한다.

- 실제 목표와 유사한 cart 자산을 2종 이상 확보하지 못함
- 500장 pilot에서 클래스 의미 또는 bbox 오류가 반복됨
- 합성 10% 노출 실험에서 대상 클래스가 개선되지 않음
- 기존 실사 도메인 중 하나라도 mAP@50-95가 0.02 이상 하락함

## 3. 자산 정책

- `AMR`: Idealworks iw.hub와 NVIDIA Nova Carter만 사용하고 동등한 노출률을 준다.
- `cart`: 검토한 비자율 바퀴식 운반장치 19종을 사용한다. Robot Trolley B/C와
  기본 Dolly는 제외한다.
- `forklift`: 좌승식 지게차 3종만 사용한다.
- `palletjack`: 수동·전동 팔레트잭과 보행식 전동 스태커 5종을 포함한다.
- `person`: 자연 자세가 확인된 Reallusion Worker만 우선 사용한다. T-pose로
  보이는 construction worker 3종은 pose 검수가 끝날 때까지 제외한다.
- 의미가 맞지 않는 자산은 `distractor` 또는 `rejected`로 관리한다.
- semantic label은 바퀴나 손잡이가 아닌 객체 최상위 prim에 한 번만 지정한다.
- 사람을 장면에 넣으면 반드시 `person`으로 라벨링해 누락 객체가 background로
  학습되지 않게 한다.

## 4. 생성 구성

- RGB 카메라: Orbbec Gemini 335L, AMR 전면 중앙, 바닥에서 `0.30m`
- 해상도/FOV: `1280x800`, RGB `94°x68°`; OpenCV pinhole 공칭값
  `fx=596.81`, `fy=593.02`, `cx=640`, `cy=400`
- 시험장: 공식 Isaac `Simple Warehouse` 환경을 90도 회전해 제공 도면의
  `29x12.122m` 시험 범위를 사용한다. 실재 USD가 확인되지 않은 충전 스테이션,
  AMR lift, 안전 가드레일과 추가 컨베이어는 임의 cube나 절차 생성 형상으로
  대체하지 않는다. 검증된 실제 자산이 확보될 때만 추가한다.
- 카메라 동선: 상·하 통로와 동측 시험구역을 잇는 폐경로, 광축은 거의 수평
- 장면 난이도: `baseline`, `mixed`, `complex`, `extreme`; 거리, 화면 가장자리, 가림,
  조명과 구조물 밀도를 단계적으로 증가
- 객체 배치: 승인된 spawn zone 안에서 카메라 전방 시야에 배치하고,
  시나리오·클래스별 최소 카메라 거리와 화면 중심 허용 범위를 적용한다.
  클래스별 차체 반경과 시나리오별 여유 거리를 이용해 같은 평면에서 객체가
  물리적으로 관통하는 조합은 해당 프레임에서 숨긴다.
- 랜덤화: 객체 위치·방향·가시성, 카메라 높이·pitch, 조명 위치·세기·색온도
- 출력: RGB, 2D tight bbox, class·asset instance 의미, occlusion ratio, 생성 seed
- 형식: Replicator BasicWriter 원본을 보존하고 별도 YOLO 데이터셋으로 변환

v1 5,000장의 권장 장면 구성은 다음과 같다.

| 조건 | 이미지 |
| --- | ---: |
| 단일 객체·깨끗한 배경 | 750 |
| 다중 객체·복잡한 배경 | 1,250 |
| 원거리·소형 객체 | 1,000 |
| 부분 가림·겹침 | 750 |
| 화면 가장자리·잘림 | 500 |
| 저조도·역광·반사 | 500 |
| 대상 객체가 없는 hard negative | 250 |

## 5. 자동 라벨 변환과 감사

`scripts/convert_isaac_replicator_to_yolo.py`는 BasicWriter의 RGB,
`bounding_box_2d_tight_*.npy`, `bounding_box_2d_tight_labels_*.json`을 읽어
YOLO 라벨로 변환한다. 완전히 가려진 객체는 Replicator annotator가 제외하며,
변환기는 이미지 경계 clipping, 최소 bbox 크기, 최대 occlusion 기준을 추가로
검사한다. 복합 USD에서 같은 asset instance로 나온 부품 박스는 하나의 객체
bbox로 합친다. 4개 자산 shard는 `scripts/merge_isaac_yolo_shards.py`로 합친다.

`scripts/audit_isaac_sdg.py`는 다음을 검사한다.

- 이미지와 라벨의 1:1 대응
- 클래스 ID와 정규화 좌표
- 클래스별 이미지·bbox 수
- 작은 bbox 비율과 빈 장면 수
- train/audit 사이 정확 중복
- 검은색 렌더 실패 프레임
- 표본 contact sheet의 bbox 시각 확인

합성 audit split은 생성 품질 확인용이며 모델의 성능 평가에는 사용하지 않는다.

## 6. 학습 비교

| 실험 | 학습 구성 |
| --- | --- |
| S0 | 현재 실사 데이터만 사용 |
| S1 | 실사 + 합성 10% 노출 |
| S2 | 실사 + 합성 25% 노출 |
| S3 | 합성 사전학습 후 실사만 fine-tuning |

합성 데이터는 고유 파일 수가 아니라 epoch당 노출 비율로 통제한다. S1에서
개선이 없으면 S2/S3로 확대하지 않는다.

채택 기준은 대상 클래스 mAP@50-95 0.03 이상 또는 Recall 5%p 이상 상승,
세 실사 도메인 평균 하락 0.01 이하, 개별 도메인 하락 0.02 이하로 둔다.

## 7. 실행 순서

1. 설정 검증과 20개 단위/통합 테스트 실행
2. 승인 자산 6종으로 2장 smoke test 생성·변환·감사
3. 전체 승인 자산을 4개 shard로 나눠 20장 `mixed` preview 생성 후 병합·검수
4. `baseline/mixed/stress`를 나눠 100장 dry run 생성
5. Replicator 출력을 YOLO로 변환하고 클래스·bbox·빈 장면 비율 감사
6. 500장 pilot contact sheet 검수
7. 5,000장 v1 생성
8. S0~S2 학습과 고정 실사 Test 비교

## 8. 예상 산출물

```text
configs/isaac_sdg_v1.yaml
scripts/generate_isaac_sdg.py
scripts/convert_isaac_replicator_to_yolo.py
scripts/merge_isaac_yolo_shards.py
scripts/audit_isaac_sdg.py
data/processed/isaac_sdg_v1/
reports/isaac_sdg_v1_audit.md
reports/figures/isaac_sdg_v1/
```

## 9. 2026-09-22 실행 결과

- Isaac Sim 6.1 Compatibility Checker: `PASSED`
- 과거 생성: 100장, 640×640, AMR 전면 시점, 약 205초
- YOLO 변환: train 90장 / audit 10장
- bbox: forklift 268개, Dolly-as-cart 225개, 필터링 6개
- 구조 감사: 이미지-라벨 연결, 좌표 범위, split 간 정확 중복 모두 통과
- 수동 검수: forklift는 사용 가능. Dolly는 현재 프로젝트의 케이지형 cart와 의미가 달라 사용 불가.
- 판정: dry run 전체는 학습에 합치지 않고 파이프라인 검증용으로만 보존한다.
- 신규 설정 smoke test: 1280×800 2장 생성, 첫 uncached 실행 약 137초,
  cached 실행 약 21초
- 현재 기준 검증 preview: 공식 다중 선반 창고, 4개 shard 40장, 84 bbox.
  AMR 12, cart 37, forklift 7, palletjack 11, person 17, 빈 장면 1장
- 복잡도 검증 preview: 공식 팔레트·카드보드 박스·KLT 빈을 추가한 stress
  20장 중 초소형 target이 있던 1장을 제외하고 19장, 53 bbox. AMR 10,
  cart 20, forklift 6, palletjack 5, person 12
- 추가 복잡도 preview: 위 clutter에 공식 컨베이어, 포장 작업대, 소화기
  스탠드, 폐유통, 분리수거함, 이동식 사다리, 철제 비계를 추가한 complex
  24장 중 품질 기준 미달 2장을 제외하고 22장, 58 bbox. AMR 13, cart 21,
  forklift 7, palletjack 6, person 11. 빈 렌더·정확 중복·거부 bbox 0건
- 카트 수동 검토: 구동형/불완전 렌더 5종(`tools_trolley`, `trash_trolley`,
  `steel_box_truck`, `picking_trolley`, `wire_tilt`)을 승인 목록에서 제외.
  이후 독립 카트 14종과 공식 창고 내장 pushcart만 사용
- `luggage_platform`과 `storage_bin`은 공식 자산 썸네일로 비자율 카트 외형을
  재확인해 14종 승인 목록에 유지
- 자산별 instance 의미를 추가해 복합 USD의 부품 박스를 객체 하나로 병합
- Reallusion Worker와 DigitalTwin 카트 10종의 센티미터 단위를 `0.01` scale로 보정
- USD 실제 외형과 카메라 FOV로 최소 거리·화면 여백을 계산하고, 배치 불가능한
  프레임에서는 해당 자산을 숨김
- 충전 스테이션을 우회하는 카메라 경로로 검은 렌더 원인을 제거
- 공식 Simple Warehouse를 완전한 배경으로 사용하고, 확인된 USD가 없는
  추가 구조물은 모두 제외
- 클래스별 차체 반경을 이용한 교차 배치 억제로 실제 객체의 물리적 관통 방지
- 배경 semantic은 무시하되 공식 환경의 검증된 `cart`는 라벨로 보존
- 생성 대상 semantic은 항상 유지하고 숨김 대상은 화면 밖으로 이동해
  보이는 객체가 무라벨 background가 되는 오류 방지
- annotator 결과의 초소형/과가림 target, 심한 bbox 겹침 또는 비정상 개수는
  객체만 무라벨로 남기지 않고 프레임 전체 제외
- 구현 검증: 카메라 intrinsics, URL 처리, 전방/안전거리 배치, hard negative,
  대소문자 semantic 변환, instance 병합, shard frame 분배, 상단 잘림 검출,
  배치 가능 frame 제한, 배경 semantic 차단, 충돌 가시성 억제,
  static structure 실자산 검증, split/변환/감사까지 29개 테스트 통과
- 100장 dry run 완료: `mixed` 25장, `stress` 25장, `complex` 50장을
  4개 자산 shard로 생성. 품질 기준 미달 8장을 프레임 단위로 제외하여 최종
  92장(train 59/audit 33), 213 bbox를 보존했다. AMR 43, cart 72,
  forklift 26, palletjack 28, person 44이며 빈 hard-negative 5장,
  정확 중복·좌표 오류·거부 bbox는 모두 0건이다.
- contact sheet 검수: 공중 객체, 구조물 전체 bbox, 심한 바닥 침투는 발견되지
  않았다. 16px 미만 AMR 8개와 cart 27개는 원거리 저시점 난이도 사례로 유지한다.
- 랜덤 표본에 없던 `cart_storage_bin`, `cart_stainless_security`은 별도 4장
  one-target coverage run으로 렌더 및 bbox를 확인했다. 이 QA 전용 결과는
  92장 학습 후보 통계에는 포함하지 않는다.
- 100장 단계의 gate는 500장 pilot 생성,
  contact sheet 전수 표본 검수와 실제 카메라 영상 기반 sim-to-real 비교다.
- 500장 pilot 완료: `mixed` 100장, `stress` 150장, `complex` 250장으로
  생성했다. 각 난이도에 2개 asset shard와 별도 seed를 사용해 승인 자산과
  카메라 경로의 편향을 줄였다.
- 소형 객체 개선: 생성 AMR·cart 최대 거리를 9m로 제한하고, 공식 배경의
  고정 pushcart는 16px 이상만 학습 라벨로 보존한다. 40장 사전 검증에서
  16px 미만은 AMR 0/18, cart 1/19였다.
- 최종 pilot: 과도한 겹침 24장과 초소형·과가림 target 5장을 제외해
  471장(train 394/audit 77), 1,092 bbox를 보존했다. AMR 177, cart 369,
  forklift 118, palletjack 232, person 196이며 hard-negative는 19장이다.
- 16px 미만 bbox는 AMR 24/177(13.6%), cart 0/369, palletjack 1/232,
  person 3/196이다. 정확 중복과 좌표 오류는 0건이며 승인 카트 14종은 모두
  노출됐고 제외 카트 5종은 0건이다.
- 구현 검증은 29개 테스트를 통과했다. 다음 gate는 실제 Gemini 335L 영상의
  고정 validation/test split을 확보하고 S0(실사), S1(+합성 10%),
  S2(+합성 25%)를 동일 조건으로 학습 비교하는 것이다.

## 10. Cart 강화·고복잡도 200장 QA

- 목적: 본 생성 전에 cart 비중 약 35%와 더 복잡한 실제 창고 배치가 라벨 및
  물리 품질 기준을 유지하는지 검증한다.
- 구성: `baseline 30`, `mixed 50`, `complex 100`, `extreme 20`장. 모든
  시나리오에 hard-negative 5%를 포함한다.
- `complex`와 `extreme`은 검증된 NVIDIA 팔레트·박스·KLT·컨베이어·작업대
  USD만 사용하며 임의 형상은 추가하지 않는다.
- 자동 gate: 잘못된 좌표·정확 중복·검은 렌더 0건, 승인 제외 자산 0건,
  심한 bbox 겹침/초소형·과가림 target frame 제외, cart bbox 35% 이상을
  목표로 한다.
- 200장 검수 통과 후 동일 설정으로 v1 원본 5,000장 생성에 들어간다.

### QA 실행 결과

- 원본 200장 생성 완료: baseline 30, mixed 50, complex 100, extreme 20.
- 자동 gate에서 과도한 bbox 겹침 4장, 비현실적 상단 잘림 1장,
  초소형·과가림 target 1장을 제외해 194장을 보존했다.
- 최종 bbox 399개: AMR 71, cart 153, forklift 49, palletjack 76,
  person 50. cart는 bbox의 38.3%이며 111/194장(57.2%)에 포함됐다.
- 16px 미만 bbox는 AMR 4개, person 2개이고 cart/forklift/palletjack은 0개다.
- 빈 hard-negative 12장, train/audit 정확 중복 0건, 좌표·연결 오류 0건이다.
- 상단 대형 target 잘림을 변환 단계에서 자동 제외하도록 gate와 회귀 테스트를
  추가했으며 전체 30개 테스트가 통과했다.

## 11. v1 5,000장 생성 결과

- 원본 5,000장 생성 완료: `baseline 750`, `mixed 1,250`, `complex 2,500`,
  `extreme 500`. 28개 chunk 모두 RGB·2D bbox·semantic JSON이 1:1로
  일치하며 원본 누락은 0건이다.
- 자동 품질 gate에서 140장(2.8%)을 제외하고 4,860장을 보존했다.
  학습용 4,215장, 합성 품질 감사용 645장이다.
- 최종 bbox 8,882개: AMR 1,989, cart 3,059, forklift 1,064,
  palletjack 1,116, person 1,654. cart 비율은 34.4%다.
- 16px 미만 bbox는 AMR 266, cart 10, forklift 0, palletjack 20,
  person 15개다. 원거리 AMR을 제외하면 초소형 비율은 낮다.
- 대상 객체가 없는 hard-negative는 339장(7.0%)이며 배경만 있는 정상 장면으로
  확인했다. train/audit 정확 중복, 검은 렌더, 좌표 및 연결 오류는 0건이다.
- 전체 구간에서 균등하게 뽑은 train/audit/hard-negative 접촉시트를 수동
  검수했다. 공중 객체나 명백한 구조물 오라벨은 발견되지 않았다.
- 검수 도구가 빈 장면 전체를 한 장에 붙이지 않고 최대 표본 수만 균등 추출하도록
  개선했고, 관련 회귀 테스트를 포함한 전체 31개 테스트가 통과했다.
- 다음 gate는 기존 실사 데이터와 병합해 S0(실사), S1(+합성 10%),
  S2(+합성 25%)를 동일 조건으로 재학습하고 고정 실사 검증셋에서 비교하는 것이다.

## 12. S0/S1/S2 혼합 학습 결과

- 동일 초기 가중치·seed·hyperparameter로 S0 18,756회, S1 20,840회,
  S2 25,008회 노출을 각각 10 epoch 학습했다.
- AI-Hub·Addverb·LOCO Balanced Validation mAP@50 평균으로 선택한 checkpoint는
  S0 epoch 9(0.6186), S1 epoch 9(0.6135), S2 시작 모델(0.6118)이다.
- S0는 시작 모델 대비 네 고정 실사 Test mAP@50이 각각 `+0.0027`,
  `+0.0078`, `+0.0098`, `+0.0317` 상승했다.
- S1은 LOCO hard/balanced가 `+0.0137`/`+0.0233` 상승했지만 AI-Hub와
  Addverb가 `-0.0043`/`-0.0182` 하락했다. LOCO cart는 개선됐으나 Addverb
  AMR·cart·palletjack·person이 함께 하락해 범용 모델 채택 기준을 통과하지 못했다.
- S2는 모든 학습 checkpoint가 시작 모델의 다중 도메인 Validation 평균보다 낮아
  시작 모델이 그대로 선택됐다.
- 판정: 합성 10%·25% 직접 혼합은 채택하지 않는다. 현재 후보는 실사 추가학습
  S0 epoch 9이며, 후속 합성 실험은 3~5% 저비율 또는 합성 사전학습 후 실사 전용
  fine-tuning으로 제한한다.

## 13. 기존 실사 모델의 합성 중간학습 결과(정정)

> 이 절은 기존 실사 모델→합성→전체 실사 순서로 실행되어 진정한 합성
> 사전학습 실험이 아니다. 합성 사전학습 효과 판단에서 제외한다.

- LOCO Train 3,962장 전체를 포함한 실데이터를 사용했다. LOCO Validation
  207장과 Test 230장은 학습에서 제외했다.
- 기존 실사 모델에서 합성 4,215장으로 5 epoch 사전학습한 뒤, 고유 실사
  20,806개(21,860회 노출)로 10 epoch 미세학습했다.
- 합성 직후 실제 Test mAP@50은 AI-Hub 0.3394, Addverb 0.4223,
  LOCO Hard 0.2493, LOCO Balanced 0.2635로 낮아 합성 단독 배포는 부적합하다.
- 세 도메인 Validation 평균으로 실사 미세학습 epoch 3을 선택했다. 고정 Test
  mAP@50은 AI-Hub 0.6030, Addverb 0.5852, LOCO Hard 0.4885,
  LOCO Balanced 0.5183이다.
- 기존 실사 모델 대비 각각 +0.0154, -0.0083, +0.0605, +0.0608이며,
  4개 평균은 0.5166→0.5487로 +0.0321 상승했다.
- 합성 없이 전체 LOCO만 학습한 v4보다 4개 평균이 +0.0059 높아 합성
  사전학습의 소폭 이득이 확인됐다. 그러나 LOCO Hard와 palletjack 일부 지표는
  낮아 범용 모델 자동 교체는 보류한다.
- 최종 후보는
  `runs/final_five_no_pallet/yolo11s_synthpre_loco_full_v1/weights/multidomain_best.pt`다.

## 14. COCO → 합성 → 전체 실사 학습 결과

- 초기 가중치는 실사 학습 이력이 없는 로컬 COCO `yolo11s.pt`를 사용했다.
- 합성 4,215장으로 30 epoch 학습했고 합성 audit 기준 epoch 29가
  mAP@50 0.9698, mAP@50-95 0.8379로 선택됐다.
- 합성 best에서 전체 실사 21,860회 노출을 30 epoch 학습했다.
- AI-Hub·Addverb·LOCO Balanced Validation 평균으로 epoch 25를 선택했으며
  Validation mAP@50은 각각 0.6330, 0.6313, 0.6953이다.
- 고정 Test mAP@50은 AI-Hub 0.6208, Addverb 0.6191, LOCO Hard 0.6150,
  LOCO Balanced 0.6332다. 기존 실사 모델 대비 각각 +0.0333, +0.0257,
  +0.1870, +0.1756이며 4개 평균은 0.5166→0.6220으로 +0.1054 상승했다.
- 현재 최우선 후보는
  `runs/final_five_no_pallet/yolo11s_coco_synth30_real30/weights/multidomain_best.pt`다.
- 합성 순수 기여도 확인에는 동일 COCO 초기값의 `COCO→전체 실사 30 epoch`
  대조군이 추가로 필요하다.
