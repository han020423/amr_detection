# Addverb split 품질 Audit 보고서

<!-- ADDVERB_SPLIT_AUDIT_START -->
## Addverb split 품질 Audit

> 갱신 시각: 2026-09-09T17:14:14+09:00  
> 대상: `C:\Users\RND-001\prj\amr_detection\data\processed\addverb_v1`  
> 상태: 현재 split은 학습/공식 평가에 사용하기 전에 재구성 필요

### source key 누출과 숫자 파일명 오탐 정정

Roboflow 파일명의 `.rf.<hash>` 앞부분이 여러 split에 나타난 그룹은 총 **305개**다. 이 중 timestamp/frame 계보가 있는 **264개, 1,029장**만 신뢰 가능한 동일 source key로 분류한다. 순수 숫자 파일명의 **41개 그룹**은 서로 다른 촬영본에서 번호가 재사용된 충돌이며 동일 사진으로 확정하지 않는다.

| split | 전체 이미지 | 신뢰 가능한 동일 key 이미지 | 비율 |
| --- | --- | --- | --- |
| train | 19510 | 765 | 3.92% |
| valid | 1185 | 264 | 22.28% |
| test | 412 | 0 | 0.00% |

| split 조합 | 원본 frame key 그룹 |
| --- | --- |
| train+valid | 264 |

신뢰 가능한 key 기준으로 valid 이미지의 22.28%가 train과 같은 timestamp+camera key에 연결된다. 숫자 이름 오탐은 이 비율에 포함하지 않았다.

### Perceptual hash 후보

64-bit pHash Hamming distance 8 이하인 교차 split 최근접 후보는 1,532장이다. 이 중 신뢰 가능한 동일 source key 후보는 55장, 숫자 이름이 우연히 같은 후보는 17장, key가 다른 추가 시각 유사 후보는 1,460장이다. pHash가 같아도 다른 사진일 수 있으므로 모두 확정 중복이 아닌 검수 후보로만 취급한다.

| split/거리 구간 | 가장 가까운 후보 이미지 수 |
| --- | --- |
| train-test:0-2 | 242 |
| train-test:3-4 | 38 |
| train-test:5-8 | 43 |
| train-valid:0-2 | 735 |
| train-valid:3-4 | 74 |
| train-valid:5-8 | 119 |
| valid-test:0-2 | 197 |
| valid-test:3-4 | 38 |
| valid-test:5-8 | 46 |

### 연속 프레임 근접도

| 형식 | 그룹 | 대상 split | 이미지 | 중앙 최근접 거리 | 동일 값 | 매우 근접 |
| --- | --- | --- | --- | --- | --- | --- |
| timestamp | camera1 | valid | 234 | 0.611984 seconds | 0 | 183 |
| timestamp | camera1 | test | 105 | 0.60062 seconds | 0 | 88 |
| timestamp | camera2 | valid | 221 | 0.600438 seconds | 0 | 180 |
| timestamp | camera2 | test | 103 | 0.617177 seconds | 0 | 82 |
| timestamp | camera3 | valid | 104 | 0.599961 seconds | 0 | 84 |
| timestamp | camera3 | test | 57 | 0.584114 seconds | 0 | 47 |
| timestamp | camera4 | valid | 380 | 0.0 seconds | 264 | 375 |
| timestamp | camera4 | test | 34 | 0.589319 seconds | 0 | 32 |
| frame | frame | valid | 108 | 1.0 frames | 0 | 96 |
| frame | frame | test | 44 | 1.0 frames | 0 | 37 |
| pframe | pframe | valid | 61 | 1.0 frames | 0 | 56 |
| pframe | pframe | test | 25 | 1.0 frames | 0 | 25 |

timestamp와 frame 번호가 인접한 이미지는 byte나 source key가 달라도 거의 같은 촬영 장면일 수 있다. 파일명만으로 촬영 장소 경계를 완전히 복원할 수 없으므로, 같은 카메라의 연속 구간을 하나의 group으로 묶은 뒤 group 단위로 split해야 한다.

### 결론과 재구성 원칙

- exact duplicate 285장을 제거한 현재 `addverb_v1`에도 timestamp 및 연속 촬영 구간 누출이 남아 있다.
- timestamp/frame 계보가 분명한 같은 source key의 augmentation만 같은 split에 둔다.
- 순수 숫자 파일명은 같은 숫자라는 이유로 합치지 않고 평가 split에서 제외한다.
- timestamp-camera 연속 구간, `frame_*`, `pframe_*` 연속 구간도 가능한 한 같은 split에 둔다.
- test와 valid를 우선 고정한 뒤 같은 source/sequence의 train 이미지를 이동 또는 제외해 평가 오염을 막는다.
- `cart`, `ladder`, `AMR`의 test 표본이 이미 적으므로 단순 삭제보다 group 기반 80/10/10 재분할안을 먼저 산출해야 한다.
- 이 Audit에서는 split 이동·삭제, taxonomy 변환, 학습을 수행하지 않았다.
- 상세 그룹은 `reports/addverb_split_source_leakage.csv`, pHash 후보는 `reports/addverb_near_duplicate_pairs.csv`에 있다. 동일 source 비교 12장과 source가 다른 pHash 후보 비교 12장은 `reports/figures/addverb_split_leakage`에 있다.
<!-- ADDVERB_SPLIT_AUDIT_END -->
