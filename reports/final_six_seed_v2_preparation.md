# 최종 6-class Seed v2 데이터 준비

> AI-Hub 검수 1,050장 기반, 자동 후보 미사용

## AI-Hub 확정 데이터

- 기존/신규/전체: 450/600/1,050장
- Train/Validation/Test: 790/130/130장
- 촬영 시퀀스: Train 32, Validation 11, Test 11개
- split 사이 이미지 및 촬영 시퀀스 중복: 0건
- 신규 이미지 저장: hardlink 600, copy 0장

## Seed v2 학습 구성

- AI-Hub Train 790장 × 2회
- Addverb replay 138장, LOCO replay 500장
- 전체 학습 항목 2,218개, 고유 이미지 1,428장
- Validation/Test 130/130장

## 학습 노출 기준 annotation

| 클래스 | bbox | 비율 |
| --- | ---: | ---: |
| AMR | 108 | 0.97% |
| cart | 610 | 5.47% |
| forklift | 368 | 3.30% |
| pallet | 8,612 | 77.26% |
| palletjack | 800 | 7.18% |
| person | 649 | 5.82% |

## 주의

- 신규 600장은 active-learning으로 선별된 표본이라 전체 AI-Hub 분포의 무작위 표본이 아님
- AI-Hub validation/test에는 AMR 양성이 없어 AMR은 Addverb 평가로만 확인
- Test는 학습과 early stopping에 사용하지 않음
