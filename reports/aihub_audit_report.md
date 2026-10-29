# AI-Hub 로봇 관점 주행 영상 Audit

> 대상: `C:\Users\RND-001\Downloads\121.로봇 관점 주행 영상 데이터`  
> 검사 범위: 압축 해제된 이미지와 COCO JSON annotation  
> 동영상 ZIP: 열기/해제하지 않음  
> 학습 및 데이터 변환: 미실행

## 실제 구조

| 공식 구분 | 시퀀스 | 이미지 | bbox 있는 이미지 | bbox 없는 이미지 | bbox |
| --- | --- | --- | --- | --- | --- |
| Training | 48 | 28764 | 28229 | 535 | 139943 |
| Validation | 6 | 3656 | 3593 | 63 | 21548 |

- 이미지 32,420장과 JSON images 32,420건이 모두 1:1 연결됨
- 누락 이미지 및 JSON 미등록 이미지 0장
- 전체 이미지 크기 3840x2160
- 시퀀스별 JSON 54개에서 category ID 순서가 18종류이므로 파일별 categories 해석 필수
- 유효하지 않은 bbox 3건 확인

## 클래스 분포

| 정규화 클래스 | bbox | 비율 | 포함 이미지 | 실제 ID |
| --- | --- | --- | --- | --- |
| door | 6729 | 4.17% | 5255 | 파일별 상이(1,2,3,4) |
| fixed object | 148564 | 92.00% | 30959 | 파일별 상이(1,2,3,4) |
| moving object | 528 | 0.33% | 521 | 파일별 상이(1,2,3,4) |
| person | 5670 | 3.51% | 4966 | 파일별 상이(1,2,3,4) |

`fixed object`가 전체 bbox의 대부분을 차지한다. `moving object`는 세부적으로 AMR,
지게차, 카트 등을 구분하지 않는 coarse label이므로 Addverb의 7개 클래스에 자동
매핑하면 안 된다. 대소문자 표기와 실제 `movin object` 오타만 정규화했다.

## 권장 split 후보

| split | 시퀀스 | 이미지 | door | fixed object | moving object | person | bbox 없는 이미지 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| train | 42 | 25158 | 5031 | 112718 | 382 | 3953 | 525 |
| valid | 6 | 3606 | 759 | 16095 | 100 | 905 | 10 |
| test | 6 | 3656 | 939 | 19751 | 46 | 812 | 63 |

- train: S_I_001~042
- valid: S_I_043~048
- test: S_I_049~054(공식 Validation)
- 같은 주행 시퀀스의 연속 프레임을 서로 다른 split으로 나누지 않는 약 78/11/11 구성
- 공식 Validation을 검증과 테스트에 동시에 사용하지 않고 독립 test로 보존
- bbox 없는 이미지 598장은 정상 배경 또는 누락 annotation일 수 있으므로 `aihub_unannotated_images.csv` 기준 검수 필요
- 이 보고서는 권고안만 산출했으며 원본 이동, split 생성 및 학습은 수행하지 않음
