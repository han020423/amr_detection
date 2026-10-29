# Addverb 전체 + AI-Hub Job 9~12 검수본 데이터 준비

> 자동 후보와 미검수 Job 13~14는 학습에 사용하지 않음

## 데이터 구성

- 기존 학습 manifest: 17,870개
- 신규 AI-Hub 검수 Train: 264장 × 2회
- 최종 학습 manifest: 18,398개
- AI-Hub Validation: 기존 130 + 신규 71 = 201장
- AI-Hub Test: 기존 130 + 신규 65 = 195장
- 신규 이미지 저장: hardlink 400, copy 0장
- 제거한 신규 pallet bbox: 1,013개
- pallet 제거 후 빈 라벨로 유지한 신규 이미지: 183장
- 기존/신규 원본 frame 중복: 0건

## 학습 annotation 노출

| 클래스 | bbox | 비율 |
| --- | ---: | ---: |
| AMR | 3,900 | 13.16% |
| cart | 1,153 | 3.89% |
| forklift | 8,274 | 27.91% |
| palletjack | 8,111 | 27.36% |
| person | 8,203 | 27.67% |

## 평가 원칙

- 이전 AI-Hub 고정 Test 130장과 신규 포함 Test 195장을 둘 다 평가
- Addverb Test 1,992장과 LOCO Test 423장은 이전 실험과 동일하게 유지
- 신규 Validation/Test는 학습 manifest에 포함하지 않음
- AI-Hub에는 AMR 양성이 없으므로 AMR은 Addverb Test로 판단
